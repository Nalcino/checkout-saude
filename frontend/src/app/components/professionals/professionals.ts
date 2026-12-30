import { Component, inject, input, output, signal } from '@angular/core';
import { Professional } from '../../models/crm.model';
import { Action } from '../../services/action';
import { CrmApi } from '../../services/crm-api';

/** Quem atende na clínica. Só a gestão cadastra; não são contas do sistema. */
@Component({
  selector: 'app-professionals',
  templateUrl: './professionals.html',
  styleUrls: ['../panel.css', './professionals.css'],
})
export class Professionals {
  private readonly api = inject(CrmApi);
  readonly organizationId = input.required<string>();
  readonly list = input.required<Professional[]>();
  readonly changed = output<void>();
  readonly closed = output<void>();
  protected readonly action = new Action();
  protected readonly editing = signal<Professional | null>(null);

  protected edit(item: Professional | null): void {
    this.action.clear();
    this.editing.set(item);
  }

  protected async save(event: Event, field: HTMLInputElement): Promise<void> {
    event.preventDefault();
    const name = field.value.trim();
    this.action.clear();
    if (!name) {
      this.action.error.set('Escreva o nome do profissional.');
      return;
    }
    const current = this.editing();
    const saved = await this.change(async (org) => {
      if (current) await this.api.editProfessional(org, current.id, name, current.active);
      else await this.api.createProfessional(org, name);
      return `${name} ${current ? 'atualizado' : 'cadastrado'}.`;
    });
    if (saved) {
      field.value = '';
      this.editing.set(null);
    }
  }

  protected setActive(item: Professional, active: boolean): Promise<boolean> {
    return this.change(async (org) => {
      await this.api.editProfessional(org, item.id, item.name, active);
      return `${item.name} ${active ? 'reativado' : 'desativado'}.`;
    });
  }

  private async change(work: (org: string) => Promise<string>): Promise<boolean> {
    const saved = await this.action.run(() => work(this.organizationId()));
    // Também depois de uma falha: a resposta pode ter se perdido com a mudança já feita.
    this.changed.emit();
    return saved;
  }
}
