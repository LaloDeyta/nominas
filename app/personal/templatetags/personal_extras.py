from decimal import Decimal

from django import template

register = template.Library()

CLASES = {"A": "ok", "R": "warn", "F": "bad", "I": "warn", "P": "warn", "D": "muted", "NI": "muted",
          "FE": "info", "FL": "info", "DL": "info", "VAC": "info", "PCG": "info", "PSG": "bad", "INC": "info"}


@register.filter
def clase_codigo(codigo):
    return CLASES.get(codigo, "")


@register.filter
def dinero(v):
    try:
        v = Decimal(v)
    except Exception:
        return v
    signo = "−" if v < 0 else ""
    return f"{signo}${abs(v):,.2f}"


@register.filter
def get(d, k):
    try:
        return d[k]
    except Exception:
        return ""


@register.filter
def estatus_clase(e):
    return {"VALIDA": "ok", "PENDIENTE": "warn", "RECHAZADA": "bad", "APROBADA": "ok"}.get(e, "")
