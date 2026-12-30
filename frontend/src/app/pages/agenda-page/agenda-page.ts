import { Component, DestroyRef, OnInit, computed, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { MainNav } from '../../components/main-nav/main-nav';
import { Professionals } from '../../components/professionals/professionals';
import { WhatsAppStatus } from '../../components/whatsapp-status/whatsapp-status';
import { AgendaItem, Busy, Organization, Professional } from '../../models/crm.model';
import { addDays, dayKey, parseDay, startOfDay, startOfWeek, within } from '../../services/agenda';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { APPOINTMENT, clock, isLate, weekday } from '../../services/format';
import { poll } from '../../services/poll';
import { Session } from '../../services/session';

const NOTHING: Busy = { periods: [], unknown: [] };

/** As consultas marcadas da clínica, por dia ou semana. Marcar e mudar é pelo card. */
@Component({
  selector: 'app-agenda-page',
  imports: [MainNav, Professionals, RouterLink, WhatsAppStatus],
  templateUrl: './agenda-page.html',
  styleUrls: ['../shell.css', './agenda-page.css'],
})
export class AgendaPage implements OnInit {
  /** Vêm da URL, para recarregar a página sem perder o lugar. */
  readonly clinica = input<string>();
  readonly dia = input<string>();
  readonly modo = input<string>();

  private readonly api = inject(CrmApi);
  private readonly router = inject(Router);
  private readonly lifetime = inject(DestroyRef);
  protected readonly session = inject(Session);
  protected readonly names = APPOINTMENT;
  protected readonly clock = clock;
  protected readonly weekday = weekday;

  protected readonly organizations = signal<Organization[]>([]);
  protected readonly organizationId = signal('');
  protected readonly organization = computed(() =>
    this.organizations().find((o) => o.id === this.organizationId()),
  );
  protected readonly professionals = signal<Professional[]>([]);
  protected readonly professional = signal('');
  protected readonly day = signal(startOfDay(new Date()));
  protected readonly daily = signal(false);
  protected readonly items = signal<AgendaItem[] | null>(null);
  /** Compromissos no Google dos profissionais conectados. */
  private readonly busy = signal(NOTHING);
  protected readonly managing = signal(false);
  protected readonly now = signal(Date.now());
  protected readonly error = signal('');
  /** Respostas de uma escolha anterior são descartadas. */
  private version = 0;

  private readonly start = computed(() => (this.daily() ? this.day() : startOfWeek(this.day())));
  private readonly length = computed(() => (this.daily() ? 1 : 7));
  protected readonly days = computed(() => {
    const today = dayKey(new Date(this.now()));
    const shown = (this.items() ?? []).filter(
      (a) => !this.professional() || a.professional_id === this.professional(),
    );
    return Array.from({ length: this.length() }, (_, index) => {
      const date = addDays(this.start(), index);
      const key = dayKey(date);
      const items = shown.filter((a) => dayKey(new Date(a.starts_at)) === key);
      const entries = [
        ...items.map((item) => ({ id: item.id, at: item.starts_at, item, busy: null })),
        ...this.busy().periods.flatMap((period, order) => {
          const who = this.professionals().find((p) => p.id === period.professional_id);
          const hidden = this.professional() && this.professional() !== period.professional_id;
          const part = hidden ? null : within(period, date);
          const busy = part && { ...part, name: who?.name ?? '' };
          return busy ? [{ id: `google-${order}`, at: busy.from, item: null, busy }] : [];
        }),
      ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
      return { key, name: weekday(date.toISOString()), today: key === today, entries };
    });
  });
  /** De quem a tela pode estar mostrando como livre um horário ocupado. */
  protected readonly unknown = computed(() =>
    this.professionals()
      .filter((p) => p.active && (p.google === 'broken' || this.busy().unknown.includes(p.id)))
      .map((p) => p.name)
      .join(', '),
  );

  constructor() {
    poll(() => this.load(), 30_000);
  }

  async ngOnInit(): Promise<void> {
    this.day.set(parseDay(this.dia()) ?? this.day());
    // Sete colunas não cabem em um celular.
    this.daily.set(this.modo() ? this.modo() === 'dia' : window.innerWidth <= 760);
    try {
      const list = await this.api.organizations();
      this.organizations.set(list);
      const first =
        list.find((o) => o.id === this.clinica()) ?? list.find((o) => o.active) ?? list[0];
      if (first) await this.openOrganization(first.id);
      else this.items.set([]);
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
  }

  protected async openOrganization(id: string): Promise<void> {
    this.organizationId.set(id);
    this.professional.set('');
    this.professionals.set([]);
    this.managing.set(false);
    await Promise.all([this.show(), this.loadProfessionals()]);
  }

  protected async go(by: -1 | 0 | 1): Promise<void> {
    this.day.set(by ? addDays(this.day(), by * this.length()) : startOfDay(new Date()));
    await this.show();
  }

  protected async setDaily(daily: boolean): Promise<void> {
    this.daily.set(daily);
    await this.show();
  }

  /** Já começou e ninguém disse se a pessoa foi. */
  protected pending(item: AgendaItem): boolean {
    const open = item.status === 'scheduled' || item.status === 'confirmed';
    return open && isLate(item.starts_at, this.now());
  }

  /** Conectar ou desconectar o Google também muda os horários ocupados. */
  protected refreshPeople(): void {
    void this.loadProfessionals();
    const start = this.start();
    void this.loadBusy(this.organizationId(), start, addDays(start, this.length()), this.version);
  }

  private async loadProfessionals(): Promise<void> {
    const org = this.organizationId();
    try {
      const list = await this.api.professionals(org);
      if (org === this.organizationId()) this.professionals.set(list);
    } catch (error) {
      if (org === this.organizationId()) this.error.set(toApiError(error).message);
    }
  }

  private async show(): Promise<void> {
    this.items.set(null);
    this.busy.set(NOTHING);
    this.remember();
    await this.load();
  }

  private async load(): Promise<void> {
    const org = this.organizationId();
    if (!org) return;
    const version = ++this.version;
    const start = this.start();
    const end = addDays(start, this.length());
    void this.loadBusy(org, start, end, version);
    try {
      const items = await this.api.agenda(org, start, end);
      if (version !== this.version) return;
      this.items.set(items);
      this.now.set(Date.now());
      this.error.set('');
    } catch (error) {
      if (version === this.version) this.error.set(toApiError(error).message);
    }
  }

  /** À parte: o Google lento ou fora do ar não atrasa as consultas. */
  private async loadBusy(org: string, start: Date, end: Date, version: number): Promise<void> {
    let busy: Busy;
    try {
      busy = await this.api.busy(org, start, end);
    } catch {
      const connected = this.professionals().filter((p) => p.google === 'connected');
      busy = { periods: this.busy().periods, unknown: connected.map((p) => p.id) };
    }
    if (version === this.version) this.busy.set(busy);
  }

  private remember(): void {
    // Quem já saiu daqui não pode ser trazido de volta por uma resposta atrasada.
    if (!this.session.user() || this.lifetime.destroyed) return;
    this.router.navigate([], {
      queryParams: {
        clinica: this.organizationId() || null,
        dia: dayKey(this.day()),
        modo: this.daily() ? 'dia' : 'semana',
      },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
}
