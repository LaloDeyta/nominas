#!/bin/sh
# Respaldo de PostgreSQL (pg_dump formato custom) y de las fotos (selfies) con retención por días.
#   sh /respaldo.sh ahora   -> un respaldo y termina
#   sh /respaldo.sh ciclo   -> uno al arrancar y luego cada RESPALDO_CADA_SEG segundos
# Restaurar: pg_restore --clean --if-exists -d <base> /respaldos/nominas_AAAAMMDD_HHMMSS.dump
set -eu
DESTINO=/respaldos
DIAS="${RESPALDO_DIAS:-30}"

respaldar() {
  sello=$(date +%Y%m%d_%H%M%S)
  tmp="$DESTINO/.nominas_$sello.dump.tmp"
  pg_dump --format=custom --no-owner --file="$tmp"
  pg_restore --list "$tmp" > /dev/null   # verifica que el archivo se pueda leer antes de darlo por bueno
  mv "$tmp" "$DESTINO/nominas_$sello.dump"
  if [ -d /fotos ]; then
    tar -czf "$DESTINO/media_$sello.tar.gz" -C /fotos .
  fi
  find "$DESTINO" -maxdepth 1 \( -name 'nominas_*.dump' -o -name 'media_*.tar.gz' \) -mtime +"$DIAS" -delete
  echo "$(date -Iseconds) respaldo listo: nominas_$sello.dump"
}

case "${1:-ahora}" in
  ahora) respaldar ;;
  ciclo)
    until pg_isready -q; do sleep 2; done
    while true; do
      respaldar || echo "$(date -Iseconds) ERROR en el respaldo" >&2
      sleep "${RESPALDO_CADA_SEG:-86400}"
    done
    ;;
  *) echo "uso: respaldo.sh ahora|ciclo" >&2; exit 2 ;;
esac
