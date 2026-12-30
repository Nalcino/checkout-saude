# Arquitetura

```
Navegador ──> Angular (nginx) ──/api──> FastAPI ──> PostgreSQL
```

Tela e API ficam na mesma origem, atrás do nginx. Por isso não há CORS, e o cookie de sessão pode ser `SameSite=Strict`.

## Decisões

| Decisão | Motivo |
|---|---|
| **PostgreSQL**, não um banco de documentos | Clínicas, usuários, contatos e oportunidades são relacionados e mudam juntos. O próprio banco também garante o isolamento. |
| **Um serviço só**, em camadas | Uma pessoa mantém. Separar em microsserviços agora só acrescentaria deploy e falhas de rede. |
| **Um banco para todas as clínicas**, com isolamento por linha | Um banco por clínica multiplicaria custo, backup e migrations, e dificultaria os indicadores gerais. |
| **Sessão no servidor**, não JWT | Logout, troca de senha e desativação cortam o acesso na hora. |
| **Sem cadastro aberto** | A gestão cria as contas e envia um convite. |

## Isolamento entre clínicas

São duas barreiras independentes:

1. **Na API:** cada rota exige um perfil. Clínica sem acesso responde `404`, igual a uma que não existe.
2. **No PostgreSQL (Row Level Security):** ao autenticar, a API informa ao banco quem está agindo (`set_actor`). As políticas da migration `0002` filtram as linhas mesmo que uma consulta esqueça o `WHERE`. Sem essa informação, nada aparece.

O filtro do banco protege contra erro de programação. Ele não protege se alguém controlar a própria API, porque é ela quem informa o usuário.

**Ao criar uma tabela com dados de clínica:** inclua `organization_id`, ative o RLS e use a política `organization_id IN (SELECT id FROM organizations)`. Um teste falha se a tabela ficar sem política.

Além disso, as chaves estrangeiras incluem `organization_id`. O banco recusa, por exemplo, uma oportunidade de uma clínica apontando para o contato de outra.

## Contatos e busca

- **Telefone e e-mail** são achados por um índice HMAC (`SEARCH_KEY`), sem decifrar nada. O índice inclui a clínica, então o mesmo telefone em duas clínicas não pode ser cruzado.
- **Nome** é procurado decifrando os nomes da clínica na API, porque o banco não lê texto cifrado. Serve para dezenas de milhares de contatos por clínica; acima disso, precisa de outra solução.
- **A busca vai no corpo da requisição**, para dados pessoais não aparecerem em logs de acesso.
- **O telefone é único por clínica.** Trocar a `SEARCH_KEY` exige recalcular os índices.

## Funis e oportunidades

- Toda clínica nova começa com três funis e motivos de perda, todos editáveis pela gestão.
- Chegar a uma etapa de ganho fecha a oportunidade. Uma perda exige motivo e guarda a etapa em que aconteceu.
- Uma etapa só sai do funil sem oportunidades abertas. Ela fica inativa, para preservar o histórico.
- A tela envia o funil inteiro ao salvar, junto com o que viu ao abrir (`seen`). Se outra pessoa mudou o funil nesse meio-tempo, a API responde `409` em vez de apagar a mudança.
- Reordenar as etapas muda também a leitura dos indicadores antigos, que seguem a ordem atual do funil.
- Ao mover, a tela informa a etapa de origem. Se outra pessoa já moveu o card, a API responde `409` em vez de sobrescrever.
- O operador vê o funil inteiro da clínica, mas só altera o que é dele ou está sem responsável. Alterar um sem responsável é assumi-lo.
- A gestão atribui qualquer oportunidade a um operador ativo da clínica. O operador só assume uma sem responsável ou devolve a própria.
- O histórico guarda de quem para quem passou a oportunidade e o interesse e o valor de antes e de depois. Comissões e indicadores dependem disso.
- `opportunity_events` só cresce, e é a base dos indicadores de conversão.

## Tarefas e anotações

- **A tarefa é da oportunidade.** O responsável é o do card: transferir o card transfere as tarefas, e as permissões são as mesmas.
- **A próxima ação** é a tarefa pendente que vence primeiro.
- Uma oportunidade perdida esconde as tarefas pendentes. Ao reabrir, elas voltam.
- Tarefas não são apagadas: são concluídas, e a conclusão pode ser desfeita. Cada passo vai para o histórico.
- Anotações não podem ser editadas nem apagadas. **O cliente da clínica também as lê.**
- As datas são gravadas com fuso e exibidas no horário de quem usa.

## Agenda

