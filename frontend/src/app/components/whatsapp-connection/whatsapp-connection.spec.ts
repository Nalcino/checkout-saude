import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { WhatsApp } from '../../models/crm.model';
import { STAGES, failure, settle, setUp } from '../../testing';
import { WhatsAppConnection } from './whatsapp-connection';

const URL = '/api/organizations/a/whatsapp';
const SOURCE = {
  id: 'w1',
  name: 'WhatsApp',
  pipeline_id: 'p1',
  active: true,
  last_received_at: null,
  owner_ids: ['u1'],
};
const PNG = 'data:image/png;base64,AAAA';

describe('WhatsAppConnection', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<WhatsAppConnection>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function serve(changes: Partial<WhatsApp>) {
    await settle();
    http
      .expectOne({ url: URL, method: 'GET' })
      .flush({ state: 'disconnected', phone: null, source: null, unidentified: 0, ...changes });
    await render();
  }

  async function start(changes: Partial<WhatsApp> = {}) {
    http = setUp('manager');
    fixture = TestBed.createComponent(WhatsAppConnection);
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

  afterEach(() => {
    vi.useRealTimers();
    http.verify();
  });

  it('avisa do risco, mostra o QR code e reconhece a conexão', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    await start();
    await click('Conectar número');
    expect(page.textContent).toContain('pode ser banido');
    page.querySelector<HTMLInputElement>('[type=checkbox]')!.click();
    await click('Gerar QR code');
    const request = http.expectOne({ url: URL, method: 'PUT' });
    expect(request.request.body).toEqual({ pipeline_id: 'p1', owner_ids: ['u1'] });
    request.flush(null);
    await settle();
    http.expectOne(`${URL}/qr`).flush({ state: 'waiting', image: PNG });
    await render();
    expect(page.querySelector('img')!.src).toBe(PNG);
    vi.advanceTimersByTime(4000);
    http.expectOne(`${URL}/qr`).flush({ state: 'connected', image: null });
    await serve({ state: 'connected', phone: '5511900000000', source: SOURCE });
    expect(page.querySelector('img')).toBeNull();
    expect(page.textContent).toContain('(11) 90000-0000');
  });

  it('para de pedir o código depois de três minutos', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    await start();
    await click('Conectar número');
    await click('Gerar QR code');
    http.expectOne({ url: URL, method: 'PUT' }).flush(null);
    await settle();
    http.expectOne(`${URL}/qr`).flush({ state: 'waiting', image: PNG });
    await render();
    vi.setSystemTime(Date.now() + 3 * 60_000);
    vi.advanceTimersByTime(4000);
    await serve({ state: 'waiting', source: SOURCE });
    expect(page.querySelector('img')).toBeNull();
    expect(page.querySelector('[role=alert]')!.textContent).toContain('expirou');
    vi.advanceTimersByTime(60_000); // e não pergunta mais nada
  });

  it('confirma antes de desconectar', async () => {
    await start({ state: 'connected', phone: '5511900000000', source: SOURCE, unidentified: 2 });
    expect(page.textContent).toContain('não entraram: 2');
    await click('Desconectar número');
    await click('Confirmar desconexão');
    http.expectOne({ url: URL, method: 'DELETE' }).flush(null);
    await serve({ source: { ...SOURCE, active: false } });
    expect(page.textContent).toContain('As conversas continuam nos cards');
  });

  it('explica o que falta no servidor', async () => {
    await start({ state: 'unlicensed' });
    expect(page.textContent).toContain('ativar a licença');
    expect(page.textContent).toContain('Conexão feita com a Evolution API');
  });

  it('mostra a recusa e mantém o formulário', async () => {
    await start();
    await click('Conectar número');
    await click('Gerar QR code');
    http
      .expectOne({ url: URL, method: 'PUT' })
      .flush(failure('O WhatsApp não respondeu'), { status: 503, statusText: '' });
    await serve({});
    expect(page.querySelector('[role=alert]')!.textContent).toBe('O WhatsApp não respondeu');
    expect(page.querySelector('form')).toBeTruthy();
  });
});
