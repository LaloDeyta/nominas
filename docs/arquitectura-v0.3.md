# Arquitectura — Sistema de Gestión de Personal y Asistencia (v0.3)

Versión 0.3 · 8 de diciembre de 2026

## Resumen ejecutivo

Para unos 50 empleados recomiendo **una sola aplicación Django** (monolito modular con plantillas y HTMX) y PostgreSQL, dentro del VPS de Hostinger donde ya vive ERP Zada. No requiere servidores ni licencias adicionales: el costo mensual nuevo es básicamente los mensajes de WhatsApp del personal de campo y el almacenamiento de respaldos externos.

El checado es **híbrido**:

- **Sucursal**: los relojes checadores ZKTeco que ya tienen (con huella) envían cada checada al servidor por internet. La hora oficial es la del reloj, vigilada contra el servidor. No se necesita IP fija porque es el reloj el que se conecta al servidor.
- **Campo**: el empleado escribe al bot de WhatsApp; el bot le envía un enlace de un solo uso que abre una página segura, toma la ubicación GPS en tiempo real del teléfono y una selfie con la cámara en vivo. Si está fuera de la geocerca, la checada pasa a autorización del supervisor.

Esta versión **aprovecha los relojes ZKTeco existentes**: no hay que comprar lectores ni instalar programas en las PCs, y el reloj guarda las checadas si se cae el internet. Con esas checadas el sistema genera reportes personalizados para pantalla, impresión, Excel y CSV, y un estimado de prenómina por periodo.

La versión 0.3 agrega el **ciclo de vida del empleado y la nómina**: alta con ID de empleado automático (por ejemplo `EMP-001`) y fotografía, expediente digital con alertas de papelería faltante, historial de movimientos, baja ordenada, y un perfil salarial con cálculo automático de cuotas IMSS, ISR, caja de ahorro y préstamos con control de saldos.

Además de los relojes, se puede checar desde una **PC registrada de la sucursal** (ID, PIN y foto por webcam) como canal adicional. La nómina oficial la sigue calculando y timbrando **CONTPAQi Nóminas**: el módulo le envía cada periodo las incidencias y los movimientos, y cuadra el resultado contra su propio cálculo.

El principio rector es la **defensa ante el Centro de Conciliación y el Tribunal Laboral**. Cada checada, incidencia, aprobación y documento se guarda como un registro inmutable con quién, cuándo, desde dónde y con qué evidencia, y el sistema exporta en minutos el expediente probatorio de un trabajador.

Dos cambios legales de 2026 hacen urgente el sistema:

- **Registro electrónico de jornada obligatorio desde el 1 de enero de 2027** (nueva fracción XXXIV del art. 132 LFT, DOF 1 de mayo de 2026), con multas de 250 a 5,000 UMA.
- **Reducción gradual de la jornada a 40 horas**: 46 h en 2027, 44 h en 2028, 42 h en 2029 y 40 h en 2030, con nuevos topes de horas extra.

### Supuestos (por confirmar)

| # | Supuesto | Impacto si es distinto |
| --- | --- | --- |
| S1 | Unos 50 empleados: cerca de 15 en campo (WhatsApp) y el resto en sucursales | Arriba de 300 conviene agregar Redis + Celery y separar la base de datos |
| S2 | Equipo de 1 a 2 desarrolladores | Con más gente, el roadmap se comprime |
| S3 | Confirmado: VPS de Hostinger donde corre ERP Zada (Python) | Un solo VPS concentra el riesgo: exige respaldos fuera del servidor y monitoreo |
| S4 | ERP Zada puede consumir una API REST y recibir webhooks HTTPS | Si solo acepta archivos, se agrega un exportador por lotes |
| S5 | Confirmado: el módulo calcula la nómina con IMSS, ISR, caja de ahorro y préstamos, a partir de la **prenómina** (incidencias) | Confirmado: CONTPAQi Nóminas calcula la nómina oficial y timbra; este módulo le envía incidencias y movimientos (sección 4.6) |
| S6 | El personal de campo tiene smartphone con WhatsApp, GPS y datos móviles | Sin datos no hay checado en tiempo real; se usaría checada diferida con revisión |
| S7 | Confirmado: sin IP fija; las sucursales tienen relojes ZKTeco con huella | Falta confirmar que el firmware de cada reloj tenga ADMS; si no, se usa un agente en una PC de la sucursal |
| S8 | Sin contrato colectivo que cambie vacaciones u horas extra | Un CCT obliga a parametrizar reglas por convenio |

Las reglas legales vienen de fuentes secundarias consultadas el 8 de diciembre de 2026. Antes de programarlas hay que validarlas con su asesor laboral contra el DOF; por eso el diseño las guarda como **parámetros configurables**, no fijas en el código.

## 1. Arquitectura tecnológica recomendada

Un solo lenguaje (Python), una sola aplicación web y una base de datos: lo mínimo que hay que operar para 50 usuarios, sin cerrar la puerta a crecer.

&#91;embedded content: arquitectura · 3 clientes, 8 módulos, 4 servicios de datos\]

La página de checado de campo y el panel web son parte de la aplicación Django, y los relojes ZKTeco de sucursal envían sus checadas a la misma aplicación; WhatsApp solo entrega el mensaje y el enlace. Zada consume la API y recibe webhooks del módulo de Integración.

### Stack (dimensionado para \~50 usuarios)

| Capa | Recomendación | Por qué | Alternativa al crecer |
| --- | --- | --- | --- |
| Backend / API | Python 3.12 + Django 5.2 LTS + Django REST Framework, una app por dominio | Mismo lenguaje que Zada; admin, autenticación, permisos y migraciones incluidos | FastAPI, si Zada lo usa |
| Frontend (panel) | Plantillas Django + HTMX + Alpine.js, estilos con Tailwind | Un solo código y un solo lenguaje; sin Node en el servidor; suficiente para tablas, formularios y aprobaciones | React, si se quiere una interfaz más rica |
| Página de checado en campo | Página móvil ligera servida por Django, con JavaScript nativo: API de geolocalización del navegador y cámara (getUserMedia) | Abre desde el enlace del bot, sin instalar nada | App nativa con detección de GPS falso |
| Mapas | Leaflet + OpenStreetMap | Sin costo a este volumen; dibujar geocercas y ver el mapa de checadas | Google Maps (cobra por carga) |
| Documentación de API | drf-spectacular (OpenAPI 3), Swagger UI en `/docs` | Contrato siempre al día |  |
| Base de datos | PostgreSQL 16 en el VPS, base y usuario propios, separados de Zada | Transaccional y robusta; a 50 empleados la distancia a la geocerca se calcula con la fórmula de haversine, sin PostGIS | PostGIS para polígonos complejos |
| Tareas en segundo plano | Django-Q2 usando PostgreSQL como cola | Sin Redis ni servicios extra: alertas, recálculo de score, reportes, procesamiento de webhooks | Celery + Redis |
| Archivos | Disco del VPS vía django-storages, fuera de la carpeta pública y con descarga controlada por permisos; respaldo diario cifrado a Backblaze B2 o Cloudflare R2 | Unos 3 GB al año si 15 personas checan en campo con fotos comprimidas a 200 KB | Almacenamiento S3 directo |
| WhatsApp | **WhatsApp Cloud API de Meta, conexión directa** | Sin intermediario; la API On-Premises se retiró en octubre de 2025 | Twilio (más caro, soporte más simple) |
| Verificación de rostro | MVP: el supervisor compara la foto contra la foto de referencia en el panel. Después, opcional: comparación automática local (InsightFace) | A 50 personas la revisión visual es viable y evita procesar biometría automática desde el inicio | AWS Rekognition |
| Autenticación | Usuario y contraseña con MFA (TOTP) para RH y supervisores; huella en los relojes ZKTeco de sucursal; OAuth2 client credentials para Zada | Cada sistema y cada checador con credencial revocable | SSO con Zada |
| Reportes | openpyxl (Excel), CSV nativo, WeasyPrint (PDF) | Sin licencias | Metabase |
| Infraestructura | Docker Compose: Nginx con TLS de Let's Encrypt, Gunicorn, worker de Django-Q2, PostgreSQL | Cuatro contenedores, reproducibles y portables | Servidor dedicado |
| Monitoreo | Sentry y UptimeRobot en sus planes gratuitos; logs con rotación | Avisos de errores y caídas | Grafana |
| CI/CD | GitHub Actions: pruebas y despliegue por SSH al VPS |  |  |
| Checado en sucursal | Relojes ZKTeco existentes enviando por ADMS (push) al VPS; si un modelo no lo soporta, agente en Python en una PC de la sucursal con pyzk (puerto 4370) | Aprovecha el hardware y las huellas ya registradas; el reloj guarda las checadas si se cae el internet | Importación del archivo descargado del reloj por USB |
| Reportes imprimibles | Plantillas HTML de Django convertidas a PDF con WeasyPrint (carta u oficio, logo, pie de firmas) | Diseño de impresión controlado y sin licencias | ReportLab |
| Checado web en PC (canal adicional) | Página de Django en modo kiosco en PCs registradas por RH: ID de empleado + PIN, foto con la webcam (getUserMedia) y hora del servidor | Para sucursales u oficinas sin reloj, o para quien no puede usar la huella; sin hardware nuevo | Comparación facial automática (Fase 5) |
| Importación de Excel y CSV | openpyxl en modo de solo lectura, módulo csv con charset-normalizer para la codificación, rapidfuzz para comparar encabezados | Ligeras y sin pandas; 2,000 filas se leen en segundos | pandas, si llegan archivos muy grandes |
| Nómina oficial y timbrado | CONTPAQi Nóminas, que ya usan: el módulo le entrega cada periodo las incidencias y los movimientos en el formato de su hoja de Excel | CONTPAQi sigue calculando y timbrando el CFDI; no se contrata otro timbrador | Conexión por el SDK de CONTPAQi si el volumen lo justifica |

### Despliegue en el VPS de Hostinger

El módulo vive en el mismo VPS que Zada pero **aislado**: contenedores, base de datos, usuario de PostgreSQL y subdominio propios (por ejemplo `personal.empresa.mx`). Nginx enruta cada subdominio a su aplicación.

