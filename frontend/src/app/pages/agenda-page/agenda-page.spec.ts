import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AgendaItem, Busy, Role } from '../../models/crm.model';
import { failure, google, settle, setUp, visit } from '../../testing';
import { AgendaPage } from './agenda-page';

const ORG = '/api/organizations/a';
const PEOPLE = [
  { id: 'd1', name: 'Dra. Helena', active: true, google: 'off', google_calendar: null },
  { id: 'd2', name: 'Dr. Caio', active: true, google: 'connected', google_calendar: 'Caio' },
];
const at = (day: number, hour: number) => new Date(2027, 0, day, hour).toISOString();

describe('AgendaPage', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<AgendaPage>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  const agenda = () => http.expectOne((r) => r.url.startsWith(`${ORG}/appointments?`));

  async function start(items: AgendaItem[], role: Role = 'manager', busy: Partial<Busy> = {}) {
    http = setUp(role);
    Object.assign(google, busy);
    fixture = TestBed.createComponent(AgendaPage);
    fixture.componentRef.setInput('dia', '2027-01-06');
    fixture.componentRef.setInput('modo', 'semana');
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/organizations').flush([{ id: 'a', name: 'Sorriso', active: true }]);
    await settle();
    const request = agenda();
    http.expectOne(`${ORG}/professionals`).flush(PEOPLE);
    request.flush(items);
    await render();
    return new URL(request.request.url, 'http://x').searchParams;
  }

  const button = (name: string) =>
    [...page.querySelectorAll('button')].find(
      (b) => (b.getAttribute('aria-label') ?? b.textContent!.trim()) === name,
    );
  const links = () => [...page.querySelectorAll<HTMLAnchorElement>('.days a')];

  async function click(name: string) {
    button(name)!.click();
    await render();
  }

  afterEach(() => http.verify());

  it('mostra a semana, de segunda a domingo, e leva ao card', async () => {
    const asked = await start([
      visit({ starts_at: at(4, 9) }),
      visit({ id: 'v2', starts_at: at(10, 23), professional_id: 'd2' }),
    ]);
    expect([asked.get('start'), asked.get('end')]).toEqual([at(4, 0), at(11, 0)]);
    const days = [...page.querySelectorAll('.days section')];
    expect(days.map((d) => d.querySelectorAll('a').length)).toEqual([1, 0, 0, 0, 0, 0, 1]);
    expect(links()[0].getAttribute('href')).toBe('/?clinica=a&funil=p1&card=o1');
    // O nome da pessoa não vai para a URL.
    expect(links()[0].href).not.toContain('Lima');
    expect(links()[0].textContent).toContain('09:00 às 09:30');

    const who = page.querySelector<HTMLSelectElement>('[aria-label=Profissional]')!;
    who.value = 'd2';
    who.dispatchEvent(new Event('change'));
    await render();
    expect(links().length).toBe(1);
  });

  it('avança a semana e troca para o dia', async () => {
    await start([]);
    await click('Próxima semana');
    const next = agenda();
    expect(next.request.url).toContain(at(11, 0));
    next.flush([]);
    await render();
    await click('Dia');
    const day = agenda();
    expect(day.request.url).toContain(`start=${at(13, 0)}&end=${at(14, 0)}`);
    day.flush(failure('Tente de novo'), { status: 500, statusText: 'Erro' });
    await render();
    expect(page.querySelector('[role=alert]')!.textContent).toBe('Tente de novo');
  });

  it('destaca a que passou sem registro', async () => {
    vi.useFakeTimers({ now: new Date(2027, 0, 5, 12), toFake: ['Date'] });
    try {
      await start([
        visit({ starts_at: at(4, 9) }),
        visit({ id: 'v2', starts_at: at(4, 10), status: 'missed' }),
        visit({ id: 'v3', starts_at: at(6, 10), status: 'confirmed' }),
      ]);
      const states = links().map((a) => a.querySelector('em')!.textContent!.trim());
      expect(states).toEqual(['Falta registrar', 'Faltou', 'Confirmada']);
    } finally {
      vi.useRealTimers();
    }
  });

  it('a gestão cadastra profissionais, e só ela', async () => {
    await start([]);
    await click('Profissionais');
    const field = page.querySelector<HTMLInputElement>('app-professionals input')!;
    field.value = ' Dra. Inês ';
    await click('Cadastrar');
    const request = http.expectOne({ url: `${ORG}/professionals`, method: 'POST' });
    expect(request.request.body).toEqual({ name: 'Dra. Inês' });
    request.flush({});
    await settle();
    http
      .expectOne({ url: `${ORG}/professionals`, method: 'GET' })
      .flush([...PEOPLE, { id: 'd3', name: 'Dra. Inês', active: true }]);
    await render();
    expect(field.value).toBe('');

    await click('Desativar Dra. Helena');
    http
      .expectOne(`${ORG}/professionals/d1`)
      .flush(failure('Remarque ou cancele antes'), { status: 409, statusText: 'Conflito' });
    await settle();
    http.expectOne({ url: `${ORG}/professionals`, method: 'GET' }).flush(PEOPLE);
    await render();
    expect(page.querySelector('app-professionals [role=alert]')!.textContent).toContain('Remarque');
  });

  it('o operador consulta e não cadastra', async () => {
    await start([visit({ starts_at: at(4, 9) })], 'operator');
    expect(links().length).toBe(1);
    expect(button('Profissionais')).toBeUndefined();
  });

  it('mostra os horários ocupados no Google entre as consultas', async () => {
    const block = (starts_at: string, ends_at: string) => ({
      professional_id: 'd2',
      starts_at,
      ends_at,
    });
    const periods = [block(at(4, 8), at(4, 9)), block(at(5, 22), at(7, 0))];
    await start(
      [visit({ starts_at: at(4, 7) }), visit({ id: 'v2', starts_at: at(4, 10) })],
      'operator',
      {
        periods,
      },
    );
    const days = [...page.querySelectorAll('.days section')];
    const text = (day: number) =>
      [...days[day].querySelectorAll('a > time, .busy > b')].map((e) => e.textContent!.trim());
    expect(text(0)).toEqual(['07:00 às 07:30', '08:00 às 09:00', '10:00 às 10:30']);
    // Um compromisso longo aparece em cada dia que ocupa.
    expect([text(1), text(2), text(3)]).toEqual([['22:00 às 00:00'], ['Dia todo'], []]);
    expect(days[0].querySelector('.busy')!.textContent).toContain('Dr. Caio');

    const who = page.querySelector<HTMLSelectElement>('[aria-label=Profissional]')!;
    who.value = 'd1';
    who.dispatchEvent(new Event('change'));
    await render();
    expect(page.querySelectorAll('.busy').length).toBe(0);
  });

  it('avisa quando não conseguiu consultar o Google', async () => {
    await start([], 'operator', { unknown: ['d2'] });
    expect(page.querySelector('footer')!.textContent).toContain('Google Agenda de Dr. Caio');
  });

  const people = () => http.expectOne({ url: `${ORG}/professionals`, method: 'GET' });

  it('gera o link para o profissional conectar', async () => {
    await start([]);
    await click('Profissionais');
    await click('Conectar Google Agenda de Dra. Helena');
    http
      .expectOne({ url: `${ORG}/professionals/d1/google`, method: 'POST' })
      .flush({ token: 'codigo', valid_hours: 72 });
    await settle();
    people().flush([{ ...PEOPLE[0], google: 'waiting' }, PEOPLE[1]]);
    await render();
    const url = `${location.origin}/conectar-agenda#codigo`;
    expect(page.querySelector<HTMLInputElement>('.note input')!.value).toBe(url);
    expect(page.querySelector<HTMLAnchorElement>('.note a')!.href).toBe(url);
    expect(button('Gerar novo link do Google de Dra. Helena')).toBeDefined();
  });

  it('desconecta só depois de confirmar', async () => {
    const period = { professional_id: 'd2', starts_at: at(4, 8), ends_at: at(4, 9) };
    await start([], 'manager', { periods: [period] });
    await click('Profissionais');
    expect(page.querySelector('app-professionals')!.textContent).toContain('conectado: Caio');
    expect(page.querySelectorAll('.busy').length).toBe(1);
    google.periods = [];
    await click('Desconectar o Google Agenda de Dr. Caio');
    await click('Confirmar');
    http
      .expectOne({ url: `${ORG}/professionals/d2/google`, method: 'DELETE' })
      .flush(null, { status: 204, statusText: 'Ok' });
    await settle();
    people().flush([PEOPLE[0], { ...PEOPLE[1], google: 'broken' }]);
    await render();
    expect(page.querySelectorAll('.busy').length).toBe(0);
    expect(page.querySelector('footer')!.textContent).toContain('Dr. Caio');
    expect(button('Reconectar Google Agenda de Dr. Caio')).toBeDefined();
  });
});
