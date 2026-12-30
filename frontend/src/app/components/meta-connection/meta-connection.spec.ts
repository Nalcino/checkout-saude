import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Meta } from '../../models/crm.model';
import { STAGES, failure, settle, setUp } from '../../testing';
import { MetaConnection } from './meta-connection';

const URL = '/api/organizations/a/meta';
const SOURCE = {
  id: 'm1',
  name: 'Facebook e Instagram',
  pipeline_id: 'p1',
  active: true,
  last_received_at: null,
  owner_ids: ['u1'],
};
const LINKED = { page_id: '1001', page_name: 'Clínica Sorriso', source: SOURCE };

describe('MetaConnection', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<MetaConnection>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function serve(changes: Partial<Meta> = {}) {
    await settle();
    http.expectOne({ url: URL, method: 'GET' }).flush({
      state: 'disconnected',
      page_id: null,
      page_name: null,
      source: null,
      unreadable: 0,
      ...changes,
    });
    await render();
  }

  async function start(changes: Partial<Meta> = {}) {
    http = setUp('manager');
    fixture = TestBed.createComponent(MetaConnection);
    fixture.componentRef.setInput('organizationId', 'a');
    fixture.componentRef.setInput('pipelines', [
      { id: 'p1', name: 'Novos leads', active: true, stages: STAGES },
    ]);
    fixture.componentRef.setInput('operators', [{ id: 'u1', name: 'Bruno' }]);
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await serve(changes);
  }

  async function click(text: string) {
    const all = [...page.querySelectorAll('button')];
    all.find((b) => b.textContent!.trim().startsWith(text))!.click();
    await render();
  }

  afterEach(() => http.verify());

  it('liga a página escolhida', async () => {
    await start();
    await click('Escolher página');
    http.expectOne(`${URL}/pages`).flush([
      { id: '1002', name: 'Clínica Pele' },
      { id: '1001', name: 'Clínica Sorriso' },
    ]);
    await render();
    page.querySelector('select')!.value = '1001';
    page.querySelector<HTMLInputElement>('[type=checkbox]')!.click();
    await click('Ligar página');
    const request = http.expectOne({ url: URL, method: 'PUT' });
    expect(request.request.body).toEqual({
      page_id: '1001',
      pipeline_id: 'p1',
      owner_ids: ['u1'],
    });
    request.flush(null);
    await serve({ ...LINKED, state: 'connected' });
    expect(page.querySelector('form')).toBeNull();
    expect(page.textContent).toContain('Clínica Sorriso ligada');
  });

  it('mostra a recusa e mantém o formulário', async () => {
    await start();
    await click('Escolher página');
    http.expectOne(`${URL}/pages`).flush([{ id: '1001', name: 'Clínica Sorriso' }]);
    await render();
    await click('Ligar página');
    http
      .expectOne({ url: URL, method: 'PUT' })
      .flush(failure('Esta página já está ligada a outra clínica'), {
        status: 409,
        statusText: '',
      });
    await render();
    expect(page.querySelector('[role=alert]')!.textContent).toContain('outra clínica');
    expect(page.querySelector('form')).toBeTruthy();
  });

  it('explica o que falta quando nenhuma página foi compartilhada', async () => {
    await start();
    await click('Escolher página');
    http.expectOne(`${URL}/pages`).flush([]);
    await render();
    expect(page.textContent).toContain('compartilha a página com a ANX');
  });

  it('busca os leads que faltaram', async () => {
    await start({ ...LINKED, state: 'connected', unreadable: 2 });
    expect(page.textContent).toContain('não entraram: 2');
    await click('Buscar leads');
    http.expectOne(`${URL}/recover`).flush({ added: 100, more: true });
    await serve({ ...LINKED, state: 'connected' });
    expect(page.textContent).toContain('100 leads entraram no funil. Ainda há outros');
    await click('Buscar leads');
    http.expectOne(`${URL}/recover`).flush({ added: 0, more: false });
    await serve({ ...LINKED, state: 'connected' });
    expect(page.textContent).toContain('Nenhum lead faltando');
  });

  it('avisa quando os leads param e liga de novo', async () => {
    await start({ ...LINKED, state: 'blocked' });
    expect(page.textContent).toContain('pararam de chegar');
    await click('Ligar de novo');
    const request = http.expectOne({ url: URL, method: 'PUT' });
    expect(request.request.body.page_id).toBe('1001');
    request.flush(null);
    await serve({ ...LINKED, state: 'connected' });
    expect(page.textContent).toContain('Página ligada de novo');
  });

  it('confirma antes de desligar', async () => {
    await start({ ...LINKED, state: 'connected' });
    await click('Desligar página');
    await click('Confirmar desligamento');
    http.expectOne({ url: URL, method: 'DELETE' }).flush(null);
    await serve({ ...LINKED, source: { ...SOURCE, active: false } });
    expect(page.textContent).toContain('continuam no funil');
  });

  it('diz quando o servidor não está configurado', async () => {
    await start({ state: 'off' });
    expect(page.textContent).toContain('não estão configurados');
    expect(page.querySelector('button')).toBeNull();
  });
});
