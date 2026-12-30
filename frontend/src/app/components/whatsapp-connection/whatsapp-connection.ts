import {
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
  output,
} from '@angular/core';
import { Operator, Pipeline, WhatsApp } from '../../models/crm.model';
import { Action } from '../../services/action';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { phone } from '../../services/format';
import { poll } from '../../services/poll';
import { OperatorPicker } from '../operator-picker/operator-picker';

const QR_LIFETIME = 3 * 60_000;

/** O número de WhatsApp da clínica: conectar pelo QR code, dividir quem chega e desconectar. */
@Component({
  selector: 'app-whatsapp-connection',
  imports: [OperatorPicker],
  templateUrl: './whatsapp-connection.html',
  styleUrls: ['../../pages/management.css', './whatsapp-connection.css'],
})
export class WhatsAppConnection {
  private readonly api = inject(CrmApi);
  readonly organizationId = input.required<string>();
  readonly pipelines = input.required<Pipeline[]>();
  readonly operators = input.required<Operator[]>();
  protected readonly action = new Action();

  protected readonly current = signal<WhatsApp | null>(null);
  protected readonly owners = signal<string[]>([]);
  protected readonly preparing = signal(false);
  protected readonly confirming = signal(false);
  /** Só em memória: quem lê este código passa a controlar o número. */
  protected readonly image = signal<string | null>(null);
  /** Até quando pedir o código. Zero quando ele não está na tela. */
  protected readonly until = signal(0);

  protected readonly number = computed(() => {
    const digits = this.current()?.phone;
    return digits?.startsWith('55') ? phone(digits.slice(2)) : digits;
  });
  protected readonly pipeline = computed(
    () => this.pipelines().find((p) => p.id === this.current()?.source?.pipeline_id)?.name,
  );
  protected readonly ownersChanged = computed(() => {
    const saved = this.current()?.source?.owner_ids ?? [];
    return saved.length !== this.owners().length || saved.some((o) => !this.owners().includes(o));
  });

  /** O sinal do cabeçalho não precisa esperar a próxima consulta. */
  readonly changed = output<void>();

  constructor() {
    effect(() => {
      this.organizationId();
      untracked(() => this.load());
    });
    poll(() => {
      if (this.until()) this.refreshCode();
    }, 4_000);
  }

  protected async load(): Promise<void> {
    try {
      const found = await this.api.whatsapp(this.organizationId());
      this.current.set(found);
      this.changed.emit();
      this.owners.set(found.source?.owner_ids ?? []);
    } catch (error) {
      this.action.error.set(toApiError(error).message);
    }
  }

  protected async connect(event: Event, pipeline: string): Promise<void> {
    event.preventDefault();
    const ready = await this.action.run(async () => {
      await this.api.connectWhatsApp(this.organizationId(), pipeline, this.owners());
      return '';
    });
    if (!ready) return this.load();
    this.preparing.set(false);
    await this.showCode();
  }

  protected async showCode(): Promise<void> {
    this.action.clear();
    this.until.set(Date.now() + QR_LIFETIME);
    await this.refreshCode();
  }

  protected hideCode(): void {
    this.until.set(0);
    this.image.set(null);
  }

  protected async saveOwners(): Promise<void> {
    const source = this.current()!.source!;
    await this.action.run(async () => {
      await this.api.setLeadOwners(this.organizationId(), source.id, this.owners());
      return 'A divisão vale a partir da próxima pessoa que escrever.';
    });
    await this.load();
  }

  protected async disconnect(): Promise<void> {
    await this.action.run(async () => {
      await this.api.disconnectWhatsApp(this.organizationId());
      return 'Número desconectado. As conversas continuam nos cards.';
    });
    this.confirming.set(false);
    this.hideCode();
    await this.load();
  }

  private async refreshCode(): Promise<void> {
    if (Date.now() > this.until()) {
      this.hideCode();
      this.action.error.set('O código expirou. Peça outro para conectar.');
      return this.load();
    }
    try {
      const { state, image } = await this.api.whatsappCode(this.organizationId());
      if (!this.until()) return;
      if (state === 'connected') {
        this.hideCode();
        this.action.status.set('Número conectado.');
        return this.load();
      }
      this.image.set(image);
    } catch (error) {
      this.hideCode();
      this.action.error.set(toApiError(error).message);
      await this.load();
    }
  }
}
