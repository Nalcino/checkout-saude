import { Component, input, model } from '@angular/core';
import { Operator } from '../../models/crm.model';

/** Entre quem os leads novos são divididos. Ninguém marcado: entram sem responsável. */
@Component({
  selector: 'app-operator-picker',
  templateUrl: './operator-picker.html',
  styleUrl: './operator-picker.css',
})
export class OperatorPicker {
  readonly operators = input.required<Operator[]>();
  readonly chosen = model.required<string[]>();
  readonly disabled = input(false);

  protected toggle(id: string, checked: boolean): void {
    this.chosen.update((ids) => (checked ? [...ids, id] : ids.filter((other) => other !== id)));
  }

  protected toggleAll(): void {
    this.chosen.set(this.all() ? [] : this.operators().map((o) => o.id));
  }

  protected all(): boolean {
    return this.operators().every((o) => this.chosen().includes(o.id));
  }
}
