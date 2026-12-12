# Nómina fiscal, timbrado CFDI y cierre híbrido

App Django `nomina_fiscal` (en `app/nomina_fiscal/`). Toma la prenómina de asistencia de `personal`, calcula la parte fiscal y cierra el periodo de dos maneras. **Todos los datos de ejemplo son ficticios.** Valide los cálculos con su contador antes de pagar o timbrar en producción.

| Modalidad | Quién calcula | Quién timbra | Contabilidad y tesorería |
| --- | --- | --- | --- |
| **A · Nativa** | Zada | Zada, con el PAC configurado (o el simulador local) | Zada |
| **B · Híbrida** | Zada | CONTPAQi Nóminas (Zada exporta el layout e importa los UUID) | Zada |

## Flujo del periodo

```
ABIERTO → CALCULADO → AUTORIZADO → TIMBRADO (A)                         → PAGADO
                                 → CERRADO_EXTERNO (B, "Cerrado - Enviado a Timbrado Externo") → PAGADO
```

1. **Calcular** (`Prenómina › Recalcular`): asistencia, ausencias y horas extra autorizadas → percepciones, y luego `nomina_fiscal.servicios.calculo.aplicar()` agrega claves SAT, gravado/exento, ISR, subsidio, IMSS, préstamos, caja de ahorro y ajuste al neto.
2. **Autorizar y contabilizar** (`Prenómina › Cierre y timbrado`): eliges la modalidad. En una sola transacción (`servicios/cierre.py: autorizar`) se generan:
   - Póliza de **provisión** (regla contable `NOMINA_PROVISION`): cargo a sueldos y a cuotas patronales; abono a sueldos por pagar (neto), ISR retenido, IMSS por pagar, INFONAVIT, préstamos a empleados, caja de ahorro y ajuste al neto.
   - **Lote de dispersión** APROBADO con el neto por empleado, y su salida de banco `DISPERSION_NOMINA` *pendiente* en el libro de tesorería (la conciliación la cruza con el estado de cuenta).
   - Movimientos `IMPUESTOS` *pendientes*: ISR (día 17 del mes siguiente), IMSS obrero + patronal (día 17) e INFONAVIT (bimestral).
   - **Abonos a préstamos** (`abonos_prestamo`) y saldos actualizados.
   Desde aquí el periodo ya no se edita.
3. **A · Timbrar**: XML CFDI 4.0 + Nómina 1.2 → sello con el CSD → PAC → UUID. Se guardan el XML, el PDF (formato ZD-NOM-03, con el logo de la empresa que timbra) y, si no es simulado, el CFDI en `comprobantes_fiscales` ligado al renglón de la póliza.
   **B · CONTPAQi**: descarga el Excel o el `.txt`, marca “Enviado a Timbrado Externo” y, cuando CONTPAQi timbre, sube los XML (uno o un `.zip`). Zada guarda cada UUID, lo liga a la póliza y compara el total del CFDI contra su neto.
4. **Registrar pago**: póliza de egreso (regla `DISPERSION_NOMINA`: sueldos por pagar contra banco) y lote PAGADO.
5. **Reabrir y reversar** (solo antes de pagar y sin CFDI reales): reversa las pólizas, cancela los movimientos, regresa los saldos de préstamos y borra los recibos simulados.

## Cálculo (`servicios/`)

| Archivo | Qué hace |
| --- | --- |
| `tablas.py` | Lee los parámetros vigentes a la fecha (UMA, salario mínimo, subsidio, tarifas ISR, tasas IMSS, CEAV). Todos son tablas editables en `/admin/` por año. |
| `isr.py` | Tarifa del art. 96 LISR por periodicidad y subsidio para el empleo del periodo. |
| `imss.py` | Factor de integración por antigüedad, SDI, SBC con tope de 25 UMA y piso de salario mínimo, cuotas por rama. |
| `calculo.py` | Une todo por empleado y guarda el resultado en la prenómina. |
| `cierre.py` | Autorizar, cerrar externo, pagar y reabrir, con pólizas y tesorería. |
| `contpaqi.py` | Layout `.txt` e importación de XML de CONTPAQi. |

Criterios aplicados (también se anotan en cada prenómina, en `notas_fiscales`). Conviene confirmarlos con su contador:

- Tarifa del periodo (quincenal o semanal), sin ajuste mensual ni anual.
- Subsidio 2026: % de la UMA mensual entre 30.4 por los días del periodo. Solo aplica si el ingreso gravable proyectado al mes no pasa de $11,492.66. No se paga en efectivo: reduce el ISR hasta cero y se reporta como OtroPago 002 con importe 0 y su SubsidioCausado.
- Quien percibe solo el salario mínimo no tiene retención de ISR (art. 96 LISR), y el patrón paga su cuota obrera del IMSS (art. 36 LSS). Se compara el salario diario contra el mínimo de su zona.
- Exenciones (art. 93 LISR): las horas extra dobles exentan el 50% hasta 5 UMA por semana (100% con salario mínimo). La prima dominical exenta 1 UMA por domingo y la prima vacacional 15 UMA al año. Las horas triples y los descansos o festivos laborados quedan gravados al 100% (criterio conservador).
- IMSS: en E y M las faltas siguen cotizando (art. 31 LSS) y las incapacidades no. En las demás ramas no cotizan ni faltas ni incapacidades. El SDI cubre solo la parte fija; la parte variable bimestral queda pendiente.
- Faltas y séptimos nunca dejan el sueldo negativo, y el préstamo y la caja se recortan si el neto quedara negativo.
- Ajuste al neto (D004/099, como en su recibo de CONTPAQi): el neto se redondea hacia abajo a décimos. Se puede cambiar a pesos o quitar en la configuración de nómina de la empresa.

