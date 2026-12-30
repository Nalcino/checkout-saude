import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AgendaItem, Role } from '../../models/crm.model';
import { BoardPage } from '../../pages/board-page/board-page';
import { toLocalInput } from '../../services/format';
import {
  card,
  failure,
  google,
  serveBoard,
  serveRefresh,
  settle,
  setUp,
  visit,
} from '../../testing';

const ORG = '/api/organizations/a';
const HELENA = { id: 'd1', name: 'Dra. Helena', active: true };
const CAIO = { id: 'd2', name: 'Dr. Caio', active: true };
const PAST = new Date(Date.now() - 3_600_000).toISOString();

describe('CardAppointment', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<BoardPage>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function serveDetail(appointments: AgendaItem[]) {
    http.expectOne(`${ORG}/opportunities/o1`).flush({
      opportunity: card(),
      tasks: [],
      history: [],
      appointments,
      has_messages: false,
    });
    http.expectOne(`${ORG}/contacts/c1`).flush({ id: 'c1', name: 'José Lima', phone: null });
    await render();
  }

  async function start(appointments: AgendaItem[] = [], role: Role = 'operator') {
    http = setUp(role);
    fixture = TestBed.createComponent(BoardPage);
    // Chega pela agenda, só com o id da oportunidade.
    fixture.componentRef.setInput('card', 'o1');
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await serveBoard(http, [card()]);
    http.expectOne(`${ORG}/opportunities/o1`).flush({ opportunity: card() });
    await settle();
    await serveDetail(appointments);
  }

  const box = () => page.querySelector<HTMLElement>('app-card-appointment')!;
  const text = () => box().textContent!.replace(/\s+/g, ' ');
  const button = (name: string) =>
    [...box().querySelectorAll('button')].find((b) => b.textContent!.trim().startsWith(name));

  async function click(name: string) {
    button(name)!.click();
    await render();
  }

  async function set(selector: string, value: string) {
    const field = box().querySelector<HTMLInputElement>(selector)!;
    field.value = value;
    field.dispatchEvent(new Event('change'));
    await render();
  }

  const agenda = () => http.expectOne((r) => r.url.startsWith(`${ORG}/appointments?`));
  const alert = () => box().querySelector('[role=alert]')?.textContent;

  afterEach(() => http.verify());

  it('marca com o profissional, mostrando o que já está ocupado', async () => {
    await start();
    await click('Marcar consulta');
    http
      .expectOne(`${ORG}/professionals`)
      .flush([HELENA, CAIO, { ...CAIO, id: 'd3', name: 'Dra. Inês', active: false }]);
    await render();
    expect(text()).not.toContain('Dra. Inês');
    await click('Marcar');
    expect(alert()).toBe('Escolha o profissional.');

    const nine = new Date();
    nine.setDate(nine.getDate() + 1);
    nine.setHours(9, 0, 0, 0);
    // O compromisso do Google entra na mesma lista, e o de outro profissional não.
    const hour = (h: number) => new Date(new Date(nine).setHours(h)).toISOString();
    google.periods = [
      { professional_id: 'd1', starts_at: hour(7), ends_at: hour(8) },
      { professional_id: 'd2', starts_at: hour(12), ends_at: hour(13) },
    ];
    await set('select', 'd1');
    agenda().flush([
      visit({ id: 'v9', starts_at: nine.toISOString() }),
      visit({ id: 'v8', professional_id: 'd2', starts_at: nine.toISOString(), minutes: 60 }),
    ]);
    await render();
    expect(text()).toContain('Ocupado neste dia: 07:00 às 08:00, 09:00 às 09:30.');

    nine.setHours(10);
    await set('input', toLocalInput(nine));
    agenda().flush([]);
    await click('Marcar');
    const url = `${ORG}/opportunities/o1/appointments`;
    const refused = http.expectOne(url);
    expect(refused.request.body).toMatchObject({
      professional_id: 'd1',
      starts_at: nine.toISOString(),
      minutes: 30,
    });
    refused.flush(failure('O profissional já tem uma consulta nesse horário', 'starts_at'), {
      status: 409,
      statusText: 'Conflito',
    });
    await settle();
    await serveRefresh(http, [card()]);
    await serveDetail([]);
    // A recusa mantém o que foi preenchido, e tentar de novo não duplica.
    await click('Marcar');
    const again = http.expectOne(url);
    expect(again.request.body).toEqual(refused.request.body);
    again.flush(visit());
    await settle();
    await serveRefresh(http, [card()]);
    await serveDetail([visit()]);
    expect(text()).toContain('Falta confirmar');
    expect(box().querySelector('form')).toBeNull();
  });

  it('não envia um horário que já passou', async () => {
    await start();
    await click('Marcar consulta');
    http.expectOne(`${ORG}/professionals`).flush([HELENA]);
    await settle();
    agenda().flush([]); // com um só profissional, ele já vem escolhido
    await render();
    await set('input', '2024-01-01T09:00');
    agenda().flush([]);
    await click('Marcar');
    expect(alert()).toContain('ainda não passaram');
  });

  it('confirma dizendo qual horário a pessoa viu', async () => {
    const next = visit();
    await start([next]);
    await click('A pessoa confirmou');
    const request = http.expectOne(`${ORG}/appointments/v1/status`);
    expect(request.request.body).toEqual({ status: 'confirmed', seen_at: next.starts_at });
    request.flush({});
    await settle();
    await serveRefresh(http, [card()]);
    await serveDetail([visit({ status: 'confirmed' })]);
    expect(text()).toContain('Confirmada');
    expect(button('A pessoa confirmou')).toBeUndefined();
  });

  it('desmarcar pede confirmação', async () => {
    await start([visit()]);
    await click('Desmarcar');
    http.expectNone(`${ORG}/appointments/v1/status`);
    await click('Cancelar consulta');
    const request = http.expectOne(`${ORG}/appointments/v1/status`);
    expect(request.request.body.status).toBe('canceled');
    request.flush({});
    await settle();
    await serveRefresh(http, [card()]);
    await serveDetail([]);
    expect(button('Marcar consulta')).toBeTruthy();
  });

  it('depois do horário, só pergunta se a pessoa foi', async () => {
    await start([visit({ starts_at: PAST })]);
    expect(text()).toContain('a pessoa foi?');
    expect(button('Mudar horário')).toBeUndefined();
    await click('Faltou');
    http.expectOne(`${ORG}/appointments/v1/status`).flush({});
    await settle();
    await serveRefresh(http, [card()]);
    await serveDetail([visit({ starts_at: PAST, status: 'missed' })]);
    expect(button('Corrigir para “Compareceu”')).toBeTruthy();
    expect(button('Marcar consulta')).toBeTruthy();
  });

  it('a clínica vê a consulta e não altera', async () => {
    await start([visit()], 'client');
    expect(text()).toContain('Dra. Helena');
    expect(box().querySelector('button')).toBeNull();
  });
});
