import { Routes } from '@angular/router';
import { signedIn, staffOnly } from './services/session';

export const routes: Routes = [
  {
    path: 'entrar',
    title: 'Entrar · ANX',
    loadComponent: () => import('./pages/login-page/login-page').then((m) => m.LoginPage),
  },
  {
    path: 'convite',
    title: 'Criar senha · ANX',
    loadComponent: () => import('./pages/invite-page/invite-page').then((m) => m.InvitePage),
  },
  {
    path: '',
    pathMatch: 'full',
    title: 'Funil · ANX',
    canActivate: [signedIn],
    loadComponent: () => import('./pages/board-page/board-page').then((m) => m.BoardPage),
  },
  {
    path: 'leads',
    title: 'Entrada de leads · ANX',
    canActivate: [staffOnly],
    loadComponent: () => import('./pages/leads-page/leads-page').then((m) => m.LeadsPage),
  },
  {
    path: 'clinicas',
    title: 'Clínicas · ANX',
    canActivate: [staffOnly],
    loadComponent: () =>
      import('./pages/organizations-page/organizations-page').then((m) => m.OrganizationsPage),
  },
  {
    path: 'usuarios',
    title: 'Usuários · ANX',
    canActivate: [staffOnly],
    loadComponent: () => import('./pages/accounts-page/accounts-page').then((m) => m.AccountsPage),
  },
  { path: '**', redirectTo: '' },
];
