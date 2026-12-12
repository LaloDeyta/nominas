"""Prenómina por asistencia (sección 4.4) y exportación a CONTPAQi (sección 4.6).

Aquí se calculan las percepciones a partir de checadas, ausencias y horas extra, y las
deducciones internas (préstamos y caja de ahorro). Si la app nomina_fiscal está instalada,
ella agrega claves SAT, ISR, subsidio, IMSS y neto, y decide la modalidad de cierre
(timbrado en Zada o exportación a CONTPAQi).
"""
import io
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.apps import apps
from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from ..models import (Ausencia, Checada, ConceptoCONTPAQi, DiaFestivo, Empleado, Prenomina, PrenominaLinea,
                      SolicitudHorasExtra)
from . import parametros as P
from .jornada import jornadas

C = Decimal("0.01")


def _q(x):
    return Decimal(x).quantize(C, rounding=ROUND_HALF_UP)


def _fechas(dias):
    return ", ".join(d.fecha.strftime("%d/%m") for d in dias)


def calcular_empleado(periodo, emp, dias):
    sd = emp.salario_diario
    horas_jornada = Decimal(str(emp.horario.horas_jornada if emp.horario else 8))
    valor_hora = sd / horas_jornada
    faltas = [d for d in dias if d.codigo == "F"]
    vac = [d for d in dias if d.codigo == "VAC" and d.laboral]
    inc = [d for d in dias if d.codigo == "INC"]
    psg = [d for d in dias if d.codigo == "PSG"]
    retardos = [d for d in dias if d.codigo == "R"]
    domingos = [d for d in dias if d.trabajado and d.fecha.weekday() == 6]
    desc_lab = [d for d in dias if d.codigo == "DL"]
    fest_lab = [d for d in dias if d.codigo == "FL"]
    antes_ingreso = sum(1 for d in dias if d.codigo == "NI")

    # Horas extra por semana: las primeras N al doble, el resto al triple
    dobles = triples = Decimal(0)
    tope = Decimal(P.horas_dobles_semana(periodo.fecha_inicio.year))
    por_semana = defaultdict(Decimal)
    origen_he = []
    for d in dias:
        if d.horas_extra_aprobadas:
            semana = d.fecha.isocalendar()[:2]
            disponible = max(tope - por_semana[semana], Decimal(0))
            dob = min(d.horas_extra_aprobadas, disponible)
            dobles += dob
            triples += d.horas_extra_aprobadas - dob
            por_semana[semana] += d.horas_extra_aprobadas
            origen_he.append(f"{d.fecha:%d/%m} {d.horas_extra_aprobadas} h")

    base = max(periodo.dias_base - antes_ingreso, 0)
    dias_pago = Decimal(base - len(faltas) - len(psg) - len(inc))
    lineas = [("Sueldo", f"${sd} × {base} días", base, "días", sd * base, "Días del periodo")]
    if faltas:
        lineas.append(("Faltas", f"−${sd} × {len(faltas)}", len(faltas), "días", -sd * len(faltas), _fechas(faltas)))
        lineas.append(("Séptimo proporcional", f"−${sd} / 6 × {len(faltas)}", len(faltas), "días",
                       -sd * P.SEPTIMO_POR_FALTA * len(faltas), "1/6 por falta"))
    if psg:
        lineas.append(("Permiso sin goce", f"−${sd} × {len(psg)}", len(psg), "días", -sd * len(psg), _fechas(psg)))
    if inc:
        lineas.append(("Incapacidad IMSS", "El subsidio lo paga el IMSS", len(inc), "días", -sd * len(inc), _fechas(inc)))
    if dobles:
        lineas.append(("Horas extra dobles", f"{dobles} h × ${_q(valor_hora)} × 2", dobles, "horas",
                       dobles * valor_hora * 2, "; ".join(origen_he)))
    if triples:
        lineas.append(("Horas extra triples", f"{triples} h × ${_q(valor_hora)} × 3", triples, "horas",
                       triples * valor_hora * 3, f"Excede {tope} h dobles por semana"))
    if domingos:
        lineas.append(("Prima dominical", f"{len(domingos)} × ${sd} × 25%", len(domingos), "domingos",
                       sd * P.PRIMA_DOMINICAL * len(domingos), _fechas(domingos)))
    if desc_lab:
        lineas.append(("Descanso laborado", f"{len(desc_lab)} × ${sd} × 2", len(desc_lab), "días",
                       sd * 2 * len(desc_lab), _fechas(desc_lab)))
    if fest_lab:
        lineas.append(("Festivo laborado", f"{len(fest_lab)} × ${sd} × 2", len(fest_lab), "días",
                       sd * 2 * len(fest_lab), _fechas(fest_lab)))
    if vac:
        lineas.append(("Prima vacacional", f"{len(vac)} días × ${sd} × 25%", len(vac), "días",
                       sd * P.PRIMA_VACACIONAL * len(vac), _fechas(vac)))
    total = sum((_q(l[4]) for l in lineas), Decimal(0))
    deducciones = deducciones_referencia(periodo, emp, total, dias_pago)
    total_ded = sum((_q(l[4]) for l in deducciones), Decimal(0))

    pre, _ = Prenomina.objects.update_or_create(periodo=periodo, empleado=emp, defaults=dict(
        salario_diario=sd, dias_pago=dias_pago, faltas=len(faltas), dias_vacaciones=len(vac),
        dias_incapacidad=len(inc), dias_permiso_sin_goce=len(psg), retardos=len(retardos),
        horas_extra_dobles=dobles, horas_extra_triples=triples, domingos=len(domingos),
        descansos_laborados=len(desc_lab), festivos_laborados=len(fest_lab), total_percepciones=total,
        total_deducciones=total_ded))
    pre.lineas.all().delete()
    PrenominaLinea.objects.bulk_create([
        PrenominaLinea(prenomina=pre, tipo=t, concepto=c, detalle=det, cantidad=cant, unidad=u, importe=_q(imp), origen=o[:200])
        for t, grupo in (("P", lineas), ("D", deducciones)) for c, det, cant, u, imp, o in grupo])
    return pre


