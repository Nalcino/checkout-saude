import { Component, computed, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { toApiError } from '../../services/api-error';
import { ROLES } from '../../services/format';
import { Session } from '../../services/session';

export type Section =
  'board' | 'tasks' | 'agenda' | 'dashboard' | 'leads' | 'pipelines' | 'organizations' | 'accounts';

@Component({
  selector: 'app-main-nav',
  imports: [RouterLink],
  templateUrl: './main-nav.html',
  styleUrl: './main-nav.css',
})
export class MainNav {
  protected readonly session = inject(Session);
  private readonly router = inject(Router);
  readonly current = input.required<Section>();
  readonly dueCount = input(0);
  protected readonly roles = ROLES;
  protected readonly error = signal('');
  protected readonly links = computed(() => {
    const own = this.session.user()?.role === 'operator';
    const links: { id: Section; name: string; path: string; ver: string | null }[] = [
      { id: 'board', name: 'Funil', path: '/', ver: null },
      { id: 'tasks', name: own ? 'Minhas tarefas' : 'Tarefas', path: '/', ver: 'tarefas' },
      { id: 'agenda', name: 'Agenda', path: '/agenda', ver: null },
      { id: 'dashboard', name: 'Indicadores', path: '/indicadores', ver: null },
    ];
    if (this.session.staff()) {
      links.push(
        { id: 'leads', name: 'Entrada de leads', path: '/leads', ver: null },
        { id: 'pipelines', name: 'Funis e etapas', path: '/funis', ver: null },
        { id: 'organizations', name: 'Clínicas', path: '/clinicas', ver: null },
        { id: 'accounts', name: 'Usuários', path: '/usuarios', ver: null },
      );
    }
    return links;
  });

  protected async logout(): Promise<void> {
    try {
      await this.session.logout();
      await this.router.navigateByUrl('/entrar');
    } catch (error) {
      // Não finge que saiu: a sessão continuaria valendo no servidor.
      this.error.set(toApiError(error).message);
    }
  }
}
