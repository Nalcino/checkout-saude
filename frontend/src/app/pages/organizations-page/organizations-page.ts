import { Component, OnInit, computed, inject, linkedSignal, signal } from '@angular/core';
import { MainNav } from '../../components/main-nav/main-nav';
import { Organization } from '../../models/crm.model';
import { Action } from '../../services/action';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';

const NEW = 'new';

@Component({
  selector: 'app-organizations-page',
  imports: [MainNav],
  templateUrl: './organizations-page.html',
  styleUrls: ['../shell.css', '../../components/panel.css', '../management.css'],
})
export class OrganizationsPage implements OnInit {
  private readonly api = inject(CrmApi);
  protected readonly action = new Action();
  protected readonly organizations = signal<Organization[] | null>(null);
  /** Id da clínica aberta, NEW para o cadastro ou vazio. */
  protected readonly opened = signal('');
  protected readonly creating = computed(() => this.opened() === NEW);
  protected readonly selected = computed(() =>
    this.organizations()?.find((o) => o.id === this.opened()),
  );
  protected readonly confirming = linkedSignal({ source: this.opened, computation: () => false });

  async ngOnInit(): Promise<void> {
    try {
      await this.load();
    } catch (error) {
      this.action.error.set(toApiError(error).message);
    }
  }

  protected open(id: string): void {
    this.action.clear();
    this.opened.set(id);
  }

  protected startCreating(): void {
    this.open(NEW);
  }

  protected async save(event: Event, field: HTMLInputElement): Promise<void> {
    event.preventDefault();
    const name = field.value.trim();
    if (!name) {
      this.action.clear();
      this.action.error.set('Preencha o nome da clínica.');
      return;
    }
    const current = this.selected();
    await this.change(async () => {
      if (current) {
        await this.api.renameOrganization(current.id, name);
        return 'Nome alterado.';
      }
      const created = await this.api.createOrganization(name);
      this.opened.set(created.id);
      return `${created.name} criada, com os funis padrão. Agora vincule os operadores em Usuários.`;
    });
  }

  protected async setActive(organization: Organization, active: boolean): Promise<void> {
    await this.change(async () => {
      await this.api.activateOrganization(organization.id, active);
      this.confirming.set(false);
      return `${organization.name} ${active ? 'reativada' : 'desativada'}.`;
    });
  }

  private async change(work: () => Promise<string>): Promise<void> {
    await this.action.run(work);
    // Também depois de uma falha: a resposta pode ter se perdido com a mudança já feita.
    await this.load().catch(() => undefined);
  }

  private async load(): Promise<void> {
    this.organizations.set(await this.api.organizations());
  }
}