def deducciones_referencia(periodo, emp, percepciones, dias_pago=None):
    """Deducciones para revisar contra CONTPAQi: préstamo, caja de ahorro, ISR e IMSS de referencia.

    Los montos del expediente son por periodo de pago del empleado; si es semanal
    se prorratean a los días del periodo (15 días = 2.14 semanas). El préstamo
    nunca pasa del saldo. ISR e IMSS oficiales los calcula CONTPAQi.
    """
    factor = Decimal(periodo.dias) / 7 if emp.esquema_pago == "SEMANAL" and periodo.periodicidad == "04" else Decimal(1)
    nota = f"Semanal × {factor:.2f} semanas" if factor != 1 else "Por quincena"
    sueldo = emp.salario_diario * (periodo.dias_base if dias_pago is None else max(dias_pago, 0))
    lineas = []
    for pr in emp.prestamos.filter(estatus="ACTIVO", saldo__gt=0):
        imp = min(pr.descuento_periodo * factor, pr.saldo)
        lineas.append(("Préstamo", f"${pr.descuento_periodo} por periodo · saldo ${pr.saldo}", 1, "periodo", imp,
                       f"{pr.concepto}. {nota}" + (" (último pago)" if imp == pr.saldo else "")))
    if emp.caja_ahorro_valor:
        if emp.caja_ahorro_tipo == "PORCENTAJE":
            lineas.append(("Caja de ahorro", f"{emp.caja_ahorro_valor}% × sueldo pagado ${_q(sueldo)}", emp.caja_ahorro_valor, "%",
                           sueldo * emp.caja_ahorro_valor / 100, "Porcentaje del sueldo del periodo"))
        else:
            lineas.append(("Caja de ahorro", f"${emp.caja_ahorro_valor} por periodo", 1, "periodo",
                           emp.caja_ahorro_valor * factor, nota))
    if emp.isr_valor:
        if emp.isr_tipo == "PORCENTAJE":
            lineas.append(("ISR (referencia)", f"{emp.isr_valor}% × percepciones ${percepciones}", emp.isr_valor, "%",
                           percepciones * emp.isr_valor / 100, "Referencia: el ISR oficial lo calcula CONTPAQi"))
        else:
            lineas.append(("ISR (referencia)", f"${emp.isr_valor} por periodo", 1, "periodo", emp.isr_valor * factor,
                           f"{nota}. Referencia: el ISR oficial lo calcula CONTPAQi"))
    if emp.imss_cuota:
        lineas.append(("IMSS cuota obrera (referencia)", f"${emp.imss_cuota} por periodo", 1, "periodo",
                       emp.imss_cuota * factor, f"{nota}. Referencia: la cuota oficial la calcula CONTPAQi"))
    return lineas


