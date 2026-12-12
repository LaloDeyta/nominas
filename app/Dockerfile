# Imagen única para la demo y para el entorno tipo VPS (deploy/docker-compose.yml).
#   MODO=demo        (por defecto) SQLite + datos ficticios + servidor de desarrollo
#   MODO=produccion  PostgreSQL (DATABASE_URL) + gunicorn + estáticos con WhiteNoise
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# Pango y fuentes para generar los formatos PDF con WeasyPrint
RUN apt-get update && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-inter fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# Los estáticos se empaquetan en la imagen (nombres con hash para caché larga)
RUN DJANGO_DEBUG=0 DJANGO_SECRET_KEY=solo-para-collectstatic python manage.py collectstatic --noinput -v0 \
 && useradd --uid 1000 --create-home app && mkdir -p /app/media /app/datos && chown -R app:app /app/media /app/datos \
 && chmod +x /app/docker-entrypoint.sh
USER app
ENV DJANGO_DB_PATH=/app/datos/demo.sqlite3
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=6 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/salud/', timeout=4).status == 200 else 1)"
ENTRYPOINT ["/app/docker-entrypoint.sh"]
