# Demo funcional del módulo de personal (Django)

Primera versión que funciona de verdad del diseño en `docs/arquitectura-v0.3.md`: base de datos, checadas guardadas, autorizaciones, vacaciones y prenómina con exportación para CONTPAQi. **Todos los datos son ficticios.**

## Cómo correrla

Necesitas Python 3.12 o más reciente.

```bash
cd app
python -m venv .venv
# Windows: .venv\Scripts\activate    ·    Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_demo --password "elige-una-clave"
python manage.py runserver
```

Abre http://localhost:8000 y entra con:

| Usuario | Qué ve |
| --- | --- |
| `rh` | Todo: empleados, relojes, prenómina y catálogos (`/admin/`) |
| `supervisor` | Solo su equipo de campo: tablero, autorizaciones, checadas y mapa |

La contraseña es la que pusiste en `--password` (si no pones nada, `cargar_demo` usa `demo1234`; solo para tu computadora). El PIN de kiosco de todos los empleados de la demo es `1234`.

Con Docker: `docker build -t personal-demo app && docker run -p 8000:8000 -e DEMO_PASSWORD=elige-una-clave personal-demo`. Para un entorno igual al del VPS (PostgreSQL, gunicorn y respaldos) ver [deploy/README.md](../deploy/README.md).

`cargar_demo` borra la base y genera 50 empleados (35 de sucursal y 15 de campo), unas 3,500 checadas desde el inicio de la quincena anterior hasta hoy, ausencias, horas extra y tres periodos quincenales. Puedes volver a correrlo cuando quieras empezar de cero.

## Pruebas automáticas

Corren solas en GitHub Actions con cada cambio (`.github/workflows/pruebas.yml`). Para correrlas en tu computadora:

```bash
pip install -r requirements-dev.txt
python manage.py test personal                         # 62 pruebas de Django (SQLite)
DATABASE_URL=postgres://usuario:clave@localhost/base python manage.py test personal   # las mismas en PostgreSQL

# Navegador (Playwright): necesita la demo corriendo con la misma contraseña
python -m playwright install chromium
python manage.py cargar_demo --password prueba-e2e-123 && python manage.py runserver &
E2E_PASSWORD=prueba-e2e-123 pytest --base-url http://localhost:8000        # agrega --headed para ver el navegador
```

| Nivel | Dónde | Qué cubre |
| --- | --- | --- |
| Reglas de negocio | `personal/tests.py` | ID automático, importación, ADMS, geocerca, LFT, horas extra, prenómina y Excel CONTPAQi |
| Vistas y permisos | `personal/tests_vistas.py` | Cada pantalla para RH y supervisor, permisos, kiosco, WhatsApp, autorizaciones, prenómina, datos basura, `cargar_demo` |
| Navegador | `e2e/test_recorrido.py` | Entrar, alta y edición, importación CSV, checadas y exportación, mapa, reloj ADMS y PIN sin asignar, kiosco con webcam, WhatsApp con geocerca y autorización, vacaciones, reporte imprimible, prenómina y Excel |
| Infraestructura | `deploy/pruebas_humo.sh` | Docker Compose con PostgreSQL: arranque, estáticos, migraciones, `check --deploy`, respaldo y restauración |

## Qué probar

