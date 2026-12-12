"""Catálogo de formatos ZD con el diseño base de Zada (empresa vacía).

Las tres con plantilla HTML lista quedan vigentes; el resto se registra para
reservar su código y se activa cuando su diseño esté terminado.
"""
from django.db import migrations

FORMATOS = [
    # código, tipo, nombre, plantilla o None, salidas
    ("ZD-TES-01", "ORDEN_PAGO", "Orden de pago", "formatos/orden_pago.html", ["PDF"]),
    ("ZD-TES-02", "RECIBO_INGRESO", "Recibo de ingreso", None, ["PDF"]),
    ("ZD-TES-03", "TRASPASO", "Comprobante de traspaso", None, ["PDF"]),
    ("ZD-TES-04", "CORTE_CAJA_CHICA", "Corte de caja chica", None, ["PDF"]),
    ("ZD-TES-05", "AUXILIAR_BANCOS", "Auxiliar de bancos", None, ["PDF", "XLSX"]),
    ("ZD-TES-06", "CONCILIACION", "Conciliación bancaria", None, ["PDF"]),
    ("ZD-TES-07", "SALDOS_TESORERIA", "Saldos de tesorería", None, ["PDF", "XLSX"]),
    ("ZD-NOM-01", "DISPERSION_NOMINA", "Dispersión de nómina", "formatos/dispersion_nomina.html", ["PDF"]),
    ("ZD-NOM-02", "POLIZA_NOMINA", "Póliza de nómina", None, ["PDF"]),
    ("ZD-CON-01", "POLIZA", "Póliza contable", "formatos/poliza.html", ["PDF"]),
    ("ZD-CON-02", "AUXILIAR_CONTABLE", "Auxiliar contable", None, ["PDF", "XLSX"]),
    ("ZD-CON-03", "BALANZA", "Balanza de comprobación", None, ["PDF", "XLSX"]),
    ("ZD-CON-04", "ESTADO_RESULTADOS", "Estado de resultados", None, ["PDF"]),
    ("ZD-CON-05", "BALANCE_GENERAL", "Balance general", None, ["PDF"]),
]


def crear(apps, schema_editor):
    Plantilla = apps.get_model("empresas", "PlantillaDocumento")
    for codigo, tipo, nombre, ruta, salidas in FORMATOS:
        for salida in salidas:
            Plantilla.objects.get_or_create(
                empresa=None, tipo_documento=tipo, salida=salida, version=1,
                defaults={"codigo_formato": codigo, "nombre": nombre, "vigente": bool(ruta) and salida == "PDF",
                          "plantilla_ruta": ruta or f"formatos/{tipo.lower()}.html"})


def quitar(apps, schema_editor):
    apps.get_model("empresas", "PlantillaDocumento").objects.filter(empresa=None, version=1).delete()


class Migration(migrations.Migration):
    dependencies = [("empresas", "0001_initial")]
    operations = [migrations.RunPython(crear, quitar)]
