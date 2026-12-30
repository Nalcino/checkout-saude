# Meta Lead Ads

Traz para o funil quem preenche um formulário de anúncio no Facebook ou no Instagram. Está pronto no ambiente local e testado com uma Meta simulada. Ainda não recebeu nenhum lead real.

## Como funciona

1. A pessoa envia o formulário. A Meta avisa o CRM em `/api/meta/events`, só com os números da página e do lead.
2. O CRM confere a assinatura, descobre a clínica pela página e busca os dados do lead na Meta.
3. O lead entra no funil escolhido, é dividido entre os operadores e abre a tarefa "Fazer o primeiro contato". Os 20 minutos contam de quando a pessoa enviou o formulário.

- O nome do formulário vira o interesse do card. Dê a ele o nome do procedimento.
- Campanha, anúncio e as demais respostas ficam no histórico do card.
- Quem já está em aberto no funil não ganha outro card: aparece a tarefa "Retornar".
- Só entra quem tem telefone do Brasil ou e-mail válido. Os outros são contados na tela.
- **Autorização de contato:** preencher o formulário não basta para registrá-la. O nome da pergunta ou da caixa precisa ter "autoriz" e "contat", como em "Você autoriza contato pelo WhatsApp?", e a resposta precisa começar com "Sim". "Não" vira recusa, e a caixa em branco deixa sem registro.
- **Se algo falhar,** a Meta reenvia o aviso por até 36 horas. Depois disso, **Buscar leads dos últimos 7 dias**, em **Entrada de leads**, traz o que faltou, sem duplicar.

A Meta [proíbe perguntar sobre saúde](https://transparency.meta.com/policies/ad-standards/objectionable-content/privacy-violations-personal-attributes/) no formulário sem autorização prévia dela.

## Regras de segurança

- Todo aviso precisa da assinatura feita com o segredo do aplicativo, conferida no corpo exato antes de ler qualquer coisa.
- Cada página pertence a uma clínica só, e o banco garante isso. O número da página é público, por isso não serve como credencial em nenhuma entrada.
- Existe uma chave só, a do usuário do sistema da ANX, e ela fica no servidor. Nenhuma chave vai para o banco, para a tela ou para os endereços das chamadas. **Ela alcança as páginas de todas as clínicas:** se vazar, revogue no Gerenciador de Negócios e gere outra.
- Cada chamada à Meta leva a prova do segredo (`appsecret_proof`). Para uma chave vazada não servir sozinha, ligue **Exigir prova do segredo** no aplicativo.
- Ligar, desligar e buscar leads fica na auditoria, sem dados pessoais. Só a gestão tem acesso.

## Ligar de verdade

Exige o CRM em um endereço HTTPS. Os passos seguem a documentação da Meta e ainda não foram feitos por nós: confira os nomes nas telas dela.

1. Verificar a empresa ANX no Gerenciador de Negócios e criar o aplicativo.
2. Pedir na análise do aplicativo: `leads_retrieval`, `pages_manage_ads`, `pages_manage_metadata`, `pages_show_list`, `pages_read_engagement` e `ads_management`.
3. Criar um usuário do sistema e gerar a chave dele com essas permissões.
4. No servidor, preencher as quatro variáveis no `.env`, que fica fora do Git:

   | Variável | O que é |
   |---|---|
   | `META_APP_ID` | Número do aplicativo |
   | `META_APP_SECRET` | Segredo do aplicativo |
   | `META_VERIFY_TOKEN` | Texto aleatório criado por nós: `openssl rand -hex 32` |
   | `META_TOKEN` | Chave do usuário do sistema |

5. No aplicativo, em Webhooks, escolher o objeto **Page**, assinar o campo `leadgen` e informar `https://ENDEREÇO/api/meta/events` com o `META_VERIFY_TOKEN`.
6. A clínica compartilha a página com a ANX, e a ANX a atribui ao usuário do sistema, com acesso aos leads.
7. No CRM, em **Entrada de leads**, escolher a página e o funil.
8. Conferir com a [ferramenta de teste da Meta](https://developers.facebook.com/tools/lead-ads-testing). Personalize o lead com um telefone válido: o padrão dela vem com textos fictícios e não entra.

## Etapas

- [x] Ligar a página da clínica, pela tela
- [x] Receber os avisos e buscar os leads
- [x] Recuperar os que faltaram, pelo botão
- [ ] Servidor de produção: as variáveis `META_`, a saída da API só para `graph.facebook.com` e `/api/meta/events` sem o código por e-mail da Cloudflare
- [ ] Recuperação automática todos os dias
- [ ] Verificação da empresa e análise do aplicativo na Meta
- [ ] Teste com uma página de verdade
