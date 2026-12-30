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

/** Situação da consulta que traz o card para a etapa. */
export type StageAppointment = 'scheduled' | 'confirmed' | 'attended' | null;

export interface Stage {
  id: string;
  name: string;
  won: boolean;
  appointment: StageAppointment;
}

export interface Pipeline {
  id: string;
  name: string;
  active: boolean;
  stages: Stage[];
}

/** Etapa em edição. Sem id, é nova. */
export interface StageDraft {
  id?: string;
  name: string;
  won: boolean;
  appointment: StageAppointment;
}

export interface PipelineChanges {
  name?: string;
  active?: boolean;
  stages?: StageDraft[];
}

/** Quem pode ser responsável por uma oportunidade da clínica. */
export interface Operator {
  id: string;
  name: string;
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
  /** Dividem as oportunidades novas em rodízio, a partir do primeiro. */
  owner_ids: string[];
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
  owner_ids: string[];
}

/** O número de WhatsApp da clínica. */
export interface WhatsApp {
  state: 'off' | 'disconnected' | 'waiting' | 'connected' | 'unlicensed' | 'unavailable';
  /** Com o código do país. */
  phone: string | null;
  /** Vazio se a clínica nunca conectou. */
  source: LeadSource | null;
  unidentified: number;
}

/** A página da clínica no Facebook. Traz os leads dos anúncios do Facebook e do Instagram. */
export interface Meta {
  state: 'off' | 'disconnected' | 'connected' | 'blocked' | 'unavailable';
  page_id: string | null;
  page_name: string | null;
  /** Vazio se a clínica nunca ligou uma página. */
  source: LeadSource | null;
  unreadable: number;
}

export interface MetaPage {
  id: string;
  name: string;
}

export interface Message {
  id: string;
  direction: 'in' | 'out';
  kind: 'text' | 'image' | 'audio' | 'video' | 'document' | 'other';
  body: string | null;
  /** Só no que a clínica enviou. */
  status: 'sending' | 'sent' | 'delivered' | 'read' | 'failed' | null;
  at: string;
  /** Vazio se foi enviada pelo celular. */
  sender_name: string | null;
}

export interface Conversation {
  messages: Message[];
  more: boolean;
  /** Por que não se pode escrever. */
  blocked: string | null;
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
  /** Prazo de resposta a quem procurou a clínica. Vazio nas tarefas criadas por alguém. */
  sla_minutes: number | null;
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

/** Quem atende na clínica. Não é uma conta. */
export interface Professional {
  id: string;
  name: string;
  active: boolean;
  /** Vazio quando este servidor não tem o Google Agenda. */
  google: 'off' | 'waiting' | 'connected' | 'broken' | null;
  /** Só a gestão recebe. */
  google_calendar: string | null;
}

export interface GoogleInvitation {
  organization_name: string;
  professional_name: string;
}

export interface GoogleCalendar {
  id: string;
  name: string;
  primary: boolean;
}

/** Compromisso no Google do profissional: só o horário, sem título. */
export interface BusyPeriod {
  professional_id: string;
  starts_at: string;
  ends_at: string;
}

export interface Busy {
  periods: BusyPeriod[];
  /** Profissionais que não deu para consultar agora. */
  unknown: string[];
}

export interface Slot {
  professional_id: string;
  starts_at: string;
  minutes: number;
}

export interface Appointment extends Slot {
  id: string;
  opportunity_id: string;
  status: 'scheduled' | 'confirmed' | 'attended' | 'missed' | 'canceled';
}

/** Consulta com o que identifica a pessoa e o card. */
export interface AgendaItem extends Appointment {
  professional_name: string;
  contact_name: string;
  title: string;
  pipeline_id: string;
  owner_id: string | null;
  owner_name: string | null;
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
  /** Consulta marcada, ainda sem resultado. */
  appointment_at: string | null;
}

export interface OpportunityEvent {
  at: string;
  kind: string;
  /** Vazio quando foi uma integração. */
  actor_name: string | null;
  from_stage: string | null;
  to_stage: string | null;
  note: string | null;
  /** Horário da consulta, nos registros da agenda. */
  appointment_at: string | null;
}

export interface OpportunityDetail {
  opportunity: Opportunity;
  history: OpportunityEvent[];
  /** Só as pendentes, da que vence primeiro à última. */
  tasks: Task[];
  /** Da mais recente à mais antiga, sem as desmarcadas. */
  appointments: AgendaItem[];
  /** Já há conversa de WhatsApp com este contato. */
  has_messages: boolean;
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

export interface Sales {
  count: number;
  value_cents: number;
  /** Vendas com valor preenchido, base do ticket médio. */
  with_value: number;
}

export interface Dashboard {
  leads: number;
  previous_leads: number;
  attended: number;
  first_attendance_seconds: number | null;
  sales: Sales;
  previous_sales: Sales;
  /** Consultas com horário no período. */
  visits: { attended: number; missed: number; unrecorded: number };
  funnel: { name: string; won: boolean; leads: number }[];
  /** Sem nome: cadastrado na tela. */
  sources: { name: string | null; leads: number; won: number; value_cents: number }[];
  losses: { reason: string; count: number }[];
  /** Só para a gestão. Sem nome: sem responsável. */
  operators: { name: string | null; open: number; won: number; value_cents: number }[] | null;
}