### Valores 2026 precargados (`nomina_fiscal/datos_2026.py`)

| Dato | Valor | Fuente |
| --- | --- | --- |
| Tarifas ISR semanal, decenal, quincenal y mensual | Anexo 8 RMF 2026 | [SAT, DOF 28/12/2025](https://www.sat.gob.mx/minisitio/NormatividadRMFyRGCE/documentos2026/rmf/anexos/Anexo-8-RMF-2026_DOF-28122025.pdf) |
| Subsidio para el empleo | 15.59% de la UMA mensual en enero, 15.02% de febrero a diciembre ($535.65 al mes); tope de ingreso $11,492.66 | [Decreto DOF 31/12/2025](https://dof.gob.mx/nota_detalle.php?codigo=5777649&fecha=31/12/2025) |
| UMA | $113.14 en enero y $117.31 desde el 1/02/2026 | INEGI, DOF 09/01/2026 |
| Salario mínimo | $315.04 general y $440.87 frontera norte | CONASAMI 2026 |
| IMSS | E y M fija 20.40%; excedente 1.10/0.40; dinero 0.70/0.25; GMP 1.05/0.375; IV 1.75/0.625; guarderías 1; retiro 2; CEAV obrero 1.125; INFONAVIT 5 | LSS arts. 25, 106, 107, 147, 168, 211 |
| CEAV patronal 2026 | 3.150% (1 SM) a 7.513% (más de 4 UMA) | Reforma LSS DOF 16/12/2020, transitorio; tabla de [IDC](https://idconline.mx/seguridad-social/2026/02/16/factores-para-cuotas-y-aportaciones-2026) |
| Prima de riesgo de trabajo | 0.54355% por defecto | Se captura la de cada empresa |

Para 2027, captura en `/admin/` los nuevos `Parámetros fiscales`, `Tarifas de ISR`, `Tasas IMSS` y `Tramos CEAV`. Si un año aún no se captura, se usa el último año disponible.

## Timbrado (`timbrado/`)

| Archivo | Qué hace |
| --- | --- |
| `cfdi.py` | Arma el XML CFDI 4.0 con el Complemento de Nómina 1.2: Emisor, Receptor (CP, régimen 605, UsoCFDI CN01), percepciones con gravado y exento y su nodo HorasExtra, deducciones, OtrosPagos con SubsidioAlEmpleo, riesgo de puesto, periodicidad, SBC, SDI y entidad. |
| `sello.py` | Sella con el CSD (RSA-SHA256). En producción la cadena original sale del **XSLT oficial del SAT**. El simulador usa una cadena aproximada y un certificado de prueba generado en memoria. |
| `pac/base.py` | Interfaz `ProveedorTimbrado` (Adapter): `timbrar(xml_sellado)` y `cancelar(uuid, ...)`. |
| `pac/simulador.py` | **Simulador local**: valida RFC, CURP, NSS, CP y totales como lo haría un PAC, y agrega el TimbreFiscalDigital con un UUID ficticio y la leyenda “SIMULADO - SIN VALIDEZ FISCAL”. |
| `pac/finkok.py`, `pac/sw_sapien.py` | Adaptadores implementados según la documentación pública de cada PAC. **No se probaron contra sus sandbox**: haga la primera prueba en ambiente PRUEBAS. |
| `pac/facturama.py` | Punto de extensión. Facturama arma el CFDI desde JSON y no recibe XML sellado; si se elige, muestra un mensaje claro en lugar de fallar en silencio. |
| `servicio.py` | Orquesta el periodo: folio, XML, sello, PAC, archivos, alta del CFDI y liga a la póliza. |
| `pdf.py` + `empresas/templates/formatos/recibo_nomina.html` | Recibo ZD-NOM-03 con el diseño base de los formatos ZD, el logo de la empresa emisora y el QR de verificación del SAT. Se genera al abrirlo por primera vez. |

### Configurar un PAC real

Ningún secreto va en la base de datos ni en el repositorio (que es público).

1. Guarda el CSD fuera del repositorio, por ejemplo en `/etc/zada/csd/<RFC>.cer` y `.key`, con permisos `600` para el usuario del servicio.
2. Descarga el XSLT de cadena original del CFDI 4.0 del SAT (`cadenaoriginal_4_0.xslt`) con sus includes, incluido el del complemento de nómina 1.2, a una carpeta local. Ajusta los `xsl:include` a rutas locales.
3. Define las variables de entorno del servicio, por ejemplo `ZADA_CSD_PASSWORD_EKU9003173C9` y `ZADA_PAC_SECRETO`.
4. En `/admin/ › Configuración de timbrado (PAC y CSD)` de la empresa, elige el PAC y el ambiente PRUEBAS. Captura el usuario, las **nombres** de las variables de entorno, las rutas del `.cer`, del `.key` y del XSLT, y la serie y el folio inicial.
5. Timbra un periodo de prueba con el RFC y el CSD de pruebas del PAC. Cuando cuadre, cambia a PRODUCCION.

Para agregar otro PAC, crea una clase en `timbrado/pac/` que herede de `ProveedorTimbrado`, regístrala en `pac/base.py: obtener()` y agrega su clave en `ConfiguracionTimbrado.PACS`.

## CONTPAQi (modalidad B)

- Excel (`/prenomina/<id>/contpaqi.xlsx`): días y horas por valor, y percepciones y deducciones por importe.
- Texto (`/nomina/<id>/contpaqi.txt`): `Código ⇥ Concepto ⇥ Nombre ⇥ Tipo (V/I) ⇥ Cantidad`.
- El layout exacto depende de la versión de CONTPAQi Nóminas. Con un archivo de importación exportado de su CONTPAQi se ajustan las columnas. Los números de concepto se capturan en `/admin/` (Conceptos CONTPAQi y Conceptos de nómina). Los que faltan salen con `?`.
- CONTPAQi recalcula el ISR y el IMSS con su propia configuración. Al importar los XML, la columna “Diferencia” muestra cualquier diferencia contra el neto de Zada.

## Reglas contables

`servicios/demo.py` trae un catálogo y reglas de ejemplo. En producción, el contador define en `/admin/` las reglas `NOMINA_PROVISION` y `DISPERSION_NOMINA` de cada empresa. Cada línea usa uno de estos importes:

| Clave | Importe |
| --- | --- |
| `nomina.percepciones.total`, `nomina.percepciones.<concepto>` | Percepciones (ej. `sueldo`, `he_dobles`, `prima_vacacional`) |
| `nomina.deducciones.isr`, `.imss`, `.prestamo`, `.caja_ahorro`, `.ajuste_neto`, `.total` | Deducciones |
| `nomina.neto` | Neto a dispersar |
| `nomina.patronal.imss`, `nomina.patronal.infonavit`, `nomina.patronal.total` | Cuotas patronales |
| `nomina.imss_por_pagar` | IMSS obrero + patronal |
| `monto` | En `DISPERSION_NOMINA`: el total del lote |

## Tablas nuevas y campos agregados

El esquema PostgreSQL está en [`esquema.sql`](esquema.sql). Se generó de las migraciones y sirve para integrarlo a un ERP que no use Django.

- Nuevas: `parametros_fiscales`, `tarifas_isr` y `tarifas_isr_renglones`, `tasas_imss`, `tramos_ceav_patronal`, `conceptos_nomina` (claves SAT y número CONTPAQi), `configuracion_nomina` y `configuracion_timbrado` (una por empresa), `recibos_nomina` (UUID, XML, PDF, origen y diferencia) y `abonos_prestamo`.
- `empleados`: empresa patrón, nombre fiscal, CP fiscal, régimen, tipo de contrato, de régimen y de jornada, sindicalizado, riesgo de puesto, entidad, zona de salario mínimo, factor de integración, SDI manual, banco, cuenta y CLABE.
- `periodos_nomina`: empresa, periodicidad, tipo de nómina, fecha de pago, modalidad, quién cerró y cuándo, y revisión. Los estatus nuevos son CALCULADO, TIMBRADO, CERRADO_EXTERNO y PAGADO; el antiguo ENVIADO se migra a CERRADO_EXTERNO.
- `prenominas`: gravado, exento, SDI, SBC, días cotizados, ISR de tarifa, subsidio, ISR retenido, IMSS obrero y patronal con su desglose, INFONAVIT, ajuste y neto.
- `prenomina_lineas`: clave del concepto, importe gravado y exento, y el tipo O (otro pago).

Diferencias con la propuesta aprobada: las prestaciones de la empresa y la cuenta de dispersión viven en `configuracion_nomina` y no como columnas de `empresas`. `ConceptoCONTPAQi` se conserva para las incidencias de días y horas, que no son conceptos SAT. `esquema_pago` se conserva y su clave SAT sale de `Empleado.periodicidad_sat`.

## Pendiente antes de producción

- Validar el XML contra los XSD del SAT y timbrar en el sandbox del PAC elegido.
- Cancelación de CFDI (motivos 01 a 04) y nómina extraordinaria (aguinaldo, finiquito).
- Ajuste anual o mensual de ISR, si su contador lo usa.
- Parte variable del SDI (modificación bimestral) y movimientos afiliatorios (IDSE/SUA).
- Layout exacto de su versión de CONTPAQi y su catálogo completo de conceptos.
