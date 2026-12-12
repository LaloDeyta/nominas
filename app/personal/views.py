import csv
import io
import json
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password
from django.core.signing import BadSignature
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from openpyxl import Workbook

from .forms import AusenciaForm, EmpleadoForm, HorasExtraForm, ImportarForm, PeriodoForm, RelojArchivoForm
from .models import (Ausencia, Checada, ConceptoCONTPAQi, EnlaceChecada, Empleado, KioscoRegistrado,
                     LoteImportacion, Movimiento, PeriodoNomina, Prenomina, RegistroReloj, RelojZK, Revision,
                     SitioCampo, SolicitudHorasExtra, Sucursal)
from .permisos import empleados_visibles, es_rh, solo_rh
from .servicios import checado, importacion, prenomina, vacaciones
from .servicios.jornada import CODIGOS, jornadas

MOTIVOS = {
    "FUERA_GEOCERCA": "Fuera de geocerca", "PRECISION_BAJA": "GPS con baja precisión",
    "VELOCIDAD_IMPOSIBLE": "Velocidad imposible entre checadas", "COORDENADAS_REPETIDAS": "Coordenadas idénticas a otro día",
    "RELOJ_DESFASADO": "Reloj con hora desfasada", "TIPO_DUDOSO": "Más checadas de las esperadas",
    "SIN_FOTO": "Sin foto",
}


def _hoy():
    return timezone.localdate()


def _rango_dia(fecha):
    ini = timezone.make_aware(datetime.combine(fecha, datetime.min.time()))
    return ini, ini + timedelta(days=1)


def _periodo_actual():
    hoy = _hoy()
    return PeriodoNomina.objects.filter(fecha_inicio__lte=hoy, fecha_fin__gte=hoy).first() or PeriodoNomina.objects.first()


def _entero_param(request, nombre):
    """Entero de la URL o None si viene vacío o con basura (evita error 500 con ?periodo=abc)."""
    try:
        return int(request.GET.get(nombre, ""))
    except ValueError:
        return None


def _entero_post(request, nombre):
    v = request.POST.get(nombre, "")
    return int(v) if v.isdigit() else None


def _fecha_param(request, nombre, defecto):
    try:
        return datetime.strptime(request.GET.get(nombre, ""), "%Y-%m-%d").date()
    except ValueError:
        return defecto


# --------------------------------------------------------------------- Tablero
@login_required
def tablero(request):
    hoy = _hoy()
    emps = list(empleados_visibles(request.user).filter(estatus="ACTIVO").select_related("horario", "sucursal", "sitio_campo"))
    ini, fin = _rango_dia(hoy)
    chec = defaultdict(list)
    for c in Checada.objects.filter(empleado__in=emps, ocurrida_en__gte=ini, ocurrida_en__lt=fin).exclude(estatus="RECHAZADA"):
        chec[c.empleado_id].append(c)
    aus = defaultdict(list)
    for a in Ausencia.objects.filter(empleado__in=emps, estatus="APROBADA", fecha_inicio__lte=hoy, fecha_fin__gte=hoy):
        aus[a.empleado_id].append(a)
    conteo, filas = Counter(), []
    for e in emps:
        dia = jornadas(e, hoy, hoy, hoy=hoy, checadas=sorted(chec[e.id], key=lambda c: c.ocurrida_en),
                       ausencias=aus[e.id], extras=[])[0]
        ahora = timezone.localtime()
        if dia.codigo == "" and e.horario and dia.laboral:
            limite = ahora.replace(hour=e.horario.hora_entrada.hour, minute=e.horario.hora_entrada.minute) + timedelta(minutes=e.horario.tolerancia_min)
            dia.codigo = "F" if ahora > limite else ""
        conteo[dia.codigo] += 1
        filas.append((e, dia))
    pendientes = Checada.objects.filter(empleado__in=emps, estatus="PENDIENTE").count()
    pendientes += SolicitudHorasExtra.objects.filter(empleado__in=emps, estatus="PENDIENTE").count()
    pendientes += Ausencia.objects.filter(empleado__in=emps, estatus="PENDIENTE").count()
    relojes = RelojZK.objects.select_related("sucursal")
    sin_asignar = RegistroReloj.objects.filter(estatus="SIN_ASIGNAR").count()
    ultimas = Checada.objects.filter(empleado__in=emps).select_related("empleado", "sucursal", "sitio")[:12]
    return render(request, "personal/tablero.html", {
        "titulo": "Tablero del día", "hoy": hoy, "filas": filas, "conteo": conteo,
        "presentes": conteo["A"] + conteo["R"] + conteo["I"] + conteo["DL"] + conteo["FL"],
        "pendientes": pendientes, "relojes": relojes, "sin_asignar": sin_asignar, "ultimas": ultimas,
        "en_campo": sum(1 for e in emps if e.modalidad == "CAMPO"), "total": len(emps),
        "ahora": timezone.now(),
    })


