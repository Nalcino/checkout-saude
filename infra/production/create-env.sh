#!/usr/bin/env bash
# Cria o .env do servidor com senhas e chaves aleatórias. Nunca substitui um que já existe.
set -euo pipefail
cd "$(dirname "$0")"
umask 077

if [[ -e .env ]]; then
  echo "O .env já existe. Trocar a chave de cifragem tornaria os dados ilegíveis." >&2
  exit 1
fi

cat >.env <<EOF
OWNER_DB_PASSWORD=$(openssl rand -hex 32)
APP_DB_PASSWORD=$(openssl rand -hex 32)
# Sem esta chave, os dados pessoais ficam ilegíveis, inclusive os dos backups.
# Guarde uma cópia fora do servidor, em um gerenciador de senhas.
ENCRYPTION_KEYS=$(openssl rand -base64 32 | tr '+/' '-_')
SEARCH_KEY=$(openssl rand -hex 32)
# Código do túnel, copiado do painel da Cloudflare.
TUNNEL_TOKEN=
EOF
echo "Criado $PWD/.env. Falta preencher TUNNEL_TOKEN."
