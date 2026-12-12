#!/bin/sh
# Arranque del contenedor. Con argumentos, los ejecuta tal cual (ej. "python manage.py shell").
set -e
if [ "$#" -gt 0 ]; then
  exec "$@"
fi
case "${MODO:-demo}" in
  demo)
    python manage.py migrate --noinput
    python manage.py cargar_demo
    exec python manage.py runserver 0.0.0.0:8000
    ;;
  produccion)
    python manage.py migrate --noinput
    exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 \
      --workers "${GUNICORN_WORKERS:-3}" --timeout "${GUNICORN_TIMEOUT:-60}" \
      --access-logfile - --error-logfile - --forwarded-allow-ips "*"
    ;;
  *)
    echo "MODO desconocido: $MODO (usa demo o produccion)" >&2
    exit 2
    ;;
esac
