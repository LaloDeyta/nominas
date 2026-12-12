"""Lectura de los parámetros fiscales vigentes a una fecha."""
from django.core.exceptions import ImproperlyConfigured

from ..models import ParametroFiscal, TarifaISR, TasaIMSS, TramoCEAV

TARIFA_POR_PERIODICIDAD = {"02": "SEMANAL", "03": "DECENAL", "04": "QUINCENAL", "05": "MENSUAL"}


def parametros(fecha):
    p = ParametroFiscal.objects.filter(vigente_desde__lte=fecha).order_by("-vigente_desde").first()
    if not p:
        raise ImproperlyConfigured(f"No hay parámetros fiscales (UMA, salario mínimo) vigentes al {fecha:%d/%m/%Y}.")
    return p


def tarifa_isr(fecha, periodicidad):
    """Renglones de la tarifa del año; si el año aún no se captura, la del último año disponible."""
    nombre = TARIFA_POR_PERIODICIDAD.get(periodicidad, periodicidad)
    t = (TarifaISR.objects.filter(periodicidad=nombre, ejercicio__lte=fecha.year).order_by("-ejercicio").first())
    if not t:
        raise ImproperlyConfigured(f"No hay tarifa de ISR {nombre} para {fecha.year}.")
    return t, list(t.renglones.all())


def tasas_imss(fecha):
    desde = (TasaIMSS.objects.filter(vigente_desde__lte=fecha).order_by("-vigente_desde")
             .values_list("vigente_desde", flat=True).first())
    if not desde:
        raise ImproperlyConfigured(f"No hay tasas IMSS vigentes al {fecha:%d/%m/%Y}.")
    return {t.rama: t for t in TasaIMSS.objects.filter(vigente_desde=desde)}


def tramos_ceav(fecha):
    anio = (TramoCEAV.objects.filter(ejercicio__lte=fecha.year).order_by("-ejercicio")
            .values_list("ejercicio", flat=True).first())
    if anio is None:
        raise ImproperlyConfigured(f"No hay tabla de CEAV patronal para {fecha.year}.")
    return list(TramoCEAV.objects.filter(ejercicio=anio))


def asegurar_datos_base():
    """Si la BD se vació (pruebas con flush, cargar_demo), recarga los valores 2026 precargados."""
    if not ParametroFiscal.objects.exists():
        from .. import datos_2026
        from ..models import ConceptoNomina, TarifaISRRenglon
        datos_2026.cargar(ParametroFiscal, TarifaISR, TarifaISRRenglon, TasaIMSS, TramoCEAV, ConceptoNomina)
