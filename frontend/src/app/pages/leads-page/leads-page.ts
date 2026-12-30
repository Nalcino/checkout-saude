import { DatePipe } from '@angular/common';
import {
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  input,
  linkedSignal,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { ImportSheet } from '../../components/import-sheet/import-sheet';
import { MainNav } from '../../components/main-nav/main-nav';
import { MetaConnection } from '../../components/meta-connection/meta-connection';
import { OperatorPicker } from '../../components/operator-picker/operator-picker';
import { WhatsAppConnection } from '../../components/whatsapp-connection/whatsapp-connection';
import { LeadSource, Operator, Organization, Pipeline } from '../../models/crm.model';
import { Action } from '../../services/action';
import { toApiError } from '../../services/api-error';
import { WhatsAppStatus } from '../../components/whatsapp-status/whatsapp-status';
import { CrmApi } from '../../services/crm-api';

const NEW = 'new';

/** Por onde os leads entram: planilha e sistemas externos. */
@Component({
  selector: 'app-leads-page',
  imports: [
    DatePipe,
    ImportSheet,
    MainNav,
    MetaConnection,
    OperatorPicker,
    WhatsAppConnection,
    WhatsAppStatus,
  ],
  templateUrl: './leads-page.html',
  styleUrls: [
    '../shell.css',
    '../../components/panel.css',
    '../management.css',
    './leads-page.css',
  ],
})
export class LeadsPage implements OnInit {
  readonly clinica = input<string>();
  private readonly api = inject(CrmApi);
  private readonly router = inject(Router);
  private readonly lifetime = inject(DestroyRef);
  protected readonly action = new Action();
  protected readonly importer = viewChild(ImportSheet);
  protected readonly address = `${location.origin}/api/leads`;

  protected readonly example = JSON.stringify(
    {
      name: 'Maria Souza',
      phone: '11 95555-0100',
      email: 'maria@exemplo.com',
      title: 'Clareamento',
      message: 'Prefiro à tarde',
      consent: true,
      external_id: '123',
    },
    null,
    2,
  );

  protected readonly organizations = signal<Organization[]>([]);
  protected readonly organizationId = signal('');
  protected readonly organization = computed(() =>
    this.organizations().find((o) => o.id === this.organizationId()),
  );
  protected readonly pipelines = signal<Pipeline[]>([]);
  protected readonly activePipelines = computed(() => this.pipelines().filter((p) => p.active));
  protected readonly operators = signal<Operator[]>([]);
  protected readonly sources = signal<LeadSource[] | null>(null);
  protected readonly loading = signal(true);

  /** Id da integração aberta, NEW para o cadastro ou vazio. */
  protected readonly opened = signal('');
  protected readonly creating = computed(() => this.opened() === NEW);
  protected readonly selected = computed(() => this.sources()?.find((s) => s.id === this.opened()));
  protected readonly confirming = linkedSignal({ source: this.opened, computation: () => false });
  /** Começa pelo que está salvo e volta a ele ao trocar de integração. */
  protected readonly owners = linkedSignal<string, string[]>({
    source: this.opened,
    computation: (id) => untracked(this.sources)?.find((s) => s.id === id)?.owner_ids ?? [],
  });
  protected readonly ownersChanged = computed(() => {
    const saved = this.selected()?.owner_ids ?? [];
    const chosen = this.owners();
    return saved.length !== chosen.length || saved.some((id) => !chosen.includes(id));
  });
  /** Só em memória, e some ao trocar de integração. */
  protected readonly token = linkedSignal({ source: this.opened, computation: () => '' });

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
    this.open('');
    this.organizationId.set(id);
    this.pipelines.set([]);
    this.operators.set([]);
    this.sources.set(null);
    if (!this.lifetime.destroyed) {
      const queryParams = id === this.clinica() ? {} : { clinica: id, funil: null };
      this.router.navigate(['/leads'], {
        queryParams,
        queryParamsHandling: 'merge',
        replaceUrl: true,
      });
    }
    try {
      const [pipelines, operators, sources] = await Promise.all([
        this.api.pipelines(id),
        this.api.operators(id),
        this.api.leadSources(id),
      ]);
      // Outra clínica foi escolhida enquanto esta carregava.
      if (id !== this.organizationId()) return;
      this.pipelines.set(pipelines);
      this.operators.set(operators);
      this.sources.set(sources);
    } catch (error) {
      if (id === this.organizationId()) this.action.error.set(toApiError(error).message);
    }
  }

  protected pipelineName(source: LeadSource): string {
    return this.pipelines().find((p) => p.id === source.pipeline_id)?.name ?? '';
  }

  protected receivers(source: LeadSource): string {
    const names = this.operators().filter((o) => source.owner_ids.includes(o.id));
    return names.length ? names.map((o) => o.name).join(', ') : 'sem responsável';
  }

  protected open(id: string): void {
    this.action.clear();
    this.opened.set(id);
  }

  protected startCreating(): void {
    this.open(NEW);
  }

  protected async create(event: Event, text: string, pipeline: string): Promise<void> {
    event.preventDefault();
    const name = text.trim();
    if (!name) {
      this.action.clear();
      this.action.error.set('Dê um nome para a integração.');
      return;
    }
    await this.change(async (org) => {
      const { source, token } = await this.api.createLeadSource(org, name, pipeline, this.owners());
      this.sources.update((list) => [...(list ?? []), source]);
      this.opened.set(source.id);
      this.token.set(token);
      return `${source.name} criada.`;
    });
  }

  protected async saveOwners(source: LeadSource): Promise<void> {
    await this.change(async (org) => {
      await this.api.setLeadOwners(org, source.id, this.owners());
      return `${source.name}: a divisão vale a partir do próximo lead.`;
    });
  }

  protected async setActive(source: LeadSource, active: boolean): Promise<void> {
    await this.change(async (org) => {
      await this.api.activateLeadSource(org, source.id, active);
      if (!active) this.token.set('');
      return `${source.name} ${active ? 'reativada' : 'desativada'}.`;
    });
  }

  protected async renew(source: LeadSource): Promise<void> {
    await this.change(async (org) => {
      const { token } = await this.api.renewLeadToken(org, source.id);
      this.confirming.set(false);
      this.token.set(token);
      return 'Código trocado. O anterior deixou de valer.';
    });
  }

  protected async copy(field: HTMLInputElement): Promise<void> {
    this.action.clear();
    try {
      await navigator.clipboard.writeText(field.value);
      this.action.status.set('Código copiado.');
    } catch {
      field.select();
      this.action.status.set('O código está selecionado. Copie com o teclado.');
    }
  }

  private async change(work: (org: string) => Promise<string>): Promise<void> {
    const org = this.organizationId();
    await this.action.run(() => work(org));
    // Também depois de uma falha: a resposta pode ter se perdido com a mudança já feita.
    const sources = await this.api.leadSources(org).catch(() => null);
    if (sources && org === this.organizationId()) this.sources.set(sources);
  }
}
