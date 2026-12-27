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
- Ao mover, a tela informa a etapa de origem. Se outra pessoa já moveu o card, a API responde `409` em vez de sobrescrever.
- O operador vê o funil inteiro da clínica, mas só altera o que é dele ou está sem responsável. Alterar um sem responsável é assumi-lo.
- `opportunity_events` só cresce, e é a base dos indicadores de conversão.

## Tarefas e anotações

- **A tarefa é da oportunidade.** O responsável é o do card: transferir o card transfere as tarefas, e as permissões são as mesmas.
- **A próxima ação** é a tarefa pendente que vence primeiro.
- Uma oportunidade perdida esconde as tarefas pendentes. Ao reabrir, elas voltam.
- Tarefas não são apagadas: são concluídas, e a conclusão pode ser desfeita. Cada passo vai para o histórico.
- Anotações não podem ser editadas nem apagadas. **O cliente da clínica também as lê.**
- As datas são gravadas com fuso e exibidas no horário de quem usa.

## Tela

- **Mesma origem:** o nginx entrega o Angular e repassa `/api` para a API. Não há CORS.
- **As permissões são da API.** A tela só esconde o que a API recusaria.
- **Dados pessoais ficam só na memória da página.** Nada vai para `localStorage`, e a URL só leva os ids da clínica e do funil.
- **Uma alteração recusada recarrega o quadro**, para mostrar a posição real do card.
- **Reenviar o formulário não duplica:** todas as tentativas levam o mesmo `request_id`.

## Outras proteções

| Risco | Proteção |
|---|---|
| Gestor assumir a conta de um superadministrador | Cada perfil só alcança os que pode gerenciar; o restante responde `404`. |
| Vazamento do banco | Senhas em Argon2id e tokens só como hash. Nome, telefone, e-mail, título da oportunidade, tarefas e anotações são cifrados pela aplicação. |
| Adivinhar senhas | Bloqueio por 15 minutos: 5 erros por e-mail e IP, 30 por IP, 50 por e-mail. Resposta igual para e-mail inexistente. |
| Roubo de sessão | Cookie `HttpOnly`, `Secure` e `SameSite=Strict`. Expira com 1 h sem uso ou 12 h no total. |
| Ação forjada por outro site (CSRF) | Cabeçalho obrigatório que outro site não consegue enviar, além do `SameSite`. |
| Script malicioso na tela (XSS) | O Angular trata textos como texto, a CSP só aceita script do próprio site, e a sessão fica fora do alcance do JavaScript. |
| Dados em logs e erros | Erros de validação não repetem o que foi enviado, e erros do banco omitem os parâmetros. |
| Alteração do histórico | O usuário da API no banco não altera a auditoria, não apaga contas nem clínicas e não muda tabelas. |
| Dependência vulnerável ou segredo no Git | `pip-audit`, `npm audit` e `gitleaks` no CI, Dependabot e versões travadas. |

## Obrigatório antes de usar dados reais

- [ ] Segundo fator (TOTP) para superadministrador, gestor e operador
- [ ] HTTPS, `FORWARDED_ALLOW_IPS` com o IP do proxy e limite de requisições no nginx. Sem o IP do proxy, todos dividem o mesmo limite de login.
- [ ] Backup automático com restauração testada e cópia da chave de cifragem fora do servidor
- [ ] Autorização de contato, prazo de retenção e exclusão a pedido (LGPD), validados por advogado
- [ ] Alertas de erro e de falhas de login

## Etapas do MVP

- [x] 1. Clínicas, usuários e perfis, com isolamento
- [x] 2. Contatos, funis e oportunidades (API)
- [x] 3. Tarefas e histórico
- [ ] 4. Importação por CSV e webhook de leads
- [ ] 5. Dashboard básico
- [ ] 6. Telas em Angular, em paralelo a partir da etapa 2 (prontas: acesso, quadro e tarefas)
