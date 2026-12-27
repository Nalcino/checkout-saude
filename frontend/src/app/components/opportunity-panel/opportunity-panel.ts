import { DatePipe } from '@angular/common';
import { Component, computed, inject, linkedSignal } from '@angular/core';
import { Consent } from '../../models/crm.model';
import { BoardStore } from '../../services/board-store';
import { CardTasks } from '../card-tasks/card-tasks';
import { describe, money, phone } from '../../services/format';

@Component({
  selector: 'app-opportunity-panel',
  imports: [CardTasks, DatePipe],
  templateUrl: './opportunity-panel.html',
  styleUrl: '../panel.css',
})
export class OpportunityPanel {
  protected readonly store = inject(BoardStore);
  protected readonly describe = describe;
  protected readonly money = money;
  protected readonly phone = phone;

  protected readonly card = computed(() => this.store.selected()!.opportunity);
  /** Memorizado: recarregar o mesmo card não pode apagar o que está sendo preenchido. */
  private readonly cardId = computed(() => this.card().id);
  protected readonly editable = computed(() => this.store.canChange(this.card()));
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
