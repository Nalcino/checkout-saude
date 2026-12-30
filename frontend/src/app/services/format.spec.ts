import { due, isLate, money, normalize, parseMoney, phone, toLocalInput, urgency } from './format';

describe('format', () => {
  it.each([
    ['', null],
    ['1500', 150000],
    ['1.500,5', 150050],
    ['R$ 12.345.678,90', 1234567890],
    // Ambíguos ou inválidos não podem virar outro valor.
    ['1500.50', undefined],
    ['1.50', undefined],
    ['-10', undefined],
    ['1e3', undefined],
    ['abc', undefined],
  ])('lê o valor "%s"', (text, cents) => {
    expect(parseMoney(text)).toBe(cents);
  });

  it('mostra os centavos só quando existem', () => {
    expect(money(150000).replace(/\s/g, ' ')).toBe('R$ 1.500');
    expect(money(150050).replace(/\s/g, ' ')).toBe('R$ 1.500,50');
  });

  it('diz quando a tarefa vence, no fuso de quem usa', () => {
    const now = new Date(2026, 11, 31, 23, 50).getTime();
    const at = (...parts: [number, number, number, number, number]) =>
      new Date(...parts).toISOString();
    expect(due(at(2026, 11, 31, 9, 5), now)).toBe('hoje, 09:05');
    expect(due(at(2027, 0, 1, 0, 10), now)).toBe('amanhã, 00:10');
    expect(due(at(2026, 11, 30, 23, 0), now)).toBe('ontem, 23:00');
    expect(due(at(2027, 0, 8, 9, 0), now)).toBe('08/01/2027, 09:00');
    expect(isLate(at(2026, 11, 31, 23, 49), now)).toBe(true);
    expect(isLate(at(2027, 0, 1, 0, 10), now)).toBe(false);
  });

  it('o campo de data vai e volta sem mudar a hora', () => {
    const date = new Date(2027, 0, 4, 15, 30);
    expect(toLocalInput(date)).toBe('2027-01-04T15:30');
    expect(new Date(toLocalInput(date)).getTime()).toBe(date.getTime());
  });

  it('formata telefone e ignora acentos', () => {
    expect(phone('11955550142')).toBe('(11) 95555-0142');
    expect(phone('1155550142')).toBe('(11) 5555-0142');
    expect(normalize(' JOSÉ Ângelo')).toBe('jose angelo');
  });

  it.each([
    [0, 'ok', 'Faltam 20 min', 0],
    [5, 'ok', 'Faltam 15 min', 25],
    [10, 'warn', 'Faltam 10 min', 50],
    [19.5, 'warn', 'Falta 1 min', 97.5],
    [20, 'late', 'Prazo acabou agora', 100],
    [25, 'late', 'Prazo estourado há 5 min', 100],
    [20 + 130, 'late', 'Prazo estourado há 2 h', 100],
    [20 + 60 * 24, 'late', 'Prazo estourado há 1 dia', 100],
    [-1, 'ok', 'Faltam 20 min', 0], // relógio do computador atrasado
  ])('%d min depois da mensagem: %s, %s', (minutes, level, text, spent) => {
    const now = Date.now();
    const due_at = new Date(now + (20 - minutes) * 60_000).toISOString();
    expect(urgency({ due_at, sla_minutes: 20 }, now)).toEqual({ level, text, spent });
  });

  it('mostra a data nas tarefas comuns e nas remarcadas', () => {
    const now = new Date(2026, 11, 31, 12).getTime();
    const at = (hour: number) => new Date(2026, 11, 31, hour).toISOString();
    const late = urgency({ due_at: at(9), sla_minutes: null }, now);
    expect(late).toEqual({ level: 'late', text: 'Atrasada: hoje, 09:00', spent: null });
    for (const sla_minutes of [null, 20]) {
      const later = urgency({ due_at: at(15), sla_minutes }, now);
      expect(later).toEqual({ level: 'plain', text: 'hoje, 15:00', spent: null });
    }
  });
});
