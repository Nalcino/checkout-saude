import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { Meta, MetaPage, Operator, Pipeline } from '../../models/crm.model';
import { Action } from '../../services/action';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { OperatorPicker } from '../operator-picker/operator-picker';

/** A página da clínica no Facebook: ligar, dividir os leads, buscar os que faltaram e desligar. */
@Component({
  selector: 'app-meta-connection',
  imports: [OperatorPicker],
  templateUrl: './meta-connection.html',
  styleUrls: ['../../pages/management.css', '../whatsapp-connection/whatsapp-connection.css'],
})
export class MetaConnection {
  private readonly api = inject(CrmApi);
  readonly organizationId = input.required<string>();
  readonly pipelines = input.required<Pipeline[]>();
  readonly operators = input.required<Operator[]>();
  protected readonly action = new Action();

  protected readonly current = signal<Meta | null>(null);
  /** Páginas para escolher. Vazio quando o formulário está fechado. */
  protected readonly pages = signal<MetaPage[] | null>(null);
  protected readonly owners = signal<string[]>([]);
  protected readonly confirming = signal(false);

  protected readonly pipeline = computed(
    () => this.pipelines().find((p) => p.id === this.current()?.source?.pipeline_id)?.name,
  );
  protected readonly ownersChanged = computed(() => {
    const saved = this.current()?.source?.owner_ids ?? [];
    return saved.length !== this.owners().length || saved.some((o) => !this.owners().includes(o));
  });

  constructor() {
    effect(() => {
      this.organizationId();
      untracked(() => this.load());
    });
  }

  protected async load(): Promise<void> {
    try {
      const found = await this.api.meta(this.organizationId());
      this.current.set(found);
      this.owners.set(found.source?.owner_ids ?? []);
    } catch (error) {
      this.action.error.set(toApiError(error).message);
    }
  }

  protected async choose(): Promise<void> {
    await this.action.run(async () => {
      this.pages.set(await this.api.metaPages(this.organizationId()));
      return '';
    });
  }

  protected async connect(event: Event, page: string, pipeline: string): Promise<void> {
    event.preventDefault();
    const done = await this.action.run(async () => {
      await this.api.connectMeta(this.organizationId(), page, pipeline, this.owners());
      return 'Página ligada. Os próximos leads entram no funil.';
    });
    // Depois de uma recusa, o formulário continua como estava.
    if (!done) return;
    this.pages.set(null);
    await this.load();
  }

  /** Alguém tirou o acesso e devolveu: refaz o pedido com o que já estava escolhido. */
  protected async reconnect(): Promise<void> {
    const { page_id, source } = this.current()!;
    await this.action.run(async () => {
      const org = this.organizationId();
      await this.api.connectMeta(org, page_id!, source!.pipeline_id, source!.owner_ids);
      return 'Página ligada de novo. Busque os leads recentes para não perder nenhum.';
    });
    await this.load();
  }

  protected async saveOwners(): Promise<void> {
    const source = this.current()!.source!;
    await this.action.run(async () => {
      await this.api.setLeadOwners(this.organizationId(), source.id, this.owners());
      return 'A divisão vale a partir do próximo lead.';
    });
    await this.load();
  }

  protected async recover(): Promise<void> {
    await this.action.run(async () => {
      const { added, more } = await this.api.recoverMeta(this.organizationId());
      if (!added) return 'Nenhum lead faltando nos últimos 7 dias.';
      const found = added === 1 ? '1 lead entrou no funil.' : `${added} leads entraram no funil.`;
      return more ? `${found} Ainda há outros: busque de novo.` : found;
    });
    await this.load();
  }

  protected async disconnect(): Promise<void> {
    await this.action.run(async () => {
      await this.api.disconnectMeta(this.organizationId());
      return 'Página desligada. Os leads que já entraram continuam no funil.';
    });
    this.confirming.set(false);
    await this.load();
  }
}
