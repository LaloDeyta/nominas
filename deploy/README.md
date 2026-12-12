# Entorno tipo VPS (Docker Compose)

Réplica local de cómo correrá el módulo en el VPS de Hostinger, aislado de ERP Zada:

| Servicio | Qué hace |
| --- | --- |
| `db` | PostgreSQL 16 con volumen propio (`pgdata`) |
| `web` | La app con gunicorn, `DJANGO_DEBUG=0`, estáticos con WhiteNoise y fotos en el volumen `media`. Escucha solo en `127.0.0.1:8000`; el proxy con HTTPS del VPS la publica |
| `respaldo` | `pg_dump` + tar de las fotos al arrancar y luego cada 24 h, con retención de 30 días (`respaldo.sh`) |

## Levantarlo

```bash
cd deploy
cp .env.ejemplo .env      # cambia TODAS las claves; .env no se sube al repo
docker compose up -d --build --wait
docker compose exec web python manage.py createsuperuser
```

Para probar con datos ficticios: `docker compose exec web python manage.py cargar_demo --password "una-clave"`.

En una computadora sin HTTPS pon `DJANGO_HTTPS=0` en `.env`; si no, el navegador no guarda la sesión (cookies seguras).

## Respaldos

```bash
docker compose exec respaldo sh /respaldo.sh ahora           # respaldo inmediato
docker compose exec respaldo ls -lh /respaldos               # lista
docker compose exec respaldo pg_restore --clean --if-exists -d nominas /respaldos/nominas_AAAAMMDD_HHMMSS.dump
```

`RUTA_RESPALDOS` en `.env` permite guardarlos en una carpeta del VPS (y de ahí copiarlos fuera del servidor).

## Pruebas de humo

```bash
./deploy/pruebas_humo.sh                 # levanta un entorno aparte, lo prueba y lo borra
CONSERVAR=1 ./deploy/pruebas_humo.sh     # lo deja arriba en http://127.0.0.1:18000 para Playwright
```

Revisa: arranque con healthcheck, `/salud/` contra PostgreSQL, redirección al login, Host no permitido, DEBUG apagado,
receptor ADMS, estáticos con hash y caché larga, migraciones aplicadas y completas, `check --deploy` con HTTPS,
`cargar_demo` sobre PostgreSQL, inicio de sesión real, una checada ADMS, respaldo + restauración en una base nueva
con los mismos conteos, reinicio sin pérdida de datos y bitácora sin errores 500. Usa claves aleatorias de un solo uso.

GitHub Actions corre esto en cada cambio (`.github/workflows/pruebas.yml`).
