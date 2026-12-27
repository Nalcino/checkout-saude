# CRM comercial para clínicas

CRM multiempresa: uma equipe comercial atende várias clínicas em uma única plataforma, e cada clínica só enxerga os próprios dados.

**API** em Python (FastAPI) · **banco** PostgreSQL · **tela** em Angular (próxima etapa)

`index.html` é o [protótipo da primeira ideia](https://nalcino.github.io/checkout-saude/), um checkout, com dados fictícios. Ele fica na raiz porque o GitHub Pages o publica a partir da `main`.

## Como rodar

Só é preciso ter Docker com Compose:

```bash
make up
make admin name="Ana" email=ana@exemplo.com
```

O segundo comando cria o superadministrador e mostra um convite de uso único. Use-o em `POST /auth/accept-invite` para definir a senha. A API fica em http://localhost:8000 e a documentação interativa em http://localhost:8000/docs.

Toda requisição que altera dados precisa do cabeçalho `X-Requested-With: checkout`.

## Perfis

| Perfil | Alcança |
|---|---|
| `superadmin` | Tudo, incluindo gestores e outros superadministradores |
| `manager` | Todas as clínicas; cria operadores e clientes |
| `operator` | Só as clínicas a que está vinculado |
| `client` | Só a própria clínica |

## Como testar

`make test` roda os testes contra um PostgreSQL real (requer [uv](https://docs.astral.sh/uv/) e Docker). `make help` lista os demais comandos.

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
├── infra/postgres/       # criação do usuário restrito da API
└── docs/arquitetura.md   # decisões, segurança e o que falta para produção
```

## Branches

`develop` recebe o desenvolvimento. `main` é produção: só recebe pull request da `develop` com o CI verde.
