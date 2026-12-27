import { Component, inject, output, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { Contact } from '../../models/crm.model';
import { toApiError } from '../../services/api-error';
import { BoardStore } from '../../services/board-store';
import { CrmApi } from '../../services/crm-api';
import { normalize, parseMoney } from '../../services/format';
import { Session } from '../../services/session';

const text = () => new FormControl('', { nonNullable: true });

@Component({
  selector: 'app-new-opportunity',
  imports: [ReactiveFormsModule],
  templateUrl: './new-opportunity.html',
  styleUrl: '../panel.css',
})
export class NewOpportunity {
  private readonly api = inject(CrmApi);
  protected readonly store = inject(BoardStore);
  protected readonly session = inject(Session);
  readonly closed = output<void>();
  protected readonly sending = signal(false);
  protected readonly error = signal('');
  /** Dono do telefone digitado, à espera de confirmação. */
  protected readonly existing = signal<Contact | null>(null);
  protected readonly form = new FormGroup({
    name: text(),
    phone: text(),
    title: text(),
    value: text(),
  });
  /** O mesmo em todas as tentativas deste formulário: reenviar não duplica. */
  private readonly requestId = crypto.randomUUID();

  constructor() {
    this.form.controls.phone.valueChanges.subscribe(() => this.existing.set(null));
  }

  protected async submit(): Promise<void> {
    if (this.sending()) return;
    const { name, phone, title, value } = this.form.getRawValue();
    const cents = parseMoney(value);
    const problem = !name.trim()
      ? 'Preencha o nome do contato.'
      : !/^(55)?[1-9]\d{9,10}$/.test(phone.replace(/\D/g, ''))
        ? 'O telefone precisa do DDD e do número.'
        : !title.trim()
          ? 'Diga qual é o procedimento ou interesse.'
          : cents === undefined
            ? 'Escreva o valor como 1.500,00.'
            : '';
    this.error.set(problem);
    if (problem || cents === undefined) return;

    const org = this.store.organizationId();
    const pipeline_id = this.store.pipelineId();
    this.sending.set(true);
    try {
      let contact = this.existing();
      if (!contact) {
        const [found] = await this.api.findByPhone(org, phone);
        if (found && normalize(found.name) !== normalize(name)) {
          this.existing.set(found);
          return;
        }
        contact = found ?? (await this.api.createContact(org, name.trim(), phone));
      }
      const created = await this.api.createOpportunity(org, {
        request_id: this.requestId,
        contact_id: contact.id,
        pipeline_id,
        title: title.trim(),
        value_cents: cents,
      });
      this.closed.emit();
      await this.store.created(created);
    } catch (error) {
      const failure = toApiError(error);
      if (failure.status === 409 && failure.field === 'request_id') {
        // A tentativa anterior chegou ao servidor, só a resposta se perdeu.
        this.closed.emit();
        await this.store.refresh();
        return;
      }
      this.error.set(failure.message);
    } finally {
      this.sending.set(false);
    }
  }
}
