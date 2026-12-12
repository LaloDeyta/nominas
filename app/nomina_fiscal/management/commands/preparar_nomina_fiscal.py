from django.core.management.base import BaseCommand

from nomina_fiscal.servicios.demo import preparar_empresa_demo


class Command(BaseCommand):
    help = ("Crea una empresa FICTICIA con catálogo, reglas contables, cuenta de dispersión y timbrado con el "
            "simulador, y le asigna los empleados y periodos sin empresa. Úsese después de cargar_demo.")

    def handle(self, *args, **opts):
        e = preparar_empresa_demo()
        self.stdout.write(self.style.SUCCESS(f"Empresa demo lista: {e.rfc} {e.razon_social} (timbrado: simulador)"))
