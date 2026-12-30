#!/usr/bin/env bash
# Sobe a configuração de produção sem o tunnel, confere as proteções e apaga tudo no final.
# Um container com o IP do tunnel faz o papel da Cloudflare. Nada fica acessível de fora.
set -euo pipefail
cd "$(dirname "$0")"
export COMPOSE_PROJECT_NAME=anx-test

# Também impede que rode em um servidor de verdade.
./create-env.sh
trap 'docker compose down --volumes --timeout 2 >/dev/null 2>&1; rm -f .env' EXIT

check() { # descrição, esperado, obtido
  if [[ $2 != "$3" ]]; then
    echo "FALHOU: $1 (esperado: $2; obtido: $3)" >&2
    docker compose logs --tail 30 >&2
    exit 1
  fi
  echo "ok: $1"
}

# request IP_DO_CONTAINER argumentos do curl...
request() {
  docker run --rm --network anx-test_edge --ip "$1" --entrypoint curl anx-frontend \
    -s -m 10 -H 'X-Requested-With: checkout' -H 'Content-Type: application/json' "${@:2}"
}
TUNNEL=172.30.1.2
SITE=http://172.30.1.3:4200
status=(-o /dev/null -w '%{http_code}')
login() { # IP do container, IP informado, e-mail, senha
  request "$1" "${status[@]}" -H "CF-Connecting-IP: $2" \
    -d "{\"email\":\"$3\",\"password\":\"$4\"}" "$SITE/api/auth/login"
}
accept() { # convite, senha
  request $TUNNEL "${status[@]}" -d "{\"token\":\"$1\",\"password\":\"$2\"}" $SITE/api/auth/accept-invite
}
sql() { docker compose exec -T backup psql -qAt -d checkout -c "$1"; }

docker compose up --detach --build --wait --quiet-pull frontend backup

check "nenhuma porta publicada" "" "$(docker compose ps --format '{{.Publishers}}' | grep -o '0\.0\.0\.0[^ ]*\|127\.0\.0\.1[^ ]*' || true)"
check "a tela abre" 200 "$(request $TUNNEL "${status[@]}" $SITE/)"
check "a API responde" 200 "$(request $TUNNEL "${status[@]}" $SITE/api/health)"
check "a documentação da API fica desligada" 404 "$(request $TUNNEL "${status[@]}" $SITE/api/docs)"
check "o tunnel não alcança a API" 000 "$(request $TUNNEL -m 3 "${status[@]}" http://172.30.2.4:8000/health || true)"
check "o frontend não sai para a internet" 000 \
  "$(docker compose exec -T frontend curl -s -m 3 "${status[@]}" https://1.1.1.1 || true)"

for _ in 1 2 3 4 5; do login $TUNNEL 203.0.113.5 a@example.com errada >/dev/null; done
check "cinco erros bloqueiam o visitante" 429 "$(login $TUNNEL 203.0.113.5 a@example.com errada)"
check "e não bloqueiam os outros" 401 "$(login $TUNNEL 203.0.113.6 a@example.com errada)"
login 172.30.1.9 203.0.113.99 b@example.com errada >/dev/null
check "um IP forjado é ignorado" "172.30.1.9" \
  "$(sql "SELECT DISTINCT ip FROM login_failures WHERE ip IN ('172.30.1.9', '203.0.113.99')")"

invite=$(docker compose exec -T api python -m app.cli create-admin --name Teste --email gestao@example.com | sed 's/.*: //')
password=$(openssl rand -hex 16)
check "o convite cria a senha" 204 "$(accept "$invite" "$password")"
cookie=$(request $TUNNEL -D - -o /dev/null -H 'CF-Connecting-IP: 203.0.113.7' \
  -d "{\"email\":\"gestao@example.com\",\"password\":\"$password\"}" $SITE/api/auth/login | grep -i '^set-cookie')
check "o cookie só trafega em HTTPS" "__Host-session HttpOnly Secure" \
  "$(grep -o '__Host-session\|HttpOnly\|Secure' <<<"$cookie" | xargs)"

check "rajadas são contidas" 429 "$(request $TUNNEL "${status[@]}" -Z --parallel-max 50 -H 'CF-Connecting-IP: 203.0.113.8' \
  -w '%{http_code}\n' "$SITE/api/health?[1-300]" -o /dev/null | grep -o 429 | sort -u)"
# O curl repete a mesma chamada: é a mesma conta, a partir de um IP só.
codes=$(request $TUNNEL "${status[@]}" -Z --parallel-max 60 -H 'CF-Connecting-IP: 203.0.113.10' \
  -w '%{http_code}\n' -d '{"email":"d@example.com","password":"errada"}' "$SITE/api/auth/login?[1-60]" | sort -u | xargs)
check "uma rajada de logins não derruba a API" "401 429" "$codes"
check "sem afetar os outros" 200 "$(request $TUNNEL "${status[@]}" -H 'CF-Connecting-IP: 203.0.113.9' $SITE/api/health)"

docker compose exec -T backup sh /backup.sh once
file=$(docker compose exec -T backup sh -c 'cd /var/lib/postgresql && ls -- *.dump | tail -1' | tr -d '\r')
./restore.sh check "$file"
sql "UPDATE users SET active = false"
./restore.sh apply "$file"
check "a restauração desfaz a mudança" 1 "$(sql 'SELECT count(*) FROM users WHERE active')"
check "e a API volta a funcionar" 200 \
  "$(login $TUNNEL 203.0.113.7 gestao@example.com "$password")"
echo "Tudo certo."
