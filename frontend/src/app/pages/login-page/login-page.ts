import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { toApiError } from '../../services/api-error';
import { Session } from '../../services/session';

@Component({
  selector: 'app-login-page',
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './login-page.html',
})
export class LoginPage {
  protected readonly session = inject(Session);
  private readonly router = inject(Router);
  protected readonly sending = signal(false);
  protected readonly error = signal('');
  protected readonly form = new FormGroup({
    email: new FormControl('', { nonNullable: true, validators: Validators.required }),
    password: new FormControl('', { nonNullable: true, validators: Validators.required }),
  });

  protected async submit(): Promise<void> {
    if (this.sending()) return;
    if (this.form.invalid) {
      this.error.set('Preencha o e-mail e a senha.');
      return;
    }
    const { email, password } = this.form.getRawValue();
    this.sending.set(true);
    this.error.set('');
    this.session.notice.set('');
    try {
      await this.session.login(email.trim(), password);
      await this.router.navigateByUrl('/');
    } catch (error) {
      const { field, message } = toApiError(error);
      this.error.set(field === 'email' ? 'Confira o e-mail digitado.' : message);
      this.form.controls.password.reset();
    } finally {
      this.sending.set(false);
    }
  }
}
