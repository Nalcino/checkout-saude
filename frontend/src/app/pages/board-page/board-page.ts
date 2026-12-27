import { Component, OnInit, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { BoardColumn } from '../../components/board-column/board-column';
import { NewOpportunity } from '../../components/new-opportunity/new-opportunity';
import { OpportunityPanel } from '../../components/opportunity-panel/opportunity-panel';
import { Opportunity, PendingTask, Role } from '../../models/crm.model';
import { TaskList } from '../../components/task-list/task-list';
import { toApiError } from '../../services/api-error';
import { BoardStore, FILTERS } from '../../services/board-store';
import { Session } from '../../services/session';

const ROLES: Record<Role, string> = {
  superadmin: 'Superadministração',
  manager: 'Gestão',
  operator: 'Operação',
  client: 'Clínica',
};

@Component({
  selector: 'app-board-page',
  imports: [BoardColumn, NewOpportunity, OpportunityPanel, TaskList],
  providers: [BoardStore],
  templateUrl: './board-page.html',
  styleUrl: './board-page.css',
})
export class BoardPage implements OnInit {
  /** Vêm da URL, para recarregar a página sem perder o lugar. */
  readonly clinica = input<string>();
  readonly funil = input<string>();
  readonly ver = input<string>();

  protected readonly store = inject(BoardStore);
  protected readonly session = inject(Session);
  private readonly router = inject(Router);
  protected readonly filters = FILTERS;
  protected readonly roles = ROLES;
  protected readonly showingTasks = signal(false);
  protected readonly creating = signal(false);
  protected readonly draggable = (card: Opportunity) =>
    card.status !== 'lost' && this.store.canChange(card);
  private dragging: Opportunity | null = null;

  async ngOnInit(): Promise<void> {
    this.showingTasks.set(this.ver() === 'tarefas');
    await this.store.start(this.clinica(), this.funil());
    this.remember();
  }

  protected async changeOrganization(id: string): Promise<void> {
    this.creating.set(false);
    await this.store.openOrganization(id);
    this.remember();
  }

  protected async changePipeline(id: string): Promise<void> {
    this.creating.set(false);
    await this.store.openPipeline(id);
    this.remember();
  }

  protected show(event: Event, tasks: boolean): void {
    event.preventDefault();
    this.showingTasks.set(tasks);
    this.creating.set(false);
    this.store.close();
    this.remember();
  }

  protected async openTask(task: PendingTask): Promise<void> {
    this.creating.set(false);
    await this.store.openTask(task);
    this.remember();
  }

  protected startCreating(): void {
    this.store.close();
    this.creating.set(true);
  }

  protected open(card: Opportunity): void {
    this.creating.set(false);
    this.store.open(card);
  }

  protected drag(card: Opportunity): void {
    this.dragging = card;
  }

  protected drop(stageId: string): void {
    const card = this.dragging;
    this.dragging = null;
    if (card) this.store.move(card, stageId);
  }

  protected async logout(): Promise<void> {
    try {
      await this.session.logout();
      await this.router.navigateByUrl('/entrar');
    } catch (error) {
      // Não finge que saiu: a sessão continuaria valendo no servidor.
      this.store.error.set(toApiError(error).message);
    }
  }

  private remember(): void {
    if (!this.session.user()) return;
    const queryParams = {
      clinica: this.store.organizationId() || null,
      funil: this.store.pipelineId() || null,
      ver: this.showingTasks() ? 'tarefas' : null,
    };
    this.router.navigate([], { queryParams, replaceUrl: true });
  }
}
