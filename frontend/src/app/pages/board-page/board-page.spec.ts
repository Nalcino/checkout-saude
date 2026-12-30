import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Opportunity, PendingTask, Role, Task } from '../../models/crm.model';
import { card, failure, pending, serveBoard, serveRefresh, settle, setUp } from '../../testing';
import { BoardPage } from './board-page';

const OPPORTUNITIES = '/api/organizations/a/opportunities';
const CONTACTS = '/api/organizations/a/contacts';

describe('BoardPage', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<BoardPage>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function start(cards = [card()], role: Role = 'operator', tasks = [] as PendingTask[]) {
    http = setUp(role);
    fixture = TestBed.createComponent(BoardPage);
    fixture.componentRef.setInput('clinica', 'a');
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await serveBoard(http, cards, true, tasks);
    await render();
  }

  const button = (text: string) =>
    [...page.querySelectorAll('button')].find((b) => b.textContent!.trim().startsWith(text));

  async function click(text: string) {
    button(text)!.click();
    await render();
  }

  async function serveDetail(opportunity: Opportunity = card(), tasks: Task[] = []) {
    http.expectOne(`${OPPORTUNITIES}/o1`).flush({
      opportunity,
      tasks,
      has_messages: false,
      history: [
        {
          at: '2026-12-27T12:00:00Z',
          kind: 'created',
          actor_name: 'Bruna',
          from_stage: null,
          to_stage: 'Novo lead',
          note: null,
        },
      ],
    });
    http.expectOne(`${CONTACTS}/c1`).flush({
      id: 'c1',
      name: 'José Lima',
      phone: '11955550142',
      email: null,
      consent: 'unknown',
    });
    await render();
  }

  async function fill(values: Record<string, string>) {
    for (const [name, value] of Object.entries(values)) {
      const input = page.querySelector<HTMLInputElement>(`[formControlName=${name}]`)!;
      input.value = value;
      input.dispatchEvent(new Event('input'));
    }
    await click('Criar');
  }

  afterEach(() => http.verify());

  it('abre o card com contato e histórico', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    const panel = page.querySelector('aside')!.textContent!;
    expect(panel).toContain('(11) 95555-0142');
    expect(panel).toContain('Oportunidade criada');
    expect(button('Mover para Em atendimento')).toBeTruthy();
  });

  it('solta o card em outra etapa', async () => {
    await start();
    page.querySelector('article')!.dispatchEvent(new Event('dragstart'));
    page.querySelectorAll('section')[1].dispatchEvent(new Event('drop', { cancelable: true }));
    const request = http.expectOne(`${OPPORTUNITIES}/o1/move`);
    expect(request.request.body).toEqual({ from_stage_id: 's1', to_stage_id: 's2' });
    const moved = card({ stage_id: 's2' });
    request.flush(moved);
    await serveRefresh(http, [moved]);
    await render();
    expect(page.querySelectorAll('section')[1].querySelectorAll('article').length).toBe(1);
  });

  it('só confirma a perda com um motivo', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    await click('Marcar como perdida');
    expect(button('Confirmar perda')!.disabled).toBe(true);
    const reason = page.querySelector<HTMLSelectElement>('.loss select')!;
    reason.value = 'r1';
    reason.dispatchEvent(new Event('change'));
    await render();
    await click('Confirmar perda');
    http.expectOne(`${OPPORTUNITIES}/o1/lose`).error(new ProgressEvent('error'));
    await serveRefresh(http, [card()]);
    await serveDetail();
    // Depois de uma falha, o motivo escolhido continua lá.
    await click('Confirmar perda');
    const request = http.expectOne(`${OPPORTUNITIES}/o1/lose`);
    expect(request.request.body).toEqual({ loss_reason_id: 'r1' });
    const lost = card({ status: 'lost', loss_reason_id: 'r1' });
    request.flush(lost);
    await serveRefresh(http, [lost]);
    await serveDetail(lost);
    expect(page.querySelectorAll('article').length).toBe(0);
    expect(button('Reabrir oportunidade')).toBeTruthy();
  });

  it('mostra o card do colega sem permitir alterar', async () => {
    const other = card({ owner_id: 'outro', owner_name: 'Diego' });
    await start([other]);
    expect(page.querySelector('article')!.getAttribute('draggable')).toBe('false');
    await click('José Lima');
    await serveDetail(other);
    expect(button('Mover para')).toBeUndefined();
    expect(button('Marcar como perdida')).toBeUndefined();
  });

  it('edita interesse e valor sem perder o texto numa falha', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    await click('Editar interesse e valor');
    const [title, value] = page.querySelectorAll<HTMLInputElement>('aside form.loss input');
    expect([title.value, value.value]).toEqual(['Implante', '4.800,00']);
    value.value = '5200.50';
    await click('Salvar');
    expect(page.querySelector('aside [role=alert]')!.textContent).toContain('1.500,00');
    value.value = '5.200,50';
    await click('Salvar');
    http.expectOne(`${OPPORTUNITIES}/o1`).error(new ProgressEvent('error'));
    await serveRefresh(http, [card()]);
    await serveDetail(card({ value_cents: 1 }));
    expect(value.value).toBe('5.200,50');
    await click('Salvar');
    const request = http.expectOne(`${OPPORTUNITIES}/o1`);
    expect(request.request.method).toBe('PUT');
    expect(request.request.body).toEqual({ title: 'Implante', value_cents: 520050 });
    const edited = card({ value_cents: 520050 });
    request.flush(edited);
    await serveRefresh(http, [edited]);
    await serveDetail(edited);
    expect(page.querySelector('aside form.loss')).toBeNull();
  });

  it('a gestão atribui, e uma recusa volta ao responsável real', async () => {
    // Bruna já não está entre os operadores da clínica, mas ainda responde pelo card.
    await start([card()], 'manager');
    await click('José Lima');
    await serveDetail();
    const owner = [...page.querySelectorAll('aside label')]
      .find((l) => l.textContent!.includes('Responsável'))!
      .querySelector('select')!;
    expect([...owner.options].map((o) => o.text.trim())).toEqual([
      'Sem responsável',
      'Bruna',
      'Diego',
    ]);
    const choose = async (id: string) => {
      owner.value = id;
      owner.dispatchEvent(new Event('change'));
      await render();
      return http.expectOne(`${OPPORTUNITIES}/o1/owner`);
    };
    const refused = await choose('op2');
    expect(refused.request.body).toEqual({ owner_id: 'op2' });
    refused.flush(failure('Escolha um operador ativo'), { status: 400, statusText: 'Erro' });
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(owner.value).toBe('me');
    const released = await choose('');
    expect(released.request.body).toEqual({ owner_id: null });
    const free = card({ owner_id: null, owner_name: null });
    released.flush(free);
    await serveRefresh(http, [free]);
    await serveDetail(free);
    expect(owner.value).toBe('');
  });

  it('o operador assume uma sem responsável, sem escolher colegas', async () => {
    const free = card({ owner_id: null, owner_name: null });
    await start([free]);
    await click('José Lima');
    await serveDetail(free);
    expect(page.querySelector('aside')!.textContent).not.toContain('Diego');
    await click('Assumir');
    const request = http.expectOne(`${OPPORTUNITIES}/o1/owner`);
    expect(request.request.body).toEqual({ owner_id: 'me' });
    request.flush(card());
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(button('Deixar sem responsável')).toBeTruthy();
  });

  it('o cliente da clínica só consulta', async () => {
    await start([card()], 'client');
    expect(button('Nova oportunidade')).toBeUndefined();
    expect(page.querySelector('article')!.getAttribute('draggable')).toBe('false');
  });

  it('trata o nome digitado por alguém como texto', async () => {
    await start([card({ contact_name: '<img src=x onerror=alert(1)>' })]);
    expect(page.querySelector('article img')).toBeNull();
    expect(page.querySelector('article')!.textContent).toContain('<img');
  });

  it('mostra no card a próxima ação, atrasada ou ausente', async () => {
    await start([card({ next_task: pending() }), card({ id: 'o2', contact_name: 'Ana' })]);
    const [late, none] = page.querySelectorAll('article');
    expect(late.querySelector('.late')!.textContent).toContain('Ligar');
    expect(late.textContent).toContain('Atrasada');
    expect(none.textContent).toContain('Sem próxima ação');
  });

  it('cria uma tarefa, e reenviar depois de uma falha não duplica', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    await click('Nova tarefa');
    const [title, when] = page.querySelectorAll<HTMLInputElement>('app-card-tasks input');
    await click('Salvar tarefa');
    expect(page.querySelector('app-card-tasks [role=alert]')!.textContent).toContain('Escreva');
    title.value = 'Enviar proposta';
    when.value = '2027-01-04T15:30';
    await click('Salvar tarefa');
    const first = http.expectOne(`${OPPORTUNITIES}/o1/tasks`);
    expect(first.request.body.due_at).toBe(new Date(2027, 0, 4, 15, 30).toISOString());
    first.error(new ProgressEvent('error'));
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(title.value).toBe('Enviar proposta');
    await click('Salvar tarefa');
    const second = http.expectOne(`${OPPORTUNITIES}/o1/tasks`);
    expect(second.request.body.request_id).toBe(first.request.body.request_id);
    second.flush(pending());
    await serveRefresh(http, [card()], [pending()]);
    await serveDetail(card(), [pending()]);
    expect(page.querySelector('app-card-tasks form')).toBeNull();
    expect(page.querySelector('app-card-tasks')!.textContent).toContain('Ligar');
  });

  it('uma falha ao salvar a anotação não apaga o texto', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    const note = page.querySelector('textarea')!;
    note.value = 'Pediu retorno';
    await click('Salvar anotação');
    http.expectOne(`${OPPORTUNITIES}/o1/notes`).error(new ProgressEvent('error'));
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(note.value).toBe('Pediu retorno');
    await click('Salvar anotação');
    http.expectOne(`${OPPORTUNITIES}/o1/notes`).flush(card());
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(note.value).toBe('');
  });

  it('conclui pela lista de tarefas', async () => {
    await start([card()], 'operator', [pending()]);
    const link = [...page.querySelectorAll('nav a')].find((a) =>
      a.textContent!.includes('tarefas'),
    );
    expect(link!.querySelector('b')!.textContent).toBe('1');
    expect(link!.getAttribute('href')).toContain('ver=tarefas');
    fixture.componentRef.setInput('ver', 'tarefas');
    await render();
    expect(page.querySelector('app-task-list')!.textContent).toContain('Atrasadas');
    await click('Concluir');
    const request = http.expectOne('/api/organizations/a/tasks/t1/done');
    expect(request.request.body).toEqual({ done: true });
    request.flush(pending());
    await serveRefresh(http, [card()]);
    await render();
    expect(page.querySelector('app-task-list')!.textContent).toContain('Nenhuma tarefa');
  });

  it('o cliente vê as tarefas, mas não as conclui', async () => {
    await start([card()], 'client', [pending()]);
    await click('José Lima');
    await serveDetail(card(), [pending()]);
    expect(page.querySelector('app-card-tasks')!.textContent).toContain('Ligar');
    for (const text of ['Concluir', 'Nova tarefa', 'Salvar anotação']) {
      expect(button(text)).toBeUndefined();
    }
  });

  it('registra a recusa de contato e volta atrás se a API não aceitar', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    const select = [...page.querySelectorAll<HTMLSelectElement>('aside select')].find(
      (s) => s.options[2]?.value === 'refused',
    )!;
    select.value = 'refused';
    select.dispatchEvent(new Event('change'));
    const request = http.expectOne(`${CONTACTS}/c1/consent`);
    expect(request.request.body).toEqual({ consent: 'refused' });
    request.flush(failure('Não'), { status: 403, statusText: 'Forbidden' });
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(select.value).toBe('unknown');
  });

  it('confere o formulário antes de enviar', async () => {
    await start([]);
    await click('Nova oportunidade');
    const alert = () => page.querySelector('aside [role=alert]')!.textContent;
    await fill({ name: '' });
    expect(alert()).toContain('nome');
    await fill({ name: 'Ana', phone: '123' });
    expect(alert()).toContain('DDD');
    await fill({ phone: '11 95555-0142', title: 'Implante', value: '1500.50' });
    expect(alert()).toContain('1.500,00');
  });

  it('pede confirmação quando o telefone já é de outra pessoa', async () => {
    await start([]);
    await click('Nova oportunidade');
    await fill({ name: 'Ana', phone: '11 95555-0142', title: 'Implante' });
    http
      .expectOne(`${CONTACTS}/search`)
      .flush([{ id: 'c1', name: 'José Lima', phone: '11955550142', email: null }]);
    await render();
    http.expectNone(OPPORTUNITIES);
    await click('Criar para José Lima');
    const request = http.expectOne(OPPORTUNITIES);
    expect(request.request.body.contact_id).toBe('c1');
    request.flush(card());
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(page.querySelectorAll('article').length).toBe(1);
  });

  it('reenviar depois de uma falha não duplica', async () => {
    await start([]);
    await click('Nova oportunidade');
    await fill({ name: 'José Lima', phone: '11 95555-0142', title: 'Implante' });
    http.expectOne(`${CONTACTS}/search`).flush([]);
    await render();
    const person = { id: 'c1', name: 'José Lima', phone: '11955550142', email: null };
    http.expectOne(CONTACTS).flush(person);
    await render();
    const first = http.expectOne(OPPORTUNITIES);
    first.error(new ProgressEvent('error'));
    await render();
    await click('Criar');
    http.expectOne(`${CONTACTS}/search`).flush([person]);
    await render();
    const second = http.expectOne(OPPORTUNITIES);
    expect(second.request.body.request_id).toBe(first.request.body.request_id);
    second.flush(failure('já foi enviada', 'request_id'), { status: 409, statusText: 'Conflict' });
    await serveRefresh(http, [card()]);
    await render();
    expect(page.querySelector('aside')).toBeNull();
    expect(page.querySelectorAll('article').length).toBe(1);
  });

  it('abre o card em uma janela e mostra nela os avisos', async () => {
    await start();
    await click('José Lima');
    await serveDetail();
    const box = page.querySelector('dialog')!;
    expect(box.open).toBe(true);
    expect(box.querySelector('app-opportunity-panel')).toBeTruthy();
    expect(page.querySelector('footer')).toBeNull();
    await click('Mover para Em atendimento');
    http.expectOne(`${OPPORTUNITIES}/o1/move`).flush(failure('Outra pessoa já moveu'), {
      status: 409,
      statusText: 'Conflict',
    });
    await serveRefresh(http, [card()]);
    await serveDetail();
    expect(box.querySelector('.messages [role=alert]')!.textContent).toBe('Outra pessoa já moveu');
    await click('Fechar');
    expect(page.querySelector('dialog')).toBeNull();
    expect(page.querySelector('footer')).toBeTruthy();
  });

  it('Esc ou clique fora fecham, mas perguntam antes de descartar um texto', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValue(false);
    await start();
    const escape = async () => {
      const event = new Event('cancel', { cancelable: true });
      page.querySelector('dialog')!.dispatchEvent(event);
      expect(event.defaultPrevented).toBe(true);
      await render();
    };
    await click('José Lima');
    await serveDetail();
    const note = page.querySelector('textarea')!;
    note.value = 'Pediu retorno';
    note.dispatchEvent(new Event('input', { bubbles: true }));
    await escape();
    expect(ask).toHaveBeenCalledOnce();
    expect(note.isConnected).toBe(true);
    ask.mockReturnValue(true);
    await escape();
    expect(page.querySelector('dialog')).toBeNull();

    await click('José Lima');
    await serveDetail();
    const box = page.querySelector('dialog')!;
    // Selecionar um texto e soltar o mouse lá fora não fecha.
    box.querySelector('h2')!.dispatchEvent(new Event('mousedown', { bubbles: true }));
    box.click();
    await render();
    expect(box.isConnected).toBe(true);
    box.dispatchEvent(new Event('mousedown'));
    box.click();
    await render();
    expect(box.isConnected).toBe(false);
    expect(ask).toHaveBeenCalledTimes(2);
    ask.mockRestore();
  });
});
