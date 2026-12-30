import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Role } from '../../models/crm.model';
import { setUp, settle, whatsapp } from '../../testing';
import { WhatsAppStatus } from './whatsapp-status';

describe('WhatsAppStatus', () => {
  let fixture: ComponentFixture<WhatsAppStatus>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function start(role: Role = 'operator', changes: Partial<typeof whatsapp> = {}) {
    setUp(role);
    Object.assign(whatsapp, changes);
    fixture = TestBed.createComponent(WhatsAppStatus);
    fixture.componentRef.setInput('organizationId', 'a');
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await render();
  }

  afterEach(() => vi.useRealTimers());

  it.each([
    [{ up: true }, 'up', 'no ar'],
    [{ up: false }, 'down', 'fora do ar'],
    [{ up: null }, 'none', 'não conectado'],
    [{ fails: true }, 'unknown', 'sem resposta'],
  ])('com %j mostra %s', async (changes, color, text) => {
    await start('operator', changes);
    expect(page.querySelector(`.${color}`)!.textContent!.trim()).toBe(`WhatsApp ${text}`);
  });

  it('muda sozinho quando o número cai', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    await start();
    whatsapp.up = false;
    vi.advanceTimersByTime(30_000);
    await render();
    expect(page.textContent).toContain('fora do ar');
  });

  it('acompanha a troca de clínica', async () => {
    await start();
    fixture.componentRef.setInput('organizationId', 'b');
    await render();
    expect(whatsapp.asked).toEqual([
      '/api/organizations/a/whatsapp/state',
      '/api/organizations/b/whatsapp/state',
    ]);
  });

  it('leva a gestão até a conexão e não aparece para o cliente', async () => {
    await start('manager');
    expect(page.querySelector('a')!.getAttribute('href')).toContain('/leads');
    TestBed.resetTestingModule();
    await start('client');
    expect(page.textContent!.trim()).toBe('');
    expect(whatsapp.asked).toEqual([]);
  });
});
