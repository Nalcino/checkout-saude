import {
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  OnInit,
  afterNextRender,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';
import { Router } from '@angular/router';
import { MainNav } from '../../components/main-nav/main-nav';
import { Organization, Pipeline, StageAppointment, StageDraft } from '../../models/crm.model';
import { Action } from '../../services/action';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { WhatsAppStatus } from '../../components/whatsapp-status/whatsapp-status';
import { normalize } from '../../services/format';

const MAX_STAGES = 30;

/** Linha em edição. A chave acompanha a etapa quando ela muda de lugar. */
interface Row extends StageDraft {
  key: number;
}

/** Funis e etapas de cada clínica. */
@Component({
  selector: 'app-pipelines-page',
  imports: [MainNav, WhatsAppStatus],
  templateUrl: './pipelines-page.html',
  styleUrls: ['../shell.css', '../management.css', './pipelines-page.css'],
})
export class PipelinesPage implements OnInit {
  readonly clinica = input<string>();
  private readonly api = inject(CrmApi);
  private readonly router = inject(Router);
  private readonly lifetime = inject(DestroyRef);
  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  protected readonly action = new Action();
  protected readonly maxStages = MAX_STAGES;

  protected readonly organizations = signal<Organization[]>([]);
  protected readonly organizationId = signal('');
  protected readonly organization = computed(() =>
    this.organizations().find((o) => o.id === this.organizationId()),
  );
  protected readonly pipelines = signal<Pipeline[] | null>(null);
  protected readonly loading = signal(true);

  /** O funil como foi aberto. Nulo no cadastro de um novo. */
  protected readonly original = signal<Pipeline | null>(null);
  protected readonly editing = signal(false);
  protected readonly name = signal('');
  protected readonly rows = signal<Row[]>([]);
  protected readonly confirming = signal(false);
  private keys = 0;

  protected readonly hasWon = computed(() => this.rows().some((row) => row.won));
  protected readonly removed = computed(() => {
    const kept = new Set(this.rows().map((row) => row.id));
    return (this.original()?.stages ?? []).filter((stage) => !kept.has(stage.id));
  });
  protected readonly changed = computed(() => {
    const before = this.original();
    if (!before) return true;
    const view = (stages: StageDraft[]) =>
      JSON.stringify(stages.map((s) => [s.id, s.name, s.won, s.appointment]));
    return before.name !== this.name() || view(before.stages) !== view(this.rows());
  });

  async ngOnInit(): Promise<void> {
    try {
      const list = await this.api.organizations();
      this.organizations.set(list);
      const first =
        list.find((o) => o.id === this.clinica()) ?? list.find((o) => o.active) ?? list[0];
      if (first) await this.openOrganization(first.id);
    } catch (error) {
      this.action.error.set(toApiError(error).message);
    }
    this.loading.set(false);
  }

  protected async openOrganization(id: string): Promise<void> {
    this.close();
    this.organizationId.set(id);
    this.pipelines.set(null);
    if (!this.lifetime.destroyed && id !== this.clinica()) {
      this.router.navigate([], {
        queryParams: { clinica: id, funil: null },
        queryParamsHandling: 'merge',
        replaceUrl: true,
      });
    }
    try {
      const pipelines = await this.api.pipelines(id);
      // Outra clínica foi escolhida enquanto esta carregava.
      if (id === this.organizationId()) this.pipelines.set(pipelines);
    } catch (error) {
      if (id === this.organizationId()) this.action.error.set(toApiError(error).message);
    }
  }

  protected open(pipeline: Pipeline | null): void {
    this.action.clear();
    this.confirming.set(false);
    this.original.set(pipeline);
    this.name.set(pipeline?.name ?? '');
    const stages: StageDraft[] = pipeline?.stages ?? [
      { name: 'Novo lead', won: false, appointment: null },
      { name: 'Em atendimento', won: false, appointment: null },
      { name: 'Venda', won: true, appointment: null },
    ];
    this.rows.set(
      stages.map(({ id, name, won, appointment }) => ({
        key: this.keys++,
        id,
        name,
        won,
        appointment,
      })),
    );
    this.editing.set(true);
  }

  protected close(): void {
    this.action.clear();
    this.editing.set(false);
    this.original.set(null);
  }

  protected update(key: number, changes: Partial<StageDraft>): void {
    this.rows.update((rows) => rows.map((row) => (row.key === key ? { ...row, ...changes } : row)));
  }

  /** Cada situação da agenda leva a uma etapa só: escolher aqui tira da outra. */
  protected follow(key: number, value: string): void {
    const appointment = (value || null) as StageAppointment;
    this.rows.update((rows) =>
      rows.map((row) =>
        row.key === key
          ? { ...row, appointment }
          : appointment && row.appointment === appointment
            ? { ...row, appointment: null }
            : row,
      ),
    );
  }

  protected add(): void {
    const key = this.keys++;
    this.rows.update((rows) => {
      // Antes da venda final, que costuma ser a última.
      const at = rows.at(-1)?.won ? rows.length - 1 : rows.length;
      return [
        ...rows.slice(0, at),
        { key, name: '', won: false, appointment: null },
        ...rows.slice(at),
      ];
    });
    this.focus(key, 'input');
  }

  protected move(index: number, by: -1 | 1): void {
    const { key } = this.rows()[index];
    this.rows.update((rows) => {
      const next = [...rows];
      [next[index], next[index + by]] = [next[index + by], next[index]];
      return next;
    });
    this.focus(key, by < 0 ? '.up' : '.down');
  }

  protected remove(index: number): void {
    this.rows.update((rows) => rows.filter((_, other) => other !== index));
    const next = this.rows()[Math.min(index, this.rows().length - 1)];
    if (next) this.focus(next.key, 'input');
  }

  protected async save(event: Event): Promise<void> {
    event.preventDefault();
    const name = this.name().trim();
    const stages = this.rows().map(({ id, name, won, appointment }) => ({
      id,
      name: name.trim(),
      won,
      appointment,
    }));
    const names = stages.map((stage) => normalize(stage.name));
    const problem = !name
      ? 'Dê um nome ao funil.'
      : names.includes('')
        ? 'Há uma etapa sem nome.'
        : new Set(names).size < names.length
          ? 'Há etapas com o mesmo nome.'
          : stages[0].won
            ? 'A primeira etapa não pode ser de venda.'
            : stages[0].appointment
              ? 'A primeira etapa não pode acompanhar a agenda.'
              : '';
    if (problem) {
      this.action.clear();
      this.action.error.set(problem);
      return;
    }
    const before = this.original();
    await this.change(async (org) => {
      if (before) await this.api.editPipeline(org, before, { name, stages });
      else await this.api.createPipeline(org, name, stages);
      return before ? `${name} atualizado.` : `${name} criado.`;
    });
  }

  protected async setActive(pipeline: Pipeline, active: boolean): Promise<void> {
    await this.change(async (org) => {
      await this.api.editPipeline(org, pipeline, { active });
      return `${pipeline.name} ${active ? 'reativado' : 'desativado'}.`;
    });
  }

  private async change(work: (org: string) => Promise<string>): Promise<void> {
    const org = this.organizationId();
    const saved = await this.action.run(() => work(org));
    if (org !== this.organizationId()) return;
    // Uma recusa mantém a edição aberta: ninguém digita tudo de novo.
    if (saved) this.editing.set(false);
    const pipelines = await this.api.pipelines(org).catch(() => null);
    if (pipelines && org === this.organizationId()) this.pipelines.set(pipelines);
  }

  /** Quem usa o teclado continua na etapa que acabou de mover. */
  private focus(key: number, target: string): void {
    afterNextRender(
      () => {
        const row = this.host.nativeElement.querySelector(`[data-key="${key}"]`);
        const found = row?.querySelector<HTMLButtonElement | HTMLInputElement>(target);
        (found?.disabled ? row?.querySelector<HTMLElement>('input') : found)?.focus();
      },
      { injector: this.injector },
    );
  }
}