- **Integración por API aunque compartan servidor.** Zada no lee las tablas del módulo ni al revés; se hablan por API y webhooks por la red interna de Docker. Así el módulo se puede mover de servidor sin tocar Zada.
- **Capacidad (supuesto)**: para 50 empleados el módulo necesita del orden de 1 vCPU y 1 a 2 GB de RAM adicionales a lo que ya usa Zada. Hay que revisar el plan actual del VPS.
- **Punto único de falla**: si el VPS cae, no se puede checar. Plan de contingencia: Meta reintenta los mensajes de WhatsApp por un tiempo, y RH captura las checadas del periodo caído como correcciones con evidencia. Respaldos fuera de Hostinger y alertas de disponibilidad.
- **Endurecimiento**: firewall con solo 80, 443 y SSH; SSH solo con llave; fail2ban; actualizaciones de seguridad automáticas.

### Costo de operación estimado

| Concepto | Costo mensual |
| --- | --- |
| Servidor | Sin costo adicional, si el VPS actual tiene recursos libres |
| Dominio y certificado | Sin costo (subdominio + Let's Encrypt) |
| Respaldos externos | Pocos dólares o menos con almacenamiento de objetos para algunas decenas de GB |
| Monitoreo | Sin costo en planes gratuitos |
| WhatsApp | Según personal de campo y tarifa de Meta para México (cálculo en la sección 3.6) |
| Relojes ZKTeco | Sin costo: se reutilizan los existentes (verificar que su firmware tenga ADMS) |

### Monolito modular

Una sola aplicación, pero cada dominio es una app de Django con sus modelos, su API y sin acceso directo a las tablas de otra app. Se comunican por servicios internos y **eventos de dominio**.

1. **Core / Organización**: empresas, sucursales, geocercas, departamentos, puestos, horarios.
2. **Expediente**: empleados, contratos, documentos, historial.
3. **Asistencia**: checadas, jornadas, horas extra, autorizaciones fuera de geocerca.
4. **Canales de checado**: receptor de relojes ZKTeco en sucursal y bot de WhatsApp con página de captura.
5. **Ausencias**: vacaciones, permisos, incapacidades, saldos.
6. **Incidencias y Score**: catálogo, registro, motor de puntuación.
7. **Reportes**: prenómina estimada, reportes personalizados e imprimibles, exportaciones, mapa de checadas, analítica.
8. **Integración**: API pública, webhooks salientes, outbox, mapeo con Zada.

Ejemplo de evento: cuando un supervisor aprueba horas extra, Asistencia publica `overtime.approved`. Lo escuchan Score, Reportes (actualiza la prenómina) e Integración (encola el webhook a Zada). Si algún día Asistencia se separa en otro servicio, cambia el transporte del evento, no la lógica.

### Integración con ERP Zada desde el diseño

- **API REST versionada** (`/api/v1/...`) con contrato OpenAPI 3 publicado en `/docs`, revisado con el equipo de Zada.
- **Llaves externas**: cada entidad compartida (empleado, departamento, puesto, sucursal, centro de costos) tiene `id` (UUID interno) y `external_ref` (la clave en Zada).
- **Patrón Outbox**: cada evento se guarda en `outbox_events` en la misma transacción; un worker lo entrega como webhook. No se pierden eventos si Zada está caído.
- **Webhooks firmados** con HMAC-SHA256 (`X-Signature`), reintentos con espera exponencial e idempotencia por `event_id`.
- **Autenticación máquina a máquina** con OAuth2 client credentials y permisos por alcance (`employees:read`, `payroll-incidents:read`).

Ejemplo de webhook hacia Zada:

```json
POST https://zada.empresa.mx/webhooks/personal
X-Signature: sha256=9f2c...
{
  "event_id": "0b8e7c1a-2f44-4f0e-9d0a-5d1b2a7c9e10",
  "type": "payroll_incident.created",
  "occurred_at": "2027-01-15T18:42:10-06:00",
  "data": {
    "employee_external_ref": "ZADA-000123",
    "period": "2027-01-Q1",
    "concept": "HORAS_EXTRA_DOBLES",
    "quantity": 3.0,
    "unit": "hours",
    "source_id": "ot_7f3a..."
  }
}
```

### Seguridad y protección de datos

- **Ley de datos personales**: la nueva Ley Federal de Protección de Datos Personales en Posesión de los Particulares (2025) aplica. Selfies, rostro y ubicación son datos sensibles: aviso de privacidad específico y consentimiento expreso del trabajador, con evidencia guardada. La ubicación **solo se toma al checar**, nunca se rastrea al empleado durante el día.
- **Cifrado**: TLS en tránsito; disco y respaldos cifrados; CURP, RFC, NSS y cuenta bancaria cifrados a nivel aplicación.
- **Mínimo privilegio**: roles Administrador RH, Supervisor, Nóminas, Empleado y Auditor, con alcance por sucursal o departamento.
- **Bitácora inmutable**: altas, cambios, aprobaciones y descargas de documentos en `audit_log` (solo inserción) con usuario, IP, antes y después.
- **Integridad de checadas**: ninguna checada se edita ni se borra; una corrección es un registro nuevo con motivo, autor y aprobación. Cada checada lleva un hash encadenado con la anterior del mismo empleado.
- **Retención**: parámetro por tipo de documento. La LFT (art. 804) pide conservar controles de asistencia durante el último año y un año después de terminada la relación; conviene más tiempo por la prescripción de acciones, a definir con su abogado.
- **Respaldos**: volcado cifrado de PostgreSQL cada noche y copia de archivos fuera de Hostinger, retención de 35 días, más el snapshot del VPS; prueba de restauración trimestral.

## 2. Diseño de la base de datos

La base se organiza en ocho esquemas de PostgreSQL, uno por módulo. Tres reglas la mantienen limpia para Zada: todas las tablas usan `id UUID`, las entidades compartidas llevan `external_ref`, y los hechos (checadas, incidencias, puntos de score) **solo se insertan, nunca se actualizan ni se borran**.

Campos comunes en todas las tablas: `id`, `company_id` (multiempresa), `created_at`, `created_by`, `updated_at`, `updated_by`. Se omiten abajo para no repetirlos.

### 2.1 Organización (esquema `core`)

| Tabla | Campos clave | Relaciones y notas |
| --- | --- | --- |
| `companies` | razon\_social, rfc, registro\_patronal\_imss, external\_ref | 1:N con todo |
| `branches` (sucursales) | nombre, dirección, lat, lng, radio\_m (geocerca circular), zona\_horaria | N:1 company |
| `branch_networks` | branch\_id, ip\_o\_rango (CIDR, por ejemplo 189.203.45.10/32), descripción, activo | Opcional: solo si alguna sucursal llega a tener IP fija; hoy no se usa |
| `work_sites` (sitios de campo) | nombre (cliente, obra, ruta), lat, lng, radio\_m o polígono (GeoJSON), activo, external\_ref | Geocercas fuera de sucursal |
| `employee_site_assignments` | employee\_id, work\_site\_id, fecha\_inicio, fecha\_fin, dias\_semana | Dónde se espera que cheque cada empleado de campo |
| `departments` | nombre, parent\_id (árbol), cost\_center, external\_ref | N:1 company |
| `positions` (puestos) | nombre, nivel, salario\_min, salario\_max, external\_ref | N:1 department |
| `work_schedules` (horarios) | nombre, tipo (diurna/nocturna/mixta), tolerancia\_min, minutos\_comida, comida\_pagada (bool) | 1:N schedule\_days |
| `schedule_days` | schedule\_id, dia\_semana, hora\_entrada, hora\_salida, comida\_inicio, comida\_fin, es\_descanso | N:1 work\_schedules |
| `holidays` | fecha, descripción, obligatorio\_lft (bool) |  |
| `legal_parameters` | clave, valor (JSON), vigente\_desde, vigente\_hasta | Reglas LFT versionadas por fecha (sección 4) |

### 2.2 Expediente (esquema `hr`)

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `employees` | numero\_empleado (ID generado, único e inmutable), nombre, apellidos, curp, rfc, nss (cifrados), fecha\_nacimiento, domicilio (calle, número, colonia, CP, municipio, estado), telefono\_whatsapp (E.164, único), email, foto\_referencia\_key, pin\_hash, contpaqi\_codigo, modalidad (SUCURSAL, CAMPO, MIXTO), sucursal\_base\_id, fecha\_ingreso, fecha\_antiguedad, estatus (activo/baja), external\_ref | La fecha de antigüedad puede diferir del ingreso (recontratación o sustitución patronal) |
| `employments` (relación vigente) | employee\_id, position\_id, department\_id, branch\_id, schedule\_id, supervisor\_id, tipo\_contrato, salario\_diario, vigente\_desde, vigente\_hasta | Una fila por periodo: el historial sale de aquí |
| `employee_movements` | employee\_id, tipo (ALTA, CAMBIO\_PUESTO, AUMENTO, CAMBIO\_HORARIO, CAMBIO\_SUCURSAL, BAJA, REINGRESO), fecha\_efectiva, valores\_antes (JSONB), valores\_despues (JSONB), motivo, documento\_id, aprobado\_por | Línea de tiempo del colaborador |
| `terminations` | employee\_id, fecha, tipo (renuncia, rescisión, mutuo acuerdo, término de contrato), causa\_art\_47, finiquito\_doc\_id, convenio\_ccl\_doc\_id | Liga con el convenio ante el Centro de Conciliación |
| `document_types` | nombre, obligatorio (bool), aplica\_a (puesto o todos), vence (bool), dias\_aviso | Catálogo inicial: contrato, INE, CURP, RFC (constancia de situación fiscal), NSS, comprobante de domicilio; RH agrega otros |
| `employee_documents` | employee\_id, document\_type\_id, storage\_key, sha256, version, fecha\_emision, fecha\_vencimiento, estatus (vigente/vencido/rechazado), subido\_por | El hash prueba que el archivo no se alteró |
| `trainings` y `employee_trainings` | curso, horas, fecha, constancia\_doc\_id (DC-3) |  |
| `consents` | employee\_id, tipo (aviso\_privacidad, biometricos, geolocalizacion), version\_aviso, aceptado\_en, canal, evidencia | Exigido por la ley de datos personales |

**Alerta de documentos faltantes o vencidos**: una vista calcula, por empleado, qué `document_types` obligatorios no tienen un `employee_documents` vigente. Un job diario avisa por correo o WhatsApp a RH y al empleado cuando falta un documento o vence en menos de `dias_aviso`. Esa misma vista alimenta la regla de score de cumplimiento de papelería.

### 2.2b Alta, ID de empleado y baja

El alta es un formulario de RH en pasos (datos generales, puesto y sucursal, perfil salarial, papelería). Al guardarlo, el sistema asigna el ID de empleado en la misma transacción, así nunca se repite ni se salta un número.

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `employee_id_sequences` | prefijo (ej. EMP), relleno (3 dígitos), siguiente, separador, por\_sucursal (bool) | Formato configurable: `EMP-001`, `MTY-0001` o solo consecutivo. Se bloquea la fila al asignar |
| `onboarding_checklists` | employee\_id, tarea (alta IMSS, contrato firmado, número en relojes ZK, WhatsApp registrado, aviso de privacidad), responsable, hecho\_en | El alta queda completa cuando todas las tareas están hechas |
| `offboarding_checklists` | employee\_id, tarea (finiquito, baja IMSS, quitar de relojes ZK, desactivar WhatsApp, devolver equipo, saldar préstamo), responsable, hecho\_en | El préstamo pendiente se descuenta del finiquito |

**Datos que pide el alta**: nombre completo, domicilio, fecha de nacimiento, fotografía de perfil (tomada con la cámara o subida, la misma que se usa para validar selfies de campo), fecha de inicio de labores, puesto, departamento, sucursal, modalidad (sucursal o campo), supervisor y horario. CURP, RFC y NSS se validan por formato al capturarlos.

**Expediente digital**: la ficha del empleado muestra la papelería con semáforo (vigente, por vencer, faltante), visor del archivo y versiones anteriores; y una línea de tiempo con `employee_movements` y `employee_trainings` (aumentos, cambios de puesto, capacitaciones, bajas).

### 2.2c Carga masiva desde Excel o CSV

En el módulo de alta hay un botón para subir un archivo `.xlsx` o `.csv`. El sistema solo toma las columnas que corresponden a campos del formulario, descarta las demás y muestra una vista previa; nada se guarda hasta que RH confirma.

1. **Leer**: openpyxl para Excel (primera hoja o la que elija RH) y el módulo csv con detección de separador y codificación (UTF-8 o Windows-1252). Tope de 2,000 filas y 5 MB.
2. **Mapear encabezados**: se normalizan (minúsculas, sin acentos ni espacios) y se comparan con un diccionario de sinónimos por campo, por ejemplo "Nombre(s)", "Nombre completo" o "Empleado" van a nombre; "F. ingreso" o "Fecha de alta" van a fecha de ingreso. Si no hay coincidencia exacta se usa similitud de texto (rapidfuzz, umbral 85%).
3. **Descartar**: las columnas sin campo se listan como "ignoradas" y no se guardan. RH puede corregir el mapeo con un selector por columna antes de seguir.
4. **Validar cada fila**: fechas (dd/mm/aaaa, aaaa-mm-dd o número de serie de Excel), formato de CURP, RFC y NSS, salario mayor o igual al mínimo, puesto, departamento y sucursal existentes en catálogo, y duplicados por CURP o RFC contra la base y dentro del archivo.
5. **Vista previa**: tabla con semáforo por fila (lista, con advertencia, con error) y el detalle de cada problema. Las filas con error no se importan; se pueden corregir en la vista o descargar en un Excel de errores.
6. **Confirmar**: las filas válidas se dan de alta en una sola transacción, cada una con su ID consecutivo y su movimiento ALTA en el historial.

**Nombres de columnas de ERP**: el diccionario de sinónimos ya incluye encabezados típicos de exportaciones de Zada y de CONTPAQi Nóminas: Código, Clave, NumEmpleado, Nombre(s), Apellido paterno, Apellido materno, Fecha de alta, Salario diario, SBC, Número de seguridad social, Departamento y Puesto. Si el archivo trae nombre y apellidos por separado, se unen en el nombre completo; el Código de CONTPAQi se guarda en `contpaqi_codigo`. Así la carga inicial de los 50 empleados puede salir del catálogo que ya tienen en CONTPAQi.

Ejemplo de mapeo:

| Columna del archivo | Campo del sistema | Cómo se reconoció |
| --- | --- | --- |
| Código | contpaqi\_codigo | Sinónimo de ERP |
| Apellido paterno + Apellido materno + Nombre | nombre completo | Unión de columnas |
| F. alta | fecha de ingreso | Sinónimo |
| Área | departamento | Similitud 88% |
| Talla de playera | (se descarta) | Sin campo |

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `import_batches` | archivo\_nombre, sha256, hoja, mapeo (JSON), columnas\_ignoradas, filas\_total, filas\_ok, filas\_error, estatus (VISTA\_PREVIA, CONFIRMADO, CANCELADO), subido\_por | Evidencia de quién cargó qué y cuándo |
| `import_rows` | batch\_id, numero\_fila, datos (JSON), errores (JSON), employee\_id | El archivo original se guarda cifrado 90 días |
| `import_field_aliases` | campo, alias | RH agrega sinónimos nuevos desde la vista de mapeo |

También se ofrece una plantilla de Excel descargable con las columnas exactas, para quien prefiera llenarla desde cero.

### 2.3 Asistencia (esquema `att`)

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `whatsapp_contacts` | employee\_id, wa\_id (teléfono E.164, único), verificado\_en, activo | Liga el número de WhatsApp al empleado; revocable |
| `checkin_links` | employee\_id, tipo\_checada, token\_hash, creado\_en, expira\_en (2 min), usado\_en, wa\_message\_id | Enlace de un solo uso que manda el bot |
| `punches` (checadas) | employee\_id, tipo (ENTRADA, SALIDA\_COMIDA, REGRESO\_COMIDA, SALIDA), canal (RELOJ\_ZK, WHATSAPP, PANEL\_RH), ocurrida\_en (hora oficial), hora\_reloj, hora\_servidor\_recepcion, time\_clock\_id, raw\_clock\_log\_id, metodo\_identificacion (HUELLA, CONTRASEÑA, TARJETA, SELFIE), branch\_id o work\_site\_id, lat, lng, precision\_m, distancia\_m, dentro\_geocerca (bool), foto\_key, foto\_sha256, validaciones (JSON), estatus (VALIDA, PENDIENTE\_AUTORIZACION, RECHAZADA), prev\_hash, hash | Inmutable; `validaciones` guarda el resultado de cada control |
| `punch_reviews` | punch\_id, motivo (FUERA\_GEOCERCA, PRECISION\_BAJA, FOTO\_DUDOSA, RELOJ\_DESFASADO, SIN\_HUELLA, TIPO\_DUDOSO, VELOCIDAD\_IMPOSIBLE), revisado\_por, decision (APROBADA, RECHAZADA), comentario, decidido\_en | Autorización del supervisor |
| `punch_corrections` | employee\_id, fecha, tipo, hora\_propuesta, motivo, evidencia\_key, solicitado\_por, aprobado\_por, estatus | Olvidos de checada; nunca borra la original |
| `workdays` (jornada calculada) | employee\_id, fecha, schedule\_id, entrada, salida, minutos\_trabajados, minutos\_comida, minutos\_retardo, minutos\_extra\_calculados, resultado (ASISTENCIA, RETARDO, FALTA, DESCANSO, VACACIONES, INCAPACIDAD, PERMISO), cerrada (bool) | Se recalcula hasta el cierre del periodo |
| `overtime_requests` | employee\_id, fecha, horas\_solicitadas, motivo, origen (whatsapp, reloj, supervisor), estatus, aprobado\_por, horas\_aprobadas, horas\_dobles, horas\_triples | Solo cuentan horas aprobadas y respaldadas por checadas |
| `payroll_periods` | tipo (semanal/quincenal), fecha\_inicio, fecha\_fin, estatus (abierto, cerrado, enviado\_a\_zada) | Al cerrar se congelan las jornadas |

Ejemplo de una checada de campo que quedó pendiente de autorización:

```json
{
  "employee": "000123 · Luis García",
  "tipo": "ENTRADA",
  "canal": "WHATSAPP",
  "ocurrida_en": "2027-02-03T08:51:12-06:00",
  "work_site": "Obra Cumbres",
  "lat": 25.7342, "lng": -100.3891, "precision_m": 18,
  "distancia_m": 640,
  "dentro_geocerca": false,
  "validaciones": {
    "enlace_un_solo_uso": "ok",
    "ubicacion_fresca_seg": 4,
    "precision": "ok",
    "velocidad_desde_ultima_km_h": 22,
    "selfie_camara_en_vivo": "ok",
    "geocerca": "fuera (radio 200 m)"
  },
  "estatus": "PENDIENTE_AUTORIZACION"
}
```

### 2.4 Ausencias (esquema `abs`)

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `leave_types` | clave (VAC, PCG, PSG, INC\_EG, INC\_RT, INC\_MAT), con\_goce (bool), requiere\_documento, afecta\_score (bool) | Permiso con/sin goce, incapacidades IMSS |
| `vacation_entitlements` | employee\_id, año\_servicio (1, 2, 3...), periodo\_inicio, periodo\_fin, dias\_otorgados, dias\_tomados, dias\_pagados\_prima, vence\_en | Una fila por aniversario |
| `leave_requests` | employee\_id, leave\_type\_id, fecha\_inicio, fecha\_fin, dias\_habiles, motivo, documento\_id (folio de incapacidad), estatus, aprobado\_por, entitlement\_id |  |

### 2.5 Incidencias y score (esquema `perf`)

Aquí está el corazón del historial. La idea: **toda conducta relevante es un evento en un libro mayor (ledger)**, y el score es una suma calculada sobre ese libro, igual que el saldo de una cuenta bancaria.

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `incident_types` | clave, nombre, categoría (ASISTENCIA, DISCIPLINA, RECONOCIMIENTO, DOCUMENTOS), origen (AUTOMATICA o MANUAL), requiere\_evidencia, requiere\_testigos | Catálogo configurable |
| `incidents` | employee\_id, incident\_type\_id, fecha, descripción, origen\_tipo (workday, punch, acta, documento), origen\_id, registrado\_por, estatus (VIGENTE, ANULADA), anulada\_por, motivo\_anulacion | Una falta generada por `workdays` es automática; un acta la registra RH |
| `administrative_records` (actas) | incident\_id, hechos, fecha\_hechos, testigos (JSONB), declaracion\_trabajador, firmada\_por\_trabajador (bool), negativa\_firma (bool), documento\_id | Estructura que sirve como prueba ante conciliación |
| `score_rules` | clave, incident\_type\_id, puntos, tope\_por\_periodo, vida\_media\_dias, vigente\_desde, vigente\_hasta, version | Las reglas se versionan: cambiar puntos no altera el pasado |
| `score_events` (ledger) | employee\_id, rule\_id, rule\_version, puntos, ocurrido\_en, origen\_tipo, origen\_id, revertido\_por\_id | Solo inserción. Anular una incidencia agrega un evento de reversa |
| `score_snapshots` | employee\_id, fecha, score\_actual, score\_historico, percentil\_depto, desglose (JSONB) | Una foto diaria para gráficas y ranking rápido |

### 2.6 Integración y auditoría (esquemas `int` y `audit`)

| Tabla | Campos clave |
| --- | --- |
| `outbox_events` | event\_type, aggregate\_id, payload (JSONB), created\_at, published\_at, intentos |
| `webhook_subscriptions` | destino\_url, secreto (cifrado), eventos\[\], activo |
| `webhook_deliveries` | event\_id, subscription\_id, http\_status, respuesta, intento, siguiente\_intento |
| `external_mappings` | entidad, id\_interno, sistema (ZADA), id\_externo |
| `audit_log` | actor\_id, acción, entidad, entidad\_id, antes (JSONB), después (JSONB), ip, user\_agent, ocurrido\_en |

### 2.6b Relojes, reportes y prenómina (esquemas `att` y `rep`)

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `time_clocks` (relojes ZKTeco) | branch\_id, numero\_serie (único), modelo, firmware, forma (ADMS, AGENTE, USB), ip\_local, ultima\_conexion, desfase\_seg, activo | Solo se aceptan envíos de relojes dados de alta |
| `clock_agents` | branch\_id, nombre de la PC, client\_id, secreto\_hash, version, ultima\_conexion | Solo para relojes sin ADMS |
| `clock_user_map` | time\_clock\_id (o todos), pin\_reloj, employee\_id, vigente\_desde, vigente\_hasta | Liga el número del reloj con el empleado |
| `raw_clock_logs` | time\_clock\_id, pin\_reloj, hora\_reloj, estado\_reloj, tipo\_verificacion (huella, contraseña, tarjeta), linea\_original, recibido\_en, punch\_id, estatus (PROCESADO, DUPLICADO, SIN\_ASIGNAR) | Solo inserción; evidencia original. Único por (reloj, pin, hora) |
| `report_templates` | nombre, tipo, filtros (JSON), columnas (JSON), agrupacion, formato\_papel, orientacion, compartida (bool), creado\_por | Plantillas de reportes personalizados |
| `payroll_estimates` | payroll\_period\_id, employee\_id, salario\_diario, total\_percepciones, version\_reglas, estatus (BORRADOR, REVISADO, ENVIADO) | Una por empleado y periodo |
| `payroll_estimate_lines` | payroll\_estimate\_id, concepto, cantidad, unidad, importe, origen\_tipo, origen\_id | Cada línea apunta a lo que la originó |

### 2.6c Nómina (esquema `pay`)

La nómina toma la prenómina de cada periodo (`payroll_estimates`) y le aplica retenciones y descuentos. Todas las tasas y tablas legales viven en tablas con vigencia, así un cambio de ley es una carga de datos, no un cambio de código.

| Tabla | Campos clave | Notas |
| --- | --- | --- |
| `payroll_profiles` | employee\_id, tipo\_salario (diario o mensual), salario\_diario, periodicidad (semanal, catorcenal, quincenal, mensual), factor\_integracion, registro\_patronal\_id, forma\_pago, clabe (cifrada), vigente\_desde | Una fila por cambio de sueldo; el historial sale de aquí |
| `legal_parameters` | clave (UMA, SALARIO\_MINIMO, SM\_FRONTERA, SUBSIDIO\_PCT, TOPE\_SBC\_UMA), valor, vigente\_desde, fuente | Valores por año; RH o el contador los actualizan |
| `isr_brackets` | año, periodicidad, limite\_inferior, cuota\_fija, porcentaje\_excedente | Tarifas del art. 96 LISR (Anexo 8 de la RMF) |
| `imss_rates` | ramo, base (UMA, SBC, excedente de 3 UMA), tasa\_patron, tasa\_obrero, vigente\_desde | Una fila por ramo |
| `cesantia_brackets` | año, desde\_uma, hasta\_uma, tasa\_patron | La tasa patronal sube cada año hasta 2030 |
| `employer_registrations` | registro\_patronal, prima\_riesgo\_trabajo, estado, tasa\_isn, vigente\_desde | La prima de riesgo cambia cada año con la declaración anual |
| `savings_plans` | employee\_id, tipo (porcentaje o monto fijo), valor, aportacion\_patron, fecha\_reparto, vigente\_desde | Caja de ahorro configurable por empleado |
| `loans` | employee\_id, tipo (empresa, personal, INFONAVIT, FONACOT), monto, saldo, descuento\_por\_periodo, numero\_pagos, tasa\_interes, estatus, autorizado\_por | El saldo nunca se edita a mano: baja con cada pago |
| `loan_movements` | loan\_id, payroll\_run\_id, tipo (DESCUENTO, ABONO\_EXTRA, AJUSTE), importe, saldo\_despues | Estado de cuenta del préstamo |
| `payroll_runs` | periodo, tipo (ordinaria, extraordinaria, finiquito), estatus (BORRADOR, CALCULADA, AUTORIZADA, CERRADA), version\_reglas, autorizado\_por | Una nómina cerrada ya no se recalcula; se corrige en la siguiente |
| `payroll_lines` | payroll\_run\_id, employee\_id, concepto, clase (PERCEPCION, DEDUCCION, APORTACION\_PATRON), importe\_gravado, importe\_exento, importe, origen\_tipo, origen\_id | Cada línea enlaza con lo que la originó (checada, préstamo, tabla de ISR) |
| `contpaqi_concept_map` | concepto\_interno, archivo (DIAS\_HORAS o PDO), concepto\_contpaqi (número y nombre), modo (VALOR o IMPORTE), vigente\_desde | Traduce cada concepto del módulo al de CONTPAQi |
| `contpaqi_exports` | payroll\_run\_id, tipo\_periodo, ejercicio, numero\_periodo, archivo, sha256, generado\_por, generado\_en, cuadre\_estatus, diferencias (JSON) | Qué se mandó, cuándo y si cuadró |
| `checkin_devices` | branch\_id, nombre, token\_hash, huella\_navegador, registrado\_por, ultima\_conexion, activo | PCs autorizadas para el checado web |

### 2.7 Cómo se calcula el score

Cada empleado arranca con **70 puntos** el día de su alta (supuesto, ajustable). El score es la base más la suma de sus eventos, limitado entre 0 y 100. Se publican dos cifras:

- **Score actual**: los eventos pesan menos con el tiempo (vida media configurable, por ejemplo 180 días). Refleja cómo se comporta hoy y permite que alguien se recupere.
- **Score histórico**: suma sin decaimiento de toda su estancia. Es el expediente de largo plazo.

```latex
\text{Score actual} = \min\left(100,\ \max\left(0,\ 70 + \sum_{i} p_i \cdot 0.5^{\,d_i / h_i}\right)\right)
```

Donde p es los puntos del evento, d los días transcurridos desde el evento y h la vida media de su regla. Un evento con vida media vacía no decae (por ejemplo, una rescisión o un reconocimiento mayor).

Reglas iniciales propuestas (todas editables):

| Evento | Origen | Puntos | Tope | Vida media |
| --- | --- | --- | --- | --- |
| Semana completa sin retardos ni faltas | Automático (cierre semanal) | +1 | 1 por semana | 180 días |
| Retardo (después de la tolerancia) | Automático | −1 | 4 por quincena | 90 días |
| Retardo mayor a 30 min | Automático | −2 |  | 90 días |
| Falta injustificada | Automático | −5 |  | 365 días |
| Checada rechazada por ubicación o rostro | Automático (tras revisión) | −3 |  | 180 días |
| Acta administrativa | Manual RH | −8 |  | 365 días |
| Amonestación verbal registrada | Manual supervisor | −2 |  | 180 días |
| Reconocimiento | Manual (supervisor o RH) | +5 | 2 por mes | 365 días |
| Expediente 100% completo y vigente | Automático (mensual) | +2 | 1 por mes | 180 días |
| Documento obligatorio vencido más de 15 días | Automático | −2 | 1 por mes | 90 días |
| Capacitación concluida | Automático al cargar constancia | +3 |  | 365 días |

Las vacaciones, incapacidades, permisos autorizados y horas extra **no restan**: son derechos. Restarles puntos podría leerse como represalia o discriminación en un juicio.

**Ejemplo práctico.** Ana López entra el 1 de marzo de 2027 con 70 puntos. Al 30 de junio (día 121) tiene:

| Fecha | Evento | Puntos | Días transcurridos | Peso | Aporte |
| --- | --- | --- | --- | --- | --- |
| Mar a jun | 14 semanas perfectas | +14 | prom. 60 | 0.79 | +11.1 |
| 10 abr | Retardo | −1 | 81 | 0.54 | −0.5 |
| 22 abr | Falta injustificada | −5 | 69 | 0.88 | −4.4 |
| 15 may | Reconocimiento | +5 | 46 | 0.92 | +4.6 |
| 31 may | Expediente completo | +2 | 30 | 0.89 | +1.8 |

Score actual = 70 + 11.1 − 0.5 − 4.4 + 4.6 + 1.8 = **82.6**. Score histórico = 70 + 14 − 1 − 5 + 5 + 2 = **85**.

**Cómo se calcula técnicamente.** Cada vez que se inserta un `score_event`, se encola un recálculo del empleado; además, un job nocturno recalcula a todos (el decaimiento cambia aunque no haya eventos nuevos) y guarda `score_snapshots`. El ranking por departamento o sucursal sale de la foto del día, sin cálculos pesados. Como cada evento guarda la versión de la regla, siempre se puede explicar por qué alguien tiene su score: el desglose se muestra al empleado y al supervisor.

**Nota legal**: el score es una herramienta interna de gestión. Por sí solo no es causa de rescisión; las causas siguen siendo las del art. 47 LFT, acreditadas con actas y pruebas.

## 3. Flujo de seguridad y checado (sucursal y campo)

Dos canales con reglas comunes: cada checada guarda su evidencia (reloj o teléfono, tipo de verificación, foto o ubicación y las horas relevantes), y lo dudoso no se rechaza automáticamente sino que pasa a autorización del supervisor. **En campo la hora la pone el servidor; en sucursal es la hora del reloj checador**, vigilada contra el servidor (sección 3.1).

### 3.1 Checado en sucursal (relojes ZKTeco existentes)

Las sucursales ya tienen relojes ZKTeco con huella, así que el sistema no instala nada en las PCs ni compra lectores: **solo recibe las checadas que esos relojes ya registran**. Las huellas se quedan en los relojes; al servidor llega el registro (número de empleado en el reloj, fecha y hora, tipo de checada y forma de verificación). Eso además evita guardar datos biométricos en el servidor.

Hay tres formas de recibirlas, en orden de preferencia:

| Forma | Cómo funciona | Requisito | Cuándo usarla |
| --- | --- | --- | --- |
| 1. Envío directo (push ADMS) | El reloj se conecta por internet al servidor y envía cada checada en segundos. Como el reloj inicia la conexión, **no se necesita IP fija** en la sucursal | Firmware con la opción ADMS o "Servidor en la nube"; en el reloj se configura la dirección `personal.empresa.mx` y el puerto | Recomendada para todos los relojes que la tengan |
| 2. Agente en una PC de la sucursal | Un pequeño servicio en Python en una PC de la misma red lee el reloj cada 2 minutos por el puerto 4370 con la librería [pyzk](https://github.com/fananimi/pyzk) y envía las checadas al servidor, firmadas | Una PC encendida en horario laboral, en la misma red que el reloj | Relojes sin ADMS |
| 3. Importación de archivo | RH descarga las checadas del reloj a una USB y las sube en el panel | Ninguno | Respaldo si falla la red o el reloj |

Los protocolos de ZKTeco varían según el modelo y el firmware. Por eso la Fase 0 incluye conectar un reloj real al servidor de pruebas y capturar sus mensajes antes de programar el receptor.

**Mapeo de empleados.** Cada reloj identifica a la persona por el número que tiene registrado (PIN del reloj). El sistema guarda la relación entre ese número y el empleado. Recomendación: usar el mismo número de empleado en todos los relojes. Un registro con un número desconocido no se pierde: queda en una bandeja "Sin asignar" para que RH lo ligue.

Recepción paso a paso:

1. Ana pone su dedo en el reloj de Monterrey Centro a las 8:52; el reloj la identifica y guarda la checada en su memoria.
2. El reloj la envía al servidor (push ADMS), o el agente la lee en los siguientes 2 minutos.
3. El servidor verifica que el número de serie del reloj esté dado de alta y activo; si no, rechaza el envío y alerta a RH.
4. Guarda el registro original sin modificar (`raw_clock_logs`): serie, número, fecha y hora, estado, tipo de verificación y la línea tal como llegó. Este registro es la evidencia ante un juicio.
5. Descarta duplicados (mismo reloj, mismo número, misma hora), porque los relojes suelen reenviar.
6. Crea la checada: liga el número con el empleado y determina si es entrada, salida a comer, regreso o salida.
7. Recalcula la jornada del día y actualiza el tablero del supervisor.

**Tipo de checada.** Los relojes permiten elegir Entrada, Salida, Descanso, etc., pero es común que el empleado no presione la tecla correcta. El sistema guarda lo que marcó el reloj y además **deduce el tipo por la secuencia del día y el horario** (primera checada = entrada, la siguiente cerca de la hora de comida = salida a comer, y así). Si no se puede deducir, la checada se marca para revisión.

**Hora del reloj.** La hora oficial es la del reloj, como se pidió, con estas protecciones:

- El menú del reloj se protege con contraseña de administrador para que nadie cambie la hora.
- En cada conexión el servidor compara la hora del reloj con la suya y guarda el desfase; un desfase mayor a 2 minutos genera alerta a RH y marca las checadas afectadas para revisión.
- El servidor corrige la hora del reloj automáticamente: por ADMS cuando el firmware lo permite, o con el agente, que puede leer y ajustar la hora del reloj.
- Siempre se guardan las dos horas: `hora_reloj` y `hora_servidor_recepcion`.

Ejemplo: el internet de la sucursal se cae de 8:40 a 9:30. Ana checa a las 8:52 y el reloj guarda la checada. A las 9:30 el reloj reconecta y envía todo lo pendiente; el desfase medido es de 3 segundos, así que la checada queda `VALIDA` a las 8:52.

| Riesgo en sucursal | Control |
| --- | --- |
| Un compañero checa por otro | Huella en el reloj; reporte de checadas hechas con contraseña o tarjeta en lugar de huella (el reloj informa la forma de verificación) |
| Cambiar la hora del reloj | Menú con contraseña, vigilancia del desfase en cada conexión y corrección automática |
| Un reloj ajeno envía checadas falsas | Solo se aceptan números de serie dados de alta; el receptor usa una ruta y puerto propios, y se activa HTTPS donde el firmware lo soporte |
| Borrar checadas del reloj | El servidor ya tiene una copia en cuanto se envían; con ADMS el retraso es de segundos |
| Reloj desconectado varios días | Alerta si un reloj no se conecta en 30 minutos durante horario laboral; importación por USB como respaldo |

### 3.1b Checado web en PC o laptop (canal adicional a los relojes)

Los relojes ZKTeco siguen siendo el canal principal de sucursal porque la huella es la prueba más fuerte. El checado web se suma para oficinas o sucursales sin reloj, para cuando un reloj falla y para quien no puede usar la huella. Como las sucursales no tienen IP fija, la seguridad no depende de la red sino de **registrar cada PC**.

**Registro de la PC (una sola vez)**: RH genera en el panel un código de 8 caracteres que vence en 10 minutos y lo captura en la PC. El servidor guarda la PC en `checkin_devices` (sucursal, nombre, huella del navegador) y le entrega un token firmado que vive en una cookie segura. Una PC no registrada no puede checar; RH puede revocar cualquier PC en un clic.

**Checada paso a paso** (ejemplo: Carlos en Monterrey Centro, 9:02):

1. La PC muestra la pantalla de kiosco (Chrome en modo kiosco, pantalla completa, sin barra de direcciones).
2. Carlos escribe su ID `EMP-189` o escanea el QR de su gafete, y luego su PIN de 4 a 6 dígitos.
3. La webcam toma una foto en vivo al momento; no hay opción de subir archivo.
4. Elige el tipo: entrada, salida a comer, regreso de comer o salida. El sistema sugiere el siguiente según su última checada.
5. El servidor valida token de la PC, PIN y foto, y registra **su propia hora**, no la de la PC. La checada sale con canal WEB y la foto queda junto a la de referencia.
6. Pantalla de confirmación por 5 segundos: "Carlos Méndez · Entrada 9:02 · Folio W7K2".

| Fraude | Control |
| --- | --- |
| Un compañero checa por otro con su PIN | Foto obligatoria en cada checada; el supervisor ve fotos que no coinciden; muestreo aleatorio diario de 5% de fotos; comparación facial automática en Fase 5 |
| Adivinar un PIN | 5 intentos fallidos bloquean el PIN 15 minutos y avisan a RH |
| Checar desde casa con la URL | Solo PCs registradas con token; desde otro equipo la página no abre |
| Cambiar la hora de la PC | Siempre hora del servidor; sin internet no se checa en web (para eso está el reloj) |
| Tapar la cámara o foto en negro | Se detecta imagen oscura o sin rostro y la checada pasa a revisión |

**Comidas**: los tres canales registran las cuatro marcas del día (entrada, salida a comer, regreso, salida). En los relojes ZK se usan las teclas de estado del reloj. El sistema calcula el tiempo de comida contra la política (por ejemplo, 60 minutos): el exceso cuenta como retardo de comida y, si la comida no se registra, se aplica la regla definida en el taller de Fase 0 (descontar el tiempo fijo o marcar incidencia).

### 3.2 Checado en campo (WhatsApp con página de captura)

La API de WhatsApp permite pedir la ubicación con un botón, pero el usuario puede elegir cualquier punto del mapa o escribir una dirección ([Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/location-request-messages/)), y la documentación no ofrece recibir la ubicación en tiempo real (supuesto: no está disponible). Para cumplir el requisito de **GPS en tiempo real**, el bot no toma la ubicación: envía un enlace de un solo uso a una página propia que la lee directamente del GPS del teléfono al momento.

Vinculación (una sola vez): RH da de alta el celular del empleado; el sistema le envía una plantilla de bienvenida con el aviso de privacidad; el empleado responde ACEPTO, se guarda su consentimiento y se toma su foto de referencia. Un mensaje desde un número no registrado no se procesa.

Checada paso a paso:

1. **Luis** escribe "entrada" (o solo "hola") al número de la empresa.
2. **Servidor** valida la firma `X-Hub-Signature-256` de Meta, ignora mensajes duplicados e identifica a Luis por su número.
3. **Bot** responde con un botón de enlace: "Luis, toca el botón para registrar tu ENTRADA en Obra Cumbres. Vence en 2 minutos." \[Registrar entrada\].
4. **Página de captura** se abre en el navegador del teléfono (la primera vez pide permiso de ubicación y cámara). Lee el GPS con alta precisión y sin usar ubicaciones guardadas; si la precisión es peor que 100 m, reintenta hasta 3 veces.
5. **Cámara en vivo**: toma la selfie con la cámara frontal. No existe opción de subir una foto de la galería. Opcionalmente, una foto de evidencia con la cámara trasera (el sitio, la unidad, el cliente).
6. **Servidor** marca el enlace como usado, registra su propia hora, calcula la distancia a la geocerca asignada y corre las validaciones.
7. **Decisión**: si todo pasa, la checada es `VALIDA`; si algo falla, queda registrada como `PENDIENTE_AUTORIZACION` y aparece en la bandeja del supervisor.
8. **Confirmación** en la misma página: "Entrada 8:51 a.m. en Obra Cumbres · Folio C19D". Solo si quedó pendiente, el bot también avisa por WhatsApp: "Tu entrada quedó registrada, pero estás a 640 m de Obra Cumbres; tu supervisor la revisará".

**Horas extra en campo**: al registrar la salida 30 minutos o más después de su horario, la página pregunta si fueron horas extra y el motivo. El supervisor recibe una plantilla de WhatsApp con \[Aprobar\] \[Rechazar\] o lo resuelve en el panel. Se pagan las horas aprobadas y respaldadas por checadas, la menor de las dos, clasificadas en dobles o triples (sección 4).

**Comidas en campo**: el bot entiende "entrada", "comida", "regreso" y "salida", o muestra un menú con botones. Las cuatro checadas siguen el mismo flujo de enlace, GPS y selfie; la de comida puede hacerse fuera de la geocerca sin pasar a revisión, porque es común comer fuera del sitio.

| Fraude en campo | Control |
| --- | --- |
| Elegir un punto del mapa en WhatsApp | No se usa la ubicación de WhatsApp; el GPS se lee del teléfono al momento de checar |
| Reenviar el enlace a un compañero | Enlace de un solo uso, vence en 2 minutos, ligado al número; selfie obligatoria |
| Foto de la galería o foto de una foto | Solo cámara en vivo; revisión visual contra la foto de referencia; prueba de vida (parpadeo) como mejora posterior |
| App de GPS falso en Android | Señales que mandan a revisión: coordenadas idénticas en días distintos, precisión sospechosamente perfecta o constante, velocidad imposible entre dos checadas (por ejemplo, 300 km/h), ubicación tomada en menos de 1 segundo sin variación |
| Checar sin estar en el sitio | Geocerca por sitio asignado; fuera de ella siempre requiere autorización con motivo |
| Manipular la hora | Siempre hora del servidor |
| Mensajes falsos al servidor | Firma HMAC de Meta y HTTPS obligatorio |

**Limitación honesta**: ninguna página web puede detectar con certeza una app de GPS falso en un teléfono manipulado. Los controles anteriores la hacen detectable en la práctica y dejan evidencia; si el fraude aparece, la mejora es una app nativa con verificación de integridad del dispositivo (Fase 5).

### 3.3 Panel del supervisor

- **Bandeja "Por autorizar"**: checadas fuera de geocerca, desde una PC no registrada o con foto dudosa, y solicitudes de horas extra.
- Cada tarjeta muestra la foto junto a la de referencia, un mini mapa con el círculo de la geocerca y el punto de checada, la distancia, la precisión del GPS y las últimas 5 checadas del empleado.
- Aprobar o rechazar con comentario (obligatorio al rechazar). Lo pendiente más de 48 horas escala a RH.
- Ejemplo: "Luis García · Entrada 8:51 · 640 m de Obra Cumbres · precisión 18 m · Motivo del empleado: me mandaron a la bodega del cliente" \[Aprobar\] \[Rechazar\].

### 3.4 Mapa y reporte de ubicaciones

- Mapa (Leaflet) filtrable por fecha, empleado, sitio y estatus, con las geocercas dibujadas y cada checada como punto de color (verde válida, ámbar pendiente, rojo rechazada).
- Exportable a Excel y CSV con fecha, hora, empleado, tipo, canal, latitud, longitud, precisión, distancia y estatus; en PDF, la tabla con un mapa estático por día.

### 3.5 Reportes personalizados e impresión

Cada reporte se arma en una sola pantalla y se guarda como plantilla para reutilizarlo:

1. **Tipo**: asistencia, tarjeta de asistencia, recibo y resumen de prenómina con desglose de salario, horas extra, ISR, IMSS, préstamos y caja de ahorro, horas extra, saldo de vacaciones, incidencias, ubicaciones de checado, ranking de score.
2. **Filtros**: periodo, sucursal, departamento, modalidad (sucursal o campo), empleado, estatus.
3. **Columnas y agrupación**: el usuario elige qué columnas ver, en qué orden, y si agrupa por sucursal, departamento o empleado con subtotales.
4. **Salida**: pantalla, PDF listo para imprimir (carta u oficio, horizontal o vertical, con logo y pie de firmas), Excel y CSV.

Ejemplos de plantillas incluidas:

| Plantilla | Contenido | Uso |
| --- | --- | --- |
| Tarjeta de asistencia quincenal | Por empleado: cada día con entrada, comida, salida, retardos, horas extra y faltas; totales; espacio para firma del trabajador y del supervisor | Se imprime y firma cada quincena: es de las pruebas más fuertes ante conciliación |
| Prenómina estimada por sucursal | Una fila por empleado con días trabajados, faltas, horas extra dobles y triples, primas y percepciones estimadas | Revisión de RH antes de pasar a nómina |
| Horas extra por centro de costos | Horas aprobadas, dobles, triples e importe estimado por departamento | Control de costo |
| Checadas fuera de geocerca | Empleado de campo, fecha, distancia, decisión del supervisor y mapa | Auditoría del personal de campo |
| Incidencias del periodo | Retardos, faltas, actas y reconocimientos por empleado | Seguimiento disciplinario |

### 3.6 Costo de WhatsApp

Solo el personal de campo genera costo. Con la confirmación en la página, cada checada usa **1 mensaje facturable** del bot (el enlace); los avisos de pendiente y las aprobaciones de horas extra suman pocos más.

Ejemplo: 15 empleados de campo × 4 checadas × 22 días = unos 1,320 mensajes al mes, multiplicados por la tarifa de servicio de Meta para México vigente al contratar ([Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages/)). El personal de sucursal no usa WhatsApp para checar.

## 4. Reglas de la LFT que el sistema parametriza

Todas estas reglas viven en `legal_parameters` con fecha de vigencia, para que un cambio de ley sea un registro nuevo y no un cambio de código. Fuentes secundarias consultadas el 8 de diciembre de 2026; validar contra el DOF con su asesor laboral.

### 4.1 Vacaciones dignas (art. 76, vigente desde el 1 de enero de 2023)

| Años cumplidos | Días de vacaciones |
| --- | --- |
| 1 | 12 |
| 2 | 14 |
| 3 | 16 |
| 4 | 18 |
| 5 | 20 |
| 6 a 10 | 22 |
| 11 a 15 | 24 |
| 16 a 20 | 26 |
| 21 a 25 | 28 |
| 26 a 30 | 30 |
| 31 a 35 | 32 |

Fuente: [art. 76 LFT, SDV](https://sdv.com.mx/compendio/ley-federal-trabajo/articulo-76/); sin reformas desde el decreto del 27 de diciembre de 2022.

Reglas complementarias que el sistema aplica:

- **Prima vacacional** mínima de 25% sobre el salario de los días de vacaciones (art. 80).
- Al menos **12 días continuos** si el trabajador lo pide; el resto se distribuye como él decida (art. 78).
- Se generan en cada **aniversario** de la fecha de antigüedad y deben otorgarse dentro de los 6 meses siguientes (art. 81).
- Al terminar la relación se pagan las **vacaciones proporcionales** del año en curso (art. 79).
- Prescripción: el sistema alerta a RH antes de que un saldo envejezca (art. 516, plazo de un año; parámetro).

Ejemplo: Ana entra el 1 de marzo de 2027. El 1 de marzo de 2028 se crea su `vacation_entitlement` del año 1 con 12 días, con aviso de otorgamiento antes del 1 de septiembre de 2028. El 1 de marzo de 2033 (año 6) recibe 22 días. Si renuncia el 1 de septiembre de 2028, se le pagan 7 días proporcionales del año 2 (14 × 184/365 = 7.06) más cualquier saldo pendiente del año 1, con su prima.

### 4.2 Jornada máxima y registro electrónico (reforma 40 horas)

La reforma constitucional al art. 123 se publicó el 3 de marzo de 2026 y la reforma a la LFT el 1 de mayo de 2026, según [Vigifield](https://www.vigifield.com/ley-40-horas/) y [FiscoClic](https://blog.fiscoclic.mx/nomina/registro-electronico-de-jornada-laboral/).

| Año | Jornada máxima semanal | Horas extra semanales pagadas al doble (resto al triple) |
| --- | --- | --- |
| 2026 | 48 h | 9 h |
| 2027 | 46 h | 9 h |
| 2028 | 44 h | 10 h |
| 2029 | 42 h | 11 h |
| 2030 | 40 h | 12 h |

- **Registro electrónico obligatorio** del inicio y término de la jornada de cada trabajador desde el **1 de enero de 2027** (art. 132, fr. XXXIV), con multa de 250 a 5,000 UMA (art. 994, fr. IV Bis). La STPS aún no publica los lineamientos técnicos; el diseño ya cubre lo que piden las guías: identidad, entrada, salida, descansos, bitácora de cambios y exportación.
- **Límites de horas extra**: máximo 4 h extra por día y 12 h totales por día. Las fuentes difieren sobre el máximo de días por semana con horas extra (3 o 4): queda como parámetro hasta confirmarlo en el DOF.
- Menores de 18 años: sin horas extra. El sistema bloquea la solicitud según la fecha de nacimiento.

Ejemplo 2027: Luis tiene jornada de 46 h y en una semana trabaja 58 h, todas aprobadas. Son 12 h extra: 9 h al doble y 3 h al triple. El sistema además alerta si algún día pasó de 4 h extra o si excedió el número de días permitido.

### 4.3 Otros conceptos de prenómina

| Concepto | Regla | Cómo lo detecta el sistema |
| --- | --- | --- |
| Prima dominical | 25% adicional por trabajar en domingo (art. 71) | Checada válida en domingo |
| Descanso semanal laborado | Salario doble adicional (art. 73) | Checada en día marcado como descanso en su horario |
| Día festivo laborado | Salario doble adicional al ordinario (art. 75) | Checada en fecha de `holidays` obligatorio |
| Falta injustificada | Descuento del día y posible afectación al séptimo día | Jornada sin checadas ni ausencia autorizada |
| Incapacidad IMSS | Sin descuento por parte de la empresa según el ramo; requiere folio | Solicitud con documento de incapacidad |
| Permiso sin goce | Descuento de los días | Solicitud aprobada |

### 4.4 Estimado de prenómina

Al cierre de cada periodo el sistema calcula, por empleado, las **percepciones brutas estimadas** a partir de las jornadas, ausencias y horas extra aprobadas. Es un estimado para revisar y cargar a la nómina; las retenciones de IMSS e ISR, la caja de ahorro y los préstamos se aplican después, en la sección 4.5. Cada concepto y su regla son parámetros.

| Concepto | Cálculo |
| --- | --- |
| Sueldo del periodo | Salario diario × días del periodo (incluye el séptimo día) |
| Faltas injustificadas | − salario diario por falta, más la parte proporcional del séptimo día (1/6 por falta, parámetro) |
| Permisos sin goce | − salario diario por día |
| Incapacidades | Según el ramo y la política de la empresa (parámetro); el subsidio lo paga el IMSS |
| Horas extra dobles | Horas × valor hora × 2; valor hora = salario diario / horas de la jornada diaria |
| Horas extra triples | Horas × valor hora × 3 |
| Prima dominical | 25% del salario diario por domingo trabajado |
| Descanso o festivo laborado | Salario doble adicional por día |
| Prima vacacional | 25% del salario de los días de vacaciones gozados en el periodo |

Ejemplo: Ana gana $450 diarios, jornada de 8 horas y el domingo es día laboral en su horario (descansa los lunes). En la quincena del 1 al 15 de febrero de 2027 tuvo 1 falta injustificada, 3 horas extra dobles aprobadas y trabajó 2 domingos.

| Concepto | Detalle | Importe |
| --- | --- | --- |
| Sueldo | $450 × 15 días | $6,750.00 |
| Falta | −$450 | −$450.00 |
| Séptimo proporcional | −$450 / 6 | −$75.00 |
| Horas extra dobles | 3 h × $56.25 × 2 | $337.50 |
| Prima dominical | 2 × $450 × 25% | $225.00 |
| **Percepciones estimadas** |  | **$6,787.50** |

Cada importe enlaza con las checadas, ausencias o aprobaciones que lo originan, para que RH pueda explicar cualquier cifra.

### 4.5 Nómina con retenciones (IMSS, ISR, caja de ahorro y préstamos)

Con la prenómina autorizada, el motor calcula el neto en este orden. Cada paso usa la tabla vigente en la fecha de pago y deja su línea en `payroll_lines`.

1. **Percepciones**: las de la sección 4.4, separadas en gravadas y exentas. Ejemplos de exención: horas extra dobles 50% (hasta 5 UMA por semana), prima dominical hasta 1 UMA por domingo, prima vacacional hasta 15 UMA al año, aguinaldo hasta 30 UMA.
2. **Salario base de cotización (SBC)**: salario diario × factor de integración. El factor mínimo de ley es 1 + (15 días de aguinaldo + días de vacaciones × 25%) / 365, y sube con la antigüedad. Tope de 25 UMA.
3. **Cuotas IMSS del trabajador**: excedente de 3 UMA 0.40%, prestaciones en dinero 0.25%, gastos médicos de pensionados 0.375%, invalidez y vida 0.625%, cesantía y vejez 1.125%, por días cotizados. Las faltas restan días cotizados. Si el trabajador gana el salario mínimo, su cuota la paga el patrón (art. 36 LSS) y no se le descuenta IMSS.
4. **ISR**: tarifa del periodo sobre la base gravada, menos el subsidio para el empleo cuando el ingreso mensual no pasa del tope (2026: 15.02% de la UMA mensual, $536.22 al mes, ingresos de hasta $11,492.66).
5. **Caja de ahorro**: porcentaje o monto fijo; la aportación de la empresa se registra como percepción con su parte exenta.
6. **Préstamos**: descuento por periodo hasta liquidar el saldo; si el neto no alcanza, el descuento se recorta y el saldo se arrastra. INFONAVIT y FONACOT siguen los avisos de retención de cada institución. El neto se redondea hacia abajo a décimos con el concepto Ajuste al neto, igual que CONTPAQi.
7. **Neto a pagar** y **costo patronal** (IMSS patronal, INFONAVIT 5%, impuesto sobre nómina del estado).

Ejemplo con valores de 2026: Ana (sección 4.4) tiene 3 años de antigüedad, 16 días de vacaciones, caja de ahorro de 5% del sueldo y un préstamo de la empresa de $6,000 a 12 quincenas. Factor 1.0521, SBC $473.42, 14 días cotizados.

| Concepto | Detalle | Importe |
| --- | --- | --- |
| Percepciones | Sección 4.4 | $6,787.50 |
| Base gravada | $6,787.50 − $225.00 prima dominical exenta − $168.75 horas extra exentas | $6,393.75 |
| ISR | $499.20 + 16% × ($6,393.75 − $6,216.16), tarifa quincenal; sin subsidio porque gana más del tope | −$527.61 |
| IMSS trabajador | 0.40% sobre $121.49 de excedente + 2.375% sobre el SBC, × 14 días | −$164.20 |
| Caja de ahorro | 5% × $6,750.00 | −$337.50 |
| Préstamo empresa | Pago 1 de 12; saldo queda en $5,500.00 | −$500.00 |
| **Neto a pagar** |  | **$5,258.10** |

El neto incluye un ajuste al neto de $0.09. El costo patronal de IMSS e INFONAVIT de Ana en la quincena es de unos $1,674 (con prima de riesgo de 0.54355% y cesantía patronal de 2026, 7.513%). Para 2027 se cargan la UMA, el salario mínimo, las tarifas de ISR y la nueva tasa de cesantía cuando se publiquen; el ejemplo cambiará con ellas.

**Validación**: el motor de nómina corre 2 quincenas en paralelo con la nómina actual y su contador revisa cada diferencia antes de usarlo para pagar. El timbrado lo sigue haciendo CONTPAQi Nóminas (sección 4.6).

### 4.6 Envío a CONTPAQi Nóminas

CONTPAQi Nóminas queda como **cálculo oficial y timbrador**: tiene las tablas de ISR e IMSS que su proveedor actualiza cada año y ya emite los CFDI. Este módulo es la fuente de las incidencias y los movimientos, y su motor de la sección 4.5 sirve para revisar cada recibo antes de mandarlo y para cuadrar después.

CONTPAQi recibe movimientos desde Excel en la prenómina, por periodo, con dos exportaciones: días y horas, y percepciones, deducciones y obligaciones ([CONTPAQi](https://conocimiento.blob.core.windows.net/conocimiento/2024/Contables/Nominas/NotasTecnicas/NT_Listado_Reportes_Nominas/hoja_contpaq_i__nominas_excel.html)). Cada movimiento va por código de empleado y por concepto, "por valor" (días u horas) o "por importe" ([SP Consult](https://spconsult.com.mx/exportar-movimientos-a-nominas-desde-excel/)).

1. **Cierre del periodo**: RH autoriza la prenómina en el módulo (quincena 3 de 2027, por ejemplo).
2. **Archivo de días y horas**: faltas, incapacidades con folio y tipo, días de vacaciones, horas extra dobles y triples, domingos trabajados. Una fila por empleado (su código de CONTPAQi) y una columna por concepto.
3. **Archivo de percepciones y deducciones**: prima dominical, bonos, descuento de caja de ahorro, abono a préstamos, por importe.
4. **Carga en CONTPAQi**: quien opera la nómina pega los valores en la hoja de CONTPAQi y exporta; CONTPAQi marca en rojo lo que no acepta.
5. **Cálculo y timbrado** en CONTPAQi, como hoy.
6. **Cuadre**: se sube al módulo el reporte de nómina de CONTPAQi en Excel. El importador compara el neto, el ISR y el IMSS por empleado contra el motor y marca diferencias de más de $1.00. Al cuadrar, los saldos de préstamos y caja de ahorro se cierran.

Ejemplo de fila del archivo de días y horas: `Código 23 | Faltas 1 | Horas extra dobles 3 | Domingos 2 | Incapacidad 0`. Los nombres exactos de columnas y conceptos se toman de su CONTPAQi en la Fase 0; se guardan en `contpaqi_concept_map` para que cambiar un concepto no requiera programar.

**Lo que muestra su recibo de CONTPAQi** (quincena 22 de 2026): el motor y la exportación siguen ese mismo formato.

| Dato del recibo | Qué implica para el módulo |
| --- | --- |
| Código de empleado numérico (ej. 45) | `contpaqi_codigo` es un número sin ceros a la izquierda; se exporta tal cual |
| Periodo "22 04 Quincenal" y Días de pago 15.000 | La exportación lleva número de periodo y tipo de periodo 04; las faltas se envían como días y CONTPAQi baja los días de pago |
| Percepción P 001 / 001 Sueldo | Concepto 001 con agrupador SAT 001 |
| Otro pago OP 002 / 035 Subs al Empleo mes | El subsidio va como otro pago, aunque sea $0.00 |
| Deducción 004 / 099 Ajuste al neto | El neto se redondea a décimos; el motor replica el ajuste para cuadrar al centavo |
| SBC igual al salario mínimo y sin descuento de IMSS | Regla del art. 36 LSS: el patrón paga la cuota del trabajador de salario mínimo |
| Retenciones $0.00 | El subsidio cubrió el ISR del periodo, o CONTPAQi ajustó el ISR del mes en la segunda quincena; se confirma con el recibo de la primera quincena |

Los números de los demás conceptos (horas extra, prima dominical, IMSS, ISR, caja de ahorro, préstamos) se toman del catálogo de conceptos de su CONTPAQi y se cargan en `contpaqi_concept_map`.

## 5. Fases de desarrollo (roadmap)

El MVP es **checado híbrido (huella en sucursal y WhatsApp en campo) con prenómina básica**, porque es lo que exige la ley desde 2027 y lo que más protege en un juicio. Con 1 a 2 desarrolladores (supuesto S2) y 50 empleados, el MVP sale en la semana 11 y el sistema completo con integración a Zada en unas 30 semanas, incluida la nómina con retenciones (Fase 2b).

**Riesgo de calendario**: el registro electrónico de jornada es obligatorio desde el 1 de enero de 2027, en tres semanas, y el MVP no llegará a esa fecha. Mientras tanto conviene mantener el control actual y conservar sus registros; la STPS aún no publica sus lineamientos técnicos.

&#91;embedded content: roadmap · 5 fases, 5 criterios de salida\]

Cada fase termina en un criterio verificable; la Fase 5 (mejora continua) no tiene fecha fija.

1. **Fase 0: Arranque (2 semanas)**
   - Taller de reglas: horarios, tolerancias, política de horas extra, sucursales, sitios de campo con geocerca, catálogo de incidencias y puntos del score.
   - Alta en Meta: verificación del negocio, número dedicado y plantillas aprobadas (tarda días, se inicia el primer día).
   - Aviso de privacidad y consentimiento de foto y geolocalización revisados por su abogado; actualización del reglamento interior (PIN intransferible, uso del checador).
   - Primer borrador del contrato OpenAPI revisado con el equipo de Zada.
   - Infraestructura: repositorio, CI/CD y ambientes de pruebas y producción en el VPS. Inventario de relojes ZKTeco (modelo, firmware, si tienen ADMS) y prueba de conexión de un reloj real al servidor de pruebas.
   - **Sale cuando**: reglas firmadas por RH y número de WhatsApp verificado.
2. **Fase 1: MVP de checado híbrido (9 semanas)**
   - Organización: sucursales con IP autorizada, sitios de campo con geocerca dibujada en mapa, departamentos, puestos, horarios.
   - Empleados con datos generales, modalidad (sucursal, campo o mixto), PIN y foto de referencia; alta con ID automático y carga masiva desde Excel o CSV con vista previa.
   - Receptor de relojes ZKTeco por ADMS (o agente en PC), checado web en PC registrada con ID, PIN y foto, mapeo de números del reloj a empleados, vigilancia de la hora de cada reloj e importación por USB de respaldo. Estimado de prenómina y tarjeta de asistencia imprimible.
   - Bot de WhatsApp con enlace de un solo uso, página de captura con GPS en tiempo real y selfie en vivo, solicitud de horas extra.
   - Cálculo de jornada diaria: retardos, faltas, comida, horas extra dobles y triples.
   - Panel del supervisor: tablero del día, bandeja "Por autorizar" con foto y mini mapa, aprobación de horas extra.
   - Reportes de asistencia y prenómina en Excel y CSV; exportación del registro de jornada para la STPS.
   - Bitácora de auditoría y checadas inmutables desde el primer día.
   - **Sale cuando**: piloto con una sucursal y 5 empleados de campo durante 2 quincenas, con diferencia menor a 1% contra el control actual.
3. **Fase 2: Expediente y ausencias (5 semanas)**
   - Repositorio documental con tipos, versiones, vencimientos y alertas.
   - Historial del colaborador: movimientos, aumentos, capacitaciones, bajas con convenio.
   - Vacaciones con cálculo automático por antigüedad, saldos, prima y proporcionales.
   - Permisos con y sin goce, incapacidades con folio; aprobación en panel y WhatsApp; consulta de saldo desde el bot.
   - **Sale cuando**: los 50 expedientes cargados y los saldos de vacaciones validados por RH.
4. **Fase 3: Score, reportes y mapa (4 semanas)**
   - Catálogo de incidencias y actas administrativas con testigos y firma.
   - Motor de score con reglas versionadas, ledger y fotos diarias; ranking por departamento y sucursal.
   - Mapa y reporte de ubicaciones de checado; constructor de reportes personalizados; tablero de ausentismo, puntualidad y horas extra.
   - Expediente probatorio exportable en PDF por trabajador para conciliación.
   - **Sale cuando**: RH valida que el score de 10 empleados de muestra coincide con su criterio.
5. **Fase 4: Integración con ERP Zada (4 semanas)**
   - API pública v1 con OAuth2 y documentación OpenAPI; webhooks con outbox, firmas y reintentos.
   - Sincronización de catálogos y envío de incidencias de prenómina al cierre del periodo.
   - **Sale cuando**: un periodo de prenómina se procesa en Zada sin captura manual.
6. **Fase 5: Mejora continua**
   - Comparación facial automática y prueba de vida; app nativa con detección de GPS falso si aparece fraude; conector para relojes biométricos existentes.

**Fase 2b: Nómina con retenciones (6 semanas, después de la Fase 2)**

- Perfil salarial, tablas legales con vigencia (UMA, salario mínimo, ISR, subsidio, IMSS, cesantía) y registro patronal con prima de riesgo.
- Motor de cálculo: gravado y exento, SBC, cuotas IMSS, ISR con subsidio, caja de ahorro y préstamos con estado de cuenta.
- Recibo de prenómina imprimible con desglose, resumen de costo patronal, exportación a CONTPAQi Nóminas y cuadre contra su cálculo.
- **Sale cuando**: 2 quincenas en paralelo con la nómina actual cuadran al centavo o con cada diferencia explicada por su contador.

Con esta fase, la Fase 3 corre en las semanas 23 a 26 y la Fase 4 en las semanas 27 a 30.

**Ejemplo de un día con el MVP**: a las 8:52 Ana checa con su huella en Monterrey Centro; a las 8:51 Luis checa por WhatsApp en Obra Cumbres pero queda pendiente por estar a 640 m; a las 9:15 el supervisor ve en el tablero que 2 de 50 no han checado y aprueba la entrada de Luis con el motivo que escribió; al cierre de quincena RH descarga la prenómina en Excel con las horas dobles ya calculadas.

## 6. Decisiones pendientes y siguientes pasos

Para empezar a construir el MVP necesito que se definan estas preguntas:

Ya definido: unos 50 empleados, cerca de 15 en campo; Zada está en Python sobre un VPS de Hostinger; checado en sucursal con los relojes ZKTeco existentes (sin IP fija, con la hora del reloj) y por WhatsApp en campo; la integración con Zada se diseña independiente de su framework (API REST y webhooks); CONTPAQi Nóminas sigue calculando y timbrando la nómina oficial; la carga de empleados es masiva desde Excel o CSV, con mapeo flexible de columnas.

- [ ] ¿Qué modelos de reloj ZKTeco tienen y con qué firmware (en el menú del reloj, en Información del sistema), y si aparece la opción ADMS o Servidor en la nube?
- [ ] ¿Cuántas sucursales hay y cuántos relojes por sucursal? ¿El número de cada empleado es el mismo en todos los relojes?
- [ ] ¿Quién del equipo de Zada revisará el contrato de la API?
- [ ] ¿El personal de campo checa siempre en los mismos sitios (obras, clientes) o cambia cada día? Define cómo se asignan las geocercas.
- [ ] ¿Qué plan tiene el VPS (CPU, RAM, disco) y cuánto usa hoy Zada?
- [ ] ¿La comida se paga y cuenta como jornada, o se descuenta? ¿Varía por puesto?
- [ ] ¿Hay contrato colectivo con reglas propias de vacaciones, horas extra o tolerancias? (supuesto S8)
- [ ] ¿Quién es dueño del catálogo de empleados: este módulo o Zada?
- [ ] ¿Qué versión de CONTPAQi Nóminas usan? Necesito el catálogo de conceptos exportado de CONTPAQi (número, nombre y agrupador SAT) y saber si tienen activado el ajuste mensual de ISR.
- [ ] ¿Con qué periodicidad pagan (semanal, quincenal) y en qué estado está cada registro patronal? Define el impuesto sobre nómina.
- [ ] ¿Cuál es su prima de riesgo de trabajo vigente y dan prestaciones arriba de ley (aguinaldo, vacaciones, vales)? Cambian el factor de integración.
- [ ] Reglas de caja de ahorro: porcentaje o monto, aportación de la empresa, tope y fecha de reparto.
- [ ] Reglas de préstamos: monto máximo, interés, plazo y porcentaje máximo del sueldo que se puede descontar.
- [ ] Formato del ID de empleado: ¿`EMP-001` para todos o un prefijo por sucursal? ¿Se conservan los números actuales?
- [ ] Puntos iniciales del score: ¿aprueban la tabla de la sección 2.7 como punto de partida?
- [ ] Validar con su asesor laboral los parámetros de la sección 4, sobre todo días por semana con horas extra y plazos de conservación.

Siguiente paso propuesto: con estas respuestas, empiezo la Fase 0 con el contrato OpenAPI y el esquema de base de datos del módulo Core y Asistencia como primer entregable de código.

## Fuentes

Consultadas el 8 de diciembre de 2026.

- [Artículo 76 LFT, tabla de vacaciones (SDV)](https://sdv.com.mx/compendio/ley-federal-trabajo/articulo-76/)
- [Ley 40 horas: calendario, horas extra y registro (Vigifield)](https://www.vigifield.com/ley-40-horas/)
- [Registro electrónico de jornada laboral (FiscoClic)](https://blog.fiscoclic.mx/nomina/registro-electronico-de-jornada-laboral/)
- [Reloj checador y reforma a la LFT, DOF 1 de mayo de 2026 (AuxiliarRH)](https://auxiliarrh.control2000.com.mx/reloj-checador-ley-2027.html)
- [Senado aprueba reducción gradual a 40 horas (Holland & Knight)](https://www.hklaw.com/en/insights/publications/2026/02/mexican-senate-approves-gradual-reduction-of-the-workweek-to-40-hours)
- [Location request messages (Meta for Developers)](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/location-request-messages/)
- [Cambios de precio para mensajes de servicio y utilidad (Meta for Developers)](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages/)
- [WhatsApp Cloud API: costos y retiro de On-Premises (Zoye)](https://www.zoye.io/blog/whatsapp-cloud-api)
- [Nueva LFPDPPP 2025 (KPMG)](https://kpmg.com/mx/es/tendencias/2025/04/flash-nueva-ley-federal-de-proteccion-de-datos-personales-en-posesion-de-los-particulares.html)
- [Tablas de ISR 2026: tarifas mensual y quincenal (El Contribuyente)](https://www.elcontribuyente.mx/tablas-isr/2026/)
- [Actualización del subsidio al empleo para 2026 (IDC)](https://idconline.mx/fiscal-contable/2026/01/02/actualizacion-del-subsidio-al-empleo-para-2026)
- [Cuotas obrero patronales IMSS 2026 (El Contribuyente)](https://www.elcontribuyente.mx/indicadores/cuotas-imss/)
- [Salario mínimo y UMA 2026 (SDV)](https://sdv.com.mx/recursos/salario-minimo-uma-2026/)
- [Hoja CONTPAQi Nóminas Excel: exportar PDO y DYH a la prenómina (CONTPAQi)](https://conocimiento.blob.core.windows.net/conocimiento/2024/Contables/Nominas/NotasTecnicas/NT_Listado_Reportes_Nominas/hoja_contpaq_i__nominas_excel.html)
- [Exporta tus movimientos a CONTPAQi Nóminas desde Excel (SP Consult)](https://spconsult.com.mx/exportar-movimientos-a-nominas-desde-excel/)
