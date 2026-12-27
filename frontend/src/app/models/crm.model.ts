export type Role = 'superadmin' | 'manager' | 'operator' | 'client';

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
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

export interface Contact {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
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
  next_task: Task | null;
}

export interface OpportunityEvent {
  at: string;
  kind: string;
  actor_name: string;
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
