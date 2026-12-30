import { Component, computed, inject, input, linkedSignal, signal } from '@angular/core';
import { AgendaItem, Appointment, Busy, Opportunity, Professional } from '../../models/crm.model';
import { addDays, startOfDay, within } from '../../services/agenda';
import { toApiError } from '../../services/api-error';
import { BoardStore } from '../../services/board-store';
import { CrmApi } from '../../services/crm-api';
import { APPOINTMENT, clock, isLate, toLocalInput, weekday } from '../../services/format';

const MINUTES = [15, 20, 30, 40, 45, 60, 90, 120];

const addMinutes = (iso: string, minutes: number) =>
  new Date(Date.parse(iso) + minutes * 60_000).toISOString();

/** Um formulário aberto: consulta nova ou a marcada, em mudança de horário. */
interface Draft {
  appointment: Appointment | null;
  /** O mesmo em todas as tentativas: reenviar não duplica. */
  requestId: string;
  professional: string;
  when: string;
  minutes: number;
}

/** A consulta da oportunidade aberta: marcar, confirmar, remarcar e registrar a presença. */
@Component({
  selector: 'app-card-appointment',
  templateUrl: './card-appointment.html',
  styleUrls: ['../card-tasks/card-tasks.css', './card-appointment.css'],
})
export class CardAppointment {
  protected readonly store = inject(BoardStore);
  private readonly api = inject(CrmApi);
  readonly card = input.required<Opportunity>();
  readonly editable = input.required<boolean>();
  protected readonly names = APPOINTMENT;
  protected readonly weekday = weekday;
  protected readonly clock = clock;
  private readonly cardId = computed(() => this.card().id);

  private readonly all = computed(() => this.store.selected()?.appointments ?? []);
  protected readonly upcoming = computed(() =>
    this.all().find((a) => a.status === 'scheduled' || a.status === 'confirmed'),
  );
  protected readonly past = computed(() =>
    this.all().filter((a) => a.status === 'attended' || a.status === 'missed'),
  );
  /** Já começou: agora só falta dizer se a pessoa foi. */
  protected readonly started = computed(() => {
    const next = this.upcoming();
    return !!next && isLate(next.starts_at, this.store.now());
  });

  protected readonly error = signal('');
  protected readonly professionals = signal<Professional[] | null>(null);
  protected readonly busy = signal<{ from: string; to: string; whole: boolean }[]>([]);
  protected readonly canceling = linkedSignal({ source: this.cardId, computation: () => false });
  protected readonly draft = linkedSignal<string, Draft | null>({
    source: this.cardId,
    computation: () => null,
  });
  protected readonly durations = computed(() => {
    const own = this.draft()?.minutes ?? 30;
    return MINUTES.includes(own) ? MINUTES : [...MINUTES, own].sort((a, b) => a - b);
  });
  private version = 0;

  protected async start(appointment: AgendaItem | null): Promise<void> {
    this.error.set('');
    this.canceling.set(false);
    this.busy.set([]);
    this.professionals.set(null);
    const tomorrow = addDays(new Date(), 1);
    tomorrow.setHours(9);
    const draft: Draft = {
      appointment,
      requestId: crypto.randomUUID(),
      professional: appointment?.professional_id ?? '',
      when: toLocalInput(appointment ? new Date(appointment.starts_at) : tomorrow),
      minutes: appointment?.minutes ?? 30,
    };
    this.draft.set(draft);
    try {
      const list = await this.api.professionals(this.store.organizationId());
      if (this.draft() !== draft) return;
      const active = list.filter((p) => p.active);
      this.professionals.set(active);
      const known = active.some((p) => p.id === draft.professional);
      const professional = known ? draft.professional : active.length === 1 ? active[0].id : '';
      this.draft.set({ ...draft, professional });
      await this.look(professional, draft.when);
    } catch (error) {
      if (this.draft() === draft) this.error.set(toApiError(error).message);
    }
  }

  /** Mostra o que o profissional já tem no dia. Quem recusa um horário ocupado é a API. */
  protected async look(professional: string, when: string): Promise<void> {
    const version = ++this.version;
    this.busy.set([]);
    const day = startOfDay(new Date(when));
    if (!professional || !(day.getFullYear() > 2020 && day.getFullYear() < 2099)) return;
    const own = this.draft()?.appointment?.id;
    try {
      const org = this.store.organizationId();
      const nothing: Busy = { periods: [], unknown: [] };
      const [found, google] = await Promise.all([
        this.api.agenda(org, day, addDays(day, 1)),
        this.api.busy(org, day, addDays(day, 1)).catch(() => nothing),
      ]);
      if (version !== this.version) return;
      const booked = found
        .filter((a) => a.id !== own && a.status !== 'missed')
        .map((a) => ({ ...a, ends_at: addMinutes(a.starts_at, a.minutes) }));
      this.busy.set(
        [...booked, ...google.periods]
          .filter((p) => p.professional_id === professional)
          .flatMap((p) => within(p, day) ?? [])
          .sort((a, b) => Date.parse(a.from) - Date.parse(b.from)),
      );
    } catch {
      // Só uma ajuda: sem ela, ainda dá para marcar.
    }
  }

  protected async save(
    event: Event,
    professional_id: string,
    when: string,
    minutes: string,
  ): Promise<void> {
    event.preventDefault();
    const draft = this.draft();
    if (!draft) return;
    const date = new Date(when);
    const problem = !professional_id
      ? 'Escolha o profissional.'
      : !(date.getTime() > Date.now() && date.getFullYear() < 2100)
        ? 'Escolha um dia e uma hora que ainda não passaram.'
        : '';
    this.error.set(problem);
    if (problem) return;
    const slot = { professional_id, starts_at: date.toISOString(), minutes: Number(minutes) };
    const saved = draft.appointment
      ? await this.store.reschedule(this.card(), draft.appointment, slot)
      : await this.store.book(this.card(), { request_id: draft.requestId, ...slot });
    if (saved) this.draft.set(null);
  }

  protected async cancel(appointment: Appointment): Promise<void> {
    if (await this.store.setAppointment(this.card(), appointment, 'canceled')) {
      this.canceling.set(false);
    }
  }
}
