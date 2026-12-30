import {
  HttpErrorResponse,
  HttpInterceptorFn,
  HttpResponse,
  provideHttpClient,
  withInterceptors,
} from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';
import { AgendaItem, Busy, Column, Opportunity, PendingTask, Role, User } from './models/crm.model';
import { Session, apiInterceptor } from './services/session';

/** Dados fictícios e uma API falsa para os testes. */
export const STAGES = [
  { id: 's1', name: 'Novo lead', won: false, appointment: null },
  { id: 's2', name: 'Em atendimento', won: false, appointment: null },
  { id: 's3', name: 'Consulta paga', won: true, appointment: null },
];

export const user = (role: Role = 'operator'): User => ({
  id: 'me',
  name: 'Bruna',
  email: 'bruna@exemplo.com',
  role,
});

export const card = (changes: Partial<Opportunity> = {}): Opportunity => ({
  id: 'o1',
  title: 'Implante',
  value_cents: 480000,
  status: 'open',
  contact_id: 'c1',
  contact_name: 'José Lima',
  owner_id: 'me',
  owner_name: 'Bruna',
  pipeline_id: 'p1',
  stage_id: 's1',
  loss_reason_id: null,
  source: null,
  next_task: null,
  appointment_at: null,
  ...changes,
});

export const pending = (changes: Partial<PendingTask> = {}): PendingTask => ({
  id: 't1',
  opportunity_id: 'o1',
  title: 'Ligar',
  due_at: new Date(Date.now() - 60_000).toISOString(),
  done_at: null,
  sla_minutes: null,
  contact_id: 'c1',
  contact_name: 'José Lima',
  owner_name: 'Bruna',
  pipeline_id: 'p1',
  ...changes,
});

export const visit = (changes: Partial<AgendaItem> = {}): AgendaItem => ({
  id: 'v1',
  opportunity_id: 'o1',
  professional_id: 'd1',
  professional_name: 'Dra. Helena',
  starts_at: new Date(Date.now() + 86_400_000).toISOString(),
  minutes: 30,
  status: 'scheduled',
  contact_name: 'José Lima',
  title: 'Implante',
  pipeline_id: 'p1',
  owner_id: 'me',
  owner_name: 'Bruna',
  ...changes,
});

export const board = (...cards: Opportunity[]): Column[] =>
  STAGES.map((stage) => {
    const own = cards.filter((c) => c.stage_id === stage.id && c.status !== 'lost');
    const value_cents = own.reduce((total, c) => total + (c.value_cents ?? 0), 0);
    return { stage, cards: own, count: own.length, value_cents };
  });

export const failure = (message: string, field: string | null = null) => ({
  errors: [{ field, message }],
});

/** Espera as promessas encadeadas entre uma resposta e a próxima requisição. */
export const settle = () => new Promise((done) => setTimeout(done));

/** O sinal do WhatsApp aparece em várias páginas: responde sozinho, sem entrar em cada teste. */
export const whatsapp = { up: true as boolean | null, fails: false, asked: [] as string[] };
const answerWhatsApp: HttpInterceptorFn = (request, next) => {
  if (!request.url.endsWith('/whatsapp/state')) return next(request);
  whatsapp.asked.push(request.url);
  return whatsapp.fails
    ? throwError(() => new HttpErrorResponse({ status: 503 }))
    : of(new HttpResponse({ status: 200, body: { up: whatsapp.up } }));
};

/** O mesmo para os horários ocupados no Google. */
export const google = { periods: [], unknown: [] } as Busy;
const answerGoogle: HttpInterceptorFn = (request, next) =>
  request.url.includes('/busy?')
    ? of(new HttpResponse({ status: 200, body: { ...google } }))
    : next(request);

/** O jsdom ainda não abre janelas. */
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true;
};

export function setUp(role: Role | null = 'operator', providers: unknown[] = []) {
  Object.assign(whatsapp, { up: true, fails: false, asked: [] });
  Object.assign(google, { periods: [], unknown: [] });
  TestBed.configureTestingModule({
    providers: [
      provideHttpClient(withInterceptors([apiInterceptor, answerWhatsApp, answerGoogle])),
      provideHttpClientTesting(),
      provideRouter([{ path: '**', children: [] }]),
      ...(providers as []),
    ],
  });
  if (role) TestBed.inject(Session).user.set(user(role));
  return TestBed.inject(HttpTestingController);
}

/** Responde às requisições da abertura do quadro. */
export async function serveBoard(
  http: HttpTestingController,
  cards: Opportunity[],
  active = true,
  tasks: PendingTask[] = [],
): Promise<void> {
  await settle();
  http.expectOne('/api/organizations').flush([
    { id: 'a', name: 'Sorriso', active },
    { id: 'b', name: 'Pele', active: true },
  ]);
  await settle();
  http
    .expectOne('/api/organizations/a/pipelines')
    .flush([{ id: 'p1', name: 'Novos leads', active: true, stages: STAGES }]);
  http
    .expectOne('/api/organizations/a/loss-reasons')
    .flush([{ id: 'r1', name: 'Preço', active: true }]);
  // Só a gestão pede esta lista.
  http
    .match('/api/organizations/a/operators')
    .forEach((r) => r.flush([{ id: 'op2', name: 'Diego' }]));
  await serveRefresh(http, cards, tasks);
}

export async function serveRefresh(
  http: HttpTestingController,
  cards: Opportunity[],
  tasks: PendingTask[] = [],
): Promise<void> {
  await settle();
  http.expectOne('/api/organizations/a/pipelines/p1/board').flush(board(...cards));
  http
    .expectOne((r) => r.url.startsWith('/api/organizations/a/opportunities?status=lost'))
    .flush(cards.filter((c) => c.status === 'lost'));
  http.expectOne((r) => r.url.startsWith('/api/organizations/a/tasks')).flush(tasks);
  await settle();
}
