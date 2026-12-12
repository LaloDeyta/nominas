"""ISR de sueldos y salarios (art. 96 LISR) y subsidio para el empleo (decreto DOF 31/12/2025)."""
from decimal import ROUND_HALF_UP, Decimal

C = Decimal("0.01")


def q(x):
    return Decimal(x).quantize(C, rounding=ROUND_HALF_UP)


def isr_tarifa(base, renglones):
    """Cuota fija + (base − límite inferior) × % del renglón que contiene la base."""
    base = Decimal(base)
    if base <= 0:
        return Decimal("0.00"), None
    renglon = None
    for r in renglones:
        if r.limite_inferior <= base:
            renglon = r
    if renglon is None:
        renglon = renglones[0]
    return q(renglon.cuota_fija + (base - renglon.limite_inferior) * renglon.porcentaje / 100), renglon


def subsidio_periodo(param, gravado, dias):
    """Subsidio del periodo: el mensual (% de la UMA mensual) entre 30.4 por los días pagados.

    Solo procede si el ingreso gravable proyectado al mes no pasa del tope. Desde 2024 el subsidio
    no se entrega en efectivo: solo reduce el ISR hasta dejarlo en cero.
    """
    dias = Decimal(dias)
    if dias <= 0 or gravado <= 0:
        return Decimal("0.00")
    ingreso_mensual = Decimal(gravado) / dias * param.dias_mes
    if ingreso_mensual > param.subsidio_tope_mensual:
        return Decimal("0.00")
    return q(param.subsidio_mensual / param.dias_mes * dias)
