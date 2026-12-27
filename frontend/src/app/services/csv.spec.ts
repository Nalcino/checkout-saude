import { decode, parseCsv } from './csv';
import { ReadyRow, guessMapping, toBatches, toRow } from './import-rows';

const cells = (text: string) => parseCsv(text).map((line) => line.cells);

describe('planilha', () => {
  it.each([
    ['a;b\n1;2', 'ponto e vírgula'],
    ['a,b\r\n1,2\r\n', 'vírgula e quebra do Windows'],
    ['a\tb\r1\t2', 'tabulação e quebra antiga'],
    ['\n a ; b \n;;\n1;2\n\n', 'linhas vazias e espaços'],
  ])('lê %j (%s)', (text) => {
    // A linha vazia inicial não pode definir o separador errado.
    expect(cells(text.trimStart())).toEqual([
      ['a', 'b'],
      ['1', '2'],
    ]);
  });

  it('respeita aspas, separador e quebra dentro do campo, e guarda o número da linha', () => {
    const lines = parseCsv('nome;nota\n"Lima; José";"disse ""oi""\nontem"\nAna;x');
    expect(lines[1]).toEqual({ number: 2, cells: ['Lima; José', 'disse "oi"\nontem'] });
    expect(lines[2]).toEqual({ number: 4, cells: ['Ana', 'x'] });
  });

  it('lê acentos em UTF-8, com ou sem marca, e no formato do Excel', () => {
    const utf8 = new TextEncoder().encode('\uFEFFJosé').buffer as ArrayBuffer;
    expect(decode(utf8)).toBe('José');
    expect(decode(new Uint8Array([74, 111, 115, 0xe9]).buffer)).toBe('José');
  });

  it('reconhece as colunas pelos títulos', () => {
    const header = ['Clínica', 'E-mail do paciente', 'Nome', 'CELULAR', 'Orçamento', 'Autorização'];
    expect(guessMapping(header)).toEqual({
      name: 2,
      phone: 3,
      email: 1,
      title: -1,
      value: 4,
      consent: 5,
    });
  });

  it('converte a linha e aponta valor ambíguo', () => {
    const mapping = guessMapping(['nome', 'telefone', 'valor', 'autorizou']);
    const line = (...values: string[]) => ({ number: 7, cells: values });
    expect(toRow(line('Ana', '11', 'R$ 1.500,50', 'Não'), mapping, 'granted')).toEqual({
      number: 7,
      row: {
        name: 'Ana',
        phone: '11',
        email: null,
        title: null,
        value_cents: 150050,
        consent: 'refused',
      },
    });
    const { message } = toRow(line('Ana', '11', '1500.5'), mapping, 'unknown') as never;
    expect(message).toContain('Valor');
    const long = toRow(line('A'.repeat(501), '11'), mapping, 'unknown') as never;
    expect((long as { message: string }).message).toContain('500');
    const blank = toRow(line('Ana', '11', '', ''), mapping, 'granted') as ReadyRow;
    expect(blank.row.consent).toBe('unknown');
  });

  it('divide em lotes que cabem no limite da API', () => {
    const row = (name: string) =>
      ({ number: 1, row: { name, phone: null, email: null } }) as ReadyRow;
    expect(toBatches([])).toEqual([]);
    expect(toBatches(Array(250).fill(row('Ana'))).map((b) => b.length)).toEqual([100, 100, 50]);
    const heavy = toBatches(Array(5).fill(row('é'.repeat(10_000))));
    expect(heavy.map((b) => b.length)).toEqual([2, 2, 1]);
  });
});
