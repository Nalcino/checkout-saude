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
    path: 'agenda',
    title: 'Agenda · ANX',
    canActivate: [signedIn],
    loadComponent: () => import('./pages/agenda-page/agenda-page').then((m) => m.AgendaPage),
  },
  {
    path: 'indicadores',
    title: 'Indicadores · ANX',
    canActivate: [signedIn],
    loadComponent: () =>
      import('./pages/dashboard-page/dashboard-page').then((m) => m.DashboardPage),
  },
  {
    path: 'leads',
    title: 'Entrada de leads · ANX',
    canActivate: [staffOnly],
    loadComponent: () => import('./pages/leads-page/leads-page').then((m) => m.LeadsPage),
  },
  {
    path: 'funis',
    title: 'Funis e etapas · ANX',
    canActivate: [staffOnly],
    loadComponent: () =>
      import('./pages/pipelines-page/pipelines-page').then((m) => m.PipelinesPage),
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
