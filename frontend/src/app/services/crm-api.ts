import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import {
  Account,
  Column,
  Consent,
  Contact,
  ImportBatch,
  Invite,
  LeadSource,
  LossReason,
  NewAccount,
  NewOpportunity,
  Opportunity,
  OpportunityDetail,
  NewTask,
  Organization,
  PendingTask,
  Pipeline,
  RowResult,
  Task,
  User,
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
  createLeadSource = (org: string, name: string, pipeline_id: string) =>
    this.post<{ source: LeadSource; token: string }>(`/organizations/${org}/lead-sources`, {
      name,
      pipeline_id,
    });
  activateLeadSource = (org: string, id: string, active: boolean) =>
    this.put<LeadSource>(`/organizations/${org}/lead-sources/${id}/active`, { active });
  renewLeadToken = (org: string, id: string) =>
    this.post<{ token: string }>(`/organizations/${org}/lead-sources/${id}/token`, {});

  opportunity = (org: string, id: string) =>
    this.get<OpportunityDetail>(`/organizations/${org}/opportunities/${id}`);
  createOpportunity = (org: string, body: NewOpportunity) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities`, body);
  move = (org: string, id: string, from: string, to: string) =>
    this.post<Opportunity>(`/organizations/${org}/opportunities/${id}/move`, {
      from_stage_id: from,
      to_stage_id: to,
    });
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