# ------------------------------------------------------------------- Empleados
@login_required
def empleados(request):
    q = request.GET.get("q", "").strip()
    qs = empleados_visibles(request.user).select_related("puesto", "sucursal", "sitio_campo", "departamento")
    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(apellidos__icontains=q) | Q(numero__icontains=q) | Q(curp__icontains=q))
    estatus = request.GET.get("estatus", "ACTIVO")
    if estatus:
        qs = qs.filter(estatus=estatus)
    return render(request, "personal/empleados.html", {"titulo": "Empleados", "empleados": qs, "q": q, "estatus": estatus})


@login_required
@solo_rh
def empleado_alta(request):
    form = EmpleadoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        emp = form.save()
        messages.success(request, f"Alta guardada. ID asignado: {emp.numero}")
        return redirect("empleado_detalle", numero=emp.numero)
    from .models import SecuenciaID
    seq = SecuenciaID.objects.first()
    return render(request, "personal/empleado_form.html", {"titulo": "Alta de empleado", "form": form,
                                                            "siguiente_id": str(seq) if seq else "EMP-001"})


@login_required
@solo_rh
def empleado_editar(request, numero):
    emp = get_object_or_404(Empleado, numero=numero)
    antes = {"puesto": str(emp.puesto or ""), "salario_diario": str(emp.salario_diario),
             "sucursal": str(emp.sucursal or ""), "horario": str(emp.horario or "")}
    form = EmpleadoForm(request.POST or None, instance=emp)
    if request.method == "POST" and form.is_valid():
        emp = form.save()
        despues = {"puesto": str(emp.puesto or ""), "salario_diario": str(emp.salario_diario),
                   "sucursal": str(emp.sucursal or ""), "horario": str(emp.horario or "")}
        tipos = {"puesto": "CAMBIO_PUESTO", "salario_diario": "AUMENTO", "sucursal": "CAMBIO_SUCURSAL", "horario": "CAMBIO_HORARIO"}
        for k, tipo in tipos.items():
            if antes[k] != despues[k]:
                Movimiento.objects.create(empleado=emp, tipo=tipo, fecha=_hoy(), detalle={"antes": antes[k], "despues": despues[k]})
        messages.success(request, "Cambios guardados")
        return redirect("empleado_detalle", numero=emp.numero)
    return render(request, "personal/empleado_form.html", {"titulo": f"Editar {emp.numero}", "form": form, "empleado": emp})


@login_required
def empleado_detalle(request, numero):
    emp = get_object_or_404(empleados_visibles(request.user), numero=numero)
    periodo = _periodo_actual()
    dias = jornadas(emp, periodo.fecha_inicio, periodo.fecha_fin) if periodo else []
    return render(request, "personal/empleado_detalle.html", {
        "titulo": emp.nombre_completo, "e": emp, "periodo": periodo, "dias": dias,
        "saldo": vacaciones.saldo(emp), "checadas": emp.checadas.select_related("sucursal", "sitio")[:15],
        "movimientos": emp.movimientos.all()[:20], "ausencias": emp.ausencias.all()[:10],
    })


# ----------------------------------------------------------------- Importación
@login_required
@solo_rh
def importar(request):
    form = ImportarForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        f = form.cleaned_data["archivo"]
        contenido = f.read()
        try:
            res = importacion.analizar(f.name, contenido)
        except Exception as e:  # archivo ilegible
            messages.error(request, f"No se pudo leer el archivo: {e}")
            return redirect("importar")
        lote = LoteImportacion.objects.create(
            archivo_nombre=f.name, sha256=res["sha256"], mapeo=res["mapeo"], columnas_ignoradas=res["ignoradas"],
            filas=res["filas"], filas_ok=res["ok"], filas_error=res["error"], subido_por=request.user)
        request.session[f"lote_{lote.pk}"] = contenido.decode("latin-1")  # para re-mapear sin volver a subir
        return redirect("importar_vista_previa", pk=lote.pk)
    return render(request, "personal/importar.html", {"titulo": "Carga masiva de empleados", "form": form,
                                                      "lotes": LoteImportacion.objects.all()[:10]})


