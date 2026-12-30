.PHONY: help up whatsapp whatsapp-key down logs db web test test-api test-web lint lint-api lint-web fix audit audit-api audit-web admin

help: ## Lista os comandos
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

up: ## Constrói e sobe tudo; a tela fica em http://localhost:4200
	docker compose up -d --build --wait frontend

whatsapp: ## Sobe tudo com a Evolution API, para conectar um número de teste
	@grep -qs '^EVOLUTION_KEY=.' .env || $(MAKE) --no-print-directory .new-key
	docker compose up -d --build --wait frontend evolution

whatsapp-key: .new-key ## Troca a chave da Evolution. Obrigatório logo depois de ativar a licença
	docker compose up -d --wait evolution api

# O .env fica fora do Git. O perfil faz make down e make logs incluírem a Evolution.
.PHONY: .new-key
.new-key:
	@umask 077; { grep -vs -e '^EVOLUTION_KEY=' -e '^COMPOSE_PROFILES=' .env; \
	  echo "COMPOSE_PROFILES=whatsapp"; echo "EVOLUTION_KEY=$$(openssl rand -hex 32)"; } > .env.new; mv .env.new .env

down: ## Derruba o ambiente (os dados continuam no volume)
	docker compose down

logs: ## Acompanha os logs da API
	docker compose logs -f api

db: ## Sobe só o banco, usado pelos testes
	docker compose up -d --wait db

web: ## Tela com recarga automática, usando a API do make up
	cd frontend && npm start

test: test-api test-web ## Roda todos os testes

test-api: db ## Testes da API (requer uv e Docker)
	cd api && uv run pytest -q

test-web: ## Testes da tela (requer Node e npm ci em frontend/)
	cd frontend && npm test

lint: lint-api lint-web ## Formatação e análise estática, com regras de segurança

lint-api:
	cd api && uv run ruff format --check . && uv run ruff check .

lint-web:
	cd frontend && npm run lint

fix: ## Corrige a formatação
	cd api && uv run ruff format . && uv run ruff check --fix .
	cd frontend && npm run fix

audit: audit-api audit-web ## Procura vulnerabilidades conhecidas nas dependências

audit-api:
	cd api && uv export -q --locked --no-emit-project -o /tmp/checkout-requirements.txt && uv run pip-audit --disable-pip --require-hashes -r /tmp/checkout-requirements.txt

audit-web:
	cd frontend && npm audit

admin: ## Cria um superadministrador: make admin name="Ana" email=ana@exemplo.com
	docker compose exec api python -m app.cli create-admin --name "$(name)" --email "$(email)"
