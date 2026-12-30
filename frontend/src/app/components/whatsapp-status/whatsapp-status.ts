import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { CrmApi } from '../../services/crm-api';
import { poll } from '../../services/poll';
import { Session } from '../../services/session';

/** Sinal no canto do cabeçalho: o número da clínica está no ar ou não. */
@Component({
  selector: 'app-whatsapp-status',
  imports: [NgTemplateOutlet, RouterLink],
  templateUrl: './whatsapp-status.html',
  styleUrl: './whatsapp-status.css',
  host: { role: 'status' },
})
export class WhatsAppStatus {
  private readonly api = inject(CrmApi);
  protected readonly session = inject(Session);
  readonly organizationId = input.required<string>();
  private readonly allowed = computed(() => (this.session.user()?.role ?? 'client') !== 'client');
  protected readonly state = signal<'up' | 'down' | 'none' | 'unknown' | null>(null);
  protected readonly text = {
    up: 'no ar',
    down: 'fora do ar',
    none: 'não conectado',
    unknown: 'sem resposta',
  };

  constructor() {
    effect(() => {
      this.organizationId();
      untracked(() => {
        this.state.set(null);
        this.load();
      });
    });
    poll(() => this.load(), 30_000);
  }

  async load(): Promise<void> {
    const id = this.organizationId();
    if (!id || !this.allowed()) return;
    let state: 'up' | 'down' | 'none' | 'unknown';
    try {
      const { up } = await this.api.whatsappState(id);
      state = up === null ? 'none' : up ? 'up' : 'down';
    } catch {
      state = 'unknown'; // foi o CRM que não respondeu: não se sabe do número
    }
    if (id === this.organizationId()) this.state.set(state);
  }
}
