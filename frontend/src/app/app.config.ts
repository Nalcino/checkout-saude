import { DOCUMENT } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { ApplicationConfig, inject, provideBrowserGlobalErrorListeners } from '@angular/core';
import {
  NavigationError,
  Router,
  provideRouter,
  withComponentInputBinding,
  withNavigationErrorHandler,
} from '@angular/router';
import { routes } from './app.routes';
import { apiInterceptor } from './services/session';

/**
 * Depois de um deploy, uma página já aberta pede arquivos da versão antiga, que não existem mais.
 * Carregar o endereço do zero traz a versão nova. Só vale para quem já navegou: se a primeira
 * abertura falhar, recarregar entraria em repetição.
 */
export function reloadWhenOutdated(error: NavigationError): void {
  if (inject(Router).navigated) inject(DOCUMENT).location.assign(error.url);
}

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideHttpClient(withInterceptors([apiInterceptor])),
    provideRouter(
      routes,
      withComponentInputBinding(),
      withNavigationErrorHandler(reloadWhenOutdated),
    ),
  ],
};
