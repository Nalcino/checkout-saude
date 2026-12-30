import { Component, input, output } from '@angular/core';
import { Opportunity } from '../../models/crm.model';
import { ColumnView } from '../../services/board-store';
import { clock, money, weekday } from '../../services/format';
import { NextAction } from '../next-action/next-action';

@Component({
  selector: 'app-board-column',
  imports: [NextAction],
  templateUrl: './board-column.html',
  styleUrl: './board-column.css',
})
export class BoardColumn {
  readonly column = input.required<ColumnView>();
  readonly now = input.required<number>();
  readonly selectedId = input<string>();
  readonly draggable = input.required<(card: Opportunity) => boolean>();
  readonly opened = output<Opportunity>();
  readonly dragged = output<Opportunity>();
  readonly dropped = output<void>();
  protected readonly money = money;
  protected readonly weekday = weekday;
  protected readonly clock = clock;

  protected start(event: DragEvent, card: Opportunity): void {
    // Só o id: o texto arrastado pode ser solto em outro programa.
    event.dataTransfer?.setData('text/plain', card.id);
    this.dragged.emit(card);
  }

  protected drop(event: DragEvent): void {
    event.preventDefault();
    this.dropped.emit();
  }
}
