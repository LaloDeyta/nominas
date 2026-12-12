"""Factor de integración, SDI, SBC y cuotas obrero-patronales (LSS)."""
from decimal import ROUND_HALF_UP, Decimal

from personal.servicios import parametros as P

from .isr import q

CUATRO = Decimal("0.0001")
C2 = Decimal("0.01")


def anios_cumplidos(inicio, fecha):
    return fecha.year - inicio.year - ((fecha.month, fecha.day) < (inicio.month, inicio.day))


def factor_integracion(emp, cfg, fecha):
    """1 + (días de aguinaldo + días de vacaciones del año en curso × prima vacacional) / 365."""
    if emp.factor_integracion:
        return emp.factor_integracion
    aguinaldo = Decimal(cfg.dias_aguinaldo if cfg else 15)
    prima = cfg.prima_vacacional if cfg else P.PRIMA_VACACIONAL
    vac = Decimal(P.dias_vacaciones(anios_cumplidos(emp.inicio_antiguedad, fecha) + 1))
    return (1 + (aguinaldo + vac * prima) / Decimal(365)).quantize(CUATRO, rounding=ROUND_HALF_UP)


def sdi(emp, cfg, fecha):
    """SDI de la parte fija. Las percepciones variables del bimestre anterior se suman cuando se
    implemente la modificación bimestral de salario (art. 30 LSS)."""
    factor = factor_integracion(emp, cfg, fecha)
    if emp.sdi_manual and emp.sdi:
        return factor, emp.sdi
    return factor, q(emp.salario_diario * factor)


def sbc(sdi_valor, param, zona):
    """Topado a 25 UMA y nunca menor al salario mínimo (art. 28 LSS)."""
    tope = param.uma_diaria * param.tope_sbc_umas
    return q(max(min(Decimal(sdi_valor), tope), param.salario_minimo(zona)))


def porcentaje_ceav(sbc_valor, param, zona, tramos):
    if sbc_valor <= param.salario_minimo(zona):
        sm = [t for t in tramos if t.solo_salario_minimo]
        if sm:
            return sm[0].porcentaje
    veces = (Decimal(sbc_valor) / param.uma_diaria).quantize(C2, rounding=ROUND_HALF_UP)
    pct = None
    for t in tramos:
        if not t.solo_salario_minimo and t.desde_umas <= veces:
            pct = t.porcentaje
    return pct if pct is not None else tramos[-1].porcentaje



def cuotas(sbc_valor, dias_eym, dias_otros, param, tasas, pct_ceav, prima_rt, paga_patron_obrera):
    """Cuotas del periodo por rama: {rama: {"patron": x, "obrero": y, "base": ..., "dias": ...}}.

    E y M usa los días del periodo menos incapacidades (las faltas sí cotizan en E y M, art. 31 LSS);
    las demás ramas restan también las faltas. Con salario mínimo, la cuota obrera la paga el
    patrón (art. 36 LSS).
    """
    uma = param.uma_diaria
    resultado = {}
    for rama, t in tasas.items():
        dias = Decimal(dias_eym if t.dias_por_ausentismo else dias_otros)
        if t.base == "UMA":
            base = uma
        elif t.base == "EXCEDENTE_3UMA":
            base = max(Decimal(sbc_valor) - 3 * uma, Decimal(0))
        else:
            base = Decimal(sbc_valor)
        pct_p = pct_ceav if rama == "CEAV" else (prima_rt if rama == "RT" else (t.patron or Decimal(0)))
        patron = q(base * dias * pct_p / 100)
        obrero = q(base * dias * t.obrero / 100)
        if paga_patron_obrera:
            patron, obrero = patron + obrero, Decimal("0.00")
        if patron or obrero:
            resultado[rama] = {"base": str(q(base)), "dias": str(dias), "pct_patron": str(pct_p),
                               "pct_obrero": str(t.obrero), "patron": str(patron), "obrero": str(obrero)}
    return resultado
