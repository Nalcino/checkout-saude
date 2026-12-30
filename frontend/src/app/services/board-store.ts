import { DestroyRef, Injectable, computed, inject, signal } from '@angular/core';
import {
  Appointment,
  Column,
  Consent,
  Contact,
  LossReason,
  Opportunity,
  OpportunityDetail,
  NewTask,
  Operator,
  Organization,
  PendingTask,
  Pipeline,
  Slot,
  Task,
  User,
} from '../models/crm.model';
import { ApiError, toApiError } from './api-error';
import { CrmApi } from './crm-api';
import { daysUntil, isLate, normalize } from './format';
import { poll } from './poll';
import { Session } from './session';

export const FILTERS = ['Todos', 'Meus', 'Sem responsável', 'Perdidas'] as const;
export type Filter = (typeof FILTERS)[number];

const STALE = 'Não foi possível atualizar o quadro. Ele pode estar desatualizado.';

export interface ColumnView extends Column {
  /** Há mais cards no servidor do que os carregados. */
  hidden: number;
}

export interface TaskGroup {
  name: string;
  tasks: PendingTask[];
}

/** Só adianta na tela o que a API já garante: operador mexe no que é dele ou está sem dono. */
export function canChange(
  user: User | null,
  organization: Organization | undefined,
  card: Opportunity,
) {
  if (!user || !organization?.active || user.role === 'client') return false;
  return user.role !== 'operator' || !card.owner_id || card.owner_id === user.id;
}

/** Estado do quadro. Vive junto da página: sair dela descarta os dados das pessoas. */
@Injectable()
export class BoardStore {
  private readonly api = inject(CrmApi);
  private readonly session = inject(Session);
  private version = 0;
  private opening = 0;
  private watching = false;

  readonly organizations = signal<Organization[]>([]);
  readonly organizationId = signal('');
  readonly pipelines = signal<Pipeline[]>([]);
  readonly pipelineId = signal('');
  readonly reasons = signal<LossReason[]>([]);
  /** Só a gestão distribui, e só ela pode consultar esta lista. */
  readonly operators = signal<Operator[]>([]);
  private readonly columns = signal<Column[]>([]);
  private readonly lost = signal<Opportunity[]>([]);
  readonly tasks = signal<PendingTask[]>([]);
  /** Avança sozinho, para uma tarefa ficar atrasada sem recarregar a página. */
  readonly now = signal(Date.now());
  readonly filter = signal<Filter>('Todos');
  readonly query = signal('');
  readonly selected = signal<OpportunityDetail | null>(null);
  readonly contact = signal<Contact | null>(null);
  readonly loading = signal(true);
  readonly busy = signal(false);
  readonly status = signal('');
  readonly error = signal('');

  readonly organization = computed(() =>
    this.organizations().find((o) => o.id === this.organizationId()),
  );
  readonly pipeline = computed(() => this.pipelines().find((p) => p.id === this.pipelineId()));
  readonly canCreate = computed(
    () =>
      !!this.pipeline()?.active &&
      !!this.organization()?.active &&
      this.session.user()?.role !== 'client',
  );

  readonly view = computed<ColumnView[]>(() => {
    const filter = this.filter();
    const query = normalize(this.query());
    const me = this.session.user()?.id;
    const fits = (card: Opportunity) =>
      normalize(card.contact_name).includes(query) &&
      (filter !== 'Meus' || card.owner_id === me) &&
      (filter !== 'Sem responsável' || !card.owner_id);
    return this.columns().map((column) => {
      if (filter === 'Todos' && !query) {
        return { ...column, hidden: column.count - column.cards.length };
      }
      const source =
        filter === 'Perdidas'
          ? this.lost().filter((card) => card.stage_id === column.stage.id)
          : column.cards;
      const cards = source.filter(fits);
      const value_cents = cards.reduce((total, card) => total + (card.value_cents ?? 0), 0);
      const hidden = filter === 'Perdidas' ? 0 : column.count - column.cards.length;
      return { stage: column.stage, cards, count: cards.length, value_cents, hidden };
    });
  });

