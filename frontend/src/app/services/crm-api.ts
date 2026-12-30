import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import {
  Account,
  AgendaItem,
  Appointment,
  Busy,
  GoogleCalendar,
  GoogleInvitation,
  Column,
  Consent,
  Conversation,
  Contact,
  Dashboard,
  ImportBatch,
  Invite,
  LeadSource,
  LossReason,
  Message,
  Meta,
  MetaPage,
  NewAccount,
  NewOpportunity,
  Opportunity,
  OpportunityDetail,
  NewTask,
  Operator,
  Organization,
  PendingTask,
  Pipeline,
  Professional,
  PipelineChanges,
  RowResult,
  Slot,
  StageDraft,
  Task,
  User,
  WhatsApp,
} from '../models/crm.model';

/** Todas as chamadas à API, uma por rota usada pela tela. */
@Injectable({ providedIn: 'root' })
export class CrmApi {
  private readonly http = inject(HttpClient);

  me = () => this.get<User>('/auth/me');
  login = (email: string, password: string) => this.post<User>('/auth/login', { email, password });
  logout = () => this.post<void>('/auth/logout', {});
  acceptInvite = (token: string, password: string) =>
    this.post<void>('/auth/accept-invite', { token, password });

  organizations = () => this.get<Organization[]>('/organizations');
  createOrganization = (name: string) => this.post<Organization>('/organizations', { name });
  renameOrganization = (id: string, name: string) =>
    this.put<Organization>(`/organizations/${id}`, { name });
  activateOrganization = (id: string, active: boolean) =>
    this.put<Organization>(`/organizations/${id}/active`, { active });

  accounts = () => this.get<Account[]>('/users');
  createAccount = (body: NewAccount) => this.post<Invite & { user: Account }>('/users', body);
  linkAccount = (id: string, organization_ids: string[]) =>
    this.put<Account>(`/users/${id}/organizations`, { organization_ids });
  inviteAccount = (id: string) => this.post<Invite>(`/users/${id}/invite`, {});
  activateAccount = (id: string, active: boolean) =>
    this.put<Account>(`/users/${id}/active`, { active });

  pipelines = (org: string) => this.get<Pipeline[]>(`/organizations/${org}/pipelines`);
  createPipeline = (org: string, name: string, stages: StageDraft[]) =>
    this.post<Pipeline>(`/organizations/${org}/pipelines`, { name, stages });
  /** `seen` é o funil como foi aberto: a API recusa se alguém o mudou nesse meio-tempo. */
  editPipeline = (org: string, seen: Pipeline, changes: PipelineChanges) =>
    this.put<Pipeline>(`/organizations/${org}/pipelines/${seen.id}`, {
      name: seen.name,
      active: seen.active,
      stages: seen.stages,
      ...changes,
      seen: { name: seen.name, stages: seen.stages },
    });
  lossReasons = (org: string) => this.get<LossReason[]>(`/organizations/${org}/loss-reasons`);
  board = (org: string, pipeline: string) =>
    this.get<Column[]>(`/organizations/${org}/pipelines/${pipeline}/board`);
  lost = (org: string, pipeline: string) =>
    this.get<Opportunity[]>(
      `/organizations/${org}/opportunities?status=lost&limit=100&pipeline_id=${pipeline}`,
    );

  contact = (org: string, id: string) => this.get<Contact>(`/organizations/${org}/contacts/${id}`);
  /** A busca vai no corpo: dados pessoais não podem aparecer em URLs nem em logs. */
  findByPhone = (org: string, phone: string) =>
    this.post<Contact[]>(`/organizations/${org}/contacts/search`, { phone });
  createContact = (org: string, name: string, phone: string) =>
    this.post<Contact>(`/organizations/${org}/contacts`, { name, phone });

  setConsent = (org: string, id: string, consent: Consent) =>
    this.put<Contact>(`/organizations/${org}/contacts/${id}/consent`, { consent });

  importRows = (org: string, body: ImportBatch) =>
    this.post<RowResult[]>(`/organizations/${org}/imports`, body);
  leadSources = (org: string) => this.get<LeadSource[]>(`/organizations/${org}/lead-sources`);
  createLeadSource = (org: string, name: string, pipeline_id: string, owner_ids: string[]) =>
    this.post<{ source: LeadSource; token: string }>(`/organizations/${org}/lead-sources`, {
      name,
      pipeline_id,
      owner_ids,
    });
  setLeadOwners = (org: string, id: string, owner_ids: string[]) =>
    this.put<LeadSource>(`/organizations/${org}/lead-sources/${id}/owners`, { owner_ids });
  activateLeadSource = (org: string, id: string, active: boolean) =>
    this.put<LeadSource>(`/organizations/${org}/lead-sources/${id}/active`, { active });
  renewLeadToken = (org: string, id: string) =>
    this.post<{ token: string }>(`/organizations/${org}/lead-sources/${id}/token`, {});

  whatsapp = (org: string) => this.get<WhatsApp>(`/organizations/${org}/whatsapp`);
  whatsappState = (org: string) =>
    this.get<{ up: boolean | null }>(`/organizations/${org}/whatsapp/state`);
  connectWhatsApp = (org: string, pipeline_id: string, owner_ids: string[]) =>
    this.put<void>(`/organizations/${org}/whatsapp`, { pipeline_id, owner_ids });
  whatsappCode = (org: string) =>
    this.post<{ state: WhatsApp['state']; image: string | null }>(
      `/organizations/${org}/whatsapp/qr`,
      {},
    );
  disconnectWhatsApp = (org: string) =>
    firstValueFrom(this.http.delete<void>(`/api/organizations/${org}/whatsapp`));
  conversation = (org: string, opportunity: string, limit: number) =>
    this.get<Conversation>(
      `/organizations/${org}/opportunities/${opportunity}/messages?limit=${limit}`,
    );
  sendMessage = (org: string, opportunity: string, request_id: string, text: string) =>
    this.post<Message>(`/organizations/${org}/opportunities/${opportunity}/messages`, {
      request_id,
      text,
    });

