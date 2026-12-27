export type Role = 'superadmin' | 'manager' | 'operator' | 'client';

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
}

/** Conta na lista da gestão. */
export interface Account extends User {
  active: boolean;
  /** Ainda não criou a senha. */
  pending: boolean;
  /** Vazia para quem alcança todas as clínicas. */
  organizations: Pick<Organization, 'id' | 'name'>[];
}

export interface NewAccount {
  name: string;
  email: string;
  role: Role;
  organization_ids: string[];
}

/** O código só existe nesta resposta: o servidor guarda apenas o hash. */
export interface Invite {
  invite_token: string;
  valid_hours: number;
}

export interface Organization {
  id: string;
  name: string;
  active: boolean;
}

export interface Stage {
  id: string;
  name: string;
  won: boolean;
}

export interface Pipeline {
  id: string;
  name: string;
  active: boolean;
  stages: Stage[];
}

export interface LossReason {
  id: string;
  name: string;
  active: boolean;
}

/** A pessoa autorizou a clínica a entrar em contato? */
export type Consent = 'unknown' | 'granted' | 'refused';

export interface ImportRow {
  name: string;
  phone: string | null;
  email: string | null;
  title: string | null;
  value_cents: number | null;
  consent: Consent;
}

export interface ImportBatch {
  pipeline_id: string;
  source: string;
  rows: ImportRow[];
}

export interface RowResult {
  outcome: 'created' | 'linked' | 'skipped' | 'error';
  message: string | null;
}

/** Sistema externo que envia leads para um funil. */
export interface LeadSource {
  id: string;
  name: string;
  pipeline_id: string;
  active: boolean;
  last_received_at: string | null;
}

export interface Contact {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
  consent: Consent;
  consent_at: string | null;
  consent_origin: string | null;
}

export interface Task {
  id: string;
  opportunity_id: string;
  title: string;
  due_at: string;
  done_at: string | null;
}

/** Tarefa na lista, com o que identifica a oportunidade. */
export interface PendingTask extends Task {
  contact_id: string;
  contact_name: string;
  owner_name: string | null;
  pipeline_id: string;
}

export interface NewTask {
  request_id: string;
  title: string;
  due_at: string;
}

export interface Opportunity {
  id: string;
  title: string;
  value_cents: number | null;
  status: 'open' | 'won' | 'lost';
  contact_id: string;
  contact_name: string;
  owner_id: string | null;
  owner_name: string | null;
  pipeline_id: string;
  stage_id: string;
  loss_reason_id: string | null;
  /** Planilha ou integração. Vazia quando foi cadastrada na tela. */
  source: string | null;
  next_task: Task | null;
}

export interface OpportunityEvent {
  at: string;
  kind: string;
  /** Vazio quando foi uma integração. */
  actor_name: string | null;
  from_stage: string | null;
  to_stage: string | null;
  note: string | null;
}

export interface OpportunityDetail {
  opportunity: Opportunity;
  history: OpportunityEvent[];
  /** Só as pendentes, da que vence primeiro à última. */
  tasks: Task[];
}

export interface Column {
  stage: Stage;
  count: number;
  value_cents: number;
  cards: Opportunity[];
}

export interface NewOpportunity {
  request_id: string;
  contact_id: string;
  pipeline_id: string;
  title: string;
  value_cents: number | null;
}
