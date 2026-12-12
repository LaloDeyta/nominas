# Instalación e integración con Zada ERP

Este repositorio trae el proyecto completo:

| App Django (`app/`) | Qué hace | Origen |
| --- | --- | --- |
| `personal` | Empleados, checadas (relojes ZKTeco, kiosco, WhatsApp), autorizaciones, vacaciones LFT, reportes, prenómina | PR #1 a #3 |
| `empresas` | Empresas (multi-RFC), formatos ZD con el logo de cada empresa, documentos generados con código de verificación | PR #4 y #5 |
| `contabilidad` | Catálogo de cuentas, reglas contables, pólizas con folios por empresa, CFDI | PR #4 |
| `tesoreria` | Cuentas bancarias, libro único de movimientos, dispersión de nómina, extractos y conciliación | PR #4 |
| `nomina_fiscal` | ISR, subsidio, IMSS, timbrado CFDI 4.0 + Nómina 1.2 (PAC o simulador), modalidad CONTPAQi, pólizas y tesorería del cierre | este PR |

Diseño y detalles: [nomina-fiscal/README.md](nomina-fiscal/README.md), [arquitectura-v0.3.md](arquitectura-v0.3.md), `tesoreria/esquema.sql` y `nomina-fiscal/esquema.sql`.

## 1. Probarlo en una computadora (datos ficticios)

Requisitos: Python 3.12 o más reciente. Para los PDF, WeasyPrint necesita Pango: en Ubuntu `sudo apt install libpango-1.0-0 libpangoft2-1.0-0`; en Windows y Mac, vea la guía de instalación de WeasyPrint, o use Docker.

```bash
cd app
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_demo --password "elige-una-clave"    # 50 empleados, checadas y una empresa ficticia
python manage.py runserver
```

Entra a http://localhost:8000 con el usuario `rh` y la contraseña que elegiste. Luego:

1. **Prenómina** › un periodo › **Cierre y timbrado**.
2. Elige **A · Timbrar en Zada ERP** › **Autorizar y contabilizar** › **Timbrar**. El simulador entrega un UUID ficticio, el XML y el PDF con la marca de agua “SIMULADO”.
3. En otro periodo, elige **B · Ceder la prenómina a CONTPAQi**. Descarga el Excel o el `.txt`, marca “Enviado a Timbrado Externo” y sube los XML que devuelva CONTPAQi.
4. Revisa las pólizas y el libro de tesorería al final de la pantalla, o en `/admin/`.

Con Docker: `docker build -t zada-nomina app && docker run -p 8000:8000 -e DEMO_PASSWORD=una-clave zada-nomina`.

## 2. Instalar en el VPS (producción)

Use el entorno de [deploy/README.md](../deploy/README.md): Docker Compose con PostgreSQL 16, gunicorn y respaldos diarios.

```bash
cd deploy && cp .env.ejemplo .env     # cambia TODAS las claves
docker compose up -d --build --wait
docker compose exec web python manage.py createsuperuser
```

Después, en `/admin/`, por cada empresa (RFC):

1. **Empresas**: razón social, régimen, CP de expedición, registro patronal, prefijo, logo (ruta del archivo en el servidor) y colores. Ese logo sale en los formatos impresos. El logo de Zada solo aparece en la interfaz.
2. **Catálogo de cuentas** y **Reglas contables** `NOMINA_PROVISION` y `DISPERSION_NOMINA` (las define el contador; los importes disponibles están en `nomina-fiscal/README.md`). Para empezar, puede copiar las de `nomina_fiscal/servicios/demo.py`.
3. **Cuentas bancarias** y **Configuración de nómina**: prestaciones (aguinaldo, prima vacacional), prima de riesgo de trabajo, cuenta de dispersión, modalidad por defecto y ajuste al neto.
4. **Configuración de timbrado**: el PAC, el CSD y el XSLT del SAT (ver la sección “Configurar un PAC real”). Los secretos van en variables de entorno, en el `.env` del VPS, nunca en el repositorio.
5. **Empleados**: empresa patrón y datos fiscales (nombre fiscal, CP, régimen 605...). Puede cargarlos con la importación de Excel/CSV y completarlos en el expediente.

## 3. Integrarlo a Zada ERP

No tuvimos acceso al código de Zada: solo sabemos que es Python, corre en el VPS de Hostinger y su interfaz es una SPA. Elija la opción que corresponda:

### Opción A (recomendada): servicio aparte en el mismo VPS

Así se despliega hoy y no toca el código de Zada.

1. Levante este Compose en el VPS. Publíquelo con el proxy HTTPS en un subdominio (por ejemplo `nomina.su-dominio`) o en una ruta (`/nomina/`).
2. En el menú de la SPA de Zada, agregue un enlace a ese subdominio. La interfaz ya tiene el logo y los colores de Zada.
3. Si Zada debe ver la contabilidad, puede leer en PostgreSQL las tablas `polizas_contables`, `poliza_detalles`, `movimientos_tesoreria` y `recibos_nomina`, con un usuario de solo lectura. La otra vía es leer la tabla `eventos_integracion`.
4. Inicio de sesión único: cuando sepamos cómo autentica Zada (sesión, JWT u OAuth), se agrega un backend de autenticación de Django que acepte su token.

### Opción B: Zada está hecho en Django

1. Copie las carpetas `personal`, `empresas`, `contabilidad`, `tesoreria` y `nomina_fiscal` al proyecto de Zada.
2. En `settings.py`, agregue esas apps a `INSTALLED_APPS`, `personal.context.navegacion` a `context_processors`, `TIME_ZONE = "America/Monterrey"` y `MEDIA_ROOT`. Instale las dependencias de `app/requirements.txt`.
3. En `urls.py`, agregue `path("", include("nomina_fiscal.urls"))` y `path("", include("personal.urls"))`, o bajo un prefijo como `path("rh/", ...)`.
4. Revise los choques de nombres: si Zada ya tiene tablas de empresas, cuentas contables o pólizas, una de las dos debe adaptarse. Lo más simple es apuntar `empresas.Empresa` a la tabla de Zada con `db_table` y `managed = False`.
5. `python manage.py migrate` y corra las pruebas: `python manage.py test personal empresas contabilidad tesoreria nomina_fiscal`.

### Opción C: Zada usa otro framework (FastAPI, Flask...)

Use la opción A. El esquema SQL (`docs/tesoreria/esquema.sql` y `docs/nomina-fiscal/esquema.sql`) documenta las tablas, por si Zada necesita leerlas o crearlas en su propia base. La lógica de cálculo, timbrado y pólizas vive en los servicios de Python (`nomina_fiscal/servicios/` y `nomina_fiscal/timbrado/`). Se pueden exponer como API REST cuando Zada las necesite.

Para adaptar la integración exacta necesitamos: el `CLAUDE.md` de Zada, sus modelos o su esquema de base de datos (empresas, empleados, contabilidad), cómo autentica a los usuarios y un ejemplo del layout de importación de su CONTPAQi.

## 4. Pruebas

```bash
cd app
python manage.py test personal empresas contabilidad tesoreria nomina_fiscal        # SQLite
DATABASE_URL=postgres://usuario:clave@localhost/base python manage.py test ...        # PostgreSQL
python manage.py cargar_demo --password prueba-e2e-123 && python manage.py runserver &
E2E_PASSWORD=prueba-e2e-123 pytest e2e --base-url http://localhost:8000              # navegador (Playwright)
```
