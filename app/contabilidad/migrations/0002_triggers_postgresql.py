"""Triggers de PostgreSQL (cuadre Debe = Haber, totales e inmutabilidad de pólizas). En SQLite no hace nada: la validación vive en los modelos.

Copia fiel de docs/tesoreria/esquema.sql.
"""
from django.db import migrations

SQL = r"""
-- 1) Totales de la póliza y cuadre Debe = Haber al contabilizar.
CREATE OR REPLACE FUNCTION fn_poliza_totales() RETURNS trigger AS $$
DECLARE pid bigint := COALESCE(NEW.poliza_id, OLD.poliza_id);
BEGIN
    UPDATE polizas_contables p
       SET total_debe  = COALESCE((SELECT SUM(debe)  FROM poliza_detalles WHERE poliza_id = pid), 0),
           total_haber = COALESCE((SELECT SUM(haber) FROM poliza_detalles WHERE poliza_id = pid), 0)
     WHERE p.id = pid;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_poliza_totales
AFTER INSERT OR UPDATE OR DELETE ON poliza_detalles
FOR EACH ROW EXECUTE FUNCTION fn_poliza_totales();

-- 2) Pólizas contabilizadas o canceladas son inmutables; periodo cerrado bloquea.
CREATE OR REPLACE FUNCTION fn_poliza_inmutable() RETURNS trigger AS $$
DECLARE pol polizas_contables%ROWTYPE;
BEGIN
    IF TG_TABLE_NAME = 'poliza_detalles' THEN
        SELECT * INTO pol FROM polizas_contables WHERE id = COALESCE(NEW.poliza_id, OLD.poliza_id);
        IF pol.estatus <> 'BORRADOR' AND pg_trigger_depth() = 1 THEN
            RAISE EXCEPTION 'La póliza %-% ya está %; se corrige con una póliza de reversa',
                pol.tipo, pol.folio, pol.estatus;
        END IF;
        RETURN COALESCE(NEW, OLD);
    END IF;
    -- polizas_contables
    IF TG_OP = 'DELETE' AND OLD.estatus <> 'BORRADOR' THEN
        RAISE EXCEPTION 'No se borra una póliza contabilizada';
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.estatus = 'CANCELADA' THEN
        RAISE EXCEPTION 'La póliza está cancelada';
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.estatus = 'CONTABILIZADA' AND pg_trigger_depth() = 1
       AND (NEW.estatus <> 'CANCELADA' OR NEW.fecha <> OLD.fecha OR NEW.tipo <> OLD.tipo
            OR NEW.concepto <> OLD.concepto) THEN
        RAISE EXCEPTION 'Una póliza contabilizada solo puede cancelarse';
    END IF;
    IF TG_OP IN ('INSERT','UPDATE') AND EXISTS (
        SELECT 1 FROM periodos_contables pc
         WHERE pc.ejercicio = NEW.ejercicio AND pc.mes = NEW.mes AND pc.cerrado) THEN
        RAISE EXCEPTION 'El periodo %/% está cerrado', NEW.mes, NEW.ejercicio;
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_poliza_inmutable BEFORE INSERT OR UPDATE OR DELETE ON polizas_contables
FOR EACH ROW EXECUTE FUNCTION fn_poliza_inmutable();
CREATE TRIGGER trg_poliza_det_inmutable BEFORE INSERT OR UPDATE OR DELETE ON poliza_detalles
FOR EACH ROW EXECUTE FUNCTION fn_poliza_inmutable();

-- 3) Al contabilizar: al menos dos renglones, Debe = Haber > 0 y solo cuentas afectables.
CREATE OR REPLACE FUNCTION fn_poliza_validar() RETURNS trigger AS $$
BEGIN
    IF NEW.estatus = 'CONTABILIZADA' AND OLD.estatus = 'BORRADOR' THEN
        IF (SELECT COUNT(*) FROM poliza_detalles WHERE poliza_id = NEW.id) < 2 THEN
            RAISE EXCEPTION 'La póliza necesita al menos dos renglones';
        END IF;
        -- Se recalcula desde los renglones: no se confía en los totales que traiga el UPDATE.
        SELECT COALESCE(SUM(debe), 0), COALESCE(SUM(haber), 0) INTO NEW.total_debe, NEW.total_haber
          FROM poliza_detalles WHERE poliza_id = NEW.id;
        IF NEW.total_debe <> NEW.total_haber OR NEW.total_debe = 0 THEN
            RAISE EXCEPTION 'Póliza descuadrada: Debe % ≠ Haber %', NEW.total_debe, NEW.total_haber;
        END IF;
        IF EXISTS (SELECT 1 FROM poliza_detalles d JOIN catalogo_cuentas c ON c.id = d.cuenta_id
                    WHERE d.poliza_id = NEW.id AND NOT (c.afectable AND c.activa)) THEN
            RAISE EXCEPTION 'La póliza usa una cuenta acumulativa o inactiva';
        END IF;
        NEW.contabilizada_en := now();
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_poliza_validar BEFORE UPDATE OF estatus ON polizas_contables
FOR EACH ROW EXECUTE FUNCTION fn_poliza_validar();
"""

SQL_REVERSA = r"""
DROP TRIGGER IF EXISTS trg_poliza_validar ON polizas_contables;
DROP TRIGGER IF EXISTS trg_poliza_inmutable ON polizas_contables;
DROP TRIGGER IF EXISTS trg_poliza_det_inmutable ON poliza_detalles;
DROP TRIGGER IF EXISTS trg_poliza_totales ON poliza_detalles;
DROP FUNCTION IF EXISTS fn_poliza_validar(), fn_poliza_inmutable(), fn_poliza_totales();
"""


def instalar(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SQL, params=None)


def quitar(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(SQL_REVERSA, params=None)


class Migration(migrations.Migration):
    dependencies = [("contabilidad", "0001_initial")]
    operations = [migrations.RunPython(instalar, quitar)]