1. **Tablero**: presentes, retardos y faltas del día, últimas checadas y estado de los relojes.
2. **Simulador WhatsApp**: elige un empleado de campo y escribe `entrada`. El bot responde con un enlace de un solo uso (2 minutos). En la página de checada usa el GPS real o, en la computadora, el botón “A 640 m del sitio” y la “selfie de prueba”. La checada fuera de la geocerca queda **pendiente**.
3. **Por autorizar**: aparece la checada con selfie, mini mapa, distancia y motivo. Apruébala o recházala (rechazar pide comentario). Aquí también se aprueban horas extra y vacaciones.
4. **Relojes ZKTeco**: “Simular una huella” manda una línea ATTLOG al mismo receptor que usarán los relojes reales. Un PIN desconocido cae en la bandeja “Sin asignar” para ligarlo.
5. **Empleados → Importar Excel/CSV**: sube `personal/static/personal/ejemplos/empleados_ejemplo.csv`. Verás el mapeo automático (incluso con un encabezado mal escrito), la columna descartada y filas con errores a propósito. Al confirmar, cada alta recibe su ID `EMP-0xx`.
6. **Alta de empleado**: el ID se asigna solo al guardar.
7. **Vacaciones y permisos**: saldos con la tabla del art. 76 LFT, solicitudes y alerta del plazo de 6 meses.
8. **Reportes**: matriz de asistencia por periodo, lista para imprimir o guardar en PDF desde el navegador. Checadas exportables a Excel y CSV.
9. **Prenómina**: recalcula el periodo y abre el desglose de un empleado (cada importe dice de dónde sale). En **Cierre y timbrado** elige la modalidad: **A · Timbrar en Zada** (simulador de PAC: UUID ficticio, XML y PDF) o **B · CONTPAQi** (Excel o .txt, cierre externo e importación de UUID). Al autorizar se generan la póliza de provisión, la dispersión y los impuestos por enterar. Ver [docs/nomina-fiscal](../docs/nomina-fiscal/README.md).
10. **Kiosco web**: como RH, registra la PC; luego checa con ID, PIN y webcam.

## Qué incluye y qué no

| Incluye | Pendiente para la versión productiva |
| --- | --- |
| Alta con ID automático, edición con historial de movimientos | Papelería con archivos y alertas, foto de perfil, baja y finiquito |
| Importación Excel/CSV con sinónimos de Zada y CONTPAQi, similitud, vista previa y confirmación en una transacción | Excel de errores descargable |
| Receptor push ADMS (`/iclock/cdata`), importación USB, deducción de tipo de checada, duplicados, bandeja sin asignar, evidencia original inmutable | Probar contra un reloj real (Fase 0) y corrección automática de hora |
| WhatsApp simulado: enlace de un solo uso, GPS del navegador, selfie en vivo, geocerca, precisión, velocidad imposible, horas extra | Conexión a WhatsApp Cloud API de Meta (plantillas, firma `X-Hub-Signature-256`) |
| Autorización por supervisor con comentario obligatorio al rechazar | Escalamiento automático a RH después de 48 h y avisos por WhatsApp |
| Jornada diaria: retardos, faltas, comida, descanso y festivo laborado | Reglas de comida no checada definidas en el taller de Fase 0 |
| Vacaciones LFT con saldo, proporcionales y alerta | Prima vacacional pagada al aniversario según política |
| Prenómina estimada y Excel para CONTPAQi | Números de concepto reales de su CONTPAQi y cuadre importando el reporte de CONTPAQi |
| Checadas con cadena de hash (cada una guarda el hash de la anterior) | PostgreSQL, cifrado de CURP/RFC/NSS, Docker Compose en el VPS, respaldos |

## Notas técnicas

- Django 5.2 LTS, SQLite para la demo. La lógica vive en `personal/servicios/` (checado, jornada, vacaciones, prenómina, importación) para poder exponerla después por API REST a ERP Zada.
- Parámetros legales en `personal/servicios/parametros.py` (salario mínimo 2026 $315.04, tabla de vacaciones, horas dobles por semana de la reforma de 40 horas). En producción pasan a una tabla con vigencia. Validar con el asesor laboral y el contador.
- Pruebas: `python manage.py test personal` (19 pruebas, incluido el ejemplo de la sección 4.4 del documento: $6,787.50).
- Los mapas usan Leaflet (incluido en el repo) y mosaicos de OpenStreetMap, que requieren internet.
- Configuración por variables de entorno: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_ORIGINS`, `DEMO_PASSWORD`.