  /** O operador vê as tarefas dos cards dele; os demais perfis, as da clínica toda. */
  readonly onlyMine = computed(() => this.session.user()?.role === 'operator');
  readonly dueCount = computed(
    () => this.tasks().filter((t) => daysUntil(t.due_at, this.now()) <= 0).length,
  );
  readonly taskGroups = computed<TaskGroup[]>(() => {
    const now = this.now();
    const late = this.tasks().filter((t) => isLate(t.due_at, now));
    const rest = this.tasks().filter((t) => !isLate(t.due_at, now));
    return [
      { name: 'Atrasadas', tasks: late },
      { name: 'Hoje', tasks: rest.filter((t) => daysUntil(t.due_at, now) === 0) },
      { name: 'Próximas', tasks: rest.filter((t) => daysUntil(t.due_at, now) > 0) },
    ].filter((group) => group.tasks.length);
  });

  constructor() {
    const clock = setInterval(() => this.now.set(Date.now()), 30_000);
    inject(DestroyRef).onDestroy(() => clearInterval(clock));
    poll(() => this.watch(), 15_000);
  }

  canChange(card: Opportunity): boolean {
    return canChange(this.session.user(), this.organization(), card);
  }

  async start(organizationId?: string, pipelineId?: string): Promise<void> {
    try {
      this.organizations.set(await this.api.organizations());
    } catch (error) {
      this.fail(error);
      this.loading.set(false);
      return;
    }
    const list = this.organizations();
    const first =
      list.find((o) => o.id === organizationId) ?? list.find((o) => o.active) ?? list[0];
    if (first) await this.openOrganization(first.id, pipelineId);
    else this.loading.set(false);
  }

  async openOrganization(id: string, pipelineId?: string): Promise<void> {
    const version = this.reset();
    this.organizationId.set(id);
    this.pipelines.set([]);
    this.tasks.set([]);
    this.pipelineId.set('');
    this.reasons.set([]);
    this.operators.set([]);
    try {
      const [pipelines, reasons, operators] = await Promise.all([
        this.api.pipelines(id),
        this.api.lossReasons(id),
        this.session.staff() ? this.api.operators(id) : [],
      ]);
      // Outra clínica foi escolhida enquanto esta carregava.
      if (version !== this.version) return;
      const active = pipelines.filter((p) => p.active);
      this.pipelines.set(active);
      this.reasons.set(reasons.filter((r) => r.active));
      this.operators.set(operators);
      const first = active.find((p) => p.id === pipelineId) ?? active[0];
      if (first) await this.openPipeline(first.id);
      else this.loading.set(false);
    } catch (error) {
      if (version !== this.version) return;
      this.fail(error);
      this.loading.set(false);
    }
  }

  async openPipeline(id: string): Promise<void> {
    this.reset();
    this.pipelineId.set(id);
    await this.refresh();
  }

  async refresh(): Promise<void> {
    const version = ++this.version;
    const [org, pipeline] = [this.organizationId(), this.pipelineId()];
    try {
      const found = await this.load(org, pipeline);
      if (version === this.version) this.show(found);
    } catch (error) {
      if (version === this.version) this.fail(error);
    } finally {
      if (version === this.version) this.loading.set(false);
    }
  }

  /** Traz o que mudou sem ninguém pedir. Não mexe no que a pessoa está fazendo. */
  private async watch(): Promise<void> {
    if (this.watching || this.loading() || this.busy() || !this.pipelineId()) return;
    const [version, opening] = [this.version, this.opening];
    const org = this.organizationId();
    const card = this.selected()?.opportunity.id;
    this.watching = true;
    try {
      const [found, detail] = await Promise.all([
        this.load(org, this.pipelineId()),
        // O contato fica de fora: cada consulta a ele é registrada na auditoria.
        card ? this.api.opportunity(org, card) : null,
      ]);
      // Uma ação da pessoa já trouxe, ou vai trazer, dados mais novos.
      if (version !== this.version || this.busy()) return;
      if (this.error() === STALE || !this.columns().length) this.error.set('');
      this.show(found);
      if (detail && opening === this.opening) this.selected.set(detail);
    } catch {
      if (version === this.version && !this.busy()) this.error.set(STALE);
    } finally {
      this.watching = false;
    }
  }

