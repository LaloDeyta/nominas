"""Genera PDF de muestra de los formatos ZD con datos ficticios, sin dejar nada en la base.

    python manage.py muestras_formatos --salida ../muestras [--logo ruta/al/logo-de-la-empresa.png]

El logo es el de la EMPRESA que usa el sistema (no el de Zada). Sin --logo, el
formato muestra las iniciales de la empresa.
"""
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from contabilidad.models import CategoriaMovimiento, CuentaContable, Poliza, PolizaDetalle
from empresas.models import Empresa
from empresas.servicios import documentos as docs
from personal.models import Empleado, PeriodoNomina
from tesoreria.models import CuentaBancaria, DetalleDispersion, LoteDispersion, MovimientoTesoreria


class Command(BaseCommand):
    help = "Genera PDF de muestra de los formatos ZD (datos ficticios; no guarda nada)."

    def add_arguments(self, parser):
        parser.add_argument("--salida", required=True)
        parser.add_argument("--logo", default="", help="Logo de la empresa emisora (PNG, JPG o SVG)")

    def handle(self, *args, **o):
        salida = Path(o["salida"])
        salida.mkdir(parents=True, exist_ok=True)
        with transaction.atomic():
            for nombre, tipo, folio, ctx, emp in self._datos(o["logo"]):
                _, codigo, pdf = docs.renderizar_pdf(emp, tipo, folio, ctx)
                destino = salida / nombre
                destino.write_bytes(pdf)
                self.stdout.write(f"{destino}  ({len(pdf) // 1024} KB, verificación {codigo})")
            transaction.set_rollback(True)

    def _datos(self, logo):
        emp = Empresa.objects.create(rfc="CDE010101AB1", razon_social="Comercializadora Demo del Norte, S.A. de C.V.",
                                     nombre_comercial="Comercializadora Demo", regimen_fiscal="601",
                                     codigo_postal="64000", prefijo="CDN",
                                     logo_ruta=str(Path(logo).resolve()) if logo else "")
        cc = lambda codigo, nombre, nat, tipo: CuentaContable.objects.create(  # noqa: E731
            empresa=emp, codigo=codigo, nombre=nombre, naturaleza=nat, tipo=tipo)
        banco = cc("102.01.001", "BBVA cuenta operativa", "D", "ACTIVO")
        sueldos_pp = cc("210.01.001", "Sueldos por pagar", "A", "PASIVO")
        sueldos = cc("601.01.001", "Sueldos y salarios", "D", "GASTO")
        isr = cc("216.01.001", "ISR retenido por salarios", "A", "PASIVO")
        imss = cc("216.02.001", "IMSS obrero retenido", "A", "PASIVO")
        prest = cc("107.05.001", "Préstamos a empleados", "D", "ACTIVO")
        combustible = cc("601.48.001", "Combustibles y lubricantes", "D", "GASTO")
        cuenta = CuentaBancaria.objects.create(empresa=emp, nombre="BBVA Operativa", tipo="BANCO", banco="BBVA",
                                               fecha_saldo_inicial=date(2026, 12, 1), cuenta_contable=banco)

        pol = Poliza.objects.create(empresa=emp, tipo="D", ejercicio=2026, mes=12, folio=15, fecha=date(2026, 12, 15),
                                    concepto="Provisión de nómina quincenal N 23 (01/12 al 15/12)",
                                    origen_sistema="PERSONAL", origen_tipo="periodo_nomina", origen_id="23")
        renglones = [(sueldos, D("184250.00"), 0, "Sueldo quincenal, 48 empleados"),
                     (sueldos, D("6830.40"), 0, "Horas extra dobles"),
                     (isr, 0, D("14120.55"), "Retención ISR"), (imss, 0, D("4210.18"), "Cuota obrera IMSS"),
                     (prest, 0, D("3500.00"), "Descuento de préstamos"),
                     (sueldos_pp, 0, D("169249.67"), "Neto a pagar")]
        for i, (c, debe, haber, concepto) in enumerate(renglones, 1):
            PolizaDetalle.objects.create(poliza=pol, renglon=i, cuenta=c, debe=debe, haber=haber, concepto=concepto)
        pol.recalcular_totales()
        yield "ZD-CON-01_poliza.pdf", "POLIZA", f"D-{pol.folio}", docs.contexto_poliza(pol), emp

        gasolina = CategoriaMovimiento.objects.create(empresa=emp, nombre="Gasolina", tipo="E",
                                                      cuenta_contable=combustible, tasa_iva=D("0.16"))
        mov = MovimientoTesoreria.objects.create(
            cuenta_bancaria=cuenta, fecha=date(2026, 12, 12), tipo="E", monto=D("12760.00"), operacion="GASTO",
            categoria=gasolina, subtotal=D("11000.00"), iva=D("1760.00"), referencia="SPEI 0045123",
            descripcion="Carga de combustible flotilla de reparto, semana 50",
            contraparte_nombre="Gasolinera Ejemplo, S.A. de C.V.", contraparte_rfc="GEJ010101AA1",
            contraparte_clabe="012580001234567891")
        yield "ZD-TES-01_orden_pago.pdf", "ORDEN_PAGO", f"OP-{mov.pk:05d}", docs.contexto_orden_pago(mov), emp

        periodo = PeriodoNomina.objects.create(ejercicio=2026, numero=23, fecha_inicio=date(2026, 12, 1),
                                               fecha_fin=date(2026, 12, 15))
        lote = LoteDispersion.objects.create(periodo_nomina=periodo, cuenta_bancaria=cuenta, fuente="NOMINA",
                                             fecha_pago=date(2026, 12, 15))
        ficticios = [("Ana", "Ejemplo Uno", "4120.50", "0"), ("Bruno", "Ejemplo Dos", "3890.00", "500.00"),
                     ("Carla", "Ejemplo Tres", "5210.75", "0"), ("Diego", "Ejemplo Cuatro", "3650.20", "1000.00"),
                     ("Elena", "Ejemplo Cinco", "4475.00", "0"), ("Fabián", "Ejemplo Seis", "3925.40", "0")]
        for nombre, apellidos, neto, prest_desc in ficticios:
            e = Empleado.objects.create(nombre=nombre, apellidos=apellidos, salario_diario=D("300"),
                                        fecha_ingreso=date(2025, 1, 6))
            DetalleDispersion.objects.create(lote=lote, empleado=e, neto=D(neto), descuento_prestamos=D(prest_desc))
        yield "ZD-NOM-01_dispersion.pdf", "DISPERSION_NOMINA", f"DN-{lote.pk:04d}", docs.contexto_dispersion(lote), emp
