import { NgTemplateOutlet } from '@angular/common';
import { Component, OnInit, computed, inject, linkedSignal, signal } from '@angular/core';
import { MainNav } from '../../components/main-nav/main-nav';
import { Account, Invite, Organization, Role } from '../../models/crm.model';
import { Action } from '../../services/action';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { ROLES } from '../../services/format';
import { Session } from '../../services/session';

const NEW = 'new';

@Component({
  selector: 'app-accounts-page',
  imports: [MainNav, NgTemplateOutlet],
  templateUrl: './accounts-page.html',
  styleUrls: ['../shell.css', '../../components/panel.css', '../management.css'],
})
export class AccountsPage implements OnInit {
  private readonly api = inject(CrmApi);
  protected readonly session = inject(Session);
  protected readonly action = new Action();
  protected readonly roles = ROLES;
  protected readonly accounts = signal<Account[] | null>(null);
  protected readonly organizations = signal<Organization[]>([]);
  /** Id da conta aberta, NEW para o cadastro ou vazio. */
  protected readonly opened = signal('');
  protected readonly creating = computed(() => this.opened() === NEW);
  protected readonly selected = computed(() =>
    this.accounts()?.find((a) => a.id === this.opened()),
  );
  protected readonly confirming = linkedSignal({ source: this.opened, computation: () => false });
  /** Só em memória, e some ao trocar de conta. */
  protected readonly invite = linkedSignal<string, { link: string; hours: number } | null>({
    source: this.opened,
    computation: () => null,
  });
  protected readonly newRole = linkedSignal<string, Role>({
    source: this.opened,
    computation: () => 'operator',
  });
  protected readonly role = computed(() => this.selected()?.role ?? this.newRole());
  /** O gestor só cuida de operadores e clientes. */
  protected readonly manageable = computed<Role[]>(() =>
    this.session.user()?.role === 'superadmin'
      ? ['operator', 'client', 'manager', 'superadmin']
      : ['operator', 'client'],
  );
  /** Clínicas marcadas no formulário. Recarregar a lista não desfaz a escolha. */
  protected readonly chosen = linkedSignal<string, string[]>({
    source: this.opened,
    computation: () => this.selected()?.organizations.map((o) => o.id) ?? [],
  });

  async ngOnInit(): Promise<void> {
    try {
      await this.load();
    } catch (error) {
      this.action.error.set(toApiError(error).message);
    }
  }

  protected where(account: Account): string {
    if (account.role === 'superadmin' || account.role === 'manager') return 'Todas as clínicas';
    return account.organizations.map((o) => o.name).join(', ') || 'Nenhuma clínica';
  }

  protected open(id: string): void {
    this.action.clear();
    this.opened.set(id);
  }

  protected startCreating(): void {
    this.open(NEW);
  }

  protected pickRole(role: string): void {
    this.newRole.set(role as Role);
    this.chosen.set([]);
  }

  protected toggle(id: string, checked: boolean): void {
    this.chosen.update((ids) => (checked ? [...ids, id] : ids.filter((other) => other !== id)));
  }

  protected async create(event: Event, name: string, email: string): Promise<void> {
    event.preventDefault();
    const problem = !name.trim()
      ? 'Preencha o nome.'
      : !/^\S+@\S+\.\S+$/.test(email.trim())
        ? 'Confira o e-mail.'
        : this.clinicProblem();
    if (problem) return this.refuse(problem);
    await this.change(async () => {
      const created = await this.api.createAccount({
        name: name.trim(),
        email: email.trim(),
        role: this.newRole(),
        organization_ids: this.chosen(),
      });
      this.accounts.update((list) => [...(list ?? []), created.user]);
      this.opened.set(created.user.id);
      this.show(created);
      return `Conta de ${created.user.name} criada.`;
    });
  }

  protected async link(event: Event, account: Account): Promise<void> {
    event.preventDefault();
    const problem = this.clinicProblem();
    if (problem) return this.refuse(problem);
    await this.change(async () => {
      await this.api.linkAccount(account.id, this.chosen());
      return `Clínicas de ${account.name} atualizadas.`;
    });
  }

  protected async renewInvite(account: Account): Promise<void> {
    await this.change(async () => {
      this.show(await this.api.inviteAccount(account.id));
      return 'Convite criado. O anterior deixou de valer.';
    });
  }

  protected async setActive(account: Account, active: boolean): Promise<void> {
    await this.change(async () => {
      await this.api.activateAccount(account.id, active);
      this.confirming.set(false);
      this.invite.set(null);
      return `Conta de ${account.name} ${active ? 'reativada' : 'desativada'}.`;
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

  private clinicProblem(): string {
    return this.role() === 'client' && this.chosen().length !== 1 ? 'Escolha a clínica.' : '';
  }

  private refuse(problem: string): void {
    this.action.clear();
    this.action.error.set(problem);
  }

  private show({ invite_token, valid_hours }: Invite): void {
    // Depois do #: o navegador não envia esta parte, então o código não chega aos logs.
    this.invite.set({ link: `${location.origin}/convite#${invite_token}`, hours: valid_hours });
  }

  private async change(work: () => Promise<string>): Promise<void> {
    await this.action.run(work);
    // Também depois de uma falha: a resposta pode ter se perdido com a mudança já feita.
    await this.load().catch(() => undefined);
  }

  private async load(): Promise<void> {
    const [accounts, organizations] = await Promise.all([
      this.api.accounts(),
      this.api.organizations(),
    ]);
    this.accounts.set(accounts);
    this.organizations.set(organizations);
  }
}
