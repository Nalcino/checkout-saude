import { Component, computed, inject, input, linkedSignal, signal } from '@angular/core';
import { Opportunity, Task } from '../../models/crm.model';
import { BoardStore } from '../../services/board-store';
import { due, isLate, toLocalInput } from '../../services/format';

/** Um formulário aberto: tarefa nova ou uma existente em edição. */
interface Draft {
  task: Task | null;
  /** O mesmo em todas as tentativas: reenviar não duplica. */
  requestId: string;
  title: string;
  due: string;
}

@Component({
  selector: 'app-card-tasks',
  templateUrl: './card-tasks.html',
  styleUrl: './card-tasks.css',
})
export class CardTasks {
  protected readonly store = inject(BoardStore);
  readonly card = input.required<Opportunity>();
  readonly editable = input.required<boolean>();
  /** Memorizado: recarregar o mesmo card não pode apagar o que está sendo preenchido. */
  private readonly cardId = computed(() => this.card().id);
  protected readonly due = due;
  protected readonly isLate = isLate;
  protected readonly error = signal('');
  protected readonly draft = linkedSignal<string, Draft | null>({
    source: this.cardId,
    computation: () => null,
  });

  protected start(task: Task | null): void {
    this.error.set('');
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    tomorrow.setHours(9, 0, 0, 0);
    this.draft.set({
      task,
      requestId: crypto.randomUUID(),
      title: task?.title ?? '',
      due: toLocalInput(task ? new Date(task.due_at) : tomorrow),
    });
  }

  protected async save(event: Event, title: string, dueText: string): Promise<void> {
    event.preventDefault();
    const draft = this.draft();
    if (!draft) return;
    const date = new Date(dueText);
    const year = date.getFullYear();
    const problem = !title.trim()
      ? 'Escreva o que precisa ser feito.'
      : !(year >= 2020 && year < 2100)
        ? 'Escolha a data e a hora.'
        : '';
    this.error.set(problem);
    if (problem) return;
    const due_at = date.toISOString();
    const saved = draft.task
      ? await this.store.editTask(this.card(), draft.task, title.trim(), due_at)
      : await this.store.addTask(this.card(), {
          request_id: draft.requestId,
          title: title.trim(),
          due_at,
        });
    if (saved && this.draft() === draft) this.draft.set(null);
  }
}
