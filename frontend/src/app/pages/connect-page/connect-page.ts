import { Location } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute } from '@angular/router';
import { GoogleCalendar, GoogleInvitation } from '../../models/crm.model';
import { Action } from '../../services/action';
import { CrmApi } from '../../services/crm-api';

/** O profissional autoriza a agenda dele, sem conta no CRM: abre o link, vai ao Google e volta. */
@Component({
  selector: 'app-connect-page',
  templateUrl: './connect-page.html',
  styleUrl: './connect-page.css',
})
export class ConnectPage {
  private readonly api = inject(CrmApi);
  protected readonly action = new Action();
  protected readonly invitation = signal<GoogleInvitation | null>(null);
  protected readonly calendars = signal<GoogleCalendar[] | null>(null);
  protected readonly done = signal(false);
  private token = '';

  constructor() {
    const location = inject(Location);
    const route = inject(ActivatedRoute);
    const query = route.snapshot.queryParamMap;
    const [state, code] = [query.get('state'), query.get('code')];
    if (state || query.has('error')) {
      // Tira o código da barra de endereço e do histórico.
      location.replaceState('/conectar-agenda');
      if (state && code) void this.finish(state, code);
      else this.action.error.set('A autorização não foi dada. Para tentar de novo, abra o link.');
      return;
    }
    // O link traz o código depois do #, parte que o navegador não envia ao servidor.
    route.fragment.pipe(takeUntilDestroyed()).subscribe((token) => {
      if (token) {
        this.token = token;
        location.replaceState('/conectar-agenda');
        void this.open();
      } else if (!this.token) {
        this.action.error.set('Abra o link completo que você recebeu.');
      }
    });
  }

  private async open(): Promise<void> {
    this.invitation.set(null);
    await this.action.run(async () => {
      this.invitation.set(await this.api.googleInvitation(this.token));
      return '';
    });
  }

  protected async leave(): Promise<void> {
    await this.action.run(async () => {
      this.go((await this.api.googleStart(this.token)).url);
      return 'Abrindo o Google…';
    });
  }

  /** Separado para os testes: o jsdom não navega. */
  protected go(url: string): void {
    location.assign(url);
  }

  private async finish(state: string, code: string): Promise<void> {
    await this.action.run(async () => {
      this.calendars.set(await this.api.googleFinish(state, code));
      return '';
    });
  }

  protected async choose(event: Event, id: string): Promise<void> {
    event.preventDefault();
    await this.action.run(async () => {
      await this.api.googleChoose(id);
      this.done.set(true);
      return '';
    });
  }
}
