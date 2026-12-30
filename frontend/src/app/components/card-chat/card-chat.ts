import {
  Component,
  ElementRef,
  afterRenderEffect,
  computed,
  effect,
  inject,
  input,
  linkedSignal,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { Conversation, Message, Opportunity } from '../../models/crm.model';
import { toApiError } from '../../services/api-error';
import { BoardStore } from '../../services/board-store';
import { CrmApi } from '../../services/crm-api';
import { due } from '../../services/format';
import { poll } from '../../services/poll';

const PAGE = 50;
const KINDS: Record<Message['kind'], string> = {
  text: '',
  image: 'Imagem',
  audio: 'Áudio',
  video: 'Vídeo',
  document: 'Documento',
  other: 'Outro conteúdo',
};
const STATUSES = {
  sending: 'Sem confirmação de envio',
  sent: 'Enviada',
  delivered: 'Entregue',
  read: 'Lida',
  failed: 'Não enviada',
};

/** Conversa de WhatsApp com o contato do card aberto. */
@Component({
  selector: 'app-card-chat',
  templateUrl: './card-chat.html',
  styleUrl: './card-chat.css',
})
export class CardChat {
  protected readonly store = inject(BoardStore);
  private readonly api = inject(CrmApi);
  readonly card = input.required<Opportunity>();
  readonly editable = input.required<boolean>();
  /** Memorizado: recarregar o mesmo card não pode apagar o que está sendo escrito. */
  private readonly cardId = computed(() => this.card().id);

  /** Já aparece em quem tem conversa. Começar uma é uma escolha. */
  protected readonly opened = linkedSignal<{ id: string; talked: boolean }, boolean>({
    source: () => ({ id: this.cardId(), talked: !!this.store.selected()?.has_messages }),
    computation: ({ id, talked }, before) => talked || (before?.source.id === id && before.value),
  });
  protected readonly conversation = linkedSignal<string, Conversation | null>({
    source: this.cardId,
    computation: () => null,
  });
  protected readonly limit = linkedSignal({ source: this.cardId, computation: () => PAGE });
  protected readonly text = linkedSignal({ source: this.cardId, computation: () => '' });
  /** O mesmo enquanto não se sabe se a mensagem foi gravada: reenviar não duplica. */
  private readonly requestId = linkedSignal({
    source: this.cardId,
    computation: () => crypto.randomUUID() as string,
  });
  protected readonly error = signal('');
  private readonly log = viewChild<ElementRef<HTMLElement>>('log');
  private readonly newest = computed(() => this.conversation()?.messages.at(-1)?.id);

  constructor() {
    effect(() => {
      this.cardId();
      // Uma recusa registrada no card muda se é possível escrever.
      this.store.contact();
      if (this.opened()) {
        this.limit();
        untracked(() => this.load());
      }
    });
    afterRenderEffect(() => {
      const box = this.log()?.nativeElement;
      if (this.newest() && box) box.scrollTop = box.scrollHeight;
    });
    poll(() => {
      if (this.opened() && !this.store.busy()) this.load();
    }, 10_000);
  }

  protected more(): void {
    this.limit.update((n) => Math.min(n + 100, 1000));
  }

  protected describe(message: Message): string {
    const who =
      message.direction === 'in'
        ? this.card().contact_name
        : (message.sender_name ?? 'Pelo celular da clínica');
    const status = message.status ? `, ${STATUSES[message.status]}` : '';
    return `${who}, ${due(message.at, this.store.now())}${status}`;
  }

  protected label(message: Message): string {
    const kind = KINDS[message.kind];
    return kind && `${kind}. Veja no celular da clínica.`;
  }

  protected async send(event: Event): Promise<void> {
    event.preventDefault();
    const [card, text] = [this.card(), this.text().trim()];
    if (!text || this.store.busy()) return;
    const before = new Set(this.conversation()?.messages.map((m) => m.id));
    const sent = await this.store.sendMessage(card, this.requestId(), text);
    if (card.id !== this.cardId()) return;
    await this.load();
    const saved = this.conversation()?.messages.find(
      (m) => m.direction === 'out' && m.body === text && !before.has(m.id),
    );
    // Só apaga o texto se a mensagem saiu ou pode ter saído.
    if (sent || (saved && saved.status !== 'failed')) this.text.set('');
    if (sent || saved) this.requestId.set(crypto.randomUUID());
  }

  private async load(): Promise<void> {
    const [id, limit] = [this.cardId(), this.limit()];
    try {
      const found = await this.api.conversation(this.store.organizationId(), id, limit);
      if (id !== this.cardId() || limit !== this.limit()) return;
      this.conversation.set(found);
      this.error.set('');
    } catch (error) {
      if (id === this.cardId()) this.error.set(toApiError(error).message);
    }
  }
}
