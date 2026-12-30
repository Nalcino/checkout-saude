import { DestroyRef, inject } from '@angular/core';

const IDLE = 10 * 60_000;

/**
 * Repete enquanto alguém usa a página. Com a aba escondida ou ninguém mexendo, para: consultar
 * sem fim manteria aberta uma sessão que deveria cair por falta de uso.
 */
export function poll(work: () => void, every: number): void {
  let used = Date.now();
  const touch = () => {
    const idle = Date.now() - used >= IDLE;
    used = Date.now();
    if (idle) work();
  };
  // Voltar para a aba também é uso, e quem volta quer ver o que mudou.
  const back = () => {
    if (document.hidden) return;
    used = Date.now();
    work();
  };
  const events = ['pointerdown', 'keydown'] as const;
  events.forEach((name) => document.addEventListener(name, touch));
  document.addEventListener('visibilitychange', back);
  const timer = setInterval(() => {
    if (!document.hidden && Date.now() - used < IDLE) work();
  }, every);
  inject(DestroyRef).onDestroy(() => {
    clearInterval(timer);
    events.forEach((name) => document.removeEventListener(name, touch));
    document.removeEventListener('visibilitychange', back);
  });
}
