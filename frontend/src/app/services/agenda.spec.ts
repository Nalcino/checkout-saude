import { addDays, dayKey, parseDay, startOfWeek } from './agenda';

describe('agenda', () => {
  it('a semana começa na segunda, inclusive para o domingo', () => {
    expect(dayKey(startOfWeek(new Date(2027, 0, 3, 22)))).toBe('2026-12-28'); // domingo
    expect(dayKey(startOfWeek(new Date(2027, 0, 4)))).toBe('2027-01-04'); // segunda
    expect(dayKey(addDays(new Date(2026, 11, 31), 1))).toBe('2027-01-01');
  });

  it.each(['', 'ontem', '2027-02-31', '0001-01-01', '2027-1-4'])('recusa o dia "%s"', (text) => {
    expect(parseDay(text)).toBeNull();
  });

  it('o dia vai e volta', () => {
    expect(dayKey(parseDay('2027-01-04')!)).toBe('2027-01-04');
  });
});