  meta = (org: string) => this.get<Meta>(`/organizations/${org}/meta`);
  metaPages = (org: string) => this.get<MetaPage[]>(`/organizations/${org}/meta/pages`);
  connectMeta = (org: string, page_id: string, pipeline_id: string, owner_ids: string[]) =>
    this.put<void>(`/organizations/${org}/meta`, { page_id, pipeline_id, owner_ids });
  disconnectMeta = (org: string) =>
    firstValueFrom(this.http.delete<void>(`/api/organizations/${org}/meta`));
  recoverMeta = (org: string) =>
    this.post<{ added: number; more: boolean }>(`/organizations/${org}/meta/recover`, {});

  dashboard = (org: string, pipeline: string, start: Date, end: Date) =>
    this.get<Dashboard>(
      `/organizations/${org}/pipelines/${pipeline}/dashboard` +
        `?start=${start.toISOString()}&end=${end.toISOString()}`,
    );

  opportunity = (org: string, id: string) =>
    this.get<OpportunityDetail>(`/organizations/${org}/opportunities/${id}`);
  createOpportunity = (org: string, body: NewOpportunity) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities`, body);
  move = (org: string, id: string, from: string, to: string) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities/${id}/move`, {
      from_stage_id: from,
      to_stage_id: to,
    });
  editOpportunity = (org: string, id: string, title: string, value_cents: number | null) =>
    this.put<Opportunity>(`/organizations/${org}/opportunities/${id}`, { title, value_cents });
  operators = (org: string) => this.get<Operator[]>(`/organizations/${org}/operators`);
  setOwner = (org: string, id: string, owner_id: string | null) =>
    this.put<Opportunity>(`/organizations/${org}/opportunities/${id}/owner`, { owner_id });
  lose = (org: string, id: string, reason: string) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities/${id}/lose`, {
      loss_reason_id: reason,
    });
  reopen = (org: string, id: string) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities/${id}/reopen`, {});

  tasks = (org: string, owner: string | null) =>
    this.get<PendingTask[]>(`/organizations/${org}/tasks${owner ? '?owner_id=' + owner : ''}`);
  createTask = (org: string, opportunity: string, body: NewTask) =>
    this.post<Task>(`/organizations/${org}/opportunities/${opportunity}/tasks`, body);
  editTask = (org: string, id: string, title: string, due_at: string) =>
    this.put<Task>(`/organizations/${org}/tasks/${id}`, { title, due_at });
  finishTask = (org: string, id: string, done: boolean) =>
    this.put<Task>(`/organizations/${org}/tasks/${id}/done`, { done });
  professionals = (org: string) => this.get<Professional[]>(`/organizations/${org}/professionals`);
  createProfessional = (org: string, name: string) =>
    this.post<Professional>(`/organizations/${org}/professionals`, { name });
  editProfessional = (org: string, id: string, name: string, active: boolean) =>
    this.put<Professional>(`/organizations/${org}/professionals/${id}`, { name, active });
  /** O código vai em um link para o profissional, e só aparece uma vez. */
  googleLink = (org: string, professional: string) =>
    this.post<{ token: string; valid_hours: number }>(
      `/organizations/${org}/professionals/${professional}/google`,
      {},
    );
  disconnectGoogle = (org: string, professional: string) =>
    firstValueFrom(
      this.http.delete<void>(`/api/organizations/${org}/professionals/${professional}/google`),
    );
  busy = (org: string, start: Date, end: Date) =>
    this.get<Busy>(
      `/organizations/${org}/busy?start=${start.toISOString()}&end=${end.toISOString()}`,
    );

  // Sem conta: valem o código do link e, na volta, o cookie deste navegador.
  googleInvitation = (token: string) =>
    this.post<GoogleInvitation>('/google/invitation', { token });
  googleStart = (token: string) => this.post<{ url: string }>('/google/start', { token });
  googleFinish = (state: string, code: string) =>
    this.post<GoogleCalendar[]>('/google/finish', { state, code });
  googleChoose = (calendar_id: string) => this.post<void>('/google/calendar', { calendar_id });

  agenda = (org: string, start: Date, end: Date) =>
    this.get<AgendaItem[]>(
      `/organizations/${org}/appointments?start=${start.toISOString()}&end=${end.toISOString()}`,
    );
  book = (org: string, opportunity: string, body: Slot & { request_id: string }) =>
    this.post<Appointment>(`/organizations/${org}/opportunities/${opportunity}/appointments`, body);
  /** `seen_at` é o horário que a tela mostrava: a API recusa se alguém remarcou. */
  reschedule = (org: string, seen: Appointment, slot: Slot) =>
    this.put<Appointment>(`/organizations/${org}/appointments/${seen.id}`, {
      ...slot,
      seen_at: seen.starts_at,
    });
  setAppointment = (org: string, seen: Appointment, status: Appointment['status']) =>
    this.put<Appointment>(`/organizations/${org}/appointments/${seen.id}/status`, {
      status,
      seen_at: seen.starts_at,
    });
  addNote = (org: string, opportunity: string, text: string) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities/${opportunity}/notes`, { text });

  private get<T>(path: string): Promise<T> {
    return firstValueFrom(this.http.get<T>('/api' + path));
  }

  private put<T>(path: string, body: object): Promise<T> {
    return firstValueFrom(this.http.put<T>('/api' + path, body));
  }

  private post<T>(path: string, body: object): Promise<T> {
    return firstValueFrom(this.http.post<T>('/api' + path, body));
  }
}
