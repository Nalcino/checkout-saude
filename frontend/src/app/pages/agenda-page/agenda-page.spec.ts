import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AgendaItem, Role } from '../../models/crm.model';
import { failure, settle, setUp, visit } from '../../testing';
import { AgendaPage } from './agenda-page';

const ORG = '/api/organizations/a';
const PEOPLE = [
  { id: 'd1', name: 'Dra. Helena', active: true },
  { id: 'd2', name: 'Dr. Caio', active: true },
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

  async function start(items: AgendaItem[], role: Role = 'manager') {
    http = setUp(role);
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
});
