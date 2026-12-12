#!/usr/bin/env bash
# Pruebas de humo del entorno tipo VPS (Docker Compose + PostgreSQL + respaldos).
#
#   ./deploy/pruebas_humo.sh              # levanta, prueba y borra todo al final
#   CONSERVAR=1 ./deploy/pruebas_humo.sh  # deja el entorno arriba (para correr Playwright encima)
#   SIN_CONSTRUIR=1 ./deploy/pruebas_humo.sh  # usa la imagen nominas-app:local ya construida
#
# Usa claves aleatorias de un solo uso: no necesita ni toca el .env real.
set -euo pipefail
cd "$(dirname "$0")"

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-nominas_humo}"
export PUERTO="${PUERTO:-18000}"
export POSTGRES_PASSWORD="humo-$(openssl rand -hex 12)"
export DJANGO_SECRET_KEY="$(openssl rand -hex 32)"
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1"
export DJANGO_HTTPS=0            # aquí no hay proxy con TLS; check --deploy se corre aparte con HTTPS=1
export RESPALDO_CADA_SEG=3600
export E2E_PASSWORD="${E2E_PASSWORD:-humo-$(openssl rand -hex 6)}"
BASE="http://127.0.0.1:${PUERTO}"
DC=(docker compose -f docker-compose.yml)
FALLAS=0
TMP="$(mktemp -d)"

ok()    { printf '  \033[32m✓\033[0m %s\n' "$1"; }
falla() { printf '  \033[31m✗ %s\033[0m\n' "$1"; FALLAS=$((FALLAS + 1)); }
paso()  { printf '\n\033[1m%s\033[0m\n' "$1"; }
codigo() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
manage() { "${DC[@]}" exec -T web python manage.py "$@"; }
consulta() { manage shell --no-imports -c "$1" 2>/dev/null | tail -1 | tr -d '\r'; }

limpiar() {
  local estado=$?
  if [ "$FALLAS" -gt 0 ] || [ "$estado" -ne 0 ]; then
    paso "Bitácora del contenedor web (últimas 80 líneas)"
    "${DC[@]}" logs --tail 80 web || true
  fi
  if [ "${CONSERVAR:-0}" != "1" ]; then
    "${DC[@]}" down -v --remove-orphans > /dev/null 2>&1 || true
  else
    echo; echo "Entorno arriba en $BASE (usuario rh, contraseña en E2E_PASSWORD). Bájalo con:"
    echo "  COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME docker compose -f deploy/docker-compose.yml down -v"
  fi
  rm -rf "$TMP"
}
trap limpiar EXIT

paso "1. Construir y arrancar (db, web, respaldo)"
# SIN_CONSTRUIR=1 usa una imagen nominas-app:${TAG:-local} ya construida (ej. la que construyó CI)
"${DC[@]}" up -d $([ "${SIN_CONSTRUIR:-0}" = 1 ] || echo --build) --wait --wait-timeout 180
ok "los tres servicios arrancaron y el healthcheck de web y db está en verde"

paso "2. La aplicación responde"
salud="$(curl -sf "$BASE/salud/" || true)"
[[ "$salud" == *'"ok": true'* && "$salud" == *postgresql* ]] && ok "/salud/ → $salud" || falla "/salud/ respondió: $salud"
[ "$(codigo "$BASE/")" = 302 ] && ok "/ sin sesión redirige al login" || falla "/ sin sesión no redirige"
[ "$(codigo "$BASE/entrar/")" = 200 ] && ok "/entrar/ → 200" || falla "/entrar/ no responde 200"
[ "$(codigo -H 'Host: sitio-ajeno.example' "$BASE/entrar/")" = 400 ] && ok "Host no permitido → 400" || falla "acepta cualquier Host"
cuerpo404="$(curl -s "$BASE/no-existe/")"
[[ "$cuerpo404" != *Traceback* && "$cuerpo404" != *"DEBUG = True"* ]] && ok "DEBUG apagado: el 404 no muestra detalles internos" || falla "la página de error muestra detalles internos"
[ "$(codigo "$BASE/iclock/cdata?SN=NO-REGISTRADO")" = 403 ] && ok "receptor ADMS rechaza relojes no registrados" || falla "receptor ADMS acepta series desconocidas"

paso "3. Estáticos servidos por WhiteNoise con caché"
css="$(curl -s "$BASE/entrar/" | grep -o '/static/personal/app\.[0-9a-f]*\.css' | head -1 || true)"
if [ -n "$css" ]; then
  ok "el HTML apunta a la versión con hash: $css"
  cab="$(curl -sI "$BASE$css")"
  grep -qi '^HTTP/.* 200' <<< "$cab" && grep -qi '^content-type: text/css' <<< "$cab" && ok "CSS → 200 text/css" || falla "el CSS no se sirve bien"
  grep -qi 'cache-control: .*max-age=315360000' <<< "$cab" && ok "caché larga e inmutable" || falla "sin cabecera de caché larga"
else
  falla "el HTML no apunta a estáticos con hash (¿falta collectstatic?)"
fi
[ "$(codigo "$BASE/static/personal/leaflet/leaflet.js")" = 200 ] && ok "Leaflet local → 200" || falla "no se sirve Leaflet"

