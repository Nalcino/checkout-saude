import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { STAGES, failure, settle, setUp } from '../../testing';
import { PipelinesPage } from './pipelines-page';

const URL = '/api/organizations/a/pipelines';
const FUNNEL = { id: 'p1', name: 'Novos leads', active: true, stages: STAGES };

describe('PipelinesPage', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<PipelinesPage>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function serve(list: object[] = [FUNNEL]) {
    await settle();
    http.expectOne({ url: URL, method: 'GET' }).flush(list);
    await render();
  }

  async function start(active = true) {
    http = setUp('manager');
    fixture = TestBed.createComponent(PipelinesPage);
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/organizations').flush([{ id: 'a', name: 'Sorriso', active }]);
    await serve();
  }

  const button = (text: string) =>
    [...page.querySelectorAll('button')].find(
      (b) => b.getAttribute('aria-label') === text || b.textContent!.trim().startsWith(text),
    );

  async function click(text: string) {
    button(text)!.click();
    await render();
  }

  const fields = () => [...page.querySelectorAll<HTMLInputElement>('ol > li > input')];
  const names = () => fields().map((f) => f.value);
  const alert = () => page.querySelector('[role=alert]')?.textContent;

  async function type(field: HTMLInputElement, value: string) {
    field.value = value;
    field.dispatchEvent(new Event('input'));
    await render();
  }

  afterEach(() => http.verify());

  it('reordena, renomeia, adiciona e remove numa gravação só', async () => {
    await start();
    await click('Novos leads');
    expect(button('Salvar funil')!.disabled).toBe(true);
    await click('Descer Novo lead');
    expect(names()).toEqual(['Em atendimento', 'Novo lead', 'Consulta paga']);
    await click('Remover Em atendimento');
    expect(page.querySelector('.note')!.textContent).toContain('Em atendimento');
    await click('Adicionar etapa');
    // Entra antes da venda, e com o cursor pronto para digitar.
    expect(names()).toEqual(['Novo lead', '', 'Consulta paga']);
    expect(document.activeElement).toBe(fields()[1]);
    await click('Salvar funil');
    expect(alert()).toContain('sem nome');
    await type(fields()[1], ' Triagem ');
    await click('Salvar funil');
    const request = http.expectOne({ url: `${URL}/p1`, method: 'PUT' });
    expect(request.request.body).toEqual({
      name: 'Novos leads',
      active: true,
      stages: [
        { id: 's1', name: 'Novo lead', won: false },
        { id: undefined, name: 'Triagem', won: false },
        { id: 's3', name: 'Consulta paga', won: true },
      ],
      seen: { name: 'Novos leads', stages: STAGES },
    });
    request.flush(FUNNEL);
    await serve();
    expect(page.querySelector('.editor')).toBeNull();
  });

  it('uma recusa mantém o que foi digitado', async () => {
    await start();
    await click('Novos leads');
    await click('Remover Novo lead');
    await click('Salvar funil');
    http
      .expectOne(`${URL}/p1`)
      .flush(failure('Mova antes as oportunidades'), { status: 409, statusText: 'Conflito' });
    await serve();
    expect(alert()).toContain('Mova antes');
    expect(names()).toEqual(['Em atendimento', 'Consulta paga']);
  });

  it('cria um funil e recusa nomes repetidos e venda na entrada', async () => {
    await start();
    await click('Novo funil');
    await type(page.querySelector<HTMLInputElement>('.name input')!, 'Retorno');
    await type(fields()[1], 'NOVO LEAD');
    await click('Criar funil');
    expect(alert()).toContain('mesmo nome');
    await type(fields()[1], 'Contato');
    await click('Descer Contato');
    await click('Subir Venda');
    await click('Criar funil');
    expect(alert()).toContain('primeira etapa');
    await click('Descer Venda');
    await click('Criar funil');
    const request = http.expectOne({ url: URL, method: 'POST' });
    expect(request.request.body.stages.map((s: { name: string }) => s.name)).toEqual([
      'Novo lead',
      'Venda',
      'Contato',
    ]);
    request.flush({ ...FUNNEL, id: 'p2' });
    await serve();
  });

  it('avisa quando nada conta como venda', async () => {
    await start();
    await click('Novos leads');
    await click('Remover Consulta paga');
    expect(page.textContent).toContain('Nenhuma etapa está marcada como venda');
  });

  it('só desativa depois de confirmar', async () => {
    await start();
    await click('Novos leads');
    await click('Desativar funil');
    await click('Confirmar desativação');
    const request = http.expectOne(`${URL}/p1`);
    expect(request.request.body.active).toBe(false);
    expect(request.request.body.stages).toEqual(STAGES);
    request.flush({ ...FUNNEL, active: false });
    await serve([{ ...FUNNEL, active: false }]);
    expect(page.querySelector('.off')!.textContent).toBe('Desativado');
  });

  it('clínica desativada só mostra os funis', async () => {
    await start(false);
    expect(button('Novo funil')).toBeUndefined();
    expect(button('Novos leads')!.disabled).toBe(true);
  });
});
