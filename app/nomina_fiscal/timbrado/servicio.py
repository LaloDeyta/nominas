"""Orquesta el timbrado del periodo en Zada (modalidad nativa)."""
import hashlib
import os
import uuid as uuidlib
from datetime import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from contabilidad.models import ComprobanteFiscal, PolizaComprobante
from empresas.models import DocumentoGenerado, PlantillaDocumento, nuevo_codigo_verificacion

from ..models import ConfiguracionTimbrado, ReciboNomina
from ..servicios import cierre
from . import cfdi, pdf
from .pac import base as pac_base
from .sello import Sellador


def carpeta(empresa, ejercicio):
    """Ruta relativa a MEDIA_ROOT (las rutas guardadas en la BD son relativas)."""
    relativa = os.path.join("cfdi_nomina", empresa.rfc, str(ejercicio))
    os.makedirs(os.path.join(settings.MEDIA_ROOT, relativa), exist_ok=True)
    return relativa


def absoluta(relativa):
    return os.path.join(settings.MEDIA_ROOT, relativa)


def _siguiente_folio(cfg):
    cfg = ConfiguracionTimbrado.objects.select_for_update().get(pk=cfg.pk)
    folio = cfg.folio_siguiente
    cfg.folio_siguiente += 1
    cfg.save(update_fields=["folio_siguiente"])
    return cfg.serie, str(folio)


def guardar_archivos(recibo, xml, usuario=None, con_pdf=False):
    """Guarda el XML. El PDF se genera al pedirlo por primera vez (generar_pdf), así timbrar 50 recibos no
    espera 50 PDF; con_pdf=True lo genera de inmediato."""
    empresa, periodo = recibo.empresa, recibo.prenomina.periodo
    base = os.path.join(carpeta(empresa, periodo.ejercicio), str(recibo.uuid).upper())
    with open(absoluta(base + ".xml"), "wb") as f:
        f.write(xml)
    recibo.xml_ruta = base + ".xml"
    if con_pdf:
        generar_pdf(recibo, usuario)


def generar_pdf(recibo, usuario=None):
    """PDF ZD-NOM-03 del recibo (solo para CFDI timbrados en Zada); se registra como documento generado."""
    if recibo.pdf_ruta and os.path.exists(absoluta(recibo.pdf_ruta)):
        return recibo.pdf_ruta
    with open(absoluta(recibo.xml_ruta), "rb") as f:
        xml = f.read()
    empresa = recibo.empresa
    plantilla = PlantillaDocumento.para(empresa, "RECIBO_NOMINA")
    codigo = nuevo_codigo_verificacion()
    contenido = pdf.generar(recibo, xml, codigo)
    recibo.pdf_ruta = recibo.xml_ruta[:-4] + ".pdf"
    with open(absoluta(recibo.pdf_ruta), "wb") as f:
        f.write(contenido)
    DocumentoGenerado.objects.create(
        empresa=empresa, plantilla=plantilla, folio=f"{recibo.serie}-{recibo.folio}", origen_sistema="PERSONAL",
        origen_tipo="recibo_nomina", origen_id=str(recibo.pk), archivo_ruta=recibo.pdf_ruta,
        archivo_sha256=hashlib.sha256(contenido).hexdigest(), codigo_verificacion=codigo, generado_por=usuario)
    recibo.save(update_fields=["pdf_ruta"])
    return recibo.pdf_ruta


def registrar_cfdi(recibo, xml_total, usuario=None):
    """CFDI real (no simulado): alta en comprobantes_fiscales y liga al renglón de sueldos de la póliza."""
    if recibo.simulado:
        return
    emp = recibo.prenomina.empleado
    comp, _ = ComprobanteFiscal.objects.get_or_create(empresa=recibo.empresa, uuid=recibo.uuid, defaults=dict(
        tipo="N", rfc_emisor=recibo.empresa.rfc, rfc_receptor=emp.rfc, nombre_emisor=recibo.empresa.razon_social,
        fecha=recibo.fecha_timbrado or timezone.now(), subtotal=recibo.prenomina.total_percepciones,
        total=xml_total, xml_ruta=recibo.xml_ruta, origen_sistema="PERSONAL", origen_tipo="recibo_nomina",
        origen_id=str(recibo.pk)))
    recibo.comprobante = comp
    poliza = cierre.polizas(recibo.prenomina.periodo).filter(regla__evento="NOMINA_PROVISION", reversa_de__isnull=True,
                                                             reversa__isnull=True).first()
    if poliza:
        renglon = poliza.detalles.filter(debe__gt=0).order_by("renglon").first()
        if renglon:
            PolizaComprobante.objects.get_or_create(poliza_detalle=renglon, comprobante=comp,
                                                    defaults={"monto": xml_total})


def timbrar_periodo(periodo, usuario=None):
    """Timbra cada recibo pendiente. Los errores quedan por recibo; el periodo pasa a TIMBRADO al completar."""
    periodo.refresh_from_db()
    if periodo.estatus != "AUTORIZADO" or periodo.modalidad_cierre != "NATIVA":
        raise ValidationError("Solo se timbra un periodo autorizado en modalidad Zada.")
    empresa = periodo.empresa
    cfg = ConfiguracionTimbrado.objects.filter(empresa=empresa).first()
    if not cfg:
        raise ValidationError("La empresa no tiene configuración de timbrado (PAC y CSD).")
    proveedor = pac_base.obtener(cfg)
    sellador = Sellador.desde_config(cfg)
    resultado = {"timbrados": 0, "errores": []}
    for pre in periodo.prenominas.select_related("empleado__puesto", "empleado__departamento").prefetch_related("lineas"):
        recibo, _ = ReciboNomina.objects.get_or_create(prenomina=pre, defaults={"empresa": empresa, "pac": cfg.pac})
        if recibo.estatus == "TIMBRADO":
            continue
        with transaction.atomic():
            if not recibo.folio:
                recibo.serie, recibo.folio = _siguiente_folio(cfg)
            raiz, total = cfdi.construir(recibo, timezone.localtime())
            sellador.sellar(raiz)
            try:
                res = proveedor.timbrar(cfdi.a_bytes(raiz))
            except (pac_base.ErrorTimbrado, NotImplementedError, OSError) as e:
                recibo.estatus, recibo.error = "ERROR", str(e)
                recibo.save()
                resultado["errores"].append((pre.empleado, str(e)))
                continue
            recibo.uuid = uuidlib.UUID(res.uuid)
            recibo.fecha_timbrado = timezone.make_aware(datetime.fromisoformat(res.fecha_timbrado[:19]))
            recibo.no_certificado_sat, recibo.total = res.no_certificado_sat, total
            recibo.simulado = res.simulado or sellador.simulado
            recibo.pac, recibo.estatus, recibo.error = cfg.pac, "TIMBRADO", ""
            recibo.diferencia_neto = total - pre.neto
            recibo.save()
            guardar_archivos(recibo, res.xml, usuario)
            registrar_cfdi(recibo, total, usuario)
            recibo.save()
            resultado["timbrados"] += 1
    if not ReciboNomina.objects.filter(prenomina__periodo=periodo).exclude(estatus="TIMBRADO").exists():
        periodo.estatus = "TIMBRADO"
        periodo.save(update_fields=["estatus"])
    return resultado