paso "4. Base de datos y migraciones"
manage migrate --check > /dev/null && ok "no hay migraciones pendientes" || falla "hay migraciones sin aplicar"
manage makemigrations --check --dry-run > /dev/null && ok "los modelos coinciden con las migraciones" || falla "faltan migraciones por generar"
# W005/W021 (HSTS para subdominios y lista de precarga) dependen del dominio del cliente: se deciden en el VPS
"${DC[@]}" exec -T -e DJANGO_HTTPS=1 -e DJANGO_HSTS_SECONDS=31536000 -e DJANGO_ALLOWED_HOSTS=personal.ejemplo.mx web \
  python manage.py check --deploy > "$TMP/deploy.txt" 2>&1 || true
if grep -oE '\((security|fields|models|urls|templates|staticfiles|admin|auth)\.[EW][0-9]+\)' "$TMP/deploy.txt" \
     | grep -vE 'security\.W(005|021)' > "$TMP/avisos.txt"; then
  falla "check --deploy encontró problemas:"; cat "$TMP/deploy.txt"
elif grep -q "Traceback" "$TMP/deploy.txt"; then
  falla "check --deploy no pudo correr:"; cat "$TMP/deploy.txt"
else
  ok "manage.py check --deploy sin problemas (con HTTPS activado)"
fi

paso "5. Datos ficticios, inicio de sesión y una checada por el receptor ADMS"
manage cargar_demo --password "$E2E_PASSWORD" > /dev/null && ok "cargar_demo corrió sobre PostgreSQL" || falla "cargar_demo falló"
JAR="$TMP/cookies"
token="$(curl -s -c "$JAR" "$BASE/entrar/" | sed -n 's/.*name="csrfmiddlewaretoken" value="\([^"]*\)".*/\1/p')"
login="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' -b "$JAR" -c "$JAR" -e "$BASE/entrar/" \
  --data-urlencode "csrfmiddlewaretoken=$token" --data-urlencode "username=rh" --data-urlencode "password=$E2E_PASSWORD" "$BASE/entrar/")"
[[ "$login" == 302* ]] && ok "RH inicia sesión" || falla "no se pudo iniciar sesión ($login)"
curl -s -b "$JAR" "$BASE/" | grep -q "Tablero del día" && ok "el tablero abre con datos" || falla "el tablero no abre"
[ "$(codigo -b "$JAR" "$BASE/prenomina/")" = 200 ] && ok "prenómina abre" || falla "prenómina no abre"
serie="$(consulta 'from personal.models import RelojZK; print(RelojZK.objects.first().numero_serie)')"
adms="$(curl -s -X POST -H 'Content-Type: text/plain' --data-binary $'123456\t2026-01-05 09:00:00\t0\t1\t0\t0\n' \
  "$BASE/iclock/cdata?SN=$serie&table=ATTLOG" || true)"
[[ "$adms" == OK* ]] && ok "reloj $serie envió una checada por ADMS ($adms)" || falla "el receptor ADMS respondió: $adms"

paso "6. Respaldo y restauración"
CONTEO='from personal.models import Empleado, Checada; print(Empleado.objects.count(), Checada.objects.count())'
antes="$(consulta "$CONTEO")"
"${DC[@]}" exec -T respaldo sh /respaldo.sh ahora > "$TMP/respaldo.txt" && ok "$(tail -1 "$TMP/respaldo.txt")" || falla "el respaldo falló"
dump="$("${DC[@]}" exec -T respaldo sh -c 'ls -t /respaldos/nominas_*.dump | head -1' | tr -d '\r')"
"${DC[@]}" exec -T respaldo sh -c "test -s $dump && ls /respaldos/media_*.tar.gz > /dev/null" && ok "hay dump de la base y tar de las fotos" || falla "faltan archivos de respaldo"
"${DC[@]}" exec -T respaldo sh -c "createdb restaurada && pg_restore --no-owner -d restaurada $dump" > /dev/null 2>&1 \
  && ok "el respaldo se restauró en una base nueva" || falla "no se pudo restaurar el respaldo"
restaurado="$("${DC[@]}" exec -T respaldo psql -d restaurada -tAc 'select (select count(*) from personal_empleado) || $$ $$ || (select count(*) from personal_checada)' | tr -d '\r')"
[ "$restaurado" = "$antes" ] && ok "la base restaurada tiene los mismos empleados y checadas ($antes)" || falla "restaurada: '$restaurado' vs original: '$antes'"
"${DC[@]}" exec -T respaldo dropdb restaurada > /dev/null 2>&1 || true

paso "7. Reinicio: los datos sobreviven"
"${DC[@]}" restart web db > /dev/null 2>&1
"${DC[@]}" up -d --wait --wait-timeout 120 > /dev/null 2>&1
despues="$(consulta "$CONTEO")"
[ "$despues" = "$antes" ] && ok "después de reiniciar siguen $despues empleados/checadas" || falla "se perdieron datos: '$despues' vs '$antes'"

paso "8. Bitácora sin errores"
# Los 403/404 esperados se registran como advertencia; aquí solo cuentan los errores del servidor (5xx)
if "${DC[@]}" logs web 2>&1 | grep -E 'Internal Server Error|" 50[0-9] ' > "$TMP/errores.txt"; then
  falla "la bitácora de web tiene errores:"; cat "$TMP/errores.txt"
else
  ok "sin errores 500 en la bitácora"
fi

echo
if [ "$FALLAS" -gt 0 ]; then
  printf '\033[31m%s prueba(s) de humo fallaron\033[0m\n' "$FALLAS"; exit 1
fi
printf '\033[32mTodas las pruebas de humo pasaron\033[0m\n'
