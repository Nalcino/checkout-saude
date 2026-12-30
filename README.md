# CRM comercial para clínicas

CRM multiempresa: uma equipe comercial atende várias clínicas em uma única plataforma, e cada clínica só enxerga os próprios dados.

**API** em Python (FastAPI) · **banco** PostgreSQL · **tela** em Angular

`index.html` é o [protótipo da primeira ideia](https://nalcino.github.io/checkout-saude/), um checkout, com dados fictícios. Ele fica na raiz porque o GitHub Pages o publica a partir da `main`.

## Como rodar

Só é preciso ter Docker com Compose:

```bash
make up
make admin name="Ana" email=ana@exemplo.com
```

O segundo comando cria o superadministrador e mostra um convite de uso único. Use-o em http://localhost:4200/convite para criar a senha e entre em http://localhost:4200. As demais contas são criadas na tela, em **Usuários**.

A API fica em http://localhost:8000, com documentação interativa em http://localhost:8000/docs. Clínicas e usuários ainda são cadastrados por ela.

Toda requisição que altera dados precisa do cabeçalho `X-Requested-With: checkout`.

## Perfis

| Perfil | Alcança |
|---|---|
| `superadmin` | Tudo, incluindo gestores e outros superadministradores |
| `manager` | Todas as clínicas; cria operadores e clientes |
| `operator` | Só as clínicas a que está vinculado |
| `client` | Só a própria clínica |

## Como testar

`make test` roda os testes da API, contra um PostgreSQL real, e os da tela. Requer [uv](https://docs.astral.sh/uv/), Docker e Node 24, com `npm ci` já executado em `frontend/`.

`make web` abre a tela com recarga automática durante o desenvolvimento. `make help` lista os demais comandos.

## Estrutura

```
├── api/
│   ├── app/
│   │   ├── controller/   # HTTP: rotas, contratos de entrada e saída, permissões
│   │   ├── service/      # regras de negócio
│   │   ├── repository/   # acesso ao banco
│   │   └── model/        # tabelas e erros
│   ├── migrations/       # evolução do banco (Alembic)
│   └── tests/            # testes, separados por camada
├── frontend/src/app/
│   ├── pages/            # telas: entrar, convite, quadro, agenda, indicadores, entrada de leads, funis, clínicas e usuários
│   ├── components/       # partes do quadro
│   ├── services/         # chamadas à API, sessão e estado do quadro
│   └── models/           # formatos dos dados
├── infra/postgres/       # criação do usuário restrito da API
├── infra/production/     # servidor na internet: instalar, atualizar e restaurar backup
└── docs/                 # arquitetura, segurança, WhatsApp, Meta Lead Ads e Google Agenda
```

## Branches

`develop` recebe o desenvolvimento. `main` é produção: só recebe pull request da `develop` com o CI verde.

Entregar uma versão:

1. Faça push na `develop`. Se todos os testes passarem, o CI abre o pull request "Versão 0.N.0" para a `main`. Os pushes seguintes entram no mesmo pull request.
2. Confira e faça o merge com **Create a merge commit**.
3. Com os testes da `main` verdes, o CI cria a tag e a página da versão em Releases.

O número do meio sobe a cada entrega. Para usar outro, como 0.2.1 em uma correção ou 1.0.0, edite o título do pull request antes do merge, mantendo o formato "Versão 1.0.0".

Exige, uma vez, marcar no GitHub *Settings > Actions > General > Allow GitHub Actions to create and approve pull requests*.
