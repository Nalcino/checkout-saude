# Arquitetura

```
Navegador ──> Angular (nginx) ──/api──> FastAPI ──> PostgreSQL
                                           └──────> gateway de pagamento (próxima etapa)
```

Tela e API ficam na mesma origem, atrás do nginx. Por isso não há CORS, e o cookie de sessão pode ser `SameSite=Strict`.

## Decisões

| Decisão | Motivo |
|---|---|
| **PostgreSQL**, não um banco de documentos | Profissional, seller, cobrança e comissão são relacionados e mudam juntos. Transações, chaves estrangeiras e `CHECK` impedem estados inválidos mesmo se o código errar. |
| **Um serviço só**, em camadas | Uma pessoa mantém. Separar em microsserviços agora só acrescentaria deploy e falhas de rede. |
| **Sessão no servidor**, não JWT | Logout, troca de senha e desativação cortam o acesso na hora. Um JWT continuaria válido até expirar. |
| **Sem cadastro aberto** | O administrador cria as contas e envia um convite. |
| **Centavos e pontos-base inteiros** | `float` erra centavos. 500 pontos-base = 5%. |
| **Comissão copiada para a cobrança** | Mudar o contrato do profissional não altera vendas antigas. |
| **Seller vinculado à cobrança** | Hoje há um só, mas um segundo não verá os pacientes do primeiro. |

## Segurança já implementada

| Risco | Proteção |
|---|---|
| Vazamento do banco | Nome, contato, procedimento e itens cifrados pela aplicação. Senhas em Argon2id. Tokens guardados só como hash. |
| Ver a cobrança de outra pessoa | O filtro por dono fica no repositório, em toda consulta. Cobrança alheia responde `404`. |
| Adivinhar senhas | Bloqueio por 15 minutos: 5 erros por e-mail e IP, 30 por IP, 50 por e-mail. Resposta igual para e-mail inexistente. |
| Roubo de sessão | Cookie `HttpOnly`, `Secure` e `SameSite=Strict`. Expira com 1 h sem uso ou 12 h no total. |
| Ação forjada por outro site (CSRF) | Cabeçalho obrigatório que outro site não consegue enviar, além do `SameSite`. |
| Dados em logs e erros | Erros de validação não repetem o que foi enviado, e erros do banco omitem os parâmetros. |
| API invadida | O usuário dela no banco não apaga cobranças, não altera a auditoria e não muda tabelas. |
| Dependência vulnerável ou segredo no Git | `pip-audit` e `gitleaks` no CI, Dependabot e versões travadas. |

O administrador não vê cobranças nem pacientes. Leituras e alterações de cobranças ficam na auditoria.

**Consequência da cifragem:** o banco não consegue buscar por nome de paciente, então a busca precisa ser feita na tela, sobre a lista carregada. Perder a chave torna os dados ilegíveis. Para trocá-la, ponha a nova na frente em `ENCRYPTION_KEYS` e mantenha a antiga até regravar os dados.

## Obrigatório antes de usar pacientes reais

- [ ] Segundo fator (TOTP) para administrador e seller, que têm o acesso mais amplo
- [ ] HTTPS, `FORWARDED_ALLOW_IPS` com o IP do proxy e limite de requisições no nginx. Sem o IP do proxy, todos dividem o mesmo limite de login.
- [ ] Backup automático com restauração testada e cópia da chave de cifragem fora do servidor
- [ ] Texto do consentimento e prazo de retenção validados por advogado. Falta a exclusão a pedido do paciente (LGPD).
- [ ] Alertas de erro e de falhas de login
- [ ] Trocar o seller de um profissional: ainda não há rota para isso

## Próximas etapas

1. Angular com login e as visões do profissional e do seller
2. Segundo fator
3. Link do paciente e gateway de pagamento. O cartão é digitado na página do gateway e nunca passa pela nossa API. O status "paga" só muda por webhook com assinatura verificada e tratamento de repetição.
4. Hospedagem e deploy automático da `main`
