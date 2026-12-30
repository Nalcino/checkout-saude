import { Appointment, OpportunityEvent, Role, Task } from '../models/crm.model';

export const ROLES: Record<Role, string> = {
  superadmin: 'Superadministração',
  manager: 'Gestão',
  operator: 'Operação',
  client: 'Clínica',
};

/** Centavos inteiros em reais, sem ",00" quando o valor é redondo. */
export function money(cents: number): string {
  return (cents / 100).toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
    minimumFractionDigits: cents % 100 ? 2 : 0,
  });
}

/** Inteiro com separador de milhar. */
export function whole(value: number): string {
  return value.toLocaleString('pt-BR');
}

/** Centavos no formato que parseMoney lê: "1.500,00". Vazio quando não há valor. */
export function moneyInput(cents: number | null): string {
  return cents === null ? '' : (cents / 100).toLocaleString('pt-BR', { minimumFractionDigits: 2 });
}

/**
 * Lê "1.500,50" ou "1500". Devolve null para vazio e undefined para um texto ambíguo:
 * "1500.50" não pode virar R$ 150.050.
 */
export function parseMoney(text: string): number | null | undefined {
  const value = text.replace('R$', '').trim();
  if (!value) return null;
  if (!/^(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?$/.test(value)) return undefined;
  const [whole, decimals = ''] = value.replaceAll('.', '').split(',');
  return Number(whole) * 100 + Number(decimals.padEnd(2, '0'));
}

export function phone(digits: string): string {
  return `(${digits.slice(0, 2)}) ${digits.slice(2, -4)}-${digits.slice(-4)}`;
}

/** "José" e "jose" se encontram. */
export function normalize(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{Mn}/gu, '')
    .toLowerCase()
    .trim();
}

export function describe(event: OpportunityEvent): string {
  switch (event.kind) {
    case 'created':
      return 'Oportunidade criada';
    case 'moved':
      return `Movida para ${event.to_stage}`;
    case 'won':
      return `Ganha em ${event.to_stage}`;
    case 'lost':
      return `Perdida em ${event.from_stage}`;
    case 'reopened':
      return `Reaberta em ${event.to_stage}`;
    case 'owner_changed':
      return 'Responsável alterado';
    case 'lead_returned':
      return 'Novo contato recebido';
    case 'note':
      return 'Anotação';
    case 'task_created':
      return 'Tarefa criada';
    case 'task_edited':
      return 'Tarefa alterada';
    case 'task_done':
      return 'Tarefa concluída';
    case 'task_undone':
      return 'Tarefa reaberta';
    case 'appt_scheduled':
      return 'Consulta marcada';
    case 'appt_changed':
      return 'Consulta remarcada';
    case 'appt_confirmed':
      return 'Consulta confirmada';
    case 'appt_attended':
      return 'Compareceu à consulta';
    case 'appt_missed':
      return 'Faltou à consulta';
    case 'appt_canceled':
      return 'Consulta desmarcada';
    default:
      return 'Dados alterados';
  }
}

/** Dias de calendário entre agora e a data, no fuso de quem está usando. */
export function daysUntil(iso: string, now: number): number {
  const day = (date: Date) => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());
  return (day(new Date(iso)) - day(new Date(now))) / 86_400_000;
}

export function isLate(iso: string, now: number): boolean {
  return new Date(iso).getTime() < now;
}

/** "hoje, 15:00", "amanhã, 09:00" ou "08/01, 09:00". */
export function due(iso: string, now: number): string {
  const date = new Date(iso);
  const names: Record<number, string> = { [-1]: 'ontem', 0: 'hoje', 1: 'amanhã' };
  const sameYear = date.getFullYear() === new Date(now).getFullYear();
  const day =
    names[daysUntil(iso, now)] ??
    date.toLocaleDateString('pt-BR', {
      day: '2-digit',
      month: '2-digit',
      year: sameYear ? undefined : 'numeric',
    });
  return `${day}, ${date.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`;
}

export const APPOINTMENT: Record<Appointment['status'], string> = {
  scheduled: 'Falta confirmar',
  confirmed: 'Confirmada',
  attended: 'Compareceu',
  missed: 'Faltou',
  canceled: 'Desmarcada',
};

/** "ter., 12/01". */
export function weekday(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR', {
    weekday: 'short',
    day: '2-digit',
    month: '2-digit',
  });
}

/** "14:00", ou a hora em que termina quando recebe a duração. */
export function clock(iso: string, minutes = 0): string {
  return new Date(new Date(iso).getTime() + minutes * MINUTE).toLocaleTimeString('pt-BR', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

const MINUTE = 60_000;

function duration(ms: number): string {
  const minutes = Math.floor(ms / MINUTE);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h`;
  const days = Math.floor(hours / 24);
  return days === 1 ? '1 dia' : `${days} dias`;
}

export interface Urgency {
  level: 'plain' | 'ok' | 'warn' | 'late';
  text: string;
  /** Quanto do prazo de resposta já passou, de 0 a 100. Vazio nas tarefas comuns. */
  spent: number | null;
}

/** Prazo de resposta: verde na primeira metade, amarelo na segunda, vermelho depois de vencer. */
export function urgency(task: Pick<Task, 'due_at' | 'sla_minutes'>, now: number): Urgency {
  const left = new Date(task.due_at).getTime() - now;
  const sla = (task.sla_minutes ?? 0) * MINUTE;
  // Remarcada para depois do prazo, vira uma tarefa comum. A folga cobre um relógio atrasado.
  if (!sla || left > sla + 2 * MINUTE) {
    const text = due(task.due_at, now);
    return left < 0
      ? { level: 'late', text: `Atrasada: ${text}`, spent: null }
      : { level: 'plain', text, spent: null };
  }
  if (left <= 0) {
    const text = left > -MINUTE ? 'Prazo acabou agora' : `Prazo estourado há ${duration(-left)}`;
    return { level: 'late', text, spent: 100 };
  }
  const minutes = Math.min(Math.ceil(left / MINUTE), sla / MINUTE);
  return {
    level: left <= sla / 2 ? 'warn' : 'ok',
    text: minutes === 1 ? 'Falta 1 min' : `Faltam ${minutes} min`,
    spent: Math.max(0, 100 - (left / sla) * 100),
  };
}

/** Formato do campo datetime-local, no fuso de quem está usando. */
export function toLocalInput(date: Date): string {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}
