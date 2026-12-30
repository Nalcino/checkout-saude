/** Contas de dia no fuso de quem usa. Somar 24 horas erraria nas mudanças de horário. */
export const addDays = (day: Date, count: number): Date =>
  new Date(day.getFullYear(), day.getMonth(), day.getDate() + count);

export const startOfDay = (date: Date): Date => addDays(date, 0);

/** A semana começa na segunda-feira. */
export const startOfWeek = (date: Date): Date => addDays(date, -((date.getDay() + 6) % 7));

/** "2027-01-04", para a URL. */
export function dayKey(date: Date): string {
  const two = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

export function parseDay(text: string | undefined): Date | null {
  const parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text ?? '');
  if (!parts) return null;
  const date = new Date(+parts[1], +parts[2] - 1, +parts[3]);
  // 31 de fevereiro viraria março; e a API só aceita uma faixa plausível de anos.
  const valid = dayKey(date) === text && date.getFullYear() > 2020 && date.getFullYear() < 2099;
  return valid ? date : null;
}

/** A parte do período que cai no dia, ou vazio. Um compromisso pode atravessar vários dias. */
export function within(
  period: { starts_at: string; ends_at: string },
  day: Date,
): { from: string; to: string; whole: boolean } | null {
  const [first, last] = [day.getTime(), addDays(day, 1).getTime()];
  const from = Math.max(new Date(period.starts_at).getTime(), first);
  const to = Math.min(new Date(period.ends_at).getTime(), last);
  if (from >= to) return null;
  return {
    from: new Date(from).toISOString(),
    to: new Date(to).toISOString(),
    whole: from === first && to === last,
  };
}
