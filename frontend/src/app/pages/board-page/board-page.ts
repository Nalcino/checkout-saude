import { NgTemplateOutlet } from '@angular/common';
import {
  Component,
  ElementRef,
  afterRenderEffect,
  viewChild,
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
import { WhatsAppStatus } from '../../components/whatsapp-status/whatsapp-status';
import { Session } from '../../services/session';

@Component({
  selector: 'app-board-page',
  imports: [
    BoardColumn,
    MainNav,
    NgTemplateOutlet,
    NewOpportunity,
    OpportunityPanel,
    TaskList,
    WhatsAppStatus,
  ],
  providers: [BoardStore],
  templateUrl: './board-page.html',
  styleUrls: ['../shell.css', './board-page.css'],
})
export class BoardPage implements OnInit {
  /** Vêm da URL, para recarregar a página sem perder o lugar. */
  readonly clinica = input<string>();
  readonly funil = input<string>();
  readonly ver = input<string>();
  /** Oportunidade a abrir, para quem veio da agenda. */
  readonly card = input<string>();

  protected readonly store = inject(BoardStore);
  private readonly session = inject(Session);
  private readonly lifetime = inject(DestroyRef);
  private readonly router = inject(Router);
  protected readonly filters = FILTERS;
  protected readonly showingTasks = computed(() => this.ver() === 'tarefas');
  protected readonly creating = signal(false);
  protected readonly draggable = (card: Opportunity) =>
    card.status !== 'lost' && this.store.canChange(card);
  protected readonly showingPanel = computed(() => this.creating() || !!this.store.selected());
  private readonly box = viewChild<ElementRef<HTMLDialogElement>>('box');
  /** Algo foi digitado no card aberto. */
  protected typed = false;
  /** O clique começou no fundo. Selecionar um texto e soltar lá fora não fecha. */
  private pressed = false;
  private opener: Element | null = null;
  private dragging: Opportunity | null = null;

  constructor() {
    afterRenderEffect(() => {
      const box = this.box()?.nativeElement;
      if (box) {
        this.typed = false;
        this.opener = document.activeElement;
        box.showModal();
        // Senão o foco iria para o telefone, e um Enter distraído ligaria para o contato.
        if (!untracked(this.creating)) box.focus();
      } else if (this.opener instanceof HTMLElement) {
        // Quem usa o teclado volta para o card de onde saiu.
        this.opener.focus();
        this.opener = null;
      }
    });
    effect(() => {
      this.showingTasks();
      untracked(() => {
        this.creating.set(false);
        this.store.close();
      });
    });
  }

  async ngOnInit(): Promise<void> {
    const card = this.card();
    await this.store.start(this.clinica(), this.funil());
    this.remember();
    if (card) await this.store.openById(card);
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

  // Métodos sem retorno: um "false" no template cancelaria o clique nos botões da janela.
  protected press(event: Event): void {
    this.pressed = event.target === this.box()?.nativeElement;
  }

  protected release(event: Event): void {
    if (this.pressed && event.target === this.box()?.nativeElement) this.dismiss();
  }

  /** Esc ou clique fora. Não descarta em silêncio o que foi escrito. */
  protected dismiss(): void {
    const fields = this.box()!.nativeElement.querySelectorAll<HTMLInputElement>('input, textarea');
    const unsaved = this.typed && [...fields].some((field) => field.value.trim());
    if (!unsaved || confirm('Fechar e descartar o que você escreveu?')) this.closePanel();
  }

  protected closePanel(): void {
    this.creating.set(false);
    this.store.close();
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
      card: null,
    };
    this.router.navigate([], {
      queryParams,
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
}
