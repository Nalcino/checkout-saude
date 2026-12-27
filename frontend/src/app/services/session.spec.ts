import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { failure, settle, setUp, user } from '../testing';
import { CrmApi } from './crm-api';
import { Session, signedIn } from './session';

describe('sessão', () => {
  const guard = () => TestBed.runInInjectionContext(() => signedIn({} as never, {} as never));

  it('leva para a entrada quem não está conectado', async () => {
    const http = setUp(null);
    const result = guard();
    http
      .expectOne('/api/auth/me')
      .flush(failure('Entre'), { status: 401, statusText: 'Unauthorized' });
    expect(String(await result)).toBe('/entrar');
    expect(TestBed.inject(Session).notice()).toBe('');
  });

  it('avisa quando o servidor não responde', async () => {
    const http = setUp(null);
    const result = guard();
    http.expectOne('/api/auth/me').error(new ProgressEvent('error'));
    expect(String(await result)).toBe('/entrar');
    expect(TestBed.inject(Session).notice()).toContain('servidor');
  });

  it('recupera a sessão ao recarregar a página', async () => {
    const http = setUp(null);
    const result = guard();
    http.expectOne('/api/auth/me').flush(user());
    expect(await result).toBe(true);
    expect(TestBed.inject(Session).user()?.name).toBe('Bruna');
  });

  it('envia o cabeçalho contra CSRF e desconecta quando a sessão expira', async () => {
    const http = setUp('operator');
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const call = TestBed.inject(CrmApi).reopen('a', 'o1');
    const request = http.expectOne('/api/organizations/a/opportunities/o1/reopen');
    expect(request.request.headers.get('X-Requested-With')).toBe('checkout');
    request.flush(failure('Entre'), { status: 401, statusText: 'Unauthorized' });
    await expect(call).rejects.toBeTruthy();
    expect(TestBed.inject(Session).user()).toBeNull();
    expect(go).toHaveBeenCalledWith('/entrar');
  });

  it('só considera que saiu quando o servidor confirma', async () => {
    const http = setUp('operator');
    const session = TestBed.inject(Session);
    const leaving = session.logout();
    http.expectOne('/api/auth/logout').error(new ProgressEvent('error'));
    await expect(leaving).rejects.toBeTruthy();
    expect(session.user()).not.toBeNull();
    await settle();
  });
});