@login_required
@solo_rh
def importar_vista_previa(request, pk):
    lote = get_object_or_404(LoteImportacion, pk=pk)
    if request.method == "POST" and lote.estatus == "VISTA_PREVIA":
        accion = request.POST.get("accion")
        if accion == "remapear":
            contenido = request.session.get(f"lote_{lote.pk}")
            if contenido is None:
                messages.error(request, "Vuelve a subir el archivo para cambiar el mapeo.")
                return redirect("importar")
            manual = {k[6:]: v for k, v in request.POST.items() if k.startswith("campo_")}
            res = importacion.analizar(lote.archivo_nombre, contenido.encode("latin-1"), mapeo_manual=manual)
            lote.mapeo, lote.columnas_ignoradas, lote.filas = res["mapeo"], res["ignoradas"], res["filas"]
            lote.filas_ok, lote.filas_error = res["ok"], res["error"]
            lote.save()
            messages.info(request, "Mapeo actualizado")
        elif accion == "confirmar":
            creados = importacion.confirmar(lote)
            messages.success(request, f"Se dieron de alta {len(creados)} empleados "
                                      f"({creados[0].numero} a {creados[-1].numero})" if creados else "No había filas válidas")
            return redirect("empleados")
        elif accion == "cancelar":
            lote.estatus = "CANCELADO"
            lote.save()
            return redirect("importar")
        return redirect("importar_vista_previa", pk=lote.pk)
    return render(request, "personal/importar_vista_previa.html", {
        "titulo": "Vista previa de importación", "lote": lote, "campos": importacion.CAMPOS,
        "columnas": [(i, m) for i, m in sorted(lote.mapeo.items(), key=lambda x: int(x[0]))],
    })


