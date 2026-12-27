import { HttpInterceptorFn } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { tap } from 'rxjs';
import { User } from '../models/crm.model';
import { toApiError } from './api-error';
import { CrmApi } from './crm-api';

/**
 * Quem está conectado. O token fica em um cookie HttpOnly, que o JavaScript não lê:
 * aqui só existe o perfil, em memória. Quem decide permissões é sempre a API.
 */
@Injectable({ providedIn: 'root' })
export class Session {
  private readonly api = inject(CrmApi);
  readonly user = signal<User | null>(null);
  /** Gestão: alcança todas as clínicas e cuida de clínicas e contas. */
  readonly staff = computed(() => ['superadmin', 'manager'].includes(this.user()?.role ?? ''));
  /** Motivo de ter voltado para a tela de acesso. */
  readonly notice = signal('');

  async restore(): Promise<boolean> {
    if (this.user()) return true;
    try {
      this.user.set(await this.api.me());
      return true;
    } catch (error) {
      const { status, message } = toApiError(error);
      if (status !== 401) this.notice.set(message);
      return false;
    }
  }

  async login(email: string, password: string): Promise<void> {
    this.user.set(await this.api.login(email, password));
    this.notice.set('');
  }

  async logout(): Promise<void> {
    await this.api.logout();
    this.user.set(null);
  }
}

export const signedIn: CanActivateFn = async () => {
  const router = inject(Router);
  return (await inject(Session).restore()) || router.createUrlTree(['/entrar']);
};

/** Só esconde a página: a API recusa os outros perfis de qualquer forma. */
export const staffOnly: CanActivateFn = async () => {
  const router = inject(Router);
  const session = inject(Session);
  if (!(await session.restore())) return router.createUrlTree(['/entrar']);
  return session.staff() || router.createUrlTree(['/']);
};

export const apiInterceptor: HttpInterceptorFn = (request, next) => {
  if (!request.url.startsWith('/api/')) return next(request);
  const router = inject(Router);
  // Fora do construtor: Session depende do HttpClient, que depende deste interceptor.
  const session = request.url.startsWith('/api/auth/') ? null : inject(Session);
  // A API recusa alterações sem este cabeçalho, que outros sites não conseguem enviar.
  const secured = request.clone({ setHeaders: { 'X-Requested-With': 'checkout' } });
  return next(secured).pipe(
    tap({
      error: (error) => {
        if (session?.user() && error.status === 401) {
          session.user.set(null);
          session.notice.set('Sua sessão expirou. Entre de novo.');
          router.navigateByUrl('/entrar');
        }
      },
    }),
  );
};
