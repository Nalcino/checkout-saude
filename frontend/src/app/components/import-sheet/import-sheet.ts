import {
  Component,
  DestroyRef,
  computed,
  inject,
  input,
  linkedSignal,
  signal,
} from '@angular/core';
import { Consent, Operator, Pipeline } from '../../models/crm.model';
import { OperatorPicker } from '../operator-picker/operator-picker';
import { Action } from '../../services/action';
import { CrmApi } from '../../services/crm-api';
import { Line, decode, parseCsv } from '../../services/csv';
import {
  FIELDS,
  Field,
  Mapping,
  ReadyRow,
  RowError,
  guessMapping,
  toBatches,
  toRow,
} from '../../services/import-rows';

const MAX_FILE = 5 * 1024 * 1024;
const MAX_LINES = 5000;
const NOTHING = { created: 0, linked: 0, skipped: 0 };

@Component({
  selector: 'app-import-sheet',
  imports: [OperatorPicker],
  templateUrl: './import-sheet.html',
  styleUrl: './import-sheet.css',
})
export class ImportSheet {
  private readonly api = inject(CrmApi);
  private readonly lifetime = inject(DestroyRef);
  readonly organizationId = input.required<string>();
  readonly pipelines = input.required<Pipeline[]>();
  readonly operators = input.required<Operator[]>();
  protected readonly action = new Action();
  readonly running = this.action.busy;

  protected readonly fields = Object.entries(FIELDS).map(([id, field]) => ({
    id: id as Field,
    label: field.label,
  }));
  protected readonly fileName = signal('');
  protected readonly header = signal<string[]>([]);
  protected readonly lines = signal<Line[]>([]);
  protected readonly mapping = signal<Mapping>(guessMapping([]));
  protected readonly pipelineId = linkedSignal(() => this.pipelines()[0]?.id ?? '');
  protected readonly source = signal('');
  protected readonly consent = signal<Consent>('unknown');

  protected readonly owners = signal<string[]>([]);

  /** O que ainda falta enviar. Depois de uma falha, a importação continua daqui. */
  private readonly waiting = signal<ReadyRow[][] | null>(null);
  protected readonly started = computed(() => this.waiting() !== null);
  protected readonly left = computed(() => (this.waiting() ?? []).flat().length);
  protected readonly finished = computed(() => this.started() && !this.left());
  protected readonly totals = signal({ ...NOTHING });
  protected readonly errors = signal<RowError[]>([]);

  protected async read(field: HTMLInputElement): Promise<void> {
    const file = field.files?.[0];
    field.value = ''; // escolher o mesmo arquivo de novo, já corrigido, precisa funcionar
    if (!file) return;
    this.discard();
    if (file.size > MAX_FILE) return this.refuse('O arquivo passa de 5 MB. Divida a planilha.');
    const text = decode(await file.arrayBuffer());
    if (/^PK|\0/.test(text)) {
      return this.refuse('Este arquivo não é CSV. No Excel, use Salvar como e escolha CSV.');
    }
    const [header, ...lines] = parseCsv(text);
    if (!lines.length) {
      return this.refuse('A planilha precisa de uma linha de títulos e pelo menos um contato.');
    }
    if (lines.length > MAX_LINES) {
      return this.refuse('São mais de 5.000 linhas. Divida a planilha em partes.');
    }
    this.fileName.set(file.name);
    this.source.set(file.name.replace(/\.\w+$/, '').slice(0, 80));
    this.header.set(header.cells);
    this.lines.set(lines);
    this.mapping.set(guessMapping(header.cells));
  }

  protected assign(field: Field, column: string): void {
    this.mapping.update((mapping) => ({ ...mapping, [field]: Number(column) }));
  }

  protected cell(line: Line, field: Field): string {
    return line.cells[this.mapping()[field]] ?? '';
  }

  protected async start(): Promise<void> {
    const { name, phone, email } = this.mapping();
    const problem =
      name < 0
        ? 'Escolha a coluna com o nome.'
        : phone < 0 && email < 0
          ? 'Escolha a coluna do telefone ou do e-mail.'
          : !this.source().trim()
            ? 'Diga de onde vieram os contatos.'
            : '';
    if (problem) return this.refuse(problem);
    const rows = this.lines().map((line) => toRow(line, this.mapping(), this.consent()));
    this.errors.set(rows.filter((row) => 'message' in row));
    this.waiting.set(toBatches(rows.filter((row) => 'row' in row)));
    await this.resume();
  }

  protected async resume(): Promise<void> {
    await this.action.run(async () => {
      for (let batch = this.waiting()?.[0]; batch; batch = this.waiting()?.[0]) {
        if (this.lifetime.destroyed) return '';
        const results = await this.api.importRows(this.organizationId(), {
          pipeline_id: this.pipelineId(),
          source: this.source().trim(),
          owner_ids: this.nextOwners(),
          rows: batch.map((ready) => ready.row),
        });
        const totals = { ...this.totals() };
        const errors: RowError[] = [];
        results.forEach(({ outcome, message }, index) => {
          if (outcome === 'error') errors.push({ number: batch![index].number, message: message! });
          else totals[outcome]++;
        });
        this.totals.set(totals);
        this.errors.update((list) => [...list, ...errors].sort((a, b) => a.number - b.number));
        this.waiting.update((batches) => batches!.slice(1));
      }
      return 'Importação concluída.';
    });
  }

  /** Cada lote começa por quem vem depois do último que recebeu, para a divisão ficar igual. */
  private nextOwners(): string[] {
    const owners = this.owners();
    const { created, linked } = this.totals();
    const turn = owners.length ? (created + linked) % owners.length : 0;
    return [...owners.slice(turn), ...owners.slice(0, turn)];
  }

  protected discard(): void {
    this.action.clear();
    this.lines.set([]);
    this.waiting.set(null);
    this.totals.set({ ...NOTHING });
    this.errors.set([]);
  }

  private refuse(problem: string): void {
    this.action.clear();
    this.action.error.set(problem);
  }
}
