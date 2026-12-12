"""Cálculo de la jornada diaria a partir de las checadas válidas, ausencias y festivos."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from ..models import Ausencia, Checada, DiaFestivo, SolicitudHorasExtra

CODIGOS = {
    "A": "Asistencia", "R": "Retardo", "F": "Falta", "D": "Descanso", "DL": "Descanso laborado",
    "FE": "Festivo", "FL": "Festivo laborado", "VAC": "Vacaciones", "PCG": "Permiso con goce",
    "PSG": "Permiso sin goce", "INC": "Incapacidad", "I": "Checadas incompletas", "P": "Pendiente de autorizar",
    "": "Sin datos aún", "NI": "Antes del ingreso",
}


@dataclass
class Dia:
    fecha: date
    laboral: bool
    festivo: bool = False
    ausencia: str = ""
    checadas: list = field(default_factory=list)
    pendientes: int = 0
    entrada: datetime = None
    salida: datetime = None
    minutos_trabajados: int = 0
    minutos_comida: int = 0
    minutos_retardo: int = 0
    minutos_extra: int = 0
    horas_extra_aprobadas: Decimal = Decimal(0)
    codigo: str = ""

    @property
    def descripcion(self):
        return CODIGOS.get(self.codigo, self.codigo)

    @property
    def trabajado(self):
        return self.entrada is not None

    @property
    def horas_trabajadas(self):
        return round(self.minutos_trabajados / 60, 2)


def _rango(inicio, fin):
    d = inicio
    while d <= fin:
        yield d
        d += timedelta(days=1)


def jornadas(empleado, inicio, fin, hoy=None, checadas=None, ausencias=None, festivos=None, extras=None):
    """Lista de Dia del empleado entre dos fechas. Acepta datos precargados para evitar consultas."""
    hoy = hoy or timezone.localdate()
    if checadas is None:
        ini_dt = timezone.make_aware(datetime.combine(inicio, datetime.min.time()))
        fin_dt = timezone.make_aware(datetime.combine(fin + timedelta(days=1), datetime.min.time()))
        checadas = list(Checada.objects.filter(empleado=empleado, ocurrida_en__gte=ini_dt, ocurrida_en__lt=fin_dt)
                        .exclude(estatus="RECHAZADA").order_by("ocurrida_en"))
    if ausencias is None:
        ausencias = list(Ausencia.objects.filter(empleado=empleado, estatus="APROBADA",
                                                 fecha_inicio__lte=fin, fecha_fin__gte=inicio))
    if festivos is None:
        festivos = set(DiaFestivo.objects.filter(fecha__range=(inicio, fin), obligatorio_lft=True)
                       .values_list("fecha", flat=True))
    if extras is None:
        extras = list(SolicitudHorasExtra.objects.filter(empleado=empleado, estatus="APROBADA",
                                                         fecha__range=(inicio, fin)))
    por_dia = defaultdict(list)
    for c in checadas:
        por_dia[timezone.localtime(c.ocurrida_en).date()].append(c)
    extra_por_dia = defaultdict(Decimal)
    for s in extras:
        extra_por_dia[s.fecha] += s.horas_aprobadas
    horario = empleado.horario
    resultado = []
    for d in _rango(inicio, fin):
        laboral = horario.es_laboral(d) if horario else d.weekday() < 6
        dia = Dia(fecha=d, laboral=laboral, festivo=d in festivos)
        for a in ausencias:
            if a.fecha_inicio <= d <= a.fecha_fin:
                dia.ausencia = a.tipo
        todas = sorted(por_dia.get(d, []), key=lambda c: c.ocurrida_en)
        dia.checadas = todas
        validas = [c for c in todas if c.estatus == "VALIDA"]
        dia.pendientes = len(todas) - len(validas)
        if validas:
            dia.entrada = validas[0].ocurrida_en
            if len(validas) > 1:
                dia.salida = validas[-1].ocurrida_en
                total = (dia.salida - dia.entrada).total_seconds() / 60
                if len(validas) >= 4:
                    dia.minutos_comida = int((validas[2].ocurrida_en - validas[1].ocurrida_en).total_seconds() / 60)
                elif horario:
                    dia.minutos_comida = horario.minutos_comida if total > 6 * 60 else 0
                dia.minutos_trabajados = max(int(total - dia.minutos_comida), 0)
            if horario and laboral:
                local = timezone.localtime(dia.entrada)
                limite = local.replace(hour=horario.hora_entrada.hour, minute=horario.hora_entrada.minute,
                                       second=0, microsecond=0) + timedelta(minutes=horario.tolerancia_min)
                if local > limite:
                    dia.minutos_retardo = int((local - limite).total_seconds() / 60) + horario.tolerancia_min
                jornada_min = int(horario.horas_jornada * 60)
                dia.minutos_extra = max(dia.minutos_trabajados - jornada_min, 0)
        # Solo cuentan las horas aprobadas y respaldadas por checadas: la menor de las dos
        aprobadas = extra_por_dia.get(d, Decimal(0))
        respaldadas = Decimal(dia.minutos_extra) / 60 if laboral else Decimal(dia.minutos_trabajados) / 60
        dia.horas_extra_aprobadas = min(aprobadas, respaldadas.quantize(Decimal("0.01")))
        dia.codigo = _codigo(dia, empleado, hoy)
        resultado.append(dia)
    return resultado


def _codigo(dia, empleado, hoy):
    if dia.fecha < empleado.fecha_ingreso:
        return "NI"
    if dia.ausencia:
        return dia.ausencia
    if dia.trabajado:
        if dia.festivo:
            return "FL"
        if not dia.laboral:
            return "DL"
        if dia.salida is None and dia.fecha < hoy:
            return "I"
        return "R" if dia.minutos_retardo else "A"
    if dia.pendientes:
        return "P"
    if dia.festivo:
        return "FE"
    if not dia.laboral:
        return "D"
    if dia.fecha < hoy:
        return "F"
    return ""