- **A consulta é da oportunidade**, com as permissões dela. O cliente da clínica vê a agenda e não altera.
- **O banco impede dois pacientes no mesmo horário** do profissional (`ex_appointments_professional`). Faltas e consultas desmarcadas liberam o horário.
- **Cada oportunidade tem no máximo uma consulta por acontecer.** Remarcar muda essa consulta. Depois de uma falta, marcar de novo cria outra, para a falta continuar nos indicadores.
- **O card segue a consulta** pela marca da etapa (`stages.appointment`), nunca pelo nome dela. Um card que já avançou não volta por causa de um retorno, e uma venda não se desfaz.
- **Falta e desmarcação** tiram o card das etapas de consulta e criam a tarefa "Remarcar a consulta", com prazo de uma hora. Marcar cria "Ligar para confirmar a consulta" para 24 horas antes.
- **Passado o horário, só resta dizer se a pessoa foi.** Remarcar ou desmarcar esconderia uma falta. Presença e falta podem ser corrigidas entre si.
- Ao mudar uma consulta, a tela informa o horário que mostrava (`seen_at`). Se outra pessoa já remarcou, a API responde `409`.
- Perder a oportunidade desmarca a consulta. Profissionais não são contas: não entram no sistema.
- **O Google Agenda do profissional é opcional.** Conectado, os horários ocupados nele recusam a marcação, e as consultas aparecem na conta dele. Detalhes em [google-agenda.md](google-agenda.md).

## Entrada de leads

Há dois caminhos, com as mesmas regras: a planilha e as integrações.

- **Ninguém é duplicado.** Quem já tem uma oportunidade aberta no funil não ganha outra. Importar a mesma planilha duas vezes não muda nada.
- **O cadastro existente não é alterado**, exceto pela autorização de contato.
- **Uma recusa de contato só é desfeita por uma pessoa**, na tela. Planilha e integração nunca a revertem.
- Toda autorização guarda a data e a origem. Toda oportunidade guarda por onde chegou.

**Distribuição.** Na planilha e em cada integração, a gestão marca entre quais operadores os leads novos são divididos, em rodízio. Sem ninguém marcado, entram sem responsável.

- Só conta quem ganhou uma oportunidade nova. Linhas com erro e contatos que já estavam no funil não gastam a vez nem trocam de responsável.
- Só operadores ativos da clínica recebem. Uma conta desativada é pulada e volta à fila se for reativada. Quem perde o acesso à clínica sai da fila.
- Se ninguém da fila puder receber, o lead da integração entra sem responsável, para nunca se perder.
- Na planilha, a tela envia a fila já na vez certa a cada lote. Na integração, `lead_source_owners` guarda quem recebeu por último.
- O histórico registra "De ninguém para Fulano", em nome de quem importou ou como entrada automática.

**Planilha.** O navegador lê o CSV e envia lotes de até 100 linhas. O arquivo inteiro não chega ao servidor, e uma falha no meio pode ser retomada. Só a gestão importa.

**Integrações.** Cada sistema recebe um código próprio, exibido uma vez e guardado como hash:

```
POST /api/leads
Authorization: Bearer CÓDIGO

{"name": "Maria Souza", "phone": "11 95555-0100", "title": "Clareamento", "consent": true, "external_id": "123"}
```

- `202`: recebido. A resposta não diz se a pessoa já era cadastrada.
- `400`: algum campo é inválido. `401`: código inválido, desativado ou de clínica desativada. `429`: mais de 120 leads em um minuto.
- Reenviar o mesmo `external_id` não duplica. Sem telefone, o e-mail identifica a pessoa.
- `consent: false` registra uma recusa. Omita o campo se o formulário não pergunta.
- Quem já está no funil gera uma tarefa "Retornar", para o novo contato não passar despercebido.
- O código fica no servidor de quem envia, nunca no código de uma página.
- O código só abre esta rota, e o próprio banco (migration `0005`) limita o que ele enxerga à clínica dele.

## Tela

- **Mesma origem:** o nginx entrega o Angular e repassa `/api` para a API. Não há CORS.
- **As permissões são da API.** A tela só esconde o que a API recusaria.
- **Dados pessoais ficam só na memória da página.** Nada vai para `localStorage`, e a URL só leva ids: da clínica, do funil e, vindo da agenda, do card.
- **O código do convite vai depois do `#` no link** (`/convite#código`). O navegador não envia essa parte ao servidor, então ela não chega aos logs, e a página a tira do endereço ao abrir.
- **O convite aparece uma única vez**, para quem o gerou. O banco guarda só o hash.
- **Uma alteração recusada recarrega o quadro**, para mostrar a posição real do card.
- **Reenviar o formulário não duplica:** todas as tentativas levam o mesmo `request_id`.

## Outras proteções

