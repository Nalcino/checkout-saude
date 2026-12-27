import { Location } from '@angular/common';
import { Type } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router } from '@angular/router';
import { of } from 'rxjs';
import { Session } from '../services/session';
import { failure, settle, setUp, user } from '../testing';
import { InvitePage } from './invite-page/invite-page';
import { LoginPage } from './login-page/login-page';

describe('acesso', () => {
  async function open<T>(component: Type<T>, fragment: string | null = null) {
    const route = { provide: ActivatedRoute, useValue: { fragment: of(fragment) } };
    const http = setUp(null, [route]);
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const fixture = TestBed.createComponent(component);
    fixture.autoDetectChanges();
    const page: HTMLElement = fixture.nativeElement;
    const send = async (values: Record<string, string>) => {
      for (const [name, value] of Object.entries(values)) {
        const input = page.querySelector<HTMLInputElement>(`[formControlName=${name}]`)!;
        input.value = value;
        input.dispatchEvent(new Event('input'));
      }
      page.querySelector<HTMLButtonElement>('[type=submit]')!.click();
      await settle();
      await fixture.whenStable();
    };
    const render = async () => {
      await settle();
      await fixture.whenStable();
    };
    return { http, go, page, send, render };
  }

  it('entra e vai para o quadro', async () => {
    const { http, go, send, render } = await open(LoginPage);
    await send({ email: 'bruna@exemplo.com', password: 'uma frase qualquer' });
    http.expectOne('/api/auth/login').flush(user());
    await render();
    expect(TestBed.inject(Session).user()?.id).toBe('me');
    expect(go).toHaveBeenCalledWith('/');
  });

  it('mostra a recusa e limpa a senha', async () => {
    const { http, go, page, send, render } = await open(LoginPage);
    await send({ email: 'bruna@exemplo.com', password: 'errada' });
    http
      .expectOne('/api/auth/login')
      .flush(failure('E-mail ou senha inválidos'), { status: 401, statusText: 'Unauthorized' });
    await render();
    expect(page.querySelector('[role=alert]')!.textContent).toBe('E-mail ou senha inválidos');
    expect(page.querySelector<HTMLInputElement>('[type=password]')!.value).toBe('');
    expect(go).not.toHaveBeenCalled();
  });

  it('usa o código do link e o tira do endereço', async () => {
    const { http, page, send } = await open(InvitePage, 'segredo');
    expect(page.querySelector('[formControlName=token]')).toBeNull();
    expect(TestBed.inject(Location).path(true)).toBe('/convite');
    await send({ password: 'uma frase longa', repeated: 'uma frase longa' });
    const request = http.expectOne('/api/auth/accept-invite');
    expect(request.request.body.token).toBe('segredo');
    request.flush(null);
  });

  it('troca o convite por uma senha', async () => {
    const { http, go, page, send, render } = await open(InvitePage);
    const alert = () => page.querySelector('[role=alert]')!.textContent;
    await send({ token: 'abc', password: 'curta', repeated: 'curta' });
    expect(alert()).toContain('12');
    await send({ password: 'uma frase longa', repeated: 'outra frase longa' });
    expect(alert()).toContain('iguais');
    await send({ repeated: 'uma frase longa' });
    const request = http.expectOne('/api/auth/accept-invite');
    expect(request.request.body).toEqual({ token: 'abc', password: 'uma frase longa' });
    request.flush(null);
    await render();
    expect(go).toHaveBeenCalledWith('/entrar');
  });
});