  private load(org: string, pipeline: string) {
    return Promise.all([
      this.api.board(org, pipeline),
      this.api.lost(org, pipeline),
      this.api.tasks(org, this.onlyMine() ? this.session.user()!.id : null),
    ]);
  }

  private show([columns, lost, tasks]: [Column[], Opportunity[], PendingTask[]]): void {
    this.columns.set(columns);
    this.lost.set(lost);
    this.tasks.set(tasks);
    this.now.set(Date.now());
  }

  async open(card: Pick<Opportunity, 'id' | 'contact_id'>): Promise<void> {
    const opening = ++this.opening;
    const org = this.organizationId();
    try {
      const [detail, contact] = await Promise.all([
        this.api.opportunity(org, card.id),
        this.api.contact(org, card.contact_id),
      ]);
      if (opening !== this.opening) return;
      this.selected.set(detail);
      this.contact.set(contact);
    } catch (error) {
      if (opening === this.opening) this.fail(error);
    }
  }

  /** Quem veio da agenda só conhece a oportunidade. */
  async openById(id: string): Promise<void> {
    const opening = ++this.opening;
    try {
      const { opportunity } = await this.api.opportunity(this.organizationId(), id);
      if (opening === this.opening) await this.open(opportunity);
    } catch (error) {
      if (opening === this.opening) this.fail(error);
    }
  }

  /** A tarefa pode ser de outro funil: o painel precisa das etapas do funil certo. */
  async openTask(task: PendingTask): Promise<void> {
    if (task.pipeline_id !== this.pipelineId()) {
      await this.openPipeline(task.pipeline_id);
      if (task.pipeline_id !== this.pipelineId()) return;
    }
    await this.open({ id: task.opportunity_id, contact_id: task.contact_id });
  }

  close(): void {
    this.opening++;
    this.selected.set(null);
    this.contact.set(null);
  }

  move(card: Opportunity, to: string): Promise<boolean> {
    if (card.stage_id === to) return Promise.resolve(false);
    if (!this.canChange(card)) {
      this.error.set('Você pode ver esta oportunidade, mas não alterá-la.');
      return Promise.resolve(false);
    }
    if (card.status === 'lost') {
      this.error.set('Reabra a oportunidade antes de movê-la.');
      return Promise.resolve(false);
    }
    const stage = this.pipeline()?.stages.find((s) => s.id === to)?.name;
    return this.change(card, `${card.contact_name} foi para ${stage}.`, (org) =>
      this.api.move(org, card.id, card.stage_id, to),
    );
  }

  lose(card: Opportunity, reason: string): Promise<boolean> {
    return this.change(card, `${card.contact_name} saiu do quadro e está em Perdidas.`, (org) =>
      this.api.lose(org, card.id, reason),
    );
  }

  reopen(card: Opportunity): Promise<boolean> {
    return this.change(card, `${card.contact_name} voltou para o quadro.`, (org) =>
      this.api.reopen(org, card.id),
    );
  }

  edit(card: Opportunity, title: string, cents: number | null): Promise<boolean> {
    return this.change(card, 'Oportunidade atualizada.', (org) =>
      this.api.editOpportunity(org, card.id, title, cents),
    );
  }

  setOwner(card: Opportunity, owner: Operator | null): Promise<boolean> {
    const done = owner
      ? `${owner.name} responde por ${card.contact_name}.`
      : `${card.contact_name} ficou sem responsável.`;
    return this.change(card, done, (org) => this.api.setOwner(org, card.id, owner?.id ?? null));
  }