| Risco | Proteção |
|---|---|
| Gestor assumir a conta de um superadministrador | Cada perfil só alcança os que pode gerenciar; o restante responde `404`. |
| Vazamento do banco | Senhas em Argon2id e tokens só como hash. Nome, telefone, e-mail, título da oportunidade, tarefas e anotações são cifrados pela aplicação. |
| Adivinhar senhas | Bloqueio por 15 minutos: 5 erros por e-mail e IP, 30 por IP, 50 por e-mail. Resposta igual para e-mail inexistente. Mínimo de 12 caracteres, sem as combinações mais comuns. |
| Alguém ler ou enviar mensagens pelo WhatsApp da clínica | Evolution em rede separada, com chave própria. Conversas cifradas e fora do alcance de outras clínicas. Detalhes em [whatsapp.md](whatsapp.md). |
| Criar leads falsos pela entrada da Meta | Só vale o aviso assinado com o segredo do aplicativo, e cada página pertence a uma clínica. Detalhes em [meta-lead-ads.md](meta-lead-ads.md). |
| Usar a agenda Google de um profissional | Permissões mínimas, autorização cifrada, link de uso único e volta presa ao navegador que começou. Detalhes em [google-agenda.md](google-agenda.md). |
| Derrubar a API com uma rajada de logins | Cada IP é atendido uma tentativa por vez, e só 3 senhas são calculadas ao mesmo tempo. Cada cálculo ocupa 64 MB. |
| Roubo de sessão | Cookie `HttpOnly`, `Secure` e `SameSite=Strict`. Expira com 1 h sem uso ou 12 h no total. |
| Ação forjada por outro site (CSRF) | Cabeçalho obrigatório que outro site não consegue enviar, além do `SameSite`. |
| Script malicioso na tela (XSS) | O Angular trata textos como texto, a CSP só aceita script do próprio site, e a sessão fica fora do alcance do JavaScript. |
| Dados em logs e erros | Erros de validação não repetem o que foi enviado, e erros do banco omitem os parâmetros. |
| Alteração do histórico | O usuário da API no banco não altera a auditoria, não apaga contas nem clínicas e não muda tabelas. |
| Acesso direto ao servidor | Nenhuma porta do sistema é publicada. O tunnel só alcança a tela, e a tela, a API e o banco não têm saída para a internet. |
| Dependência vulnerável ou segredo no Git | `pip-audit`, `npm audit` e `gitleaks` no CI, Dependabot e versões travadas. |

## Obrigatório antes de usar dados reais

- [ ] Segundo fator (TOTP) para superadministrador, gestor e operador
- [x] IP real de quem acessa no limite de login e limite de requisições no nginx ([infra/production](../infra/production/README.md))
- [ ] Servidor com HTTPS no ar, com acesso conferido de fora
- [x] Backup diário com restauração testada
- [ ] Cópia automática do backup e da chave de cifragem fora do servidor
- [ ] Autorização de contato, prazo de retenção e exclusão a pedido (LGPD), validados por advogado
- [ ] Alertas de erro e de falhas de login
- [ ] Comando para trocar a chave de cifragem e cifrar de novo o que já existe
- [ ] Exportar e apagar os dados de uma pessoa, a pedido dela
- [ ] Dados da clínica no cadastro: CNPJ, responsável, contato para assuntos de privacidade e contrato
- [ ] Tela para a gestão consultar a auditoria, que hoje só existe no banco

O nome e o e-mail de quem usa o sistema e o nome das clínicas ficam legíveis no banco, porque servem para o login e a ordenação. Os dados dos contatos são cifrados.

## Indicadores

`GET /organizations/{id}/pipelines/{id}/dashboard?start=…&end=…` devolve só totais. Nenhum dado pessoal é lido ou decifrado. É um funil por vez, porque a mesma pessoa em dois funis contaria como dois leads.

| Indicador | Como é contado |
|---|---|
| Leads | Oportunidades criadas no período. |
| Já atendidos | Desses leads, os que alguém moveu, anotou, ganhou, perdeu ou teve uma tarefa concluída. Criar, editar e distribuir não contam. O tempo é a mediana até a primeira dessas ações, em horas corridas. |
| Vendas e valor vendido | Oportunidades ganhas com fechamento no período, mesmo que o lead seja antigo. É o valor negociado, não o recebido. |
| Ticket médio | Valor vendido dividido pelas vendas com valor preenchido. |
| Até onde chegaram | Leads do período que alcançaram a etapa ou passaram dela. Pular conta como passar, e voltar não apaga o avanço. Uma venda desfeita deixa de contar. |
| Origem | Leads do período e quantos deles já viraram venda. |
| Motivos de perda | Oportunidades perdidas no período e ainda perdidas. |
| Equipe | Abertas hoje e vendas do período, pelo responsável atual. Só a gestão recebe. |

Por isso "vendas fechadas" e as vendas da tabela de origem podem ser diferentes: a primeira usa a data da venda, a segunda usa a data de entrada do lead.

## Etapas do MVP

- [x] 1. Clínicas, usuários e perfis, com isolamento
- [x] 2. Contatos, funis e oportunidades (API)
- [x] 3. Tarefas e histórico
- [x] 4. Importação por CSV e webhook de leads
- [x] 5. Dashboard básico
- [ ] 6. Telas em Angular, em paralelo a partir da etapa 2 (prontas: acesso, quadro, tarefas, indicadores, funis e etapas, clínicas, usuários e entrada de leads)
