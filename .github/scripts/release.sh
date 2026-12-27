#!/usr/bin/env bash
# Entregas da develop para a main. Usado pelo CI, depois que todos os testes passam.
#   release.sh pr       abre o PR da próxima versão ou atualiza o que já está aberto
#   release.sh publish  marca a versão do PR que acabou de entrar na main
set -euo pipefail

SEMVER='[0-9]+\.[0-9]+\.[0-9]+'

next_version() {
  local last
  last=$(git tag --list 'v*' --sort=-v:refname | grep -E "^v$SEMVER$" | head -1 || true)
  if [[ -z $last ]]; then
    echo 0.1.0
  else
    IFS=. read -r major minor _ <<<"${last#v}"
    echo "$major.$((minor + 1)).0"
  fi
}

open_pr() {
  # Chegou outro push enquanto este era testado: a execução dele cuida do PR.
  if [[ $(git rev-parse origin/develop) != "$GITHUB_SHA" ]]; then
    echo "Há um push mais novo na develop."
    return
  fi
  if git diff --quiet origin/main...origin/develop; then
    echo "Nada novo para a main."
    return
  fi

  local body number version
  body=$(mktemp)
  {
    echo "Aberto pelo CI depois que os testes da \`develop\` passaram. O merge publica a versão."
    echo
    echo "Use **Create a merge commit**: squash e rebase fazem as duas branches divergirem."
    echo
    echo "Para outro número, edite o título antes do merge."
    echo
    # Em bloco de código, um @nome em uma mensagem de commit não avisa ninguém.
    echo '```'
    git log -100 --no-merges --format='%h %s' origin/main..origin/develop
    echo '```'
  } >"$body"

  number=$(gh pr list --base main --head develop --state open --json number,isCrossRepository \
    --jq 'map(select(.isCrossRepository | not)) | .[0].number // empty')
  if [[ -n $number ]]; then
    # O título fica como está: alguém pode ter escolhido outro número.
    gh pr edit "$number" --body-file "$body"
  else
    version=$(next_version)
    gh pr create --base main --head develop --title "Versão $version" --body-file "$body"
  fi
}

publish() {
  local title version
  title=$(gh api "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA/pulls" \
    --jq 'map(select(.merged_at and .base.ref == "main" and .head.ref == "develop")) | .[0].title // empty')
  if [[ ! $title =~ ^Versão\ ($SEMVER)$ ]]; then
    echo "Este commit não veio de um PR de versão."
    return
  fi
  version="v${BASH_REMATCH[1]}"
  if git rev-parse -q --verify "refs/tags/$version" >/dev/null; then
    echo "$version já existe."
    return
  fi
  gh release create "$version" --target "$GITHUB_SHA" --title "$version" --generate-notes
}

case ${1:-} in
  pr) open_pr ;;
  publish) publish ;;
  *) echo "Uso: release.sh pr|publish" >&2; exit 2 ;;
esac
