import { due, isLate, money, normalize, parseMoney, phone, toLocalInput } from './format';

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
});
