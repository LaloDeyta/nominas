"""Empresa ficticia lista para probar el cierre: catálogo de cuentas, reglas contables de nómina,
cuenta de dispersión, configuración de nómina y timbrado con el SIMULADOR. Datos 100% ficticios."""
import unicodedata
from datetime import date

from contabilidad.models import CuentaContable, ReglaContable, ReglaContableLinea
from empresas.models import Empresa
from personal.models import Empleado, PeriodoNomina
from tesoreria.models import CuentaBancaria

from ..models import ConfiguracionNomina, ConfiguracionTimbrado

CUENTAS = [  # código, nombre, naturaleza, tipo
    ("102-01", "Bancos · cuenta de nómina", "D", "ACTIVO"), ("107-01", "Préstamos a empleados", "D", "ACTIVO"),
    ("210-01", "Sueldos por pagar", "A", "PASIVO"), ("216-01", "ISR retenido por sueldos", "A", "PASIVO"),
    ("211-01", "Cuotas IMSS por pagar", "A", "PASIVO"), ("211-02", "INFONAVIT por pagar", "A", "PASIVO"),
    ("205-01", "Caja de ahorro de empleados", "A", "PASIVO"), ("601-01", "Sueldos y salarios", "D", "GASTO"),
    ("601-02", "Cuotas patronales IMSS", "D", "GASTO"), ("601-03", "Aportaciones INFONAVIT", "D", "GASTO"),
    ("704-01", "Otros productos (ajuste al neto)", "A", "INGRESO"),
]
REGLAS = {
    "NOMINA_PROVISION": ("D", "Provisión nómina {periodo}", [
        ("D", "601-01", "nomina.percepciones.total"), ("D", "601-02", "nomina.patronal.imss"),
        ("D", "601-03", "nomina.patronal.infonavit"), ("H", "210-01", "nomina.neto"),
        ("H", "216-01", "nomina.deducciones.isr"), ("H", "211-01", "nomina.imss_por_pagar"),
        ("H", "211-02", "nomina.patronal.infonavit"), ("H", "107-01", "nomina.deducciones.prestamo"),
        ("H", "205-01", "nomina.deducciones.caja_ahorro"), ("H", "704-01", "nomina.deducciones.ajuste_neto")]),
    "DISPERSION_NOMINA": ("E", "Pago nómina {periodo}", [("D", "210-01", "monto"), ("H", None, "monto")]),
}


def sin_acentos(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").upper()


def preparar_empresa_demo(rfc="EDZ010101AA1", asignar_empleados=True):
    empresa, _ = Empresa.objects.get_or_create(rfc=rfc, defaults=dict(
        razon_social="EMPRESA DEMOSTRACION SA DE CV", nombre_comercial="Empresa Demo", regimen_fiscal="601",
        codigo_postal="64000", registro_patronal="Y0000000000", prefijo="DEMO"))
    cuentas = {}
    for codigo, nombre, nat, tipo in CUENTAS:
        cuentas[codigo], _ = CuentaContable.objects.get_or_create(empresa=empresa, codigo=codigo, defaults=dict(
            nombre=nombre, naturaleza=nat, tipo=tipo))
    banco, _ = CuentaBancaria.objects.get_or_create(empresa=empresa, nombre="Banco nómina (ficticia)", defaults=dict(
        tipo="BANCO", banco="BBVA", fecha_saldo_inicial=date(2026, 1, 1), cuenta_contable=cuentas["102-01"]))
    for evento, (tipo, plantilla, lineas) in REGLAS.items():
        regla, creada = ReglaContable.objects.get_or_create(empresa=empresa, evento=evento, defaults=dict(
            nombre=plantilla.split(" {")[0], tipo_poliza=tipo, concepto_plantilla=plantilla, vigente_desde=date(2026, 1, 1)))
        if creada:
            for i, (lado, codigo, campo) in enumerate(lineas, 1):
                ReglaContableLinea.objects.create(regla=regla, orden=i, lado=lado, campo_importe=campo,
                                                  fuente_cuenta="FIJA" if codigo else "CUENTA_BANCARIA",
                                                  cuenta=cuentas.get(codigo))
    ConfiguracionNomina.objects.get_or_create(empresa=empresa, defaults={"cuenta_dispersion": banco})
    ConfiguracionTimbrado.objects.get_or_create(empresa=empresa, defaults={"pac": "SIMULADOR"})
    if asignar_empleados:
        for e in Empleado.objects.filter(empresa__isnull=True):
            e.empresa = empresa
            e.nombre_fiscal = e.nombre_fiscal or sin_acentos(e.nombre_completo)
            e.codigo_postal_fiscal = e.codigo_postal_fiscal or "64000"
            e.entidad_federativa = e.entidad_federativa or "NLE"
            e.save()
        PeriodoNomina.objects.filter(empresa__isnull=True).update(empresa=empresa)
    return empresa
