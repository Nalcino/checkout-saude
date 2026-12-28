#!/usr/bin/env bash
# Instala ou atualiza o servidor para uma versão publicada: ./deploy.sh v0.2.0
set -euo pipefail
cd "$(dirname "$0")"

# Em função: o checkout troca este arquivo, e o bash já precisa tê-lo lido inteiro.
main() {
  local version=${1:?Informe a versão, como v0.2.0}
  if ! grep -q '^TUNNEL_TOKEN=.' .env 2>/dev/null; then
    echo "Rode ./create-env.sh e preencha TUNNEL_TOKEN no .env." >&2
    exit 1
  fi
  git fetch --quiet --tags origin
  git checkout --quiet --detach "refs/tags/$version"
  docker compose build
  # Uma migration não tem volta automática: a cópia vem antes.
  if [[ -n $(docker compose ps --quiet --status running backup) ]]; then
    docker compose exec -T backup sh /backup.sh once
  fi
  # A nova versão da API só sobe se a migration terminar bem.
  docker compose up --detach --wait --remove-orphans frontend tunnel backup
  docker image prune --force >/dev/null
  echo "$version no ar."
}

main "$@"
exit
