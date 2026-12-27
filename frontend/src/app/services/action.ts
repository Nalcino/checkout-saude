import { signal } from '@angular/core';
import { toApiError } from './api-error';

/** Uma alteração por vez, com o resultado para mostrar na página. */
export class Action {
  readonly busy = signal(false);
  readonly error = signal('');
  readonly status = signal('');

  /** Executa e guarda a mensagem devolvida. Responde se deu certo. */
  async run(work: () => Promise<string>): Promise<boolean> {
    if (this.busy()) return false;
    this.clear();
    this.busy.set(true);
    try {
      this.status.set(await work());
      return true;
    } catch (error) {
      this.error.set(toApiError(error).message);
      return false;
    } finally {
      this.busy.set(false);
    }
  }

  clear(): void {
    this.error.set('');
    this.status.set('');
  }
}