  addTask(card: Opportunity, body: NewTask): Promise<boolean> {
    return this.change(card, 'Tarefa criada.', (org) => this.api.createTask(org, card.id, body));
  }

  editTask(card: Opportunity, task: Task, title: string, dueAt: string): Promise<boolean> {
    return this.change(card, 'Tarefa alterada.', (org) =>
      this.api.editTask(org, task.id, title, dueAt),
    );
  }

  finishTask(card: Pick<Opportunity, 'id' | 'contact_id'>, task: Task): Promise<boolean> {
    return this.change(card, `Tarefa concluída: ${task.title}.`, (org) =>
      this.api.finishTask(org, task.id, true),
    );
  }

  book(card: Opportunity, body: Slot & { request_id: string }): Promise<boolean> {
    return this.change(card, `Consulta de ${card.contact_name} marcada.`, (org) =>
      this.api.book(org, card.id, body),
    );
  }

  reschedule(card: Opportunity, seen: Appointment, slot: Slot): Promise<boolean> {
    return this.change(card, 'Consulta remarcada. Falta confirmar o novo horário.', (org) =>
      this.api.reschedule(org, seen, slot),
    );
  }

  setAppointment(
    card: Opportunity,
    seen: Appointment,
    status: Appointment['status'],
  ): Promise<boolean> {
    const done = {
      scheduled: '',
      confirmed: 'Consulta confirmada.',
      attended: `${card.contact_name} compareceu.`,
      missed: `Falta de ${card.contact_name} registrada.`,
      canceled: 'Consulta desmarcada.',
    }[status];
    return this.change(card, done, (org) => this.api.setAppointment(org, seen, status));
  }

  addNote(card: Opportunity, text: string): Promise<boolean> {
    return this.change(card, 'Anotação salva no histórico.', (org) =>
      this.api.addNote(org, card.id, text),
    );
  }

  sendMessage(card: Opportunity, requestId: string, text: string): Promise<boolean> {
    return this.change(card, `Mensagem para ${card.contact_name} enviada.`, (org) =>
      this.api.sendMessage(org, card.id, requestId, text),
    );
  }

  setConsent(card: Opportunity, consent: Consent): Promise<boolean> {
    return this.change(card, 'Autorização de contato atualizada.', (org) =>
      this.api.setConsent(org, card.contact_id, consent),
    );
  }

  async created(card: Opportunity): Promise<void> {
    this.filter.set('Todos');
    this.query.set('');
    this.error.set('');
    this.status.set(`${card.contact_name} entrou no quadro.`);
    await Promise.all([this.refresh(), this.open(card)]);
  }

  /** Uma alteração por vez. Se falhar, recarrega: alguém pode ter mudado o card antes. */
  private async change(
    card: Pick<Opportunity, 'id' | 'contact_id'>,
    done: string,
    action: (org: string) => Promise<unknown>,
  ): Promise<boolean> {
    if (this.busy()) return false;
    const org = this.organizationId();
    this.busy.set(true);
    this.error.set('');
    this.status.set('');
    try {
      await action(org);
      if (org === this.organizationId()) this.status.set(done);
      return true;
    } catch (error) {
      if (org === this.organizationId()) this.fail(error);
      return false;
    } finally {
      if (org === this.organizationId() && this.session.user()) {
        const open = this.selected()?.opportunity.id === card.id;
        await Promise.all([this.refresh(), open ? this.open(card) : null]);
      }
      this.busy.set(false);
    }
  }

  private reset(): number {
    this.close();
    this.columns.set([]);
    this.lost.set([]);
    this.error.set('');
    this.status.set('');
    this.loading.set(true);
    return ++this.version;
  }

  private fail(error: unknown): ApiError {
    const parsed = toApiError(error);
    this.error.set(parsed.message);
    return parsed;
  }
}
