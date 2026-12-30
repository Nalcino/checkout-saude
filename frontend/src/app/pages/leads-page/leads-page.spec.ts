import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { STAGES, failure, settle, setUp } from '../../testing';
import { LeadsPage } from './leads-page';

const SOURCE = {
  id: 's1',
  name: 'Site',
  pipeline_id: 'p1',
  active: true,
  last_received_at: null,
  owner_ids: ['u1'],
};
const IMPORTS = '/api/organizations/a/imports';

describe('LeadsPage', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<LeadsPage>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  const serveSources = async (list: object[], org = 'a') => {
    await settle();
    http.expectOne(`/api/organizations/${org}/lead-sources`).flush(list);
    await render();
  };

  async function start(list: object[] = []) {
    http = setUp('manager');
    fixture = TestBed.createComponent(LeadsPage);
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/organizations').flush([
      { id: 'a', name: 'Sorriso', active: true },
      { id: 'b', name: 'Pele', active: false },
    ]);
    await settle();
    http
      .expectOne('/api/organizations/a/pipelines')
      .flush([{ id: 'p1', name: 'Novos leads', active: true, stages: STAGES }]);
    http.expectOne('/api/organizations/a/operators').flush([
      { id: 'u1', name: 'Bruno' },
      { id: 'u2', name: 'Carla' },
      { id: 'u3', name: 'Davi' },
    ]);
    await serveSources(list);
    http
      .expectOne('/api/organizations/a/meta')
      .flush({ state: 'off', page_id: null, page_name: null, source: null, unreadable: 0 });
    http
      .expectOne('/api/organizations/a/whatsapp')
      .flush({ state: 'off', phone: null, source: null, unidentified: 0 });
    await render();
  }

  async function mark(scope: string, ...names: string[]) {
    for (const label of page.querySelectorAll<HTMLElement>(`${scope} app-operator-picker label`)) {
      if (names.includes(label.textContent!.trim())) label.querySelector('input')!.click();
    }
    await render();
  }

  async function click(text: string) {
    const all = [...page.querySelectorAll('button')];
    all.find((b) => b.textContent!.trim().startsWith(text))!.click();
    await render();
  }

  async function choose(content: string | Uint8Array, name = 'base.csv') {
    const field = page.querySelector<HTMLInputElement>('[type=file]')!;
    const file = new File([content as BlobPart], name);
    file.arrayBuffer ??= async () => new TextEncoder().encode(String(content)).buffer as never;
    Object.defineProperty(field, 'files', { value: [file], configurable: true });
    field.dispatchEvent(new Event('change'));
    await render();
    await render();
  }

  const sheet = () => page.querySelector('app-import-sheet')!;
  const alert = () => page.querySelector('[role=alert]')?.textContent;

  afterEach(() => http.verify());

  it('importa e mostra as linhas com erro pelo número do arquivo', async () => {
    await start();
    await choose('Nome;Telefone;Valor\nAna;11955550100;1.500,00\nBia;11955550101;1500.5\nCaio;1;');
    expect(sheet().querySelectorAll('tbody tr').length).toBe(3);
    await click('Importar');
    const request = http.expectOne(IMPORTS);
    expect(request.request.body.pipeline_id).toBe('p1');
    expect(request.request.body.source).toBe('base');
    expect(request.request.body.rows.map((r: { name: string }) => r.name)).toEqual(['Ana', 'Caio']);
    request.flush([
      { outcome: 'created', message: null },
      { outcome: 'error', message: 'Telefone: deve ter DDD e número' },
    ]);
    await render();
    expect(sheet().textContent).toContain('Importação concluída');
    const errors = [...sheet().querySelectorAll('.errors li')].map((li) => li.textContent);
    expect(errors[0]).toContain('Linha 3');
    expect(errors[1]).toContain('Linha 4');
  });

  it('continua de onde parou depois de uma falha', async () => {
    await start();
    const people = Array.from({ length: 150 }, (_, n) => `P${n};119555${10000 + n}`);
    await choose(['nome;telefone', ...people].join('\n'));
    await click('Importar');
    const ok = (count: number) => Array(count).fill({ outcome: 'created', message: null });
    http.expectOne(IMPORTS).flush(ok(100));
    await render();
    http.expectOne(IMPORTS).error(new ProgressEvent('error'));
    await render();
    expect(sheet().textContent).toContain('faltam 50');
    expect(alert()).toContain('servidor');
    await click('Continuar');
    const last = http.expectOne(IMPORTS);
    expect(last.request.body.rows[0].name).toBe('P100');
    last.flush(ok(50));
    await render();
    expect(sheet().querySelector('dd')!.textContent).toBe('150');
  });

  it('divide igualmente, com cada lote seguindo de onde o outro parou', async () => {
    await start();
    const people = Array.from({ length: 150 }, (_, n) => `P${n};119555${10000 + n}`);
    await choose(['nome;telefone', ...people].join('\n'));
    await click('Marcar todos');
    await click('Importar');
    const first = http.expectOne(IMPORTS);
    expect(first.request.body.owner_ids).toEqual(['u1', 'u2', 'u3']);
    // 98 entraram: 98 = 32 voltas completas e mais dois, então a vez é do terceiro.
    first.flush([
      ...Array(97).fill({ outcome: 'created', message: null }),
      { outcome: 'linked', message: null },
      { outcome: 'skipped', message: null },
      { outcome: 'error', message: 'x' },
    ]);
    await render();
    const second = http.expectOne(IMPORTS);
    expect(second.request.body.owner_ids).toEqual(['u3', 'u1', 'u2']);
    second.flush(Array(50).fill({ outcome: 'created', message: null }));
    await render();
  });

  it('muda entre quem uma integração divide os leads', async () => {
    await start([SOURCE]);
    expect(page.querySelector('.row')!.textContent).toContain('Bruno');
    await click('Site');
    expect(page.querySelector('aside')!.textContent).not.toContain('Salvar divisão');
    await mark('aside', 'Bruno', 'Davi');
    await click('Salvar divisão');
    const request = http.expectOne('/api/organizations/a/lead-sources/s1/owners');
    expect(request.request.body).toEqual({ owner_ids: ['u3'] });
    const saved = { ...SOURCE, owner_ids: ['u3'] };
    request.flush(saved);
    await serveSources([saved]);
    expect(page.querySelector('.row')!.textContent).toContain('Davi');
    expect(page.querySelector('aside')!.textContent).not.toContain('Salvar divisão');
  });

  it.each([
    ['PK\u0003\u0004', 'não é CSV'],
    ['nome;telefone', 'pelo menos um contato'],
  ])('recusa %j', async (content, message) => {
    await start();
    await choose(content);
    expect(alert()).toContain(message);
  });

  it('exige as colunas de nome e de contato', async () => {
    await start();
    await choose('a;b\n1;2');
    await click('Importar');
    expect(alert()).toContain('nome');
  });

  it('cria uma integração e mostra o código uma vez', async () => {
    await start();
    await click('Nova integração');
    await click('Criar e gerar');
    expect(alert()).toContain('nome');
    page.querySelector<HTMLInputElement>('aside input')!.value = 'Site';
    await mark('aside', 'Carla');
    await click('Criar e gerar');
    const request = http.expectOne('/api/organizations/a/lead-sources');
    expect(request.request.body).toEqual({ name: 'Site', pipeline_id: 'p1', owner_ids: ['u2'] });
    request.flush({ source: SOURCE, token: 'segredo' });
    await serveSources([SOURCE]);
    const code = () => page.querySelector<HTMLInputElement>('aside [readonly]');
    expect(code()!.value).toBe('segredo');
    await click('Fechar');
    await click('Site');
    expect(code()).toBeNull();
  });

  it('só troca o código depois de confirmar', async () => {
    await start([SOURCE]);
    await click('Site');
    await click('Trocar código');
    await click('Confirmar troca');
    http
      .expectOne('/api/organizations/a/lead-sources/s1/token')
      .flush(failure('Tente de novo'), { status: 500, statusText: 'Erro' });
    await serveSources([SOURCE]);
    expect(alert()).toBe('Tente de novo');
  });

  it('clínica desativada não importa', async () => {
    await start();
    const select = page.querySelector<HTMLSelectElement>('nav select')!;
    select.value = 'b';
    select.dispatchEvent(new Event('change'));
    http.expectOne('/api/organizations/b/pipelines').flush([]);
    http.expectOne('/api/organizations/b/operators').flush([]);
    await serveSources([], 'b');
    expect(page.querySelector('app-import-sheet')).toBeNull();
    expect(page.textContent).toContain('desativada e não recebe leads');
  });
});
