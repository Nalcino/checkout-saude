#!/bin/sh
# Copia o banco uma vez por dia e guarda 14 dias. "backup.sh once" faz uma cópia e termina.
set -eu

save() {
  file="/var/lib/postgresql/$(date -u +%Y%m%d-%H%M%S).dump"
  rm -f /var/lib/postgresql/*.part
  pg_dump --format=custom --file="$file.part" checkout
  # Só vira backup depois de lido de volta. Uma cópia pela metade nunca recebe o nome final.
  pg_restore --file=/dev/null "$file.part"
  mv "$file.part" "$file"
  find /var/lib/postgresql -name '*.dump' -mtime +14 -delete
  echo "Backup pronto: $file"
}

if [ "${1:-}" = once ]; then
  save
  exit
fi

while true; do
  # Em um subprocesso, uma falha não derruba o laço: tenta de novo em 10 minutos.
  if sh "$0" once; then sleep 86400; else sleep 600; fi
done