def calcular_periodo(periodo, hoy=None):
    """Recalcula la prenómina de todos los empleados activos del periodo."""
    hoy = hoy or timezone.localdate()
    inicio, fin = periodo.fecha_inicio, periodo.fecha_fin
    empleados = Empleado.objects.filter(estatus="ACTIVO", fecha_ingreso__lte=fin)
    if periodo.empresa_id:
        empleados = empleados.filter(empresa_id=periodo.empresa_id)
    if periodo.periodicidad == "02":
        empleados = empleados.filter(esquema_pago="SEMANAL")
    empleados = list(empleados.select_related("horario", "empresa").prefetch_related("prestamos"))
    fiscal = apps.is_installed("nomina_fiscal")
    if fiscal:
        from nomina_fiscal.servicios import calculo
    ini_dt = timezone.make_aware(datetime.combine(inicio, datetime.min.time()))
    fin_dt = timezone.make_aware(datetime.combine(fin + timedelta(days=1), datetime.min.time()))
    chec, aus, ext = defaultdict(list), defaultdict(list), defaultdict(list)
    for c in Checada.objects.filter(ocurrida_en__gte=ini_dt, ocurrida_en__lt=fin_dt).exclude(estatus="RECHAZADA").order_by("ocurrida_en"):
        chec[c.empleado_id].append(c)
    for a in Ausencia.objects.filter(estatus="APROBADA", fecha_inicio__lte=fin, fecha_fin__gte=inicio):
        aus[a.empleado_id].append(a)
    for s in SolicitudHorasExtra.objects.filter(estatus="APROBADA", fecha__range=(inicio, fin)):
        ext[s.empleado_id].append(s)
    festivos = set(DiaFestivo.objects.filter(fecha__range=(inicio, fin), obligatorio_lft=True).values_list("fecha", flat=True))
    with transaction.atomic():
        Prenomina.objects.filter(periodo=periodo).exclude(empleado__in=empleados).delete()
        for emp in empleados:
            dias = jornadas(emp, inicio, fin, hoy=hoy, checadas=chec[emp.id], ausencias=aus[emp.id],
                            festivos=festivos, extras=ext[emp.id])
            pre = calcular_empleado(periodo, emp, dias)
            if fiscal:
                calculo.aplicar(pre)
        if periodo.estatus == "ABIERTO":
            periodo.estatus = "CALCULADO"
            periodo.save(update_fields=["estatus"])
    return Prenomina.objects.filter(periodo=periodo).select_related("empleado")


