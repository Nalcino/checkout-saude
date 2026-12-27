import { DOCUMENT } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { NavigationError, Router } from '@angular/router';
import { reloadWhenOutdated } from './app.config';

describe('versão antiga aberta depois de um deploy', () => {
  it.each([
    [true, 1],
    [false, 0],
  ])('já navegou: %s, recarrega %i vez', (navigated, times) => {
    const assign = vi.fn();
    const run = (work: () => void) =>
      TestBed.configureTestingModule({
        providers: [{ provide: Router, useValue: { navigated } }],
      }).runInInjectionContext(work);
    TestBed.overrideProvider(DOCUMENT, { useValue: { location: { assign } } });
    run(() => reloadWhenOutdated(new NavigationError(1, '/entrar', new Error('chunk'))));
    expect(assign).toHaveBeenCalledTimes(times);
    if (times) expect(assign).toHaveBeenCalledWith('/entrar');
  });
});
