import { HttpErrorResponse } from '@angular/common/http';

export interface ApiError {
  status: number;
  field: string | null;
  message: string;
}

export function toApiError(error: unknown): ApiError {
  const status = error instanceof HttpErrorResponse ? error.status : 0;
  const first = error instanceof HttpErrorResponse ? error.error?.errors?.[0] : undefined;
  if (typeof first?.message === 'string') {
    return { status, field: first.field ?? null, message: first.message };
  }
  const message = 'Não foi possível falar com o servidor. Tente de novo.';
  return { status, field: null, message };
}
