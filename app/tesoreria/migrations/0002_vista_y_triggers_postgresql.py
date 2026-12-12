"""Triggers de PostgreSQL (vista de saldos, vigencia de partidas de conciliación y misma empresa). En SQLite no hace nada: la validación vive en los modelos.

Copia fiel de docs/tesoreria/esquema.sql.
"""
from django.db import migrations

SQL = r"""
CREATE VIEW v_saldos_cuentas AS
SELECT c.id AS cuenta_bancaria_id, c.empresa_id, c.nombre,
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

-- 5) Multiempresa: nada se cruza entre RFC distintos.
CREATE OR REPLACE FUNCTION fn_misma_empresa() RETURNS trigger AS $$
DECLARE e bigint;
BEGIN
    IF TG_TABLE_NAME = 'movimientos_tesoreria' THEN
        SELECT empresa_id INTO NEW.empresa_id FROM cuentas_bancarias WHERE id = NEW.cuenta_bancaria_id;
        IF NEW.categoria_id IS NOT NULL AND NEW.empresa_id <>
           (SELECT empresa_id FROM categorias_movimiento WHERE id = NEW.categoria_id) THEN
            RAISE EXCEPTION 'La categoría es de otra empresa';
        END IF;
        IF NEW.poliza_id IS NOT NULL AND NEW.empresa_id <>
           (SELECT empresa_id FROM polizas_contables WHERE id = NEW.poliza_id) THEN
            RAISE EXCEPTION 'La póliza es de otra empresa';
        END IF;
    ELSIF TG_TABLE_NAME = 'poliza_detalles' THEN
        IF (SELECT empresa_id FROM catalogo_cuentas WHERE id = NEW.cuenta_id) <>
           (SELECT empresa_id FROM polizas_contables WHERE id = NEW.poliza_id) THEN
            RAISE EXCEPTION 'La cuenta contable es de otra empresa que la póliza';
        END IF;
    ELSIF TG_TABLE_NAME = 'reglas_contables_lineas' THEN
        IF NEW.cuenta_id IS NOT NULL AND (SELECT empresa_id FROM catalogo_cuentas WHERE id = NEW.cuenta_id) <>
           (SELECT empresa_id FROM reglas_contables WHERE id = NEW.regla_id) THEN
            RAISE EXCEPTION 'La cuenta contable es de otra empresa que la regla';
        END IF;
    ELSIF TG_TABLE_NAME = 'polizas_contables' THEN
        IF NEW.regla_id IS NOT NULL AND NEW.empresa_id <>
           (SELECT empresa_id FROM reglas_contables WHERE id = NEW.regla_id) THEN
            RAISE EXCEPTION 'La regla es de otra empresa que la póliza';
        END IF;
    ELSE  -- cuentas_bancarias, categorias_movimiento, catalogo_cuentas (padre)
        IF TG_TABLE_NAME = 'catalogo_cuentas' THEN
            SELECT empresa_id INTO e FROM catalogo_cuentas WHERE id = NEW.padre_id;
        ELSE
            SELECT empresa_id INTO e FROM catalogo_cuentas WHERE id = NEW.cuenta_contable_id;
        END IF;
        IF e IS NOT NULL AND e <> NEW.empresa_id THEN
            RAISE EXCEPTION 'La cuenta contable ligada es de otra empresa';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON movimientos_tesoreria
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON poliza_detalles
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON reglas_contables_lineas
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON polizas_contables
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON cuentas_bancarias
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON categorias_movimiento
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
CREATE TRIGGER trg_misma_empresa BEFORE INSERT OR UPDATE ON catalogo_cuentas
FOR EACH ROW EXECUTE FUNCTION fn_misma_empresa();
"""

SQL_REVERSA = r"""
DROP TRIGGER IF EXISTS trg_misma_empresa ON movimientos_tesoreria;
DROP TRIGGER IF EXISTS trg_misma_empresa ON poliza_detalles;
DROP TRIGGER IF EXISTS trg_misma_empresa ON reglas_contables_lineas;
DROP TRIGGER IF EXISTS trg_misma_empresa ON polizas_contables;
DROP TRIGGER IF EXISTS trg_misma_empresa ON cuentas_bancarias;
DROP TRIGGER IF EXISTS trg_misma_empresa ON categorias_movimiento;
DROP TRIGGER IF EXISTS trg_misma_empresa ON catalogo_cuentas;
DROP FUNCTION IF EXISTS fn_misma_empresa();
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
    dependencies = [("tesoreria", "0001_initial"), ("contabilidad", "0002_triggers_postgresql")]
    operations = [migrations.RunPython(instalar, quitar)]
