export const PERIODS = [
  { id: 'mes', name: 'Este mês' },
  { id: 'mes-passado', name: 'Mês passado' },
  { id: '7', name: 'Últimos 7 dias' },
  { id: '30', name: 'Últimos 30 dias' },
  { id: '90', name: 'Últimos 90 dias' },
  { id: 'ano', name: 'Este ano' },
] as const;

export type PeriodId = (typeof PERIODS)[number]['id'];

/** Dias inteiros no fuso de quem está usando. Inclui o início e exclui o fim. */
export function periodOf(id: PeriodId, now: Date): { start: Date; end: Date } {
  const [year, month, day] = [now.getFullYear(), now.getMonth(), now.getDate()];
  const tomorrow = new Date(year, month, day + 1);
  switch (id) {
    case 'mes':
      return { start: new Date(year, month, 1), end: tomorrow };
    case 'mes-passado':
      return { start: new Date(year, month - 1, 1), end: new Date(year, month, 1) };
    case 'ano':
      return { start: new Date(year, 0, 1), end: tomorrow };
    default:
      return { start: new Date(year, month, day + 1 - Number(id)), end: tomorrow };
  }
}

/** "45 min", "3 h 20 min" ou "2 dias": o bastante para comparar, sem falsa precisão. */
export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return 'menos de 1 min';
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 1440) {
    const rest = minutes % 60;
    return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ''}`;
  }
  const days = Math.round(minutes / 1440);
  return days === 1 ? '1 dia' : `${days} dias`;
}

/** Porcentagem inteira. Vazio quando não há base para calcular. */
export function percent(part: number, total: number): string {
  if (!total) return '–';
  const value = (100 * part) / total;
  return value > 0 && value < 1 ? '< 1%' : `${Math.round(value)}%`;
}
