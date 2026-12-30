import { DatePipe } from '@angular/common';
import { Component, computed, inject, linkedSignal } from '@angular/core';
import { Consent } from '../../models/crm.model';
import { BoardStore } from '../../services/board-store';
import { CardAppointment } from '../card-appointment/card-appointment';
import { CardChat } from '../card-chat/card-chat';
import { CardTasks } from '../card-tasks/card-tasks';
import { describe, money, moneyInput, parseMoney, phone } from '../../services/format';
import { Session } from '../../services/session';

@Component({
  selector: 'app-opportunity-panel',
  imports: [CardAppointment, CardChat, CardTasks, DatePipe],
  templateUrl: './opportunity-panel.html',
  styleUrls: ['../panel.css', './opportunity-panel.css'],
})
export class OpportunityPanel {
  protected readonly store = inject(BoardStore);
  protected readonly session = inject(Session);
  protected readonly describe = describe;
  protected readonly money = money;
  protected readonly phone = phone;
  protected readonly booked = computed(() => !!this.card().appointment_at);

  protected readonly card = computed(() => this.store.selected()!.opportunity);
  /** Memorizado: recarregar o mesmo card não pode apagar o que está sendo preenchido. */
  private readonly cardId = computed(() => this.card().id);
  protected readonly editable = computed(() => this.store.canChange(this.card()));
  /** Uma perdida precisa ser reaberta antes. */
  protected readonly changeable = computed(() => this.editable() && this.card().status !== 'lost');
  protected readonly stages = computed(() => this.store.pipeline()?.stages ?? []);
  protected readonly stage = computed(() =>
    this.stages().find((s) => s.id === this.card().stage_id),
  );
  protected readonly next = computed(() => {
    const index = this.stages().findIndex((s) => s.id === this.card().stage_id);
    return this.card().status === 'open' && index >= 0 ? this.stages()[index + 1] : undefined;
  });
  protected readonly lossReason = computed(
    () => this.store.reasons().find((r) => r.id === this.card().loss_reason_id)?.name,
  );
  /** Voltam ao início quando outra oportunidade é aberta. */
  protected readonly losing = linkedSignal({
    source: this.cardId,
    computation: () => false,
  });
  protected readonly reason = linkedSignal({ source: this.cardId, computation: () => '' });

  /** O que estava salvo ao abrir a edição: recarregar o card não troca o que foi digitado. */
  protected readonly draft = linkedSignal<string, { title: string; value: string } | null>({
    source: this.cardId,
    computation: () => null,
  });
  protected readonly problem = linkedSignal({ source: this.draft, computation: () => '' });
  /** Inclui quem responde hoje, mesmo que já não atenda esta clínica. */
  protected readonly owners = computed(() => {
    const { owner_id: id, owner_name: name } = this.card();
    const list = this.store.operators();
    return !id || list.some((o) => o.id === id) ? list : [{ id, name: name ?? '' }, ...list];
  });

  protected startEditing(): void {
    const { title, value_cents } = this.card();
    this.draft.set({ title, value: moneyInput(value_cents) });
  }

  protected async saveEdit(event: Event, title: string, value: string): Promise<void> {
    event.preventDefault();
    const name = title.trim();
    const cents = parseMoney(value);
    this.problem.set(
      !name
        ? 'Diga qual é o procedimento ou interesse.'
        : cents === undefined
          ? 'Escreva o valor como 1.500,00.'
          : '',
    );
    if (!name || cents === undefined) return;
    const card = this.card();
    const same = name === card.title && cents === card.value_cents;
    // Fecha só se foi salva: uma falha não pode apagar o que a pessoa escreveu.
    if (same || (await this.store.edit(card, name, cents))) this.draft.set(null);
  }

  protected async assign(select: HTMLSelectElement): Promise<void> {
    const owner = this.owners().find((o) => o.id === select.value) ?? null;
    const saved = await this.store.setOwner(this.card(), owner);
    if (!saved) select.value = this.card().owner_id ?? '';
  }

  protected async jump(select: HTMLSelectElement): Promise<void> {
    const moved = await this.store.move(this.card(), select.value);
    // Recusada pela API: a lista volta a mostrar a etapa real.
    if (!moved) select.value = this.card().stage_id;
  }

  protected async setConsent(select: HTMLSelectElement, current: Consent): Promise<void> {
    const saved = await this.store.setConsent(this.card(), select.value as Consent);
    if (!saved) select.value = current;
  }

  protected async saveNote(event: Event, field: HTMLTextAreaElement): Promise<void> {
    event.preventDefault();
    const text = field.value.trim();
    // Só limpa se foi salva: uma falha não pode apagar o que a pessoa escreveu.
    if (text && (await this.store.addNote(this.card(), text))) field.value = '';
  }

  protected async lose(): Promise<void> {
    if (await this.store.lose(this.card(), this.reason())) {
      this.losing.set(false);
      this.reason.set('');
    }
  }
}
