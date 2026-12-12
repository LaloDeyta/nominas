# Módulo de Gestión de Personal, Asistencia y Nómina

Diseño y prototipo del módulo de personal para unos 50 empleados: checado híbrido (relojes ZKTeco, PC registrada y WhatsApp con GPS y selfie), alta y expediente digital, vacaciones y permisos según la LFT, score de desempeño, reportes, y nómina con IMSS, ISR, caja de ahorro y préstamos. Zada calcula la nómina completa y el cliente elige cómo cerrarla: timbrando en Zada con un PAC (CFDI 4.0 + Nómina 1.2) o exportándola a CONTPAQi Nóminas para timbrar allá. En los dos casos, la contabilidad, la dispersión bancaria y la conciliación viven en Zada. Está preparado para integrarse después con ERP Zada mediante API REST (OpenAPI) y webhooks.

Estado: diseño en revisión (v0.3) y una **demo funcional en Django** en `app/` (ver [app/README.md](app/README.md) para correrla).

## Contenido

| Ruta | Qué es |
| --- | --- |
| `docs/INSTALACION.md` | **Instalación e integración con Zada ERP** (empezar aquí) |
| `docs/nomina-fiscal/` | Cálculo de ISR/IMSS 2026 con fuentes, timbrado, modalidad CONTPAQi, reglas contables y esquema SQL |
| `app/` | Demo funcional en Django: empleados, checadas de relojes ZKTeco y WhatsApp, autorizaciones, vacaciones LFT, reportes y prenómina con Excel para CONTPAQi |
| `docs/demo/` | Capturas de la demo |
| `docs/arquitectura-v0.3.md` | Documento de arquitectura: stack, modelo de base de datos, importación de Excel/CSV, motor de nómina, envío a CONTPAQi, flujos de checado y seguridad, reglas LFT, roadmap y preguntas abiertas |
| `prototipo/Main.dc.html` | Panel web de RH y supervisores (tablero, checadas, autorizaciones, alta de personal, expediente, score, reportes, nómina) |
| `prototipo/WhatsApp.dc.html` | Checada de campo por WhatsApp con GPS en tiempo real y selfie |
| `prototipo/Kiosco.dc.html` | Checado web en PC de sucursal con ID, PIN y foto por webcam |
| `prototipo/canvas.json` | Acomodo de las pantallas en el lienzo del prototipo |

## Capturas de la demo

| Tablero | Autorizaciones |
| --- | --- |
| ![Tablero](docs/demo/01_tablero.png) | ![Autorizaciones](docs/demo/02_autorizaciones.png) |
| **Prenómina** | **Importación Excel/CSV** |
| ![Prenómina](docs/demo/11_prenomina.png) | ![Importación](docs/demo/05_importar_vista_previa.png) |

## Versiones en línea

- Documento (con los diagramas de arquitectura y roadmap, que no se incluyen en el .md): https://claude.ai/artifact/6J6vva6o1jtsaGzmMDeAbA
- Prototipo interactivo: https://claude.ai/artifact/1Qfs6ip4rvze59xwdE48UG

Los archivos `.dc.html` del prototipo dependen del visor de Claude (`support.js`) y no corren solos en el navegador; se guardan aquí como referencia del diseño. Todos los datos del prototipo son ficticios.

## Stack propuesto

Python 3.12 + Django 5.2 LTS + Django REST Framework, plantillas con HTMX y Alpine.js, PostgreSQL 16, Django-Q2, Leaflet + OpenStreetMap, openpyxl + rapidfuzz para importación, WeasyPrint para PDF, WhatsApp Cloud API de Meta y Docker Compose en el VPS de Hostinger, aislado de Zada.

## Notas

Los cálculos de ejemplo usan valores de 2026 (UMA, salario mínimo, tarifas de ISR y cuotas IMSS); los de 2027 se cargan como parámetros cuando se publiquen. Las reglas legales deben validarse con su asesor laboral y su contador.
