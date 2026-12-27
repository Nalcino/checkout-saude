import { Location } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { toApiError } from '../../services/api-error';
import { CrmApi } from '../../services/crm-api';
import { Session } from '../../services/session';

/** Primeiro acesso: troca o convite de uso único por uma senha. */
@Component({
  selector: 'app-invite-page',
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './invite-page.html',
})
export class InvitePage {
  private readonly api = inject(CrmApi);
  private readonly session = inject(Session);
  private readonly router = inject(Router);
  protected readonly sending = signal(false);
  protected readonly error = signal('');
  protected readonly form = new FormGroup({
    token: new FormControl('', { nonNullable: true }),
    password: new FormControl('', { nonNullable: true }),
    repeated: new FormControl('', { nonNullable: true }),
  });

  /** O link traz o código depois do #, parte que o navegador não envia ao servidor. */
  protected readonly fromLink = signal(false);

  constructor() {
    const location = inject(Location);
    inject(ActivatedRoute)
      .fragment.pipe(takeUntilDestroyed())
      .subscribe((token) => {
        if (!token) return;
        this.form.controls.token.setValue(token);
        this.fromLink.set(true);
        // Tira o código da barra de endereço e do histórico.
        location.replaceState('/convite');
      });
  }

  protected async submit(): Promise<void> {
    if (this.sending()) return;
    const { token, password, repeated } = this.form.getRawValue();
    const problem = !token.trim()
      ? 'Cole o código do convite.'
      : password.length < 12
        ? 'A senha precisa de pelo menos 12 caracteres.'
        : password !== repeated
          ? 'As senhas não são iguais.'
          : '';
    this.error.set(problem);
    if (problem) return;
    this.sending.set(true);
    try {
      await this.api.acceptInvite(token.trim(), password);
      this.session.notice.set('Senha criada. Entre com seu e-mail.');
      await this.router.navigateByUrl('/entrar');
    } catch (error) {
      this.error.set(toApiError(error).message);
    } finally {
      this.sending.set(false);
    }
  }
}
