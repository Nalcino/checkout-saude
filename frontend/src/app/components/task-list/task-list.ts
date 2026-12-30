import { Component, computed, inject, output } from '@angular/core';
import { PendingTask } from '../../models/crm.model';
import { BoardStore } from '../../services/board-store';
import { due, urgency } from '../../services/format';
import { Session } from '../../services/session';

@Component({
  selector: 'app-task-list',
  templateUrl: './task-list.html',
  styleUrl: './task-list.css',
})
export class TaskList {
  protected readonly store = inject(BoardStore);
  private readonly session = inject(Session);
  readonly opened = output<PendingTask>();
  protected readonly due = due;
  protected readonly urgency = urgency;
  /** A lista do operador só traz os cards dele, e a gestão altera todos. */
  protected readonly editable = computed(
    () => !!this.store.organization()?.active && this.session.user()?.role !== 'client',
  );

  protected finish(task: PendingTask): void {
    this.store.finishTask({ id: task.opportunity_id, contact_id: task.contact_id }, task);
  }
}
