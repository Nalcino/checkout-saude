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

## Outras proteções

| Risco | Proteção |
|---|---|
| Gestor assumir a conta de um superadministrador | Cada perfil só alcança os que pode gerenciar; o restante responde `404`. |
| Vazamento do banco | Senhas em Argon2id e tokens só como hash. Dados pessoais de contatos usarão `EncryptedText`. |
| Adivinhar senhas | Bloqueio por 15 minutos: 5 erros por e-mail e IP, 30 por IP, 50 por e-mail. Resposta igual para e-mail inexistente. |
| Roubo de sessão | Cookie `HttpOnly`, `Secure` e `SameSite=Strict`. Expira com 1 h sem uso ou 12 h no total. |
| Ação forjada por outro site (CSRF) | Cabeçalho obrigatório que outro site não consegue enviar, além do `SameSite`. |
| Dados em logs e erros | Erros de validação não repetem o que foi enviado, e erros do banco omitem os parâmetros. |
| Alteração do histórico | O usuário da API no banco não altera a auditoria, não apaga contas nem clínicas e não muda tabelas. |
| Dependência vulnerável ou segredo no Git | `pip-audit` e `gitleaks` no CI, Dependabot e versões travadas. |

## Obrigatório antes de usar dados reais

- [ ] Segundo fator (TOTP) para superadministrador, gestor e operador
- [ ] HTTPS, `FORWARDED_ALLOW_IPS` com o IP do proxy e limite de requisições no nginx. Sem o IP do proxy, todos dividem o mesmo limite de login.
- [ ] Backup automático com restauração testada e cópia da chave de cifragem fora do servidor
- [ ] Autorização de contato, prazo de retenção e exclusão a pedido (LGPD), validados por advogado
- [ ] Alertas de erro e de falhas de login

## Etapas do MVP

- [x] 1. Clínicas, usuários e perfis, com isolamento
- [ ] 2. Contatos, funis e oportunidades
- [ ] 3. Tarefas e histórico
- [ ] 4. Importação por CSV e webhook de leads
- [ ] 5. Dashboard básico
- [ ] 6. Telas em Angular, em paralelo a partir da etapa 2