@login_required
def plantilla_importacion(request):
    resp = HttpResponse(importacion.plantilla_excel(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="plantilla_empleados.xlsx"'
    return resp


# -------------------------------------------------------------------- Checadas
def _filtrar_checadas(request):
    hoy = _hoy()
    desde = _fecha_param(request, "desde", hoy - timedelta(days=6))
    hasta = _fecha_param(request, "hasta", hoy)
    qs = Checada.objects.filter(empleado__in=empleados_visibles(request.user),
                                ocurrida_en__gte=_rango_dia(desde)[0], ocurrida_en__lt=_rango_dia(hasta)[1])
    for campo in ("canal", "estatus"):
        if request.GET.get(campo):
            qs = qs.filter(**{campo: request.GET[campo]})
    if request.GET.get("empleado"):
        qs = qs.filter(empleado__numero=request.GET["empleado"])
    return qs.select_related("empleado", "sucursal", "sitio", "reloj"), desde, hasta


@login_required
def checadas(request):
    qs, desde, hasta = _filtrar_checadas(request)
    if request.GET.get("formato") in ("csv", "xlsx"):
        return _exportar_checadas(qs, request.GET["formato"])
    return render(request, "personal/checadas.html", {
        "titulo": "Checadas", "checadas": qs[:400], "total": qs.count(), "desde": desde, "hasta": hasta,
        "canales": Checada.CANALES, "estatuses": Checada.ESTATUS, "f": request.GET,
        "empleados": empleados_visibles(request.user).filter(estatus="ACTIVO"),
    })


def _exportar_checadas(qs, formato):
    cols = ["Fecha", "Hora", "ID", "Empleado", "Tipo", "Canal", "Método", "Lugar", "Latitud", "Longitud",
            "Precisión m", "Distancia m", "Dentro geocerca", "Estatus", "Folio"]
    filas = []
    for c in qs.order_by("ocurrida_en"):
        t = timezone.localtime(c.ocurrida_en)
        filas.append([t.strftime("%d/%m/%Y"), t.strftime("%H:%M:%S"), c.empleado.numero, c.empleado.nombre_completo,
                      c.get_tipo_display(), c.get_canal_display(), c.metodo, str(c.sitio or c.sucursal or ""),
                      c.lat, c.lng, c.precision_m, c.distancia_m,
                      "" if c.dentro_geocerca is None else ("Sí" if c.dentro_geocerca else "No"),
                      c.get_estatus_display(), c.folio])
    if formato == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        w.writerows(filas)
        resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="checadas.csv"'
        return resp
    wb = Workbook()
    ws = wb.active
    ws.append(cols)
    for f in filas:
        ws.append(f)
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="checadas.xlsx"'
    return resp


@login_required
def mapa(request):
    qs, desde, hasta = _filtrar_checadas(request)
    puntos = [{"lat": c.lat, "lng": c.lng, "e": c.empleado.nombre_completo, "id": c.empleado.numero,
               "t": c.get_tipo_display(), "h": timezone.localtime(c.ocurrida_en).strftime("%d/%m %H:%M"),
               "s": c.estatus, "d": c.distancia_m, "lugar": str(c.sitio or c.sucursal or "")}
              for c in qs.filter(lat__isnull=False)[:1000]]
    cercas = [{"n": s.nombre, "lat": s.lat, "lng": s.lng, "r": s.radio_m, "k": "sitio"} for s in SitioCampo.objects.filter(activo=True)]
    cercas += [{"n": s.nombre, "lat": s.lat, "lng": s.lng, "r": s.radio_m, "k": "sucursal"} for s in Sucursal.objects.all()]
    return render(request, "personal/mapa.html", {
        "titulo": "Mapa de ubicaciones", "puntos": puntos, "cercas": cercas, "desde": desde, "hasta": hasta, "f": request.GET,
        "empleados": empleados_visibles(request.user).filter(estatus="ACTIVO"), "estatuses": Checada.ESTATUS,
    })


# --------------------------------------------------------------- Autorizaciones
@login_required
def autorizaciones(request):
    visibles = empleados_visibles(request.user)
    pendientes = (Checada.objects.filter(empleado__in=visibles, estatus="PENDIENTE")
                  .select_related("empleado", "sitio", "sucursal").order_by("ocurrida_en"))
    tarjetas = []
    for c in pendientes:
        destino = c.sitio or c.sucursal
        tarjetas.append({
            "c": c, "destino": destino, "motivos": [MOTIVOS.get(m, m) for m in c.motivos_revision],
            "previas": Checada.objects.filter(empleado=c.empleado, ocurrida_en__lt=c.ocurrida_en).order_by("-ocurrida_en")[:5],
            "antiguedad_h": int((timezone.now() - c.hora_servidor).total_seconds() // 3600),
        })
    extras = SolicitudHorasExtra.objects.filter(empleado__in=visibles, estatus="PENDIENTE").select_related("empleado")
    ausencias = Ausencia.objects.filter(empleado__in=visibles, estatus="PENDIENTE").select_related("empleado")
    return render(request, "personal/autorizaciones.html", {
        "titulo": "Por autorizar", "tarjetas": tarjetas, "extras": extras, "ausencias": ausencias,
        "decididas": Revision.objects.filter(checada__empleado__in=visibles).select_related("checada__empleado", "revisado_por").order_by("-decidido_en")[:10],
    })


@login_required
@require_POST
def decidir_checada(request, pk):
    c = get_object_or_404(Checada, pk=pk, empleado__in=empleados_visibles(request.user), estatus="PENDIENTE")
    decision = request.POST.get("decision")
    comentario = request.POST.get("comentario", "").strip()
    if decision not in ("APROBADA", "RECHAZADA"):
        return HttpResponseBadRequest("Decisión inválida")
    if decision == "RECHAZADA" and not comentario:
        messages.error(request, "Para rechazar escribe el motivo.")
        return redirect("autorizaciones")
    Revision.objects.create(checada=c, decision=decision, comentario=comentario, revisado_por=request.user)
    c.estatus = "VALIDA" if decision == "APROBADA" else "RECHAZADA"
    c.save(update_fields=["estatus"])
    messages.success(request, f"Checada de {c.empleado.nombre_completo} {decision.lower()}")
    return redirect("autorizaciones")


@login_required
@require_POST
def decidir_horas_extra(request, pk):
    s = get_object_or_404(SolicitudHorasExtra, pk=pk, empleado__in=empleados_visibles(request.user), estatus="PENDIENTE")
    decision = request.POST.get("decision")
    if decision not in ("APROBADA", "RECHAZADA"):
        return HttpResponseBadRequest("Decisión inválida")
    s.comentario = request.POST.get("comentario", "").strip()
    if decision == "RECHAZADA" and not s.comentario:
        messages.error(request, "Para rechazar escribe el motivo.")
        return redirect("autorizaciones")
    try:
        horas = Decimal(request.POST.get("horas") or s.horas_solicitadas)
    except InvalidOperation:
        horas = s.horas_solicitadas
    if decision == "APROBADA" and horas > 4:
        messages.warning(request, "Máximo 4 horas extra por día (reforma 2026). Se aprobaron 4.")
        horas = Decimal(4)
    s.estatus = decision
    s.horas_aprobadas = horas if decision == "APROBADA" else 0
    s.decidido_por, s.decidido_en = request.user, timezone.now()
    s.save()
    messages.success(request, f"Horas extra de {s.empleado.nombre_completo}: {decision.lower()}")
    return redirect("autorizaciones")


@login_required
@require_POST
def decidir_ausencia(request, pk):
    a = get_object_or_404(Ausencia, pk=pk, empleado__in=empleados_visibles(request.user), estatus="PENDIENTE")
    decision = request.POST.get("decision")
    if decision not in ("APROBADA", "RECHAZADA"):
        return HttpResponseBadRequest("Decisión inválida")
    if decision == "APROBADA" and a.tipo == "VAC":
        s = vacaciones.saldo(a.empleado)
        if a.dias_laborales() > s.saldo:
            messages.error(request, f"{a.empleado.nombre_completo} solo tiene {s.saldo} días disponibles.")
            return redirect("autorizaciones")
    a.estatus, a.decidido_por = decision, request.user
    a.save()
    messages.success(request, f"{a.get_tipo_display()} de {a.empleado.nombre_completo}: {decision.lower()}")
    volver = request.POST.get("volver", "")
    if not url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        volver = ""
    return redirect(volver or "autorizaciones")


# ------------------------------------------------------------------ Vacaciones
@login_required
def vacaciones_view(request):
    visibles = empleados_visibles(request.user).filter(estatus="ACTIVO")
    form = AusenciaForm(request.POST or None)
    form.fields["empleado"].queryset = visibles
    if request.method == "POST" and form.is_valid():
        a = form.save()
        messages.success(request, f"Solicitud registrada ({a.dias_laborales()} días laborales). Queda por autorizar.")
        return redirect("vacaciones")
    form_he = HorasExtraForm()
    form_he.fields["empleado"].queryset = visibles
    saldos = [(e, vacaciones.saldo(e)) for e in visibles.select_related("puesto")]
    return render(request, "personal/vacaciones.html", {
        "titulo": "Vacaciones y permisos", "form": form, "form_he": form_he, "saldos": saldos,
        "solicitudes": Ausencia.objects.filter(empleado__in=visibles).select_related("empleado")[:30],
    })


@login_required
@require_POST
def horas_extra_nueva(request):
    form = HorasExtraForm(request.POST)
    form.fields["empleado"].queryset = empleados_visibles(request.user)
    if form.is_valid():
        s = form.save(commit=False)
        s.origen = "SUPERVISOR"
        s.save()
        messages.success(request, "Solicitud de horas extra registrada; queda por autorizar.")
    else:
        messages.error(request, "Revisa los datos de horas extra.")
    return redirect("vacaciones")


# --------------------------------------------------------------------- Relojes
@login_required
@solo_rh
def relojes(request):
    form = RelojArchivoForm()
    resumen = None
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "usb":
            form = RelojArchivoForm(request.POST, request.FILES)
            reloj = get_object_or_404(RelojZK, pk=_entero_post(request, "reloj"))
            if form.is_valid():
                texto = form.cleaned_data["archivo"].read().decode("utf-8", "ignore")
                resumen = checado.procesar_lineas_reloj(reloj, texto)
        elif accion == "simular":
            reloj = get_object_or_404(RelojZK, pk=_entero_post(request, "reloj"))
            emp = Empleado.objects.filter(pk=_entero_post(request, "empleado")).first()
            pin = emp.pin_reloj if emp else request.POST.get("pin", "").strip()
            if not str(pin or "").isdigit():
                messages.error(request, "Ese empleado no tiene PIN de reloj; captura uno o lígalo primero")
                return redirect("relojes")
            hora = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
            resumen = checado.procesar_lineas_reloj(reloj, f"{pin}\t{hora}\t0\t1\t0\t0")
        elif accion == "ligar":
            emp = get_object_or_404(Empleado, pk=_entero_post(request, "empleado"))
            pin = request.POST.get("pin", "").strip()
            if not pin.isdigit() or len(pin) > 9:
                messages.error(request, "El PIN del reloj debe ser numérico (hasta 9 dígitos)")
            elif Empleado.objects.filter(pin_reloj=int(pin)).exclude(pk=emp.pk).exists():
                messages.error(request, f"El PIN {pin} ya pertenece a otro empleado")
            elif emp.pin_reloj and str(emp.pin_reloj) != pin:
                messages.error(request, f"{emp.numero} ya tiene el PIN {emp.pin_reloj}")
            else:
                emp.pin_reloj = int(pin)
                emp.save(update_fields=["pin_reloj"])
                n = checado.reasignar_sin_asignar(pin, emp)
                messages.success(request, f"PIN {pin} ligado a {emp.nombre_completo}: {n} checadas creadas")
            return redirect("relojes")
        if resumen:
            messages.success(request, f"Procesadas {resumen['procesadas']}, duplicadas {resumen['duplicadas']}, "
                                      f"sin asignar {resumen['sin_asignar']}, inválidas {resumen['invalidas']}")
            return redirect("relojes")
    sin_asignar = (RegistroReloj.objects.filter(estatus="SIN_ASIGNAR").values("pin")
                   .annotate(n=Count("id")).order_by("pin"))
    return render(request, "personal/relojes.html", {
        "titulo": "Relojes ZKTeco", "relojes": RelojZK.objects.select_related("sucursal").annotate(n=Count("registros")),
        "sin_asignar": sin_asignar, "registros": RegistroReloj.objects.select_related("reloj")[:25], "form": form,
        "empleados": Empleado.objects.filter(estatus="ACTIVO", modalidad__in=["SUCURSAL", "MIXTO"]),
        "ahora": timezone.now(), "host": request.get_host(),
    })


# Protocolo push ADMS de ZKTeco ("Servidor en la nube"). El reloj inicia la conexión:
# no requiere IP fija en la sucursal. Solo se aceptan números de serie dados de alta.
def _reloj_por_serie(request):
    sn = request.GET.get("SN", "")
    return RelojZK.objects.filter(numero_serie=sn, activo=True).first()


@csrf_exempt
def iclock_cdata(request):
    reloj = _reloj_por_serie(request)
    if reloj is None:
        return HttpResponse("Dispositivo no registrado", status=403, content_type="text/plain")
    if request.method == "GET":  # saludo inicial: el servidor responde la configuración
        reloj.ultima_conexion = timezone.now()
        reloj.save(update_fields=["ultima_conexion"])
        cuerpo = (f"GET OPTION FROM: {reloj.numero_serie}\nATTLOGStamp=None\nOPERLOGStamp=9999\nErrorDelay=30\n"
                  f"Delay=10\nTransTimes=00:00;14:05\nTransInterval=1\nTransFlag=1000000000\nRealtime=1\nEncrypt=0\n"
                  f"TimeZone=-6\n")
        return HttpResponse(cuerpo, content_type="text/plain")
    if request.GET.get("table") != "ATTLOG":  # OPERLOG, fotos, etc.: se acusan sin procesar
        return HttpResponse("OK", content_type="text/plain")
    resumen = checado.procesar_lineas_reloj(reloj, request.body.decode("utf-8", "ignore"))
    return HttpResponse(f"OK: {resumen['procesadas'] + resumen['duplicadas'] + resumen['sin_asignar']}",
                        content_type="text/plain")


@csrf_exempt
def iclock_getrequest(request):
    reloj = _reloj_por_serie(request)
    if reloj is None:
        return HttpResponse("Dispositivo no registrado", status=403, content_type="text/plain")
    reloj.ultima_conexion = timezone.now()
    reloj.save(update_fields=["ultima_conexion"])
    return HttpResponse("OK", content_type="text/plain")


@csrf_exempt
def iclock_devicecmd(request):
    return HttpResponse("OK", content_type="text/plain")


# ------------------------------------------------------------------- WhatsApp
@login_required
def simulador_whatsapp(request):
    campo = empleados_visibles(request.user).filter(estatus="ACTIVO", modalidad__in=["CAMPO", "MIXTO"])
    emp = campo.filter(numero=request.GET.get("e") or request.POST.get("e")).first() or campo.first()
    clave = f"chat_{emp.pk}" if emp else "chat"
    chat = request.session.get(clave, [])
    if request.method == "POST" and emp:
        texto = request.POST.get("texto", "")
        chat.append({"de": "empleado", "texto": texto, "hora": timezone.localtime().strftime("%H:%M")})
        r = checado.respuesta_bot(emp, texto)
        chat.append({"de": "bot", "texto": r["texto"], "hora": timezone.localtime().strftime("%H:%M"),
                     "token": r["enlace"].token if r["enlace"] else ""})
        request.session[clave] = chat[-20:]
        return redirect(f"{request.path}?e={emp.numero}")
    if request.GET.get("limpiar") and emp:
        request.session[clave] = []
        return redirect(f"{request.path}?e={emp.numero}")
    return render(request, "personal/simulador_whatsapp.html", {
        "titulo": "Simulador de WhatsApp", "campo": campo, "emp": emp, "chat": chat,
        "destino": (emp.sitio_campo or emp.sucursal) if emp else None,
    })


def captura(request, token):
    """Página que abre el enlace del bot: lee GPS y cámara en vivo del teléfono."""
    enlace = get_object_or_404(EnlaceChecada.objects.select_related("empleado__sitio_campo", "empleado__sucursal",
                                                                     "empleado__horario"), token=token)
    emp = enlace.empleado
    destino = emp.sitio_campo or emp.sucursal
    if request.method == "POST":
        try:
            datos = json.loads(request.body)
            lat, lng = float(datos["lat"]), float(datos["lng"])
            precision = float(datos["precision"]) if datos.get("precision") is not None else None
            if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (precision is not None and not 0 <= precision < 1e6):
                raise ValueError("fuera de rango")  # también descarta NaN e infinito
        except (ValueError, KeyError, TypeError, AttributeError):
            return JsonResponse({"ok": False, "error": "Ubicación inválida"}, status=400)
        try:
            c = checado.registrar_checada_campo(enlace, lat, lng, precision, datos.get("foto"), datos.get("motivo", ""))
        except ValueError as e:
            return JsonResponse({"ok": False, "error": str(e)}, status=400)
        extra = None
        if c.tipo == "SALIDA" and datos.get("horas_extra"):
            mins = checado.minutos_despues_de_salida(emp, c.ocurrida_en)
            try:
                horas = Decimal(str(datos["horas_extra"]))
            except InvalidOperation:
                horas = Decimal(0)
            if horas > 0:
                extra = SolicitudHorasExtra.objects.create(
                    empleado=emp, fecha=timezone.localdate(c.ocurrida_en), horas_solicitadas=min(horas, Decimal(mins) / 60 if mins > 0 else horas),
                    motivo=datos.get("motivo_extra", "")[:200] or "Sin motivo", origen="WHATSAPP")
        return JsonResponse({"ok": True, "folio": c.folio, "estatus": c.estatus, "tipo": c.get_tipo_display(),
                             "hora": timezone.localtime(c.ocurrida_en).strftime("%H:%M"), "distancia": c.distancia_m,
                             "lugar": str(destino or ""), "horas_extra": str(extra.horas_solicitadas) if extra else None})
    mins = checado.minutos_despues_de_salida(emp, timezone.now()) if enlace.tipo == "SALIDA" else 0
    return render(request, "personal/captura.html", {
        "enlace": enlace, "emp": emp, "destino": destino, "tipo": dict(Checada.TIPOS)[enlace.tipo],
        "segundos": max(int((enlace.expira_en - timezone.now()).total_seconds()), 0),
        "pregunta_extra": enlace.tipo == "SALIDA" and mins >= 30, "minutos_extra": mins,
    })


# --------------------------------------------------------------------- Kiosco
COOKIE_KIOSCO = "kiosco_pc"


def _kiosco_de(request):
    try:
        token = request.get_signed_cookie(COOKIE_KIOSCO, salt="kiosco")
    except (KeyError, BadSignature):
        return None
    return KioscoRegistrado.objects.filter(token=token, activo=True).select_related("sucursal").first()


def kiosco(request):
    k = _kiosco_de(request)
    if k is None:
        return render(request, "personal/kiosco_no_registrado.html",
                      {"sucursales": Sucursal.objects.all(), "es_rh": request.user.is_authenticated and es_rh(request.user)})
    resultado = error = None
    if request.method == "POST":
        emp = Empleado.objects.filter(numero=request.POST.get("numero", "").strip().upper(), estatus="ACTIVO").first()
        clave_int = f"kiosco_intentos_{request.POST.get('numero', '')}"
        intentos = request.session.get(clave_int, 0)
        if intentos >= 5:
            error = "PIN bloqueado por 5 intentos fallidos. Avisa a RH."
        elif not emp or not emp.pin_kiosco or not check_password(request.POST.get("pin", ""), emp.pin_kiosco):
            request.session[clave_int] = intentos + 1
            error = "ID o PIN incorrecto"
        else:
            request.session[clave_int] = 0
            tipo = request.POST.get("tipo")
            if tipo not in dict(Checada.TIPOS):
                tipo = checado.siguiente_tipo(emp, timezone.now())[0]
            try:
                resultado = checado.registrar_checada_kiosco(k, emp, tipo, request.POST.get("foto"))
            except ValueError as e:
                error = str(e)
    return render(request, "personal/kiosco.html", {"k": k, "resultado": resultado, "error": error,
                                                    "tipos": Checada.TIPOS})


@login_required
@solo_rh
@require_POST
def kiosco_registrar(request):
    suc = get_object_or_404(Sucursal, pk=request.POST.get("sucursal"))
    k = KioscoRegistrado.objects.create(sucursal=suc, nombre=request.POST.get("nombre") or f"PC {suc.nombre}",
                                        token=secrets.token_urlsafe(32))
    resp = redirect("kiosco")
    resp.set_signed_cookie(COOKIE_KIOSCO, k.token, salt="kiosco", max_age=3600 * 24 * 365, httponly=True, samesite="Lax")
    messages.success(request, f"Esta PC quedó registrada como kiosco de {suc.nombre}")
    return resp


# -------------------------------------------------------------------- Reportes
@login_required
def reporte_asistencia(request):
    periodo = None
    if _entero_param(request, "periodo"):
        periodo = PeriodoNomina.objects.filter(pk=_entero_param(request, "periodo")).first()
    periodo = periodo or _periodo_actual()
    desde = _fecha_param(request, "desde", periodo.fecha_inicio if periodo else _hoy() - timedelta(days=14))
    hasta = _fecha_param(request, "hasta", periodo.fecha_fin if periodo else _hoy())
    if (hasta - desde).days > 31:
        hasta = desde + timedelta(days=31)
    emps = empleados_visibles(request.user).filter(estatus="ACTIVO").select_related("horario", "sucursal", "sitio_campo")
    if _entero_param(request, "sucursal"):
        emps = emps.filter(sucursal_id=_entero_param(request, "sucursal"))
    if request.GET.get("modalidad"):
        emps = emps.filter(modalidad=request.GET["modalidad"])
    filas = []
    for e in emps:
        dias = jornadas(e, desde, hasta)
        tot = Counter(d.codigo for d in dias)
        filas.append({"e": e, "dias": dias, "tot": tot, "horas": round(sum(d.minutos_trabajados for d in dias) / 60, 1),
                      "retardo_min": sum(d.minutos_retardo for d in dias)})
    fechas = [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]
    return render(request, "personal/reporte_asistencia.html", {
        "titulo": "Reporte de asistencia", "filas": filas, "fechas": fechas, "desde": desde, "hasta": hasta,
        "periodos": PeriodoNomina.objects.all(), "periodo": periodo, "sucursales": Sucursal.objects.all(),
        "codigos": [(k, v) for k, v in CODIGOS.items() if k], "f": request.GET, "generado": timezone.now(),
    })


# ------------------------------------------------------------------ Prenómina
@login_required
@solo_rh
def periodos(request):
    form = PeriodoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        p = form.save()
        return redirect("periodo_detalle", pk=p.pk)
    return render(request, "personal/periodos.html", {"titulo": "Prenómina", "periodos": PeriodoNomina.objects.annotate(n=Count("prenominas")),
                                                      "form": form})


@login_required
@solo_rh
def periodo_detalle(request, pk):
    periodo = get_object_or_404(PeriodoNomina, pk=pk)
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "calcular" and periodo.editable:
            prenomina.calcular_periodo(periodo)
            messages.success(request, "Prenómina recalculada con las checadas, ausencias y horas extra autorizadas.")
        elif apps.is_installed("nomina_fiscal") and accion in ("autorizar", "reabrir"):
            # Con la nómina fiscal, autorizar y reabrir pasan por el cierre (pólizas, tesorería, timbrado)
            if accion == "reabrir":
                from nomina_fiscal.servicios import cierre
                try:
                    cierre.reabrir(periodo, request.user)
                    messages.success(request, "Periodo reabierto; pólizas y movimientos reversados.")
                except ValidationError as e:
                    for m in e.messages:
                        messages.error(request, m)
                return redirect("periodo_detalle", pk=pk)
            return redirect("nomina_cierre", pk=pk)
        elif accion == "autorizar" and periodo.editable:
            prenomina.calcular_periodo(periodo)
            periodo.estatus = "AUTORIZADO"
            periodo.save()
            messages.success(request, "Prenómina autorizada. Ya puedes descargar el archivo para CONTPAQi.")
        elif accion == "reabrir":
            periodo.estatus = "ABIERTO"
            periodo.save()
        return redirect("periodo_detalle", pk=pk)
    pres = list(periodo.prenominas.select_related("empleado__puesto").prefetch_related("lineas"))
    pendientes = Checada.objects.filter(estatus="PENDIENTE", ocurrida_en__gte=_rango_dia(periodo.fecha_inicio)[0],
                                        ocurrida_en__lt=_rango_dia(periodo.fecha_fin)[1]).count()
    pendientes += SolicitudHorasExtra.objects.filter(estatus="PENDIENTE", fecha__range=(periodo.fecha_inicio, periodo.fecha_fin)).count()
    totales = {k: sum(getattr(p, k) for p in pres) for k in
               ("faltas", "retardos", "horas_extra_dobles", "horas_extra_triples", "domingos", "dias_vacaciones", "total_percepciones", "neto")}
    return render(request, "personal/periodo_detalle.html", {
        "titulo": f"Prenómina · {periodo}", "periodo": periodo, "pres": pres, "totales": totales,
        "pendientes": pendientes, "conceptos": ConceptoCONTPAQi.objects.all(), "generado": timezone.now(),
        "fiscal": apps.is_installed("nomina_fiscal"),
    })


@login_required
@solo_rh
def periodo_contpaqi(request, pk):
    periodo = get_object_or_404(PeriodoNomina, pk=pk)
    if not periodo.prenominas.exists():
        prenomina.calcular_periodo(periodo)
    resp = HttpResponse(prenomina.exportar_contpaqi(periodo),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="contpaqi_{periodo.ejercicio}_N{periodo.numero:02d}.xlsx"'
    return resp


@login_required
@solo_rh
def prenomina_empleado(request, pk):
    pre = get_object_or_404(Prenomina.objects.select_related("empleado", "periodo"), pk=pk)
    dias = jornadas(pre.empleado, pre.periodo.fecha_inicio, pre.periodo.fecha_fin)
    return render(request, "personal/prenomina_empleado.html", {"titulo": f"Prenómina de {pre.empleado.nombre_completo}",
                                                                 "pre": pre, "dias": dias, "generado": timezone.now(),
                                                                 "neto": pre.total_percepciones - pre.total_deducciones})
