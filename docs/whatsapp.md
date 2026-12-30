# WhatsApp

A conexão, o recebimento e o envio de textos funcionam no ambiente local, testados com uma Evolution simulada. Falta o teste com um número de verdade. A integração usa a [Evolution API](https://github.com/evolution-foundation/evolution-api), que fica entre o CRM e o WhatsApp.

## Dois modos de conexão

A Evolution API não simula a API oficial. Ela oferece dois caminhos:

| | Baileys (QR code) | API oficial da Meta |
|---|---|---|
| Como funciona | Imita o WhatsApp Web em um número comum | Usa a WhatsApp Cloud API, pela mesma Evolution |
| Permitido pelo WhatsApp | Não. O número pode ser banido sem aviso | Sim |
| Exige | Um celular para ler o QR code | Empresa verificada na Meta e modelos de mensagem aprovados |
| Custo por mensagem | Nenhum | Tabela da Meta, por categoria |

**Baileys fica restrito ao desenvolvimento, com um número só de teste.** Com clínicas e pacientes reais, só a API oficial: um banimento cortaria o contato da clínica com todos os pacientes.

Só `api/app/gateway/` conhece o formato da Evolution. Trocar o modo ou o fornecedor não muda o quadro nem as conversas gravadas.

## Conectar um número de teste

1. Rode `make whatsapp`. A Evolution sobe em uma rede separada, com uma chave aleatória no `.env`.
2. Abra <http://localhost:8080/manager/login> e ative a licença. O servidor é `http://localhost:8080`, e a chave é a `EVOLUTION_KEY` do `.env`.
3. Rode `make whatsapp-key` para trocar a chave. **Não pule:** até a licença ser ativada, a Evolution envia a chave em uso ao fornecedor.
4. No CRM, abra **Entrada de leads**, escolha a clínica e conecte pelo QR code.

`make down` desliga tudo e mantém a sessão do número. Para encerrá-la, use **Desconectar número**.

## Como funciona

- Quem escreve pela primeira vez vira contato e abre um card, dividido entre os operadores escolhidos.
- Quem já tem um card aberto, ou comprou nos últimos 90 dias, continua nele, com a tarefa "Responder no WhatsApp". Responder conclui a tarefa e assume o card sem dono.
- O prazo para responder é de 20 minutos, contado da primeira mensagem sem resposta, a qualquer hora. No card, a caixa fica verde até 10 minutos, amarela até 20 e vermelha depois. Responder pela tela ou pelo celular para o relógio; um envio que falha, não. As respostas automáticas do WhatsApp Business também contam como resposta.
- Quem entra por **Nova oportunidade** ou pelo site tem o mesmo prazo, na tarefa "Fazer o primeiro contato", contado da criação do card. Atribuir a um operador não renova o prazo. Os contatos importados por planilha não têm prazo. Quem fala com a pessoa por telefone conclui a tarefa no card.
- O quadro se atualiza a cada 15 segundos, e a conversa aberta, a cada 10. Com a aba escondida ou 10 minutos sem uso, a atualização para e volta quando alguém usa a página.
- O sinal no cabeçalho mostra se o número está no ar: verde, vermelho quando caiu, cinza se a clínica não tem número conectado. Confere a cada 30 segundos.
- O que a clínica escreve pelo celular também aparece, se a pessoa já for um contato.
- Só é possível escrever para quem autorizou o contato ou já escreveu para a clínica, e nunca para quem recusou.

**Ainda não entram:** arquivos (a tela só avisa que existem), grupos, edições, mensagens apagadas, números do exterior e de quem esconde o telefone. Dos dois últimos, a tela mostra a quantidade.

## Regras de segurança

- A sessão do WhatsApp dá acesso total às conversas do número. A Evolution tem banco próprio, não alcança o do CRM e, no ambiente local, só abre a porta para este computador.
- Versão fixa pelo conteúdo da imagem (2.4.0). As anteriores têm uma falha conhecida em `/metrics` (CVE-2026-91997), que fica desligado.
- A Evolution não grava mensagens, contatos nem conversas: a cópia é a do CRM, cifrada. Por isso, ela não consegue reenviar uma mensagem que o celular de destino não conseguiu decifrar.
- A telemetria opcional fica desligada. A licença ainda informa ao fornecedor a versão, o tempo no ar e a quantidade de mensagens, sem o conteúdo.
- O log fica só com avisos e erros: nos outros níveis, a Evolution imprime o QR code.
- Cada clínica tem um código próprio para receber mensagens, trocado a cada conexão. O endereço que as recebe não é acessível de fora.
- O texto não pode ser alterado nem apagado pela API. Quem abre uma conversa, vê o QR code ou envia mensagem fica na auditoria, sem o conteúdo.
- Cada clínica envia até 30 mensagens por minuto. Não há disparo em massa.
- O perfil da clínica não lê as conversas.

## Licença

A versão 2.4.0 exige ativar uma licença, que faz consultas periódicas ao fornecedor. O uso comercial é permitido, mas o sistema precisa mostrar aos administradores que usa a Evolution API.

## Etapas

- [x] Ambiente local isolado
- [x] Conectar um número por clínica, pela tela
- [x] Receber mensagens e abrir o card no funil
- [x] Conversa dentro do card, com envio pelo operador
- [ ] Teste com um número de verdade
- [ ] Ver imagens, áudios e documentos na tela
- [ ] API oficial da Meta, antes do primeiro paciente real. O servidor de produção não inclui a Evolution até lá
