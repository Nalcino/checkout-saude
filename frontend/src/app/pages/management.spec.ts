import { Type } from '@angular/core';
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Account, Role } from '../models/crm.model';
import { staffOnly } from '../services/session';
import { failure, settle, setUp } from '../testing';
import { AccountsPage } from './accounts-page/accounts-page';
import { OrganizationsPage } from './organizations-page/organizations-page';

const CLINICS = [
  { id: 'a', name: 'Sorriso', active: true },
  { id: 'b', name: 'Pele', active: false },
];

const account = (changes: Partial<Account> = {}): Account => ({
  id: 'u1',
  name: 'Caio',
  email: 'caio@exemplo.com',
  role: 'operator',
  active: true,
  pending: true,
  organizations: [{ id: 'a', name: 'Sorriso' }],
  ...changes,
});

describe('gestão', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<unknown>;
  let page: HTMLElement;

  async function render() {
    await settle();
    await fixture.whenStable();
  }

  async function open(component: Type<unknown>, role: Role = 'manager') {
    http = setUp(role);
    fixture = TestBed.createComponent(component);
    fixture.autoDetectChanges();
    page = fixture.nativeElement;
    await render();
  }

  async function serve(accounts: Account[] | null) {
    await settle();
    if (accounts) http.expectOne('/api/users').flush(accounts);
    http.expectOne('/api/organizations').flush(CLINICS);
    await render();
  }

  const button = (text: string) =>
    [...page.querySelectorAll('button')].find((b) => b.textContent!.trim().startsWith(text));

  async function click(text: string) {
    button(text)!.click();
    await render();
  }

  async function choose(select: HTMLSelectElement, value: string) {
    select.value = value;
    select.dispatchEvent(new Event('change'));
    await render();
  }

  const alert = () => page.querySelector('[role=alert]')?.textContent;
  const panel = () => page.querySelector('aside')!;

  afterEach(() => http.verify());

  it.each([
    ['superadmin', 'true'],
    ['manager', 'true'],
    ['operator', '/'],
    ['client', '/'],
  ] as const)('a página da gestão para %s: %s', async (role, expected) => {
    http = setUp(role);
    const result = TestBed.runInInjectionContext(() => staffOnly({} as never, {} as never));
    expect(String(await result)).toBe(expected);
  });

  it('cria uma clínica', async () => {
    await open(OrganizationsPage);
    await serve(null);
    expect(page.querySelector('.list')!.textContent).toContain('Desativada');
    await click('Nova clínica');
    await click('Criar clínica');
    expect(alert()).toContain('nome');
    panel().querySelector('input')!.value = ' Visão ';
    await click('Criar clínica');
    const request = http.expectOne('/api/organizations');
    expect(request.request.body).toEqual({ name: 'Visão' });
    request.flush({ id: 'c', name: 'Visão', active: true });
    await serve(null);
    expect(page.querySelector('[role=status]')!.textContent).toContain('Visão criada');
  });

  it('nome repetido mostra a recusa e mantém o que foi digitado', async () => {
    await open(OrganizationsPage);
    await serve(null);
    await click('Nova clínica');
    panel().querySelector('input')!.value = 'Sorriso';
    await click('Criar clínica');
    http
      .expectOne('/api/organizations')
      .flush(failure('Já existe'), { status: 409, statusText: 'Conflict' });
    await serve(null);
    expect(alert()).toBe('Já existe');
    expect(panel().querySelector('input')!.value).toBe('Sorriso');
  });

  it('só desativa a clínica depois de confirmar', async () => {
    await open(OrganizationsPage);
    await serve(null);
    await click('Sorriso');
    await click('Desativar clínica');
    http.expectNone('/api/organizations/a/active');
    await click('Confirmar desativação');
    const request = http.expectOne('/api/organizations/a/active');
    expect(request.request.body).toEqual({ active: false });
    request.flush({});
    await serve(null);
  });

  it('cria um operador e mostra o convite uma vez', async () => {
    await open(AccountsPage);
    await serve([]);
    await click('Novo usuário');
    const [name, email] = panel().querySelectorAll<HTMLInputElement>('input');
    name.value = 'Caio';
    email.value = 'caio';
    await click('Criar e gerar');
    expect(alert()).toContain('e-mail');
    email.value = 'caio@exemplo.com';
    panel().querySelector<HTMLInputElement>('[type=checkbox]')!.click();
    await render();
    await click('Criar e gerar');
    const request = http.expectOne('/api/users');
    expect(request.request.body).toEqual({
      name: 'Caio',
      email: 'caio@exemplo.com',
      role: 'operator',
      organization_ids: ['a'],
    });
    request.flush({ user: account(), invite_token: 'segredo', valid_hours: 72 });
    await serve([account()]);
    const link = () => panel().querySelector<HTMLInputElement>('[readonly]');
    expect(link()!.value).toBe(`${location.origin}/convite#segredo`);
    expect(panel().textContent).toContain('72 horas');
    await click('Fechar');
    await click('Caio');
    expect(link()).toBeNull();
  });

  it('o cliente precisa de uma clínica', async () => {
    await open(AccountsPage);
    await serve([]);
    await click('Novo usuário');
    const [name, email] = panel().querySelectorAll<HTMLInputElement>('input');
    name.value = 'Dra. Lia';
    email.value = 'lia@exemplo.com';
    await choose(panel().querySelector('select')!, 'client');
    expect(name.value).toBe('Dra. Lia');
    await click('Criar e gerar');
    expect(alert()).toBe('Escolha a clínica.');
    await choose(panel().querySelectorAll('select')[1], 'b');
    await click('Criar e gerar');
    const request = http.expectOne('/api/users');
    expect(request.request.body.organization_ids).toEqual(['b']);
    request.flush(failure('Já existe', 'email'), { status: 409, statusText: 'Conflict' });
    await serve([]);
    expect(email.value).toBe('lia@exemplo.com');
  });

  it.each([
    ['manager', 2],
    ['superadmin', 4],
  ] as const)('%s escolhe entre %i perfis', async (role, count) => {
    await open(AccountsPage, role);
    await serve([]);
    await click('Novo usuário');
    expect(panel().querySelectorAll('option').length).toBe(count);
  });

  it('muda as clínicas do operador', async () => {
    await open(AccountsPage);
    await serve([account()]);
    await click('Caio');
    const boxes = panel().querySelectorAll<HTMLInputElement>('[type=checkbox]');
    expect([...boxes].map((b) => b.checked)).toEqual([true, false]);
    boxes[0].click();
    boxes[1].click();
    await click('Salvar clínicas');
    const request = http.expectOne('/api/users/u1/organizations');
    expect(request.request.body).toEqual({ organization_ids: ['b'] });
    request.flush({});
    await serve([account({ organizations: [{ id: 'b', name: 'Pele' }] })]);
    expect(page.querySelector('.where')!.textContent).toContain('Pele');
  });

  it('ninguém desativa a própria conta', async () => {
    await open(AccountsPage, 'superadmin');
    await serve([account({ id: 'me', role: 'superadmin', organizations: [] }), account()]);
    page.querySelectorAll<HTMLElement>('.row')[0].click();
    await render();
    expect(button('Desativar conta')).toBeUndefined();
    page.querySelectorAll<HTMLElement>('.row')[1].click();
    await render();
    expect(button('Desativar conta')).toBeDefined();
  });
});
