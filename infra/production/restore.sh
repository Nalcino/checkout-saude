#!/usr/bin/env bash
# Restaura um backup.
#   ./restore.sh check ARQUIVO   restaura em um banco temporário, confere e apaga. Não afeta o sistema.
#   ./restore.sh apply ARQUIVO   troca o banco em uso. O atual é renomeado, e não apagado.
# Para ver os arquivos: docker compose exec backup ls -l /var/lib/postgresql
set -euo pipefail
cd "$(dirname "$0")"

action=${1:-}
file=${2:-}
if [[ ! $action =~ ^(check|apply)$ || ! $file =~ ^[0-9]{8}-[0-9]{6}\.dump$ ]]; then
  echo "Uso: restore.sh check|apply AAAAMMDD-HHMMSS.dump" >&2
  exit 2
fi

backup() { docker compose exec -T backup "$@"; }
sql() { backup psql -v ON_ERROR_STOP=1 -qAt -d "$1" -c "$2"; }

sql postgres "DROP DATABASE IF EXISTS checkout_restore"
sql postgres "CREATE DATABASE checkout_restore"
backup pg_restore --exit-on-error -d checkout_restore "/var/lib/postgresql/$file"
echo "Clínicas: $(sql checkout_restore 'SELECT count(*) FROM organizations')," \
  "contatos: $(sql checkout_restore 'SELECT count(*) FROM contacts')," \
  "oportunidades: $(sql checkout_restore 'SELECT count(*) FROM opportunities')"

if [[ $action == check ]]; then
  sql postgres "DROP DATABASE checkout_restore"
  echo "O backup está bom."
  exit
fi

old="checkout_$(date -u +%Y%m%d%H%M%S)"
docker compose stop frontend api
sql postgres "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE datname = 'checkout'" >/dev/null
sql postgres "ALTER DATABASE checkout RENAME TO $old"
sql postgres "ALTER DATABASE checkout_restore RENAME TO checkout"
# Passa pela migration: o backup pode ser de uma versão anterior.
docker compose up --detach --wait frontend
echo "Restaurado. O banco anterior ficou como $old."
