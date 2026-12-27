import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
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
