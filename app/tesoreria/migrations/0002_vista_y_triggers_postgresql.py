"""Triggers de PostgreSQL (vista de saldos y vigencia de partidas de conciliación). En SQLite no hace nada: la validación vive en los modelos.

Copia fiel de docs/tesoreria/esquema.sql.
"""
from django.db import migrations

SQL = r"""
CREATE VIEW v_saldos_cuentas AS
SELECT c.id AS cuenta_bancaria_id, c.nombre,
       c.saldo_inicial + COALESCE(SUM(m.importe_firmado) FILTER (WHERE m.estatus <> 'cancelado'), 0) AS saldo_libros,
       c.saldo_inicial + COALESCE(SUM(m.importe_firmado) FILTER (WHERE m.estatus = 'conciliado'), 0) AS saldo_conciliado,
       (SELECT d.saldo FROM detalle_extracto d
         WHERE d.cuenta_bancaria_id = c.id AND d.saldo IS NOT NULL
         ORDER BY d.fecha DESC, d.id DESC LIMIT 1) AS saldo_banco,
       COUNT(m.id) FILTER (WHERE m.estatus IN ('pendiente','en_transito')) AS movimientos_por_conciliar
FROM cuentas_bancarias c
LEFT JOIN movimientos_tesoreria m ON m.cuenta_bancaria_id = c.id AND m.fecha >= c.fecha_saldo_inicial
GROUP BY c.id;

-- 4) La partida copia si su conciliación sigue vigente (para los índices únicos parciales).
CREATE OR REPLACE FUNCTION fn_conciliacion_vigente() RETURNS trigger AS $$
BEGIN
    UPDATE conciliacion_partidas SET vigente = NEW.estatus IN ('sugerida','confirmada')
     WHERE conciliacion_id = NEW.id;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_conciliacion_vigente AFTER UPDATE OF estatus ON conciliaciones
FOR EACH ROW EXECUTE FUNCTION fn_conciliacion_vigente();
"""

SQL_REVERSA = r"""
DROP TRIGGER IF EXISTS trg_conciliacion_vigente ON conciliaciones;
DROP FUNCTION IF EXISTS fn_conciliacion_vigente();
DROP VIEW IF EXISTS v_saldos_cuentas;
"""


def instalar(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SQL, params=None)


def quitar(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SQL_REVERSA, params=None)


class Migration(migrations.Migration):
    dependencies = [("tesoreria", "0001_initial")]
    operations = [migrations.RunPython(instalar, quitar)]
