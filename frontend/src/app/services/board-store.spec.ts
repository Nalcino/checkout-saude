import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Role } from '../models/crm.model';
import { board, card, failure, pending, serveBoard, serveRefresh, settle, setUp } from '../testing';
import { BoardStore, canChange } from './board-store';

const CONFLICT = { status: 409, statusText: 'Conflict' };

describe('BoardStore', () => {
  let http: HttpTestingController;
  let store: BoardStore;

  async function start(cards = [card()], role: Role = 'operator', active = true) {
    http = setUp(role, [BoardStore]);
    store = TestBed.inject(BoardStore);
    const loading = store.start('a');
    await serveBoard(http, cards, active);
    await loading;
  }

  afterEach(() => {
    vi.useRealTimers();
    http.verify();
  });

  const useClock = () => vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
  const detail = (changes = {}) => ({
    opportunity: card(),
    history: [],
    tasks: [],
    has_messages: false,
    ...changes,
  });

  async function openCard() {
    const opening = store.open(card());
    http.expectOne('/api/organizations/a/opportunities/o1').flush(detail());
    http.expectOne('/api/organizations/a/contacts/c1').flush({ id: 'c1' });
    await opening;
  }

  it.each([
    ['operator', 'me', true],
    ['operator', null, true],
    ['operator', 'outro', false],
    ['manager', 'outro', true],
    ['superadmin', 'outro', true],
    ['client', null, false],
  ] as const)('%s com card de %s pode alterar: %s', (role, owner_id, allowed) => {
    http = setUp(null);
    const clinic = { id: 'a', name: 'Sorriso', active: true };
    const person = { id: 'me', name: '', email: '', role };
    expect(canChange(person, clinic, card({ owner_id }))).toBe(allowed);
    expect(canChange(person, { ...clinic, active: false }, card({ owner_id }))).toBe(false);
  });

  it('filtra por responsável, nome sem acento e perdidas', async () => {
    await start([
      card(),
      card({ id: 'o2', contact_name: 'Ana', owner_id: null }),
      card({ id: 'o3', contact_name: 'Caio', status: 'lost' }),
    ]);
    const ids = () => store.view().flatMap((c) => c.cards.map((x) => x.id));
    expect(ids()).toEqual(['o1', 'o2']);
    store.filter.set('Meus');
    expect(ids()).toEqual(['o1']);
    expect(store.view()[0].value_cents).toBe(480000);
    store.filter.set('Sem responsável');
    expect(ids()).toEqual(['o2']);
    store.filter.set('Perdidas');
    expect(ids()).toEqual(['o3']);
    store.filter.set('Todos');
    store.query.set('jose');
    expect(ids()).toEqual(['o1']);
  });

  it('move informando a etapa de origem e recarrega', async () => {
    await start();
    const moving = store.move(card(), 's2');
    const request = http.expectOne('/api/organizations/a/opportunities/o1/move');
    expect(request.request.body).toEqual({ from_stage_id: 's1', to_stage_id: 's2' });
    request.flush(card({ stage_id: 's2' }));
    await serveRefresh(http, [card({ stage_id: 's2' })]);
    expect(await moving).toBe(true);
    expect(store.view()[1].count).toBe(1);
    expect(store.status()).toBe('José Lima foi para Em atendimento.');
  });

  it('mostra o aviso e a posição real quando outra pessoa moveu antes', async () => {
    await start();
    const moving = store.move(card(), 's2');
    http
      .expectOne('/api/organizations/a/opportunities/o1/move')
      .flush(failure('Outra pessoa já moveu'), CONFLICT);
    await serveRefresh(http, [card({ stage_id: 's3', status: 'won' })]);
    expect(await moving).toBe(false);
    expect(store.error()).toBe('Outra pessoa já moveu');
    expect(store.view()[2].count).toBe(1);
  });

  it('não envia movimentos que a API recusaria', async () => {
    await start();
    expect(await store.move(card({ owner_id: 'outro' }), 's2')).toBe(false);
    expect(await store.move(card({ status: 'lost' }), 's2')).toBe(false);
    expect(await store.move(card(), 's1')).toBe(false);
  });

  it('descarta a resposta atrasada da clínica anterior', async () => {
    await start();
    const late = store.refresh();
    const old = http.match((r) => r.url.startsWith('/api/organizations/a/'));
    const opening = store.openOrganization('b');
    expect(store.view()).toEqual([]);
    old[0].flush(board(card()));
    old[1].flush([]);
    old[2].flush([]);
    await late;
    expect(store.view()).toEqual([]);
    http.expectOne('/api/organizations/b/pipelines').flush([]);
    http.expectOne('/api/organizations/b/loss-reasons').flush([]);
    await opening;
    expect(store.view()).toEqual([]);
    expect(store.loading()).toBe(false);
  });

  it('não abre um card depois de trocar de clínica', async () => {
    await start();
    const opening = store.open(card());
    const requests = http.match((r) => /o1$|c1$/.test(r.url));
    store.openOrganization('b');
    requests[0].flush({ opportunity: card(), history: [], tasks: [] });
    requests[1].flush({ id: 'c1', name: 'José Lima', phone: null, email: null });
    await opening;
    expect(store.selected()).toBeNull();
    http.match(() => true);
    await settle();
  });

  it('agrupa as tarefas e conta as de hoje e as atrasadas', async () => {
    await start();
    const at = (minutes: number) => new Date(noon + minutes * 60_000).toISOString();
    const noon = new Date(2027, 0, 4, 12).getTime();
    store.now.set(noon);
    store.tasks.set([
      pending({ id: 't1', due_at: at(-24 * 60) }),
      pending({ id: 't2', due_at: at(-1) }),
      pending({ id: 't3', due_at: at(60) }),
      pending({ id: 't4', due_at: at(24 * 60) }),
    ]);
    const groups = store.taskGroups().map((g) => [g.name, g.tasks.map((t) => t.id)]);
    expect(groups).toEqual([
      ['Atrasadas', ['t1', 't2']],
      ['Hoje', ['t3']],
      ['Próximas', ['t4']],
    ]);
    expect(store.dueCount()).toBe(3);
  });

  it('abre a tarefa de outro funil com as etapas dele', async () => {
    await start();
    const opening = store.openTask(pending({ pipeline_id: 'p2' }));
    http.expectOne('/api/organizations/a/pipelines/p2/board').flush(board(card()));
    http.expectOne((r) => r.url.includes('status=lost')).flush([]);
    http.expectOne((r) => r.url.includes('/tasks')).flush([]);
    await settle();
    http
      .expectOne('/api/organizations/a/opportunities/o1')
      .flush({ opportunity: card({ pipeline_id: 'p2' }), history: [], tasks: [] });
    http.expectOne('/api/organizations/a/contacts/c1').flush({ id: 'c1' });
    await opening;
    expect(store.pipelineId()).toBe('p2');
    expect(store.selected()?.opportunity.id).toBe('o1');
  });

  it.each([
    ['operator', '/api/organizations/a/tasks?owner_id=me'],
    ['manager', '/api/organizations/a/tasks'],
  ] as const)('%s pede as tarefas em %s', async (role, url) => {
    await start([], role);
    store.refresh();
    const urls = http.match(() => true).map((r) => r.request.url);
    expect(urls).toContain(url);
  });

  it('não cria em clínica desativada', async () => {
    await start([], 'manager', false);
    expect(store.canCreate()).toBe(false);
  });

  it('traz sozinho o card novo e atualiza o que está aberto, sem consultar o contato', async () => {
    useClock();
    await start();
    await openCard();
    store.status.set('Tarefa criada.');
    vi.advanceTimersByTime(15_000);
    http
      .expectOne('/api/organizations/a/opportunities/o1')
      .flush(detail({ tasks: [pending()], has_messages: true }));
    await serveRefresh(http, [card(), card({ id: 'o2', contact_name: 'Renata' })], [pending()]);
    expect(store.view()[0].cards.map((c) => c.id)).toEqual(['o1', 'o2']);
    expect(store.dueCount()).toBe(1);
    expect(store.selected()?.has_messages).toBe(true);
    expect(store.status()).toBe('Tarefa criada.');
    expect(store.loading()).toBe(false);
  });

  it('não reabre o card fechado enquanto a atualização chegava', async () => {
    useClock();
    await start();
    await openCard();
    vi.advanceTimersByTime(15_000);
    store.close();
    http.expectOne('/api/organizations/a/opportunities/o1').flush(detail());
    await serveRefresh(http, [card()]);
    expect(store.selected()).toBeNull();
  });

  it('não desfaz na tela uma ação feita durante a atualização', async () => {
    useClock();
    await start();
    vi.advanceTimersByTime(15_000);
    const old = http.match(() => true);
    expect(old.length).toBe(3);
    const moving = store.move(card(), 's2');
    vi.advanceTimersByTime(15_000); // durante uma ação, não consulta
    http.expectOne('/api/organizations/a/opportunities/o1/move').flush(card({ stage_id: 's2' }));
    await serveRefresh(http, [card({ stage_id: 's2' })]);
    await moving;
    old[0].flush(board(card()));
    old[1].flush([]);
    old[2].flush([]);
    await settle();
    expect(store.view()[1].count).toBe(1);
  });

  it('avisa quando não consegue atualizar e retira o aviso ao conseguir', async () => {
    useClock();
    await start();
    vi.advanceTimersByTime(15_000);
    http.match(() => true).forEach((r) => r.error(new ProgressEvent('error')));
    await settle();
    expect(store.error()).toContain('pode estar desatualizado');
    expect(store.view()[0].count).toBe(1);
    vi.advanceTimersByTime(15_000);
    await serveRefresh(http, [card()]);
    expect(store.error()).toBe('');
  });

  it('preserva o erro de uma ação ao atualizar', async () => {
    useClock();
    await start();
    store.error.set('Outra pessoa já moveu');
    vi.advanceTimersByTime(15_000);
    await serveRefresh(http, [card()]);
    expect(store.error()).toBe('Outra pessoa já moveu');
  });

  it('para sem uso e volta no primeiro toque ou ao voltar para a aba', async () => {
    useClock();
    await start();
    vi.setSystemTime(Date.now() + 11 * 60_000);
    vi.advanceTimersByTime(15_000);
    http.expectNone(() => true);
    document.dispatchEvent(new Event('pointerdown'));
    await serveRefresh(http, [card()]);
    document.dispatchEvent(new Event('visibilitychange'));
    await serveRefresh(http, [card()]);
  });
});
