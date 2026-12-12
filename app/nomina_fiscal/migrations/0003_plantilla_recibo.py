from django.db import migrations


def crear(apps, schema_editor):
    P = apps.get_model("empresas", "PlantillaDocumento")
    P.objects.get_or_create(empresa=None, tipo_documento="RECIBO_NOMINA", salida="PDF", version=1, defaults=dict(
        codigo_formato="ZD-NOM-03", nombre="Recibo de nómina (CFDI)",
        plantilla_ruta="formatos/recibo_nomina.html", patron_archivo="{prefijo}_{codigo}_{folio}_{fecha}"))


class Migration(migrations.Migration):
    dependencies = [("nomina_fiscal", "0002_datos_2026"), ("empresas", "0003_plantilla_recibo_nomina")]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
