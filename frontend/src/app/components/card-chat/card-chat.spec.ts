import { signal } from '@angular/core';
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Contact, Message } from '../../models/crm.model';
import { BoardStore } from '../../services/board-store';
import { card, failure, settle, setUp } from '../../testing';
import { CardChat } from './card-chat';

const URL = '/api/organizations/a/opportunities/o1/messages?limit=50';

const message = (changes: Partial<Message> = {}): Message => ({
  id: 'm1',
  direction: 'in',
  kind: 'text',
  body: 'Quero um orçamento',
  status: null,
  at: new Date().toISOString(),
  sender_name: null,
  ...changes,
});

describe('CardChat', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<CardChat>;
  let page: HTMLElement;
  const sendMessage = vi.fn();
  const contact = signal<Contact | null>(null);

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function start(has_messages = true) {
    sendMessage.mockReset();
    http = setUp('operator', [
      {
        provide: BoardStore,
        useValue: {
          organizationId: signal('a'),
          busy: signal(false),
          now: signal(Date.now()),
          contact,
          selected: signal({ has_messages }),
          sendMessage,
        },
      },
    ]);
    fixture = TestBed.createComponent(CardChat);
    fixture.componentRef.setInput('card', card());
    fixture.componentRef.setInput('editable', true);
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await render();
  }

  async function serve(messages: Message[], blocked: string | null = null, more = false) {
    http.expectOne(URL).flush({ messages, blocked, more });
    await render();
  }

  const field = () => page.querySelector('textarea');

  async function write(text: string) {
    field()!.value = text;
    field()!.dispatchEvent(new Event('input'));
    await render();
    page.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    await render();
  }

  afterEach(() => {
    vi.useRealTimers();
    http.verify();
  });

  it('abre sozinha em quem já tem conversa', async () => {
    await start();
    await serve([
      message(),
      message({ id: 'm2', direction: 'out', kind: 'image', body: null, status: 'read' }),
    ]);
    const log = page.querySelector('[role=log]')!.textContent!;
    expect(log).toContain('Quero um orçamento');
    expect(log).toContain('Imagem. Veja no celular');
    expect(log).toContain('Pelo celular da clínica');
    expect(log).toContain('Lida');
  });

  it('sem conversa, só consulta quando pedem', async () => {
    await start(false);
    http.expectNone(URL);
    page.querySelector('button')!.click();
    await render();
    await serve([]);
    expect(page.textContent).toContain('Nenhuma mensagem ainda');
  });

  it('não oferece o campo a quem não pode receber', async () => {
    await start();
    await serve([message()], 'Esta pessoa pediu para não ser contatada');
    expect(field()).toBeNull();
    expect(page.textContent).toContain('pediu para não ser contatada');
  });

  it('limpa o campo depois de enviar', async () => {
    await start();
    await serve([message()]);
    sendMessage.mockResolvedValue(true);
    await write(' Olá! ');
    expect(sendMessage).toHaveBeenCalledWith(expect.anything(), expect.any(String), 'Olá!');
    await serve([message(), message({ id: 'm2', direction: 'out', body: 'Olá!', status: 'sent' })]);
    expect(field()!.value).toBe('');
  });

  it('numa falha, guarda o texto e só repete o envio com segurança', async () => {
    await start();
    await serve([message()]);
    sendMessage.mockResolvedValue(false);
    const failed = message({ id: 'm2', direction: 'out', body: 'Olá!', status: 'failed' });
    await write('Olá!');
    await serve([message()]); // nem chegou à API: vale o mesmo código
    await write('Olá!');
    await serve([message(), failed]); // foi gravada e recusada: a próxima é outra mensagem
    expect(field()!.value).toBe('Olá!');
    await write('Olá!');
    await serve([message(), failed]);
    const [first, second, third] = sendMessage.mock.calls.map((call) => call[1]);
    expect(first).toBe(second);
    expect(third).not.toBe(second);
  });

  it('atualiza sozinha, mas para quando ninguém usa a página', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    await start();
    await serve([message()]);
    vi.advanceTimersByTime(10_000);
    await serve([message(), message({ id: 'm2', body: 'Alô?' })]);
    expect(page.textContent).toContain('Alô?');
    vi.setSystemTime(Date.now() + 11 * 60_000);
    vi.advanceTimersByTime(30_000);
    http.expectNone(URL);
  });

  it('mostra o erro da consulta', async () => {
    await start();
    http.expectOne(URL).flush(failure('Sem acesso'), { status: 403, statusText: '' });
    await render();
    expect(page.querySelector('[role=alert]')!.textContent).toBe('Sem acesso');
  });
});
