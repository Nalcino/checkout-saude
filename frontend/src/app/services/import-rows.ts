import { Consent, ImportRow } from '../models/crm.model';
import { Line } from './csv';
import { normalize, parseMoney } from './format';

export const FIELDS = {
  name: { label: 'Nome', hints: ['nome', 'name', 'paciente', 'cliente', 'contato'] },
  phone: { label: 'Telefone', hints: ['telefone', 'celular', 'whatsapp', 'fone', 'phone'] },
  email: { label: 'E-mail', hints: ['email', 'e-mail'] },
  title: { label: 'Interesse', hints: ['interesse', 'procedimento', 'tratamento', 'servico'] },
  value: { label: 'Valor', hints: ['valor', 'preco', 'orcamento'] },
  consent: { label: 'Autorizou contato', hints: ['autoriz', 'consent', 'aceit', 'lgpd', 'opt'] },
} as const;

export type Field = keyof typeof FIELDS;
/** Posição de cada campo na planilha. -1 quando não existe. */
export type Mapping = Record<Field, number>;

export function guessMapping(header: string[]): Mapping {
  const names = header.map(normalize);
  const taken = new Set<number>();
  const find = (field: Field) => {
    const hints: readonly string[] = FIELDS[field].hints;
    // O nome exato vence o parecido: "Nome" antes de "Nome da clínica".
    const free = (index: number) => !taken.has(index);
    let found = names.findIndex((name, i) => free(i) && hints.includes(name));
    if (found < 0) {
      found = names.findIndex((name, i) => free(i) && hints.some((hint) => name.includes(hint)));
    }
    if (found >= 0) taken.add(found);
    return found;
  };
  // O e-mail e o telefone antes do nome: "E-mail do paciente" não é o nome.
  const [email, phone, consent] = [find('email'), find('phone'), find('consent')];
  return { name: find('name'), phone, email, title: find('title'), value: find('value'), consent };
}

export interface ReadyRow {
  number: number;
  row: ImportRow;
}

export interface RowError {
  number: number;
  message: string;
}

/** consent: a resposta para a planilha inteira, usada quando não há coluna escolhida. */
export function toRow(line: Line, mapping: Mapping, consent: Consent): ReadyRow | RowError {
  const cell = (field: Field) => line.cells[mapping[field]] ?? '';
  // Uma linha maior que o limite da API travaria o lote inteiro.
  if (Object.values(mapping).some((column) => (line.cells[column] ?? '').length > 500)) {
    return { number: line.number, message: 'Há um campo com mais de 500 caracteres' };
  }
  const value_cents = parseMoney(cell('value'));
  if (value_cents === undefined) {
    return { number: line.number, message: 'Valor: escreva como 1.500,00' };
  }
  const row: ImportRow = {
    name: cell('name'),
    phone: cell('phone') || null,
    email: cell('email') || null,
    title: cell('title') || null,
    value_cents,
    consent: mapping.consent < 0 ? consent : answer(cell('consent')),
  };
  return { number: line.number, row };
}

function answer(text: string): Consent {
  const value = normalize(text);
  if (['sim', 's', 'true', '1', 'x', 'yes'].includes(value)) return 'granted';
  if (['nao', 'n', 'false', '0', 'no'].includes(value)) return 'refused';
  return 'unknown';
}

const MAX_ROWS = 100;
// Folga em relação aos 64 KB que a API aceita por requisição.
const MAX_BYTES = 50_000;

export function toBatches(rows: ReadyRow[]): ReadyRow[][] {
  const batches: ReadyRow[][] = [];
  let bytes = Infinity;
  for (const ready of rows) {
    const size = new TextEncoder().encode(JSON.stringify(ready.row)).length;
    if (bytes + size > MAX_BYTES || batches.at(-1)!.length === MAX_ROWS) {
      batches.push([]);
      bytes = 0;
    }
    batches.at(-1)!.push(ready);
    bytes += size;
  }
  return batches;
}
