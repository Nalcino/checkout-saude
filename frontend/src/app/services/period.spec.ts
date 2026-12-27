import { duration, percent, periodOf } from './period';

const days = (id: Parameters<typeof periodOf>[0], now: Date) => {
  const { start, end } = periodOf(id, now);
  return [start, end].map((d) => [d.getFullYear(), d.getMonth() + 1, d.getDate(), d.getHours()]);
};

describe('period', () => {
  it('usa dias inteiros e inclui o dia de hoje', () => {
    const now = new Date(2027, 0, 5, 15, 30);
    expect(days('mes', now)).toEqual([
      [2027, 1, 1, 0],
      [2027, 1, 6, 0],
    ]);
    expect(days('mes-passado', now)).toEqual([
      [2026, 12, 1, 0],
      [2027, 1, 1, 0],
    ]);
    expect(days('7', now)).toEqual([
      [2026, 12, 30, 0],
      [2027, 1, 6, 0],
    ]);
    expect(days('ano', new Date(2026, 11, 31))).toEqual([
      [2026, 1, 1, 0],
      [2027, 1, 1, 0],
    ]);
  });

  it.each([
    [20, 'menos de 1 min'],
    [2_700, '45 min'],
    [12_000, '3 h 20 min'],
    [7_200, '2 h'],
    [86_400, '1 dia'],
    [200_000, '2 dias'],
  ])('escreve %i segundos', (seconds, text) => expect(duration(seconds)).toBe(text));

  it('não inventa porcentagem sem base nem esconde valores pequenos', () => {
    expect(percent(0, 0)).toBe('–');
    expect(percent(1, 1000)).toBe('< 1%');
    expect(percent(1, 3)).toBe('33%');
  });
});
