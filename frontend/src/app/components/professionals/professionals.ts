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
  protected readonly link = signal<{ id: string; url: string; hours: number } | null>(null);
  /** De quem se está confirmando a desconexão. */
  protected readonly leaving = signal('');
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

  protected connectLabel(item: Professional): string {
    if (item.google === 'broken') return 'Reconectar Google Agenda';
    return item.google === 'waiting' ? 'Gerar novo link do Google' : 'Conectar Google Agenda';
  }

  protected askLink(item: Professional): Promise<boolean> {
    this.link.set(null);
    return this.change(async (org) => {
      const { token, valid_hours } = await this.api.googleLink(org, item.id);
      // Depois do #: o navegador não envia esta parte, então o código não chega aos logs.
      const url = `${location.origin}/conectar-agenda#${token}`;
      this.link.set({ id: item.id, url, hours: valid_hours });
      return '';
    });
  }

  protected async copy(field: HTMLInputElement): Promise<void> {
    this.action.clear();
    try {
      await navigator.clipboard.writeText(field.value);
      this.action.status.set('Link copiado.');
    } catch {
      field.select();
      this.action.status.set('O link está selecionado. Copie com o teclado.');
    }
  }

  protected async disconnect(item: Professional): Promise<void> {
    await this.change(async (org) => {
      await this.api.disconnectGoogle(org, item.id);
      this.link.set(null);
      return `Google Agenda de ${item.name} desconectado.`;
    });
    this.leaving.set('');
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
