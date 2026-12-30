import { Component, computed, input } from '@angular/core';
import { Task } from '../../models/crm.model';
import { urgency } from '../../services/format';

/** Caixa com a tarefa e o tempo dela. A cor acompanha o prazo, e o texto diz o mesmo. */
@Component({
  selector: 'app-next-action',
  templateUrl: './next-action.html',
  styleUrl: './next-action.css',
})
export class NextAction {
  readonly task = input.required<Task>();
  readonly now = input.required<number>();
  protected readonly urgency = computed(() => urgency(this.task(), this.now()));
}
