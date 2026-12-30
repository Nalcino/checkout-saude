import { NgTemplateOutlet } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { MainNav } from '../../components/main-nav/main-nav';
import { Dashboard, Organization, Pipeline } from '../../models/crm.model';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { money, whole } from '../../services/format';
import { PERIODS, PeriodId, duration, percent, periodOf } from '../../services/period';
import { WhatsAppStatus } from '../../components/whatsapp-status/whatsapp-status';
import { Session } from '../../services/session';

/** Resultados de um funil no período, para a gestão, a operação e a clínica. */
@Component({
  selector: 'app-dashboard-page',
  imports: [MainNav, NgTemplateOutlet, WhatsAppStatus],
  templateUrl: './dashboard-page.html',
  styleUrls: ['../shell.css', './dashboard-page.css'],
})
export class DashboardPage implements OnInit {
  /** Vêm da URL, para recarregar a página sem perder o lugar. */
  readonly clinica = input<string>();
  readonly funil = input<string>();
  readonly periodo = input<string>();

  private readonly api = inject(CrmApi);
  private readonly router = inject(Router);
  private readonly session = inject(Session);
  private readonly lifetime = inject(DestroyRef);
  protected readonly periods = PERIODS;
  protected readonly money = money;
  protected readonly whole = whole;
  protected readonly percent = percent;
  protected readonly duration = duration;

  protected readonly organizations = signal<Organization[]>([]);
  protected readonly organizationId = signal('');
  protected readonly pipelines = signal<Pipeline[]>([]);
  protected readonly pipelineId = signal('');
  protected readonly period = signal<PeriodId>('30');
  protected readonly data = signal<Dashboard | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  /** Respostas de uma escolha anterior são descartadas. */
  private version = 0;

  protected readonly won = computed(() =>
    (this.data()?.sources ?? []).reduce((total, source) => total + source.won, 0),
  );
  protected readonly ticket = computed(() => {
    const sales = this.data()?.sales;
    return sales?.with_value ? money(Math.round(sales.value_cents / sales.with_value)) : '–';
  });
  protected readonly funnelBars = computed(() => {
    const { funnel = [], leads = 0 } = this.data() ?? {};
    return funnel.map((s) => ({ name: s.name, count: s.leads, share: percent(s.leads, leads) }));
  });
  protected readonly lossBars = computed(() => {
    const losses = this.data()?.losses ?? [];
    const total = losses.reduce((sum, loss) => sum + loss.count, 0);
    return losses.map((l) => ({ name: l.reason, count: l.count, share: percent(l.count, total) }));
  });

  async ngOnInit(): Promise<void> {
    this.period.set(PERIODS.find((p) => p.id === this.periodo())?.id ?? '30');
    try {
      const list = await this.api.organizations();
      this.organizations.set(list);
      const first =
        list.find((o) => o.id === this.clinica()) ?? list.find((o) => o.active) ?? list[0];
      if (first) return await this.openOrganization(first.id, this.funil());
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
    this.loading.set(false);
  }

  protected async openOrganization(id: string, pipeline?: string): Promise<void> {
    const version = this.restart();
    this.organizationId.set(id);
    this.pipelines.set([]);
    this.pipelineId.set('');
    try {
      const pipelines = await this.api.pipelines(id);
      if (version !== this.version) return;
      this.pipelines.set(pipelines);
      const first =
        pipelines.find((p) => p.id === pipeline) ?? pipelines.find((p) => p.active) ?? pipelines[0];
      this.pipelineId.set(first?.id ?? '');
    } catch (error) {
      if (version === this.version) this.error.set(toApiError(error).message);
    }
    if (version === this.version) await this.load();
  }

  protected async openPipeline(id: string): Promise<void> {
    this.pipelineId.set(id);
    await this.load();
  }

  protected async openPeriod(id: string): Promise<void> {
    this.period.set(id as PeriodId);
    await this.load();
  }

  protected change(now: number, before: number): string {
    if (now === before) return 'Igual ao período anterior';
    return `${whole(before)} no período anterior`;
  }

  protected width(count: number, bars: { count: number }[]): number {
    return (100 * count) / Math.max(1, ...bars.map((bar) => bar.count));
  }

  private async load(): Promise<void> {
    const failed = this.error();
    const version = this.restart();
    this.remember();
    if (!this.pipelineId()) {
      this.error.set(failed);
      this.loading.set(false);
      return;
    }
    const { start, end } = periodOf(this.period(), new Date());
    try {
      const data = await this.api.dashboard(this.organizationId(), this.pipelineId(), start, end);
      if (version === this.version) this.data.set(data);
    } catch (error) {
      if (version === this.version) this.error.set(toApiError(error).message);
    }
    if (version === this.version) this.loading.set(false);
  }

  private restart(): number {
    this.data.set(null);
    this.error.set('');
    this.loading.set(true);
    return ++this.version;
  }

  private remember(): void {
    // Quem já saiu daqui não pode ser trazido de volta por uma resposta atrasada.
    if (!this.session.user() || this.lifetime.destroyed) return;
    this.router.navigate([], {
      queryParams: {
        clinica: this.organizationId() || null,
        funil: this.pipelineId() || null,
        periodo: this.period(),
      },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
}
