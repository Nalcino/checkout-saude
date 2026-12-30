# Google Agenda

Liga a agenda de cada profissional ao CRM. Está pronto no ambiente local e testado com um Google simulado. Ainda não foi usado com uma conta real.

## Como funciona

1. Em **Agenda > Profissionais**, a gestão clica em **Conectar Google Agenda**. Aparece um link, para abrir na hora ou enviar ao profissional, que não precisa de conta no CRM.
2. O profissional entra na conta dele, no site do Google, e autoriza. O CRM nunca vê a senha.
3. De volta, escolhe a agenda em que ficam os compromissos dele.

- **Do Google para o CRM:** os horários ocupados aparecem como "Ocupado" e não aceitam consulta. A tela pode levar cerca de um minuto para mostrar uma mudança. Ao marcar, o CRM consulta o Google na hora.
- **Do CRM para o Google:** o CRM cria uma agenda "ANX · nome da clínica" na conta do profissional e mantém nela as consultas marcadas, remarcadas e desmarcadas. Mudar um evento por lá não muda o CRM.
- **Se o Google estiver fora do ar,** o CRM não marca com aquele profissional, porque poderia haver outro compromisso. Desmarcar e registrar presença continuam funcionando, e o Google é atualizado depois, quando alguém abrir a agenda.
- **Se a autorização acabar,** a tela avisa e pede para conectar de novo. Até lá é possível marcar, sem conferir o Google.
- **Desconectar** apaga a autorização aqui e a encerra no Google. As consultas já enviadas continuam na conta do profissional.

## Regras de segurança

- Três permissões, as menores que servem: [ver ocupado ou livre](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query), [listar as agendas](https://developers.google.com/workspace/calendar/api/v3/reference/calendarList/list) e [mexer só nas agendas que o CRM criar](https://developers.google.com/workspace/calendar/api/auth). O CRM não recebe títulos nem detalhes de compromissos.
- O evento enviado leva o primeiro nome da pessoa e o link do card. Sem sobrenome, telefone ou procedimento.
- A autorização, a agenda escolhida e o nome dela ficam cifrados. Só a gestão vê o nome da agenda, que pode ser um e-mail.
- O link vale uma vez, por 72 horas, e o banco guarda só o hash. O código vai depois do `#` e não chega aos logs.
- A volta do Google só é aceita no navegador que começou (cookie `HttpOnly`, com PKCE), por 15 minutos. O endereço da volta fica fora do log.
- Quem abre o link só alcança a linha dele: o próprio banco limita. Uma autorização sem agenda escolhida é apagada e encerrada na próxima vez que alguém abrir a agenda da clínica.
- Conectar, desconectar e perder a autorização ficam na auditoria.

## Limites conhecidos

- Um profissional que atende em duas clínicas conecta cada uma em separado, e uma não vê as consultas da outra. Com a mesma conta Google, **desconectar uma encerra as duas**, porque o Google [cancela a autorização do projeto inteiro](https://developers.google.com/identity/protocols/oauth2/native-app). A outra aparece como "Conecte de novo".
- Só uma agenda por profissional é consultada.

## Ligar de verdade

Exige o CRM em um endereço HTTPS. Ainda não foi feito por nós: confira os nomes nas telas do Google.

1. Criar o projeto da ANX no Google Cloud e ligar a **Google Calendar API**.
2. Configurar a tela de consentimento com as três permissões. Enquanto ela estiver em teste, [a autorização vence em 7 dias](https://support.google.com/cloud/answer/15549945).
3. Criar uma credencial OAuth do tipo **aplicativo da Web**, com o endereço de retorno `https://ENDEREÇO/conectar-agenda/retorno`.
4. No servidor, preencher no `.env`, que fica fora do Git:

   | Variável | O que é |
   |---|---|
   | `GOOGLE_CLIENT_ID` | Código da credencial |
   | `GOOGLE_CLIENT_SECRET` | Segredo da credencial |
   | `PUBLIC_URL` | `https://ENDEREÇO`, sem barra no fim |

5. Testar com uma conta criada para isso, antes da primeira clínica.

## Etapas

- [x] Conectar, escolher a agenda e desconectar, pela tela
- [x] Horários ocupados e consultas nos dois sentidos
- [ ] Servidor de produção: as variáveis acima, a saída da API só para `oauth2.googleapis.com` e `www.googleapis.com`, e `/conectar-agenda` e `/api/google` sem o código por e-mail da Cloudflare
- [ ] Projeto no Google Cloud e verificação do aplicativo, se o Google exigir
- [ ] Teste com uma conta de verdade
