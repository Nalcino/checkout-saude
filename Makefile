.PHONY: help up down logs db test lint fix audit admin

help: ## Lista os comandos
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

up: ## Constrói e sobe banco, migrations e API
	docker compose up -d --build --wait api

down: ## Derruba o ambiente (os dados continuam no volume)
	docker compose down

logs: ## Acompanha os logs da API
	docker compose logs -f api

db: ## Sobe só o banco, usado pelos testes
	docker compose up -d --wait db

test: db ## Roda todos os testes (requer uv e Docker)
	cd api && uv run pytest -q

lint: ## Formatação e análise estática, com regras de segurança
	cd api && uv run ruff format --check . && uv run ruff check .

fix: ## Corrige a formatação
	cd api && uv run ruff format . && uv run ruff check --fix .

audit: ## Procura vulnerabilidades conhecidas nas dependências
	cd api && uv export -q --locked --no-emit-project -o /tmp/checkout-requirements.txt && uv run pip-audit --disable-pip --require-hashes -r /tmp/checkout-requirements.txt

admin: ## Cria o primeiro administrador: make admin name="Ana" email=ana@exemplo.com
	docker compose exec api python -m app.cli create-admin --name "$(name)" --email "$(email)"
