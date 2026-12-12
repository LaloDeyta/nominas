from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db.models import Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from empresas.models import Empresa
from personal.models import PeriodoNomina
from personal.permisos import solo_rh

from .models import AbonoPrestamo, ConfiguracionTimbrado, ReciboNomina
from .servicios import cierre, contpaqi
from .timbrado import servicio


def _errores(e):
    return e.messages if hasattr(e, "messages") else [str(e)]


@login_required
@solo_rh
def cierre_periodo(request, pk):
    periodo = get_object_or_404(PeriodoNomina.objects.select_related("empresa"), pk=pk)
    resultado_importacion = None
    if request.method == "POST":
        accion = request.POST.get("accion")
        try:
            if accion == "autorizar":
                if request.POST.get("empresa") and periodo.editable:
                    periodo.empresa = get_object_or_404(Empresa, pk=request.POST["empresa"])
                if request.POST.get("fecha_pago") and periodo.editable:
                    periodo.fecha_pago = date.fromisoformat(request.POST["fecha_pago"])
                periodo.save()
                cierre.autorizar(periodo, request.POST.get("modalidad", ""), request.user)
                messages.success(request, "Nómina autorizada: póliza de provisión, dispersión, impuestos por enterar "
                                          "y abonos a préstamos registrados.")
            elif accion == "timbrar":
                r = servicio.timbrar_periodo(periodo, request.user)
                if r["errores"]:
                    messages.warning(request, f"Timbrados {r['timbrados']}; {len(r['errores'])} con error (ver tabla).")
                else:
                    messages.success(request, f"{r['timbrados']} recibos timbrados.")
            elif accion == "cerrar_externo":
                cierre.cerrar_externo(periodo, request.user)
                messages.success(request, "Periodo cerrado: enviado a timbrado externo (CONTPAQi). Ya no se puede editar.")
            elif accion == "importar" and request.FILES.get("archivo"):
                f = request.FILES["archivo"]
                resultado_importacion = contpaqi.importar_cfdi(periodo, f.name, f.read(), request.user)
                ok = sum(1 for r in resultado_importacion if r[1])
                messages.success(request, f"{ok} CFDI de CONTPAQi ligados a su recibo.")
            elif accion == "pagar":
                fecha = date.fromisoformat(request.POST["fecha"]) if request.POST.get("fecha") else None
                cierre.registrar_pago(periodo, fecha, request.user)
                messages.success(request, "Pago registrado: póliza de egreso generada y lote de dispersión pagado.")
            elif accion == "reabrir":
                cierre.reabrir(periodo, request.user)
                messages.success(request, "Periodo reabierto: pólizas reversadas, movimientos cancelados y saldos de préstamos restituidos.")
        except (ValidationError, ImproperlyConfigured) as e:
            for m in _errores(e):
                messages.error(request, m)
        if resultado_importacion is None:
            return redirect("nomina_cierre", pk=pk)
        periodo.refresh_from_db()

    pres = list(periodo.prenominas.select_related("empleado", "recibo").prefetch_related("lineas"))
    for p in pres:
        imp = {}
        for l in p.lineas.all():
            if l.tipo == "D":
                imp[l.clave_concepto] = imp.get(l.clave_concepto, 0) + l.importe
        p.prestamo, p.caja = imp.get("PRESTAMO", 0), imp.get("CAJA_AHORRO", 0)
        p.recibo_ = getattr(p, "recibo", None)
    campos = ("total_percepciones", "total_gravado", "isr_retenido", "subsidio_causado", "imss_obrero", "imss_patronal",
              "infonavit_patronal", "neto", "ajuste_neto")
    totales = {c: sum((getattr(p, c) for p in pres), 0) for c in campos}
    totales["prestamo"] = sum((p.prestamo for p in pres), 0)
    totales["caja"] = sum((p.caja for p in pres), 0)
    cfg_t = ConfiguracionTimbrado.objects.filter(empresa=periodo.empresa).first() if periodo.empresa else None
    return render(request, "nomina_fiscal/cierre.html", {
        "titulo": f"Cierre de nómina · {periodo}", "periodo": periodo, "pres": pres, "totales": totales,
        "empresas": Empresa.objects.filter(activa=True), "cfg_timbrado": cfg_t,
        "polizas": cierre.polizas(periodo).order_by("id"), "movimientos": cierre.movimientos(periodo).order_by("id"),
        "abonos": AbonoPrestamo.objects.filter(prenomina__periodo=periodo, reversado=False).aggregate(t=Sum("importe"))["t"],
        "faltantes": cierre.faltantes_para_timbrar(periodo) if periodo.editable else [],
        "recibos_timbrados": ReciboNomina.objects.filter(prenomina__periodo=periodo, estatus="TIMBRADO").count(),
        "resultado_importacion": resultado_importacion, "hoy": timezone.localdate(),
    })


@login_required
@solo_rh
def exportar_txt(request, pk):
    periodo = get_object_or_404(PeriodoNomina, pk=pk)
    resp = HttpResponse(contpaqi.exportar_txt(periodo), content_type="text/plain; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="contpaqi_{periodo.ejercicio}_N{periodo.numero:02d}.txt"'
    return resp


@login_required
@solo_rh
def recibo_archivo(request, pk, tipo):
    recibo = get_object_or_404(ReciboNomina, pk=pk)
    if tipo == "pdf" and recibo.origen == "ZADA" and recibo.xml_ruta:
        ruta = servicio.generar_pdf(recibo, request.user)
    elif tipo == "xml":
        ruta = recibo.xml_ruta
    else:
        ruta = ""
    if not ruta:
        raise Http404("Sin archivo")
    nombre = f"{recibo.prenomina.empleado.numero}_{recibo.uuid}.{tipo}"
    return FileResponse(open(servicio.absoluta(ruta), "rb"), as_attachment=tipo == "xml", filename=nombre)
