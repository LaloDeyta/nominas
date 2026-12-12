# Datos de prueba para la carga masiva de empleados

`empleados_prueba.csv` y `empleados_prueba.xlsx` traen **20 empleados ficticios** y **2 filas que el sistema debe descartar**.
Se suben en *Empleados → Importar*. Todo es inventado: CURP, RFC y NSS tienen formato y dígito verificador válidos pero no son de nadie; los teléfonos y correos (`@correo-prueba.test`) tampoco existen.

Se regeneran con:

```bash
cd app
python manage.py generar_datos_prueba --salida ../datos_prueba
```

Los catálogos (sucursales, puestos, horarios, sitios de campo) son los de `cargar_demo`.

## Qué trae

| Fila | Contenido |
|---|---|
| 2–14 | 13 empleados de sucursal (checan en PC/reloj), esquema quincenal |
| 15–21 | 7 empleados de campo (Bot WhatsApp con GPS), esquema semanal, con sitio de campo |
| 3, 5, 8, 12, 16, 18 | Préstamo vigente con saldo pendiente (la 18 tiene descuento mayor al saldo: último pago) |
| 6 | Horario en texto (`L-V 08:00-17:00`): se agrega al catálogo |
| 11, 21 | Salario mínimo: cuota IMSS obrera 0 (art. 36 LSS) |
| **22** | **Incompleta**: sin fecha de ingreso ni salario; préstamo activo sin saldo ni descuento |
| **23** | **Errónea y no coincidente**: CURP repetida de la fila 4 con otra fecha de nacimiento, RFC y NSS inválidos, sucursal inexistente, SDI menor al salario, esquema mensual, correo sin @, ISR 45 %, cuota IMSS negativa, modalidad y horario desconocidos |

Resultado esperado: vista previa con 20 filas listas (2 con advertencia) y 2 con error; al confirmar se crean 20 empleados con ID consecutivo y 6 préstamos.

## Columnas

Nombre(s), Apellido paterno, Apellido materno, Fecha de nacimiento, WhatsApp, Correo electrónico, Sucursal, Puesto, Departamento, CURP, RFC, NSS, Fecha de ingreso, Salario diario, SDI, Esquema de pago (Semanal/Quincenal), Retención ISR (`9.8%` o `$441.00`), Cuota IMSS (monto por periodo), Caja de ahorro (`5%` o `$250`), Préstamo activo (Sí/No), Monto del préstamo, Saldo del préstamo, Descuento por periodo, Modalidad de checado (`PC en sucursal` / `Bot WhatsApp con GPS`), Sitio de campo, Horario, Código CONTPAQi, PIN reloj.

El importador también reconoce sinónimos (por ejemplo `SBC`, `Periodicidad`, `Turno`, `Saldo pendiente`); ver `SINONIMOS` en `app/personal/servicios/importacion.py`.

**ISR e IMSS son valores de referencia** para revisar la prenómina. El cálculo oficial lo hace CONTPAQi. La cuota IMSS es una aproximación de la cuota obrera (2.375 % del SDI más 0.40 % del excedente de 3 UMA, con UMA de referencia 117.31) y el ISR es una tasa efectiva aproximada.
