"""Motor fiscal: toma la prenómina de asistencia (personal/servicios/prenomina.py) y le agrega
claves SAT, partes gravada y exenta, ISR, subsidio para el empleo, IMSS, tope de descuentos y
ajuste al neto.

Supuestos que conviene validar con el contador (también se guardan en prenomina.notas_fiscales):
- Tarifa del periodo (quincenal o semanal) sin ajuste mensual; el subsidio usa los días del periodo.
- Horas extra dobles: exento 50% hasta 5 UMA por semana; 100% para quien gana el salario mínimo.
  Triples, descansos y festivos laborados: gravados (criterio conservador).
- No hay retención de ISR a quien solo percibe el salario mínimo (art. 96 LISR).
"""
from collections import defaultdict
from decimal import ROUND_DOWN, Decimal
from math import ceil

from django.db.models import Sum

from personal.models import PrenominaLinea

from ..models import ConceptoNomina, ConfiguracionNomina
from . import imss, tablas
from .isr import isr_tarifa, q, subsidio_periodo

CERO = Decimal("0.00")
CONCEPTO_POR_LINEA = {
    "Sueldo": "SUELDO", "Faltas": "SUELDO", "Séptimo proporcional": "SUELDO", "Permiso sin goce": "SUELDO",
    "Incapacidad IMSS": "SUELDO", "Horas extra dobles": "HE_DOBLES", "Horas extra triples": "HE_TRIPLES",
    "Prima dominical": "PRIMA_DOMINICAL", "Prima vacacional": "PRIMA_VACACIONAL",
    "Descanso laborado": "DESCANSO_LABORADO", "Festivo laborado": "FESTIVO_LABORADO",
    "Préstamo": "PRESTAMO", "Caja de ahorro": "CAJA_AHORRO",
}


def config_de(empresa):
    if empresa is None:
        return None
    return ConfiguracionNomina.objects.filter(empresa=empresa).first()


def _exento_prima_vacacional_previo(pre):
    return (PrenominaLinea.objects.filter(prenomina__empleado=pre.empleado, prenomina__periodo__ejercicio=pre.periodo.ejercicio,
                                          clave_concepto="PRIMA_VACACIONAL")
            .exclude(prenomina=pre).aggregate(t=Sum("importe_exento"))["t"] or CERO)


