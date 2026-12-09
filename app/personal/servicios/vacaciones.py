"""Vacaciones según el art. 76 LFT (vacaciones dignas)."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.utils import timezone

from ..models import Ausencia
from . import parametros as P


def _aniversario(inicio, anios):
    try:
        return inicio.replace(year=inicio.year + anios)
    except ValueError:  # 29 de febrero
        return inicio.replace(year=inicio.year + anios, day=28)


@dataclass
class SaldoVacaciones:
    anios_cumplidos: int
    ultimo_aniversario: date | None
    proximo_aniversario: date
    dias_otorgados: int
    dias_tomados: int
    dias_pendientes_aprobacion: int
    dias_siguiente_anio: int
    proporcionales: Decimal
    otorgar_antes_de: date | None

    @property
    def saldo(self):
        return self.dias_otorgados - self.dias_tomados

    @property
    def alerta(self):
        if self.saldo > 0 and self.otorgar_antes_de:
            dias = (self.otorgar_antes_de - timezone.localdate()).days
            if dias < 0:
                return "Vencido el plazo de 6 meses para otorgarlas (art. 81)"
            if dias <= 60:
                return f"Faltan {dias} días para el límite de otorgamiento (art. 81)"
        return ""


def saldo(empleado, hoy=None):
    hoy = hoy or timezone.localdate()
    inicio = empleado.inicio_antiguedad
    anios = hoy.year - inicio.year - ((hoy.month, hoy.day) < (inicio.month, inicio.day))
    anios = max(anios, 0)
    ultimo = _aniversario(inicio, anios) if anios >= 1 else None
    proximo = _aniversario(inicio, anios + 1)
    otorgados = P.dias_vacaciones(anios) if anios >= 1 else 0
    tomados = pendientes = 0
    if ultimo:
        for a in Ausencia.objects.filter(empleado=empleado, tipo="VAC", fecha_inicio__gte=ultimo).exclude(estatus="RECHAZADA"):
            if a.estatus == "APROBADA":
                tomados += a.dias_laborales()
            else:
                pendientes += a.dias_laborales()
    siguiente = P.dias_vacaciones(anios + 1)
    desde = ultimo or inicio
    transcurrido = (hoy - desde).days
    proporcionales = (Decimal(siguiente) * Decimal(transcurrido) / Decimal(365)).quantize(Decimal("0.01"))
    limite = None
    if ultimo:
        mes = ultimo.month + P.MESES_PARA_OTORGAR
        limite = ultimo.replace(year=ultimo.year + (mes - 1) // 12, month=(mes - 1) % 12 + 1, day=min(ultimo.day, 28))
    return SaldoVacaciones(anios, ultimo, proximo, otorgados, tomados, pendientes, siguiente, proporcionales, limite)