# ------------------------------------------------------------ CONTPAQi
CAMPOS_DYH = [  # (clave interna, atributo de Prenomina, nombre por defecto)
    ("FALTAS", "faltas", "Faltas"), ("INCAPACIDAD", "dias_incapacidad", "Incapacidad"),
    ("VACACIONES", "dias_vacaciones", "Vacaciones"), ("PERMISO_SIN_GOCE", "dias_permiso_sin_goce", "Permiso sin goce"),
    ("HE_DOBLES", "horas_extra_dobles", "Horas extra dobles"), ("HE_TRIPLES", "horas_extra_triples", "Horas extra triples"),
    ("DOMINGOS", "domingos", "Domingos trabajados"),
]
CAMPOS_PDO = ["Prima dominical", "Descanso laborado", "Festivo laborado", "Prima vacacional", "Préstamo", "Caja de ahorro"]
CLAVE_PDO = {"Prima dominical": "PRIMA_DOMINICAL", "Descanso laborado": "DESCANSO_LABORADO",
             "Festivo laborado": "FESTIVO_LABORADO", "Prima vacacional": "PRIMA_VACACIONAL",
             "Préstamo": "PRESTAMO", "Caja de ahorro": "CAJA_AHORRO"}


def exportar_contpaqi(periodo):
    """Excel con dos hojas: días y horas (por valor) y percepciones/deducciones (por importe).

    Una fila por empleado (código CONTPAQi) y una columna por concepto, según
    contpaqi_concept_map. Los números de concepto sin confirmar llevan "(por confirmar)".
    """
    conceptos = {c.clave_interna: c for c in ConceptoCONTPAQi.objects.all()}
    pres = list(Prenomina.objects.filter(periodo=periodo).select_related("empleado").prefetch_related("lineas"))
    wb = Workbook()
    bold, gris = Font(bold=True), PatternFill("solid", fgColor="E3E6EA")

    def encabezado(ws, titulo, cols):
        ws.append([titulo])
        ws.append([f"Periodo {periodo.numero:02d} · Tipo {periodo.tipo} {periodo.get_periodicidad_display()} · Ejercicio {periodo.ejercicio} · "
                   f"{periodo.fecha_inicio:%d/%m/%Y} al {periodo.fecha_fin:%d/%m/%Y}"])
        ws.append([])
        ws.append(cols)
        for cell in ws[4]:
            cell.font, cell.fill = bold, gris
        ws["A1"].font = Font(bold=True, size=13)

    def nombre_col(clave, defecto):
        c = conceptos.get(clave)
        if not c:
            return f"{defecto} (por confirmar)"
        numero = "" if c.numero in ("", "?") else f"{c.numero} "
        return f"{numero}{c.nombre}" + ("" if c.confirmado else " (por confirmar)")

    ws = wb.active
    ws.title = "Dias y horas"
    encabezado(ws, "Movimientos por valor (días y horas) para CONTPAQi Nóminas",
               ["Código", "Empleado", "Días de pago"] + [nombre_col(k, n) for k, _, n in CAMPOS_DYH])
    for p in pres:
        ws.append([p.empleado.contpaqi_codigo or "", p.empleado.nombre_completo, float(p.dias_pago)]
                  + [float(getattr(p, a)) for _, a, _ in CAMPOS_DYH])

    ws2 = wb.create_sheet("Percepciones y deducciones")
    encabezado(ws2, "Movimientos por importe para CONTPAQi Nóminas",
               ["Código", "Empleado"] + [nombre_col(CLAVE_PDO[c], c) for c in CAMPOS_PDO] + ["Total estimado (referencia)"])
    for p in pres:
        imp = defaultdict(Decimal)
        for l in p.lineas.all():
            imp[l.concepto] += l.importe
        ws2.append([p.empleado.contpaqi_codigo or "", p.empleado.nombre_completo]
                   + [float(imp.get(c, 0)) for c in CAMPOS_PDO] + [float(p.total_percepciones)])

    ws3 = wb.create_sheet("Conceptos")
    ws3.append(["Clave interna", "Archivo", "Número CONTPAQi", "Nombre", "Modo", "Confirmado"])
    for c in conceptos.values():
        ws3.append([c.clave_interna, c.get_archivo_display(), c.numero, c.nombre, c.get_modo_display(),
                    "Sí" if c.confirmado else "No"])
    for hoja in (ws, ws2, ws3):
        hoja.column_dimensions["B"].width = 34
        for col in "CDEFGHIJK":
            hoja.column_dimensions[col].width = 20
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
