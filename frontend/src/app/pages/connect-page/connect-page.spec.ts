import { Location } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap } from '@angular/router';
import { of } from 'rxjs';
import { failure, settle, setUp } from '../../testing';
import { ConnectPage } from './connect-page';

describe('ConnectPage', () => {
  async function open(fragment: string | null, query: Record<string, string> = {}) {
    const snapshot = { queryParamMap: convertToParamMap(query) };
    const route = { provide: ActivatedRoute, useValue: { fragment: of(fragment), snapshot } };
    const http = setUp(null, [route]);
    const replaced = vi.spyOn(TestBed.inject(Location), 'replaceState');
    const fixture = TestBed.createComponent(ConnectPage);
    const own = fixture.componentInstance as unknown as { go: (url: string) => void };
    const go = vi.spyOn(own, 'go').mockImplementation(() => undefined);
    fixture.autoDetectChanges();
    const page: HTMLElement = fixture.nativeElement;
    const render = async () => {
      await settle();
      await fixture.whenStable();
    };
    await render();
    return { http, go, page, render, replaced };
  }

  it('explica o que será compartilhado e vai para o Google', async () => {
    const { http, go, page, render, replaced } = await open('codigo');
    expect(replaced).toHaveBeenCalledWith('/conectar-agenda');
    const opened = http.expectOne('/api/google/invitation');
    expect(opened.request.body).toEqual({ token: 'codigo' });
    opened.flush({ organization_name: 'Sorriso', professional_name: 'Dra. Helena' });
    await render();
    expect(page.textContent).toContain('nunca o título');
    page.querySelector('button')!.click();
    await render();
    http.expectOne('/api/google/start').flush({ url: 'https://accounts.google.com/x' });
    await render();
    expect(go).toHaveBeenCalledWith('https://accounts.google.com/x');
    http.verify();
  });

  it('na volta, escolhe a agenda', async () => {
    const { http, page, render, replaced } = await open(null, { state: 's', code: '4/abc' });
    expect(replaced).toHaveBeenCalledWith('/conectar-agenda');
    const finished = http.expectOne('/api/google/finish');
    expect(finished.request.body).toEqual({ state: 's', code: '4/abc' });
    finished.flush([
      { id: 'eu', name: 'Helena', primary: true },
      { id: 'familia', name: 'Família', primary: false },
    ]);
    await render();
    page.querySelector('select')!.value = 'familia';
    page.querySelector<HTMLButtonElement>('[type=submit]')!.click();
    await render();
    const chosen = http.expectOne('/api/google/calendar');
    expect(chosen.request.body).toEqual({ calendar_id: 'familia' });
    chosen.flush(null, { status: 204, statusText: 'Ok' });
    await render();
    expect(page.querySelector('h1')!.textContent).toBe('Agenda conectada');
  });

  it('mostra quando o link não vale ou a pessoa recusou', async () => {
    const dead = await open('velho');
    dead.http
      .expectOne('/api/google/invitation')
      .flush(failure('Este link não vale mais'), { status: 404, statusText: 'x' });
    await dead.render();
    expect(dead.page.querySelector('[role=alert]')!.textContent).toContain('não vale mais');
    expect(dead.page.querySelector('button')).toBeNull();
    TestBed.resetTestingModule();
    const refused = await open(null, { error: 'access_denied' });
    expect(refused.page.querySelector('[role=alert]')!.textContent).toContain('não foi dada');
    refused.http.verify();
  });
});
