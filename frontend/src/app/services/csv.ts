/** Leitura de planilhas CSV no navegador: o arquivo não sai do computador, só as linhas. */

/** O Excel no Windows costuma salvar em Windows-1252, e não em UTF-8. */
export function decode(bytes: ArrayBuffer): string {
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder('windows-1252').decode(bytes);
  }
}

export interface Line {
  /** Número da linha no arquivo, para a pessoa encontrá-la. */
  number: number;
  cells: string[];
}

/** Aceita ponto e vírgula, vírgula ou tabulação, e campos entre aspas com quebras de linha. */
export function parseCsv(text: string): Line[] {
  const separator = detectSeparator(text);
  const lines: Line[] = [];
  let cells: string[] = [];
  let cell = '';
  let quoted = false;
  let number = 1;
  let start = 1;
  const endLine = () => {
    cells.push(cell.trim());
    if (cells.some(Boolean)) lines.push({ number: start, cells });
    [cells, cell] = [[], ''];
  };
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (char === '\r' && text[i + 1] === '\n') continue;
    if (char === '\n' || char === '\r') number++;
    if (quoted) {
      if (char !== '"') cell += char;
      else if (text[i + 1] === '"') cell += text[++i];
      else quoted = false;
    } else if (char === '"' && !cell.trim()) {
      [quoted, cell] = [true, ''];
    } else if (char === separator) {
      cells.push(cell.trim());
      cell = '';
    } else if (char === '\n' || char === '\r') {
      endLine();
      start = number;
    } else {
      cell += char;
    }
  }
  endLine();
  return lines;
}

function detectSeparator(text: string): string {
  const header = text.split(/\r|\n/, 1)[0].replace(/"[^"]*"/g, '');
  const count = (separator: string) => header.split(separator).length;
  return [';', ',', '\t'].reduce((best, next) => (count(next) > count(best) ? next : best));
}
