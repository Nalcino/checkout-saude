import { Routes } from '@angular/router';
import { signedIn } from './services/session';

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
  { path: '**', redirectTo: '' },
];
