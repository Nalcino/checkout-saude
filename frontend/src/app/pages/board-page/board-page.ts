import {
  Component,
  DestroyRef,
  OnInit,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { Router } from '@angular/router';
import { BoardColumn } from '../../components/board-column/board-column';
import { MainNav } from '../../components/main-nav/main-nav';
import { NewOpportunity } from '../../components/new-opportunity/new-opportunity';
import { OpportunityPanel } from '../../components/opportunity-panel/opportunity-panel';
import { Opportunity, PendingTask } from '../../models/crm.model';
import { TaskList } from '../../components/task-list/task-list';
import { BoardStore, FILTERS } from '../../services/board-store';
import { Session } from '../../services/session';

@Component({
  selector: 'app-board-page',
  imports: [BoardColumn, MainNav, NewOpportunity, OpportunityPanel, TaskList],
  providers: [BoardStore],
  templateUrl: './board-page.html',
  styleUrls: ['../shell.css', './board-page.css'],
})
export class BoardPage implements OnInit {
  /** Vêm da URL, para recarregar a página sem perder o lugar. */
  readonly clinica = input<string>();
  readonly funil = input<string>();
  readonly ver = input<string>();

  protected readonly store = inject(BoardStore);
  private readonly session = inject(Session);
  private readonly lifetime = inject(DestroyRef);
  private readonly router = inject(Router);
  protected readonly filters = FILTERS;
  protected readonly showingTasks = computed(() => this.ver() === 'tarefas');
  protected readonly creating = signal(false);
  protected readonly draggable = (card: Opportunity) =>
    card.status !== 'lost' && this.store.canChange(card);
  private dragging: Opportunity | null = null;

  constructor() {
    effect(() => {
      this.showingTasks();
      untracked(() => {
        this.creating.set(false);
        this.store.close();
      });
    });
  }

  async ngOnInit(): Promise<void> {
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

  private remember(): void {
    // Quem já saiu daqui não pode ser trazido de volta por uma resposta atrasada.
    if (!this.session.user() || this.lifetime.destroyed) return;
    const queryParams = {
      clinica: this.store.organizationId() || null,
      funil: this.store.pipelineId() || null,
    };
    this.router.navigate([], {
      queryParams,
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
}
