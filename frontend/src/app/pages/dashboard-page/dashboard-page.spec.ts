import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Dashboard, Role } from '../../models/crm.model';
import { STAGES, failure, settle, setUp } from '../../testing';
import { DashboardPage } from './dashboard-page';

const NUMBERS: Dashboard = {
  leads: 1040,
  previous_leads: 32,
  attended: 780,
  first_attendance_seconds: 2_700,
  sales: { count: 6, value_cents: 1_500_000, with_value: 5 },
  previous_sales: { count: 6, value_cents: 0, with_value: 0 },
  visits: { attended: 15, missed: 5, unrecorded: 2 },
  funnel: [
    { name: 'Novo lead', won: false, leads: 1040 },
    { name: 'Em atendimento', won: false, leads: 520 },
    { name: 'Consulta paga', won: true, leads: 104 },
  ],
  sources: [
    { name: 'Site', leads: 1030, won: 103, value_cents: 900_000 },
    { name: null, leads: 10, won: 1, value_cents: 0 },
  ],
  losses: [
    { reason: 'Preço', count: 3 },
    { reason: 'Sem resposta', count: 1 },
  ],
  operators: [{ name: null, open: 9, won: 0, value_cents: 0 }],
};
const EMPTY: Dashboard = {
  ...NUMBERS,
  leads: 0,
  attended: 0,
  first_attendance_seconds: null,
  sales: { count: 0, value_cents: 0, with_value: 0 },
  funnel: STAGES.map((s) => ({ name: s.name, won: s.won, leads: 0 })),
  visits: { attended: 0, missed: 0, unrecorded: 0 },
  sources: [],
  losses: [],
  operators: null,
};

describe('DashboardPage', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<DashboardPage>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  const request = (pipeline = 'p1') =>
    http.expectOne((r) => r.url.includes(`/organizations/a/pipelines/${pipeline}/dashboard`));

  async function start(role: Role = 'manager', pipelines = ['p1', 'p2']) {
    http = setUp(role);
    fixture = TestBed.createComponent(DashboardPage);
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/organizations').flush([
      { id: 'a', name: 'Sorriso', active: true },
      { id: 'b', name: 'Pele', active: true },
    ]);
    await settle();
    http
      .expectOne('/api/organizations/a/pipelines')
      .flush(pipelines.map((id) => ({ id, name: id, active: true, stages: STAGES })));
    await render();
  }

  async function select(label: string, value: string) {
    const field = page.querySelector<HTMLSelectElement>(label)!;
    field.value = value;
    field.dispatchEvent(new Event('change'));
    await render();
  }

  const text = () => page.querySelector('.content')!.textContent!.replace(/\s+/g, ' ');

  afterEach(() => http.verify());

  it('mostra os números com a base de cada um', async () => {
    await start();
    request().flush(NUMBERS);
    await render();
    expect(text()).toContain('Leads que entraram1.04032 no período anterior');
    expect(text()).toContain('75%');
    expect(text()).toContain('Metade deles em até 45 min');
    expect(text()).toContain('Igual ao período anterior');
    // Ticket médio só entre as vendas com valor.
    expect(text()).toMatch(/Ticket médio R\$\s3\.000/);
    expect(text()).toContain('1 sem valor preenchido');
    expect(text()).toContain('Faltas às consultas25% 5 de 20 2 sem registro');
    expect(text()).toContain('Viraram venda: 104 de 1.040 (10%)');
    const bars = [...page.querySelectorAll<HTMLElement>('.bars i')].map((i) => i.style.width);
    expect(bars.slice(0, 3)).toEqual(['100%', '50%', '10%']);
    expect(text()).toContain('Cadastro na tela');
    expect(text()).toContain('Sem responsável');
  });

  it('sem dados não inventa médias nem mostra a equipe à clínica', async () => {
    await start('client');
    request().flush(EMPTY);
    await render();
    expect(text()).toContain('Nenhum lead entrou');
    expect(text()).toContain('Ticket médio –');
    expect(text()).toContain('Nenhuma presença registrada');
    expect(text()).not.toMatch(/NaN|Infinity|Equipe/);
  });

  it('descarta a resposta de um período que já não está escolhido', async () => {
    await start();
    const slow = request();
    await select('[aria-label=Período]', '7');
    const now = request();
    const span = (r: typeof slow) => {
      const url = new URL(r.request.urlWithParams, 'http://x');
      const at = (name: string) => Date.parse(url.searchParams.get(name)!);
      return Math.round((at('end') - at('start')) / 86_400_000);
    };
    expect([span(slow), span(now)]).toEqual([30, 7]);
    now.flush({ ...NUMBERS, leads: 7 });
    slow.flush(NUMBERS);
    await render();
    expect(page.querySelector('.figures dd')!.textContent).toBe('7');
  });

  it('troca de funil e mostra a falha', async () => {
    await start();
    request().flush(NUMBERS);
    await render();
    await select('[aria-label=Funil]', 'p2');
    request('p2').flush(failure('Tente de novo'), { status: 500, statusText: 'Erro' });
    await render();
    expect(page.querySelector('[role=alert]')!.textContent).toBe('Tente de novo');
    expect(page.querySelector('.figures')).toBeNull();
  });

  it('avisa quando a clínica não tem funil', async () => {
    await start('manager', []);
    expect(text()).toContain('ainda não tem um funil');
  });
});
