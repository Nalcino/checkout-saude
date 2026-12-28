# Servidor de teste

Coloca o sistema na internet para **testes com dados fictícios**. Antes de usar dados reais, conclua a lista em [docs/arquitetura.md](../../docs/arquitetura.md#obrigatório-antes-de-usar-dados-reais).

```
navegador → Cloudflare (HTTPS e código por e-mail) → tunnel → tela → API → banco
```

O servidor não abre porta para o sistema: o tunnel se conecta à Cloudflare de dentro para fora.

## 1. Domínio e Cloudflare

1. Registre um domínio e adicione-o à Cloudflare, no plano gratuito. Ela informa dois servidores DNS; coloque-os no Registro.br.
2. Em **SSL/TLS > Edge Certificates**, ligue **Always Use HTTPS**.
3. Em **Zero Trust > Access > Applications**, crie uma aplicação *Self-hosted* para o endereço, como `teste.seudominio.com.br`. A regra deve ser *Allow* só para os **e-mails exatos** de quem vai testar, com login por *One-time PIN*.
4. Só depois disso, em **Zero Trust > Networks > Tunnels**, crie um túnel do tipo *Cloudflared* e copie o código (token). Aponte o mesmo endereço para `http://frontend:4200`.

A ordem importa: com o túnel antes da regra, o sistema ficaria aberto para qualquer pessoa.

## 2. Servidor

Ubuntu LTS com 2 GB de memória. No firewall da hospedagem, libere só a porta 22 (SSH) e só para o seu IP. Entre com chave, nunca com senha.

Instale o Docker pelo [repositório oficial](https://docs.docker.com/engine/install/ubuntu/) e mantenha as atualizações automáticas do Ubuntu ligadas. Depois:

```bash
git clone https://github.com/Nalcino/checkout-saude.git
cd checkout-saude/infra/production
./create-env.sh
```

Coloque o código do túnel em `TUNNEL_TOKEN`, no arquivo `.env`. Guarde uma cópia de `ENCRYPTION_KEYS` em um gerenciador de senhas: **sem ela, os dados e os backups ficam ilegíveis**.

## 3. Instalar e atualizar

```bash
./deploy.sh v0.2.0
docker compose exec api python -m app.cli create-admin --name "Ana" --email ana@exemplo.com
```

O segundo comando é só para a primeira vez. Ele mostra um código; abra `https://teste.seudominio.com.br/convite#CÓDIGO` para criar a senha.

Para atualizar, rode `./deploy.sh` com a nova versão. Ele faz um backup antes. Voltar para uma versão anterior só é seguro se ela não tiver mudado o banco; se mudou, restaure o backup.

## Backup

Uma cópia por dia, guardada por 14 dias **no próprio servidor**. Isso protege contra erros, mas não contra a perda do servidor.

```bash
docker compose exec backup ls -l /var/lib/postgresql   # lista
./restore.sh check 20270101-030000.dump                # confere, sem afetar o sistema
./restore.sh apply 20270101-030000.dump                # restaura; o banco atual é renomeado
docker compose cp backup:/var/lib/postgresql/20270101-030000.dump .
```

## Dia a dia

- `docker compose ps` mostra a saúde de cada parte. `backup` fica *unhealthy* se passar mais de 26 horas sem cópia nova.
- `docker compose logs api` mostra os acessos.
- **Integrações** que enviam leads para `/api/leads` são barradas pela tela de código da Cloudflare. Para testá-las, crie uma aplicação só para esse caminho, com a regra *Bypass*. A API continua exigindo o código da integração.

`test.sh` sobe esta configuração sem o túnel e confere as proteções. Ele roda no CI e se recusa a rodar onde já existe um `.env`.
