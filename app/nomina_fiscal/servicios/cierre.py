"""Cierre del periodo: autorizar (contabiliza y registra tesorería), cerrar, pagar y reabrir.

Regla crítica: sin importar si se timbra en Zada o en CONTPAQi, al autorizar se generan en una
sola transacción la póliza de provisión, el lote de dispersión con su movimiento de tesorería,
los movimientos de ISR / IMSS / INFONAVIT por enterar y los abonos a préstamos.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from contabilidad.models import Poliza, PolizaDetalle, ReglaContable
from personal.models import PeriodoNomina, Prestamo
from personal.servicios import prenomina as prenomina_srv
from tesoreria.models import DetalleDispersion, LoteDispersion, MovimientoTesoreria

from ..models import AbonoPrestamo, ReciboNomina
from .calculo import config_de

CERO = Decimal("0.00")
ORIGEN = ("PERSONAL", "periodo_nomina")


# ------------------------------------------------------------------ importes del periodo
def importes(periodo):
    """Montos para las reglas contables: nomina.percepciones.<clave>, nomina.deducciones.<clave>, etc."""
    t = defaultdict(Decimal)
    for pre in periodo.prenominas.prefetch_related("lineas"):
        for l in pre.lineas.all():
            clave = (l.clave_concepto or "otros").lower()
            if l.tipo == "P":
                t[f"nomina.percepciones.{clave}"] += l.importe
                t["nomina.percepciones.total"] += l.importe
            elif l.tipo == "D":
                t[f"nomina.deducciones.{clave}"] += l.importe
                t["nomina.deducciones.total"] += l.importe
        t["nomina.neto"] += pre.neto
        t["nomina.patronal.imss"] += pre.imss_patronal
        t["nomina.patronal.infonavit"] += pre.infonavit_patronal
        t["nomina.patronal.total"] += pre.imss_patronal + pre.infonavit_patronal
        t["nomina.subsidio_causado"] += pre.subsidio_causado
    t["nomina.imss_por_pagar"] = t["nomina.deducciones.imss"] + t["nomina.patronal.imss"]
    return dict(t)


def generar_poliza(empresa, evento, montos, fecha, contexto, origen_id, usuario=None, cuenta_bancaria=None):
    """Arma y contabiliza la póliza con la regla contable vigente de la empresa para el evento."""
    regla = (ReglaContable.objects.filter(empresa=empresa, evento=evento, activa=True, vigente_desde__lte=fecha)
             .exclude(vigente_hasta__lt=fecha).order_by("prioridad").prefetch_related("lineas__cuenta").first())
    if not regla:
        raise ValidationError(f"La empresa {empresa} no tiene regla contable activa para {evento}. "
                              "El contador la configura en Catálogos > Reglas contables.")
    poliza = Poliza.objects.create(
        empresa=empresa, tipo=regla.tipo_poliza, ejercicio=fecha.year, mes=fecha.month, fecha=fecha,
        folio=Poliza.siguiente_folio(empresa, regla.tipo_poliza, fecha.year, fecha.month),
        concepto=regla.concepto_plantilla.format(**contexto)[:300], regla=regla, creado_por=usuario,
        origen_sistema=ORIGEN[0], origen_tipo=ORIGEN[1], origen_id=str(origen_id))
    renglon = 0
    for linea in regla.lineas.all():
        importe = (Decimal(montos.get(linea.campo_importe, 0)) * linea.factor).quantize(Decimal("0.01"))
        if importe <= 0:
            continue
        if linea.fuente_cuenta == "FIJA":
            cuenta = linea.cuenta
        elif linea.fuente_cuenta == "CUENTA_BANCARIA" and cuenta_bancaria:
            cuenta = cuenta_bancaria.cuenta_contable
        else:
            raise ValidationError(f"La regla {regla} usa la fuente {linea.fuente_cuenta}, que no aplica a la nómina.")
        renglon += 1
        PolizaDetalle.objects.create(
            poliza=poliza, renglon=renglon, cuenta=cuenta, debe=importe if linea.lado == "D" else CERO,
            haber=importe if linea.lado == "H" else CERO,
            concepto=(linea.concepto_plantilla or regla.concepto_plantilla).format(**contexto)[:200])
    poliza.contabilizar()
    return poliza


def polizas(periodo):
    return Poliza.objects.filter(origen_sistema=ORIGEN[0], origen_tipo=ORIGEN[1], origen_id=str(periodo.pk))


def movimientos(periodo):
    return MovimientoTesoreria.objects.filter(origen_sistema=ORIGEN[0], origen_tipo=ORIGEN[1], origen_id=str(periodo.pk))


def _dia_17_siguiente(fecha):
    return date(fecha.year + (fecha.month == 12), fecha.month % 12 + 1, 17)


def _dia_17_bimestre(fecha):
    fin_bim = fecha.month + (fecha.month % 2)  # 2, 4, 6...
    return date(fecha.year + (fin_bim == 12), fin_bim % 12 + 1, 17)


# ------------------------------------------------------------------ validaciones
def faltantes_para_timbrar(periodo):
    """Lista de (empleado, campos faltantes) para CFDI 4.0 + Nómina 1.2."""
    faltan = []
    for pre in periodo.prenominas.select_related("empleado"):
        e = pre.empleado
        campos = [n for n, v in (("RFC", e.rfc), ("CURP", e.curp), ("NSS", e.nss), ("CP fiscal", e.codigo_postal_fiscal),
                                 ("nombre fiscal", e.nombre_fiscal)) if not v]
        if campos:
            faltan.append((e, campos))
    return faltan


def validar_autorizacion(periodo, modalidad):
    errores = []
    if not periodo.editable:
        errores.append(f"El periodo ya está {periodo.get_estatus_display().lower()}.")
    if modalidad not in dict(PeriodoNomina.MODALIDADES):
        errores.append("Elige la modalidad de cierre.")
    if not periodo.empresa_id:
        errores.append("Asigna la empresa patrón (RFC) al periodo.")
    else:
        cfg = config_de(periodo.empresa)
        if not cfg or not cfg.cuenta_dispersion_id:
            errores.append("Configura la cuenta bancaria de dispersión de la empresa (Configuración de nómina).")
        if modalidad == "NATIVA":
            e = periodo.empresa
            for n, v in (("RFC", e.rfc), ("régimen fiscal", e.regimen_fiscal), ("CP de expedición", e.codigo_postal),
                         ("registro patronal", e.registro_patronal)):
                if not v:
                    errores.append(f"Falta el {n} de la empresa.")
    return errores


# ------------------------------------------------------------------ autorizar
@transaction.atomic
def autorizar(periodo, modalidad, usuario=None):
    periodo = PeriodoNomina.objects.select_for_update().get(pk=periodo.pk)
    errores = validar_autorizacion(periodo, modalidad)
    if errores:
        raise ValidationError(errores)
    prenomina_srv.calcular_periodo(periodo)
    periodo.refresh_from_db()
    if modalidad == "NATIVA":
        faltan = faltantes_para_timbrar(periodo)
        if faltan:
            raise ValidationError([f"{e.numero} {e.nombre_completo}: falta {', '.join(c)}" for e, c in faltan])
    empresa, cfg = periodo.empresa, config_de(periodo.empresa)
    fecha_pago = periodo.fecha_de_pago
    montos = importes(periodo)
    ctx = {"periodo": f"N{periodo.numero:02d}/{periodo.ejercicio}", "empresa": empresa.prefijo}
    generar_poliza(empresa, "NOMINA_PROVISION", montos, periodo.fecha_fin, ctx, periodo.pk, usuario)

    # Lote de dispersión y su salida de banco (pendiente: la conciliación la cruza con el estado de cuenta)
    pres = list(periodo.prenominas.select_related("empleado").prefetch_related("lineas"))
    total = sum((p.neto for p in pres), CERO)
    lote = LoteDispersion.objects.create(
        periodo_nomina=periodo, cuenta_bancaria=cfg.cuenta_dispersion, fuente="NOMINA", fecha_pago=fecha_pago,
        total=total, empleados=len(pres), estatus="APROBADO", aprobado_por=usuario, aprobado_en=timezone.now())
    DetalleDispersion.objects.bulk_create([DetalleDispersion(
        lote=lote, empleado=p.empleado, prenomina=p, neto=p.neto, neto_prenomina=p.neto,
        descuento_prestamos=sum((l.importe for l in p.lineas.all() if l.clave_concepto == "PRESTAMO"), CERO))
        for p in pres])
    rev = periodo.revision
    comunes = dict(cuenta_bancaria=cfg.cuenta_dispersion, tipo="E", estatus="pendiente", creado_por=usuario,
                   origen_sistema=ORIGEN[0], origen_tipo=ORIGEN[1], origen_id=str(periodo.pk))
    if total > 0:
        MovimientoTesoreria.objects.create(
            **comunes, fecha=fecha_pago, monto=total, operacion="DISPERSION_NOMINA", lote_dispersion=lote,
            descripcion=f"Dispersión nómina {ctx['periodo']} ({len(pres)} empleados)",
            clave_idempotencia=f"NOM:{periodo.pk}:r{rev}:dispersion")
    por_enterar = [
        ("isr", montos.get("nomina.deducciones.isr", CERO), _dia_17_siguiente(periodo.fecha_fin),
         "ISR retenido por enterar (SAT)", "SAT"),
        ("imss", montos.get("nomina.imss_por_pagar", CERO), _dia_17_siguiente(periodo.fecha_fin),
         "Cuotas IMSS obrero-patronales por pagar", "IMSS"),
        ("infonavit", montos.get("nomina.patronal.infonavit", CERO), _dia_17_bimestre(periodo.fecha_fin),
         "Aportación INFONAVIT 5% por pagar (bimestral)", "INFONAVIT"),
    ]
    for clave, monto, fecha, desc, quien in por_enterar:
        if monto > 0:
            MovimientoTesoreria.objects.create(
                **comunes, fecha=fecha, monto=monto, operacion="IMPUESTOS", contraparte_nombre=quien,
                descripcion=f"{desc} · nómina {ctx['periodo']}", clave_idempotencia=f"NOM:{periodo.pk}:r{rev}:{clave}")

    # Abonos a préstamos
    for p in pres:
        for l in p.lineas.all():
            if l.clave_concepto != "PRESTAMO" or l.importe <= 0:
                continue
            restante = l.importe
            for pr in Prestamo.objects.select_for_update().filter(empleado=p.empleado, estatus="ACTIVO", saldo__gt=0).order_by("id"):
                if restante <= 0:
                    break
                abono = min(restante, pr.saldo)
                AbonoPrestamo.objects.create(prestamo=pr, prenomina=p, importe=abono, saldo_anterior=pr.saldo,
                                             saldo_nuevo=pr.saldo - abono)
                pr.saldo -= abono
                pr.estatus = "LIQUIDADO" if pr.saldo == 0 else pr.estatus
                pr.save(update_fields=["saldo", "estatus"])
                restante -= abono

    periodo.estatus, periodo.modalidad_cierre = "AUTORIZADO", modalidad
    periodo.cerrado_por, periodo.cerrado_en = usuario, timezone.now()
    periodo.save()
    return periodo


# ------------------------------------------------------------------ cerrar (híbrida) y pagar
@transaction.atomic
def cerrar_externo(periodo, usuario=None):
    periodo.refresh_from_db()
    if periodo.estatus != "AUTORIZADO" or periodo.modalidad_cierre != "HIBRIDA":
        raise ValidationError("Solo un periodo autorizado en modalidad híbrida se marca como enviado a CONTPAQi.")
    periodo.estatus = "CERRADO_EXTERNO"
    periodo.save(update_fields=["estatus"])
    return periodo


@transaction.atomic
def registrar_pago(periodo, fecha=None, usuario=None):
    """La dispersión salió del banco: póliza de egreso (sueldos por pagar contra banco)."""
    periodo.refresh_from_db()
    if periodo.estatus not in ("TIMBRADO", "CERRADO_EXTERNO"):
        raise ValidationError("Primero timbra en Zada o cierra el periodo como enviado a CONTPAQi.")
    fecha = fecha or periodo.fecha_de_pago
    lote = periodo.dispersiones.exclude(estatus="CANCELADO").get()
    ctx = {"periodo": f"N{periodo.numero:02d}/{periodo.ejercicio}", "empresa": periodo.empresa.prefijo}
    poliza = generar_poliza(periodo.empresa, "DISPERSION_NOMINA", {"monto": lote.total, "nomina.neto": lote.total},
                            fecha, ctx, periodo.pk, usuario, cuenta_bancaria=lote.cuenta_bancaria)
    lote.estatus = "PAGADO"
    lote.save(update_fields=["estatus"])
    movimientos(periodo).filter(operacion="DISPERSION_NOMINA", estatus="pendiente").update(poliza=poliza, fecha=fecha)
    periodo.estatus = "PAGADO"
    periodo.save(update_fields=["estatus"])
    return poliza


# ------------------------------------------------------------------ reabrir
@transaction.atomic
def reabrir(periodo, usuario=None):
    """Reversa todo lo que hizo autorizar. No se permite con CFDI timbrados o si ya se pagó."""
    periodo = PeriodoNomina.objects.select_for_update().get(pk=periodo.pk)
    if periodo.estatus in PeriodoNomina.EDITABLES:
        return periodo
    if periodo.estatus == "PAGADO":
        raise ValidationError("El periodo ya se pagó: registra una nómina complementaria o extraordinaria.")
    if ReciboNomina.objects.filter(prenomina__periodo=periodo, estatus="TIMBRADO", simulado=False).exists():
        raise ValidationError("Hay recibos timbrados ante el SAT: cancélalos antes de reabrir.")
    if movimientos(periodo).filter(estatus="conciliado").exists():
        raise ValidationError("La dispersión ya está conciliada con el banco; no se puede reabrir.")
    for pol in polizas(periodo).filter(estatus="CONTABILIZADA", reversa__isnull=True, reversa_de__isnull=True):
        pol.reversar(usuario)
    movimientos(periodo).exclude(estatus="cancelado").update(estatus="cancelado")
    periodo.dispersiones.exclude(estatus="CANCELADO").update(estatus="CANCELADO")
    for a in AbonoPrestamo.objects.select_related("prestamo").filter(prenomina__periodo=periodo, reversado=False):
        pr = a.prestamo
        pr.saldo += a.importe
        pr.estatus = "ACTIVO"
        pr.save(update_fields=["saldo", "estatus"])
        a.reversado = True
        a.save(update_fields=["reversado"])
    ReciboNomina.objects.filter(prenomina__periodo=periodo).exclude(estatus="TIMBRADO", simulado=False).delete()
    periodo.estatus, periodo.modalidad_cierre = "CALCULADO", ""
    periodo.revision += 1
    periodo.save()
    return periodo
