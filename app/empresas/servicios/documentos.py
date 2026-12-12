"""Genera los formatos ZD en PDF con el diseño base y el logo de la empresa emisora.

El logo de Zada ERP solo aparece en la interfaz del sistema. En los formatos va
el logo de la empresa que usa el sistema (`Empresa.logo_ruta`); si no tiene,
se muestran sus iniciales.

    doc = generar_documento(empresa, "POLIZA", folio="E-15", contexto={...}, origen=("CONTABILIDAD", "poliza", 15))
"""
import hashlib
from decimal import Decimal
from pathlib import Path

import segno
from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from num2words import num2words

from empresas import marca
from empresas.models import DocumentoGenerado, PlantillaDocumento, nuevo_codigo_verificacion

FORMAS_PAGO = {"01": "Efectivo", "02": "Cheque nominativo", "03": "Transferencia", "04": "Tarjeta de crédito",
               "28": "Tarjeta de débito"}


class FormatoNoDisponible(Exception):
    pass


def importe_con_letra(monto):
    """1234.50 → 'MIL DOSCIENTOS TREINTA Y CUATRO PESOS 50/100 M.N.'"""
    monto = Decimal(monto).quantize(Decimal("0.01"))
    pesos, centavos = int(monto), int((monto - int(monto)) * 100)
    letras = num2words(pesos, lang="es").upper()
    if letras.endswith("UNO"):
        letras = letras[:-1]  # "VEINTIUNO PESOS" → "VEINTIUN PESOS"
    return f"{letras} {'PESO' if pesos == 1 else 'PESOS'} {centavos:02d}/100 M.N."


def enmascarar_cuenta(numero):
    numero = (numero or "").strip()
    return f"•••• {numero[-4:]}" if len(numero) > 4 else numero


def _logo_uri(empresa):
    if not empresa.logo_ruta:
        return ""
    ruta = Path(empresa.logo_ruta)
    if not ruta.is_absolute():
        ruta = Path(settings.MEDIA_ROOT) / ruta
    return ruta.resolve().as_uri() if ruta.exists() else ""


def _iniciales(empresa):
    nombre = empresa.nombre_comercial or empresa.razon_social
    palabras = [p for p in nombre.split() if p[:1].isalpha() and p.upper() not in {"DE", "SA", "CV", "S.A.", "C.V."}]
    return "".join(p[0] for p in palabras[:3]).upper() or empresa.prefijo


def contexto_base(empresa, plantilla, folio, codigo_verificacion, usuario=None):
    fam = marca.familia(plantilla.codigo_formato)
    qr = segno.make(f"ZADA|{empresa.rfc}|{plantilla.codigo_formato}|{folio}|{codigo_verificacion}", error="m")
    return {
        "empresa": empresa, "plantilla": plantilla, "folio": folio, "titulo": plantilla.nombre,
        "codigo_verificacion": codigo_verificacion, "generado_en": timezone.localtime(),
        "generado_por": (usuario.get_full_name() or usuario.username) if usuario else "",
        "paleta": marca.PALETA, "familia": fam, "fuente": marca.TIPOGRAFIA,
        # La empresa puede imponer su color en el nombre; la franja conserva el color de la familia.
        "color_empresa": empresa.color_primario or marca.PALETA["tinta"],
        "logo_uri": _logo_uri(empresa), "iniciales": _iniciales(empresa),
        "qr_svg": qr.svg_inline(scale=2, dark=marca.PALETA["tinta"], border=0),
        "tamano": plantilla.estilos.get("tamano", "letter"),
    }


def renderizar_pdf(empresa, tipo_documento, folio, contexto, codigo_verificacion=None, usuario=None):
    """Devuelve (plantilla, código de verificación, bytes del PDF) sin guardar nada."""
    from weasyprint import HTML  # importación tardía: solo la necesita quien genera PDF

    plantilla = PlantillaDocumento.para(empresa, tipo_documento, "PDF")
    if plantilla is None:
        raise FormatoNoDisponible(f"No hay plantilla vigente para {tipo_documento}")
    codigo = codigo_verificacion or nuevo_codigo_verificacion()
    ctx = contexto_base(empresa, plantilla, folio, codigo, usuario) | contexto
    html = render_to_string(plantilla.plantilla_ruta, ctx)
    return plantilla, codigo, HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()


@transaction.atomic
def generar_documento(empresa, tipo_documento, folio, contexto, origen=("", "", ""), usuario=None):
    """Genera el PDF, lo guarda en MEDIA_ROOT/documentos/<prefijo>/<año>/ y lo registra."""
    plantilla, codigo, pdf = renderizar_pdf(empresa, tipo_documento, folio, contexto, usuario=usuario)
    hoy = timezone.localdate()
    nombre = DocumentoGenerado.nombre_archivo(plantilla, empresa, folio, hoy)
    relativa = Path("documentos") / empresa.prefijo / str(hoy.year) / nombre
    destino = Path(settings.MEDIA_ROOT) / relativa
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(pdf)
    return DocumentoGenerado.objects.create(
        empresa=empresa, plantilla=plantilla, folio=folio, origen_sistema=origen[0], origen_tipo=origen[1],
        origen_id=str(origen[2]), archivo_ruta=str(relativa), archivo_sha256=hashlib.sha256(pdf).hexdigest(),
        codigo_verificacion=codigo, generado_por=usuario)


# ------------------------------------------------------- contextos por formato

def contexto_poliza(poliza):
    detalles = list(poliza.detalles.select_related("cuenta").prefetch_related("comprobantes"))
    for d in detalles:
        d.cfdis = list(d.comprobantes.all())
    return {"poliza": poliza, "detalles": detalles}


def contexto_orden_pago(mov):
    return {"mov": mov, "forma_pago": FORMAS_PAGO.get(mov.forma_pago, mov.forma_pago),
            "clabe_enmascarada": enmascarar_cuenta(mov.contraparte_clabe), "importe_letra": importe_con_letra(mov.monto)}


def contexto_dispersion(lote):
    detalles = list(lote.detalles.select_related("empleado").order_by("empleado__numero"))
    total = sum((d.neto for d in detalles), Decimal("0"))
    return {"lote": lote, "detalles": detalles, "total": total,
            "total_prestamos": sum((d.descuento_prestamos for d in detalles), Decimal("0")),
            "importe_letra": importe_con_letra(total)}
