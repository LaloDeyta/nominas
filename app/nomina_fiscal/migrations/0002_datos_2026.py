
from django.db import migrations


def cargar(apps, schema_editor):
    from nomina_fiscal import datos_2026
    datos_2026.cargar(*(apps.get_model("nomina_fiscal", m) for m in (
        "ParametroFiscal", "TarifaISR", "TarifaISRRenglon", "TasaIMSS", "TramoCEAV", "ConceptoNomina")))



class Migration(migrations.Migration):
    dependencies = [("nomina_fiscal", "0001_initial")]
    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