def aplicar(pre, cfg=None):
    periodo, emp = pre.periodo, pre.empleado
    fecha = periodo.fecha_fin
    cfg = cfg or config_de(emp.empresa or periodo.empresa)
    tablas.asegurar_datos_base()
    param = tablas.parametros(fecha)
    uma, sm = param.uma_diaria, param.salario_minimo(emp.zona_salario)
    gana_minimo = emp.salario_diario <= sm
    notas = []
    conceptos = {c.clave_interna: c for c in ConceptoNomina.objects.all()}

    lineas = list(pre.lineas.all())
    PrenominaLinea.objects.filter(pk__in=[l.pk for l in lineas if "(referencia)" in l.concepto]).delete()
    lineas = [l for l in lineas if "(referencia)" not in l.concepto]
    for l in lineas:
        l.clave_concepto = CONCEPTO_POR_LINEA.get(l.concepto, "")

    # Faltas + séptimos nunca dejan el sueldo negativo (el CFDI no admite percepciones negativas)
    sueldo = sum((l.importe for l in lineas if l.tipo == "P" and l.clave_concepto == "SUELDO"), CERO)
    for l in sorted((l for l in lineas if l.clave_concepto == "SUELDO" and l.importe < 0), key=lambda x: x.importe):
        if sueldo >= 0:
            break
        corrige = min(-l.importe, -sueldo)
        l.importe += corrige
        sueldo += corrige
        notas.append(f"{l.concepto}: se limitó a ${-l.importe} para no dejar el sueldo negativo.")

    # ---------------------------------------------------------------- exenciones (art. 93 LISR)
    por_concepto = defaultdict(Decimal)
    for l in lineas:
        if l.tipo == "P":
            por_concepto[l.clave_concepto] += l.importe
    exento = defaultdict(Decimal)
    he = por_concepto.get("HE_DOBLES", CERO)
    if he > 0:
        semanas = Decimal(max(ceil(periodo.dias / 7), 1))
        exento["HE_DOBLES"] = he if gana_minimo else min(q(he / 2), q(5 * uma * semanas))
    if por_concepto.get("PRIMA_DOMINICAL"):
        exento["PRIMA_DOMINICAL"] = min(por_concepto["PRIMA_DOMINICAL"], q(uma * pre.domingos))
    if por_concepto.get("PRIMA_VACACIONAL"):
        disponible = max(q(15 * uma) - _exento_prima_vacacional_previo(pre), CERO)
        exento["PRIMA_VACACIONAL"] = min(por_concepto["PRIMA_VACACIONAL"], disponible)
    pendiente = dict(exento)
    for l in lineas:
        l.importe_exento = l.importe_gravado = CERO
        if l.tipo != "P":
            continue
        e = min(max(l.importe, CERO), pendiente.get(l.clave_concepto, CERO))
        pendiente[l.clave_concepto] = pendiente.get(l.clave_concepto, CERO) - e
        l.importe_exento, l.importe_gravado = e, l.importe - e

    percepciones = sum((l.importe for l in lineas if l.tipo == "P"), CERO)
    gravado = sum((l.importe_gravado for l in lineas if l.tipo == "P"), CERO)
    sueldo_gravado = sum((l.importe_gravado for l in lineas if l.tipo == "P" and l.clave_concepto == "SUELDO"), CERO)

    # ---------------------------------------------------------------- ISR y subsidio
    _, renglones = tablas.tarifa_isr(fecha, periodo.periodicidad)
    isr, _ = isr_tarifa(gravado, renglones)
    subsidio = subsidio_periodo(param, gravado, periodo.dias_base)
    retenido = max(isr - subsidio, CERO)
    if gana_minimo and gravado == sueldo_gravado:
        retenido = CERO
        notas.append("Percibe solo el salario mínimo: no se retiene ISR (art. 96 LISR).")
    subsidio_aplicado = min(subsidio, isr)

    # ---------------------------------------------------------------- IMSS
    factor, sdi = imss.sdi(emp, cfg, fecha)
    sbc = imss.sbc(sdi, param, emp.zona_salario)
    dias_eym = max(Decimal(periodo.dias) - pre.dias_incapacidad, Decimal(0))
    dias_otros = max(dias_eym - pre.faltas - pre.dias_permiso_sin_goce, Decimal(0))
    pct_ceav = imss.porcentaje_ceav(sbc, param, emp.zona_salario, tablas.tramos_ceav(fecha))
    prima_rt = cfg.prima_riesgo_trabajo if cfg else Decimal("0.54355")
    desglose = imss.cuotas(sbc, dias_eym, dias_otros, param, tablas.tasas_imss(fecha), pct_ceav, prima_rt, gana_minimo)
    if gana_minimo:
        notas.append("Salario mínimo: el patrón paga la cuota obrera del IMSS (art. 36 LSS).")
    obrero = sum((Decimal(v["obrero"]) for v in desglose.values()), CERO)
    infonavit = Decimal(desglose.get("INFONAVIT", {}).get("patron", "0"))
    patronal = sum((Decimal(v["patron"]) for r, v in desglose.items() if r != "INFONAVIT"), CERO)

    # ---------------------------------------------------------------- deducciones y neto
    nuevas = []

    def linea(tipo, clave, detalle, importe, origen=""):
        c = conceptos.get(clave)
        nuevas.append(PrenominaLinea(prenomina=pre, tipo=tipo, concepto=c.nombre if c else clave, clave_concepto=clave,
                                     detalle=detalle[:120], cantidad=1, unidad="periodo", importe=q(importe),
                                     origen=origen[:200]))

    if retenido:
        linea("D", "ISR", f"Tarifa ${isr} − subsidio ${subsidio_aplicado} sobre gravado ${gravado}", retenido,
              f"Tarifa {periodo.get_periodicidad_display()} {fecha.year}")
    if obrero:
        linea("D", "IMSS", f"SBC ${sbc} × {dias_otros} días (E y M {dias_eym})", obrero, "Cuotas obreras LSS")
    if subsidio:
        linea("O", "SUBSIDIO", f"Causado ${subsidio}; aplicado contra ISR ${subsidio_aplicado}", CERO,
              "Decreto DOF 31/12/2025: no se paga en efectivo")

    internas = [l for l in lineas if l.tipo == "D"]
    neto = percepciones - retenido - obrero - sum((l.importe for l in internas), CERO)
    # Nunca dejar neto negativo: se recorta primero el préstamo y luego la caja (art. 110 LFT)
    for clave in ("PRESTAMO", "CAJA_AHORRO"):
        for l in internas:
            if neto < 0 and l.clave_concepto == clave and l.importe > 0:
                recorte = min(l.importe, -neto)
                l.importe -= recorte
                neto += recorte
                notas.append(f"{l.concepto}: se recortó ${recorte} para no dejar el neto negativo.")

    ajuste = CERO
    redondeo = cfg.redondeo_neto if cfg else "DECIMOS"
    if redondeo != "NINGUNO" and neto > 0:
        paso = Decimal("0.1") if redondeo == "DECIMOS" else Decimal("1")
        ajuste = neto - (neto / paso).to_integral_value(rounding=ROUND_DOWN) * paso
        if ajuste:
            linea("D", "AJUSTE_NETO", f"Redondeo del neto a {'décimos' if paso < 1 else 'pesos'}", ajuste)
            neto -= ajuste

    for l in lineas:
        l.importe = q(l.importe)
    PrenominaLinea.objects.bulk_update(lineas, ["clave_concepto", "importe_gravado", "importe_exento", "importe"])
    PrenominaLinea.objects.filter(pk__in=[l.pk for l in internas if l.importe == 0]).delete()
    PrenominaLinea.objects.bulk_create(nuevas)

    deducciones = retenido + obrero + ajuste + sum((l.importe for l in internas), CERO)
    pre.total_percepciones = q(percepciones)
    pre.total_deducciones = q(deducciones)
    pre.total_otros_pagos = CERO
    pre.total_gravado, pre.total_exento = q(gravado), q(percepciones - gravado)
    pre.factor_integracion, pre.sdi, pre.sbc = factor, sdi, sbc
    pre.dias_cotizados = dias_otros
    pre.isr_tarifa, pre.subsidio_causado, pre.isr_retenido = isr, subsidio, retenido
    pre.imss_obrero, pre.imss_patronal, pre.infonavit_patronal = obrero, patronal, infonavit
    pre.desglose_imss = desglose
    pre.ajuste_neto = q(ajuste)
    pre.neto = q(neto)
    pre.notas_fiscales = notas
    pre.save()
    return pre
