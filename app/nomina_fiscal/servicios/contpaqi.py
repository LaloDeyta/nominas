"""Modalidad híbrida: Zada calcula y contabiliza; CONTPAQi Nóminas timbra.

1. exportar_txt(): movimientos del periodo, uno por renglón (código de empleado, número de
   concepto CONTPAQi, valor o importe). El Excel de personal/servicios/prenomina.py sigue igual.
   El layout exacto depende de la versión de CONTPAQi: se ajusta con un archivo de ejemplo suyo.
2. cierre.cerrar_externo(): "Cerrado - Enviado a Timbrado Externo"; ya no se edita.
3. importar_cfdi(): lee los XML timbrados por CONTPAQi (uno o un .zip), guarda los UUID y
   compara el total de cada CFDI contra el neto de Zada.
"""
import io
import uuid as uuidlib
import zipfile
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from lxml import etree

from personal.models import ConceptoCONTPAQi
from personal.servicios.prenomina import CAMPOS_DYH

from ..models import ConceptoNomina, ReciboNomina

NS = {"cfdi": "http://www.sat.gob.mx/cfd/4", "nomina12": "http://www.sat.gob.mx/nomina12",
      "tfd": "http://www.sat.gob.mx/TimbreFiscalDigital"}


def exportar_txt(periodo):
    """Texto separado por tabuladores: Código, Número de concepto, Nombre, Tipo (V=valor, I=importe), Cantidad."""
    dyh = {c.clave_interna: c for c in ConceptoCONTPAQi.objects.all()}
    pdo = {c.clave_interna: c for c in ConceptoNomina.objects.all()}
    filas = ["Codigo\tConcepto\tNombre\tTipo\tCantidad"]
    for pre in periodo.prenominas.select_related("empleado").prefetch_related("lineas"):
        codigo = pre.empleado.contpaqi_codigo or pre.empleado.numero
        for clave, atributo, nombre in CAMPOS_DYH:
            valor = getattr(pre, atributo)
            if valor:
                c = dyh.get(clave)
                filas.append(f"{codigo}\t{c.numero if c else '?'}\t{c.nombre if c else nombre}\tV\t{Decimal(valor):.2f}")
        importes = {}
        for l in pre.lineas.all():
            if l.clave_concepto and l.clave_concepto not in ("SUELDO", "ISR", "IMSS", "SUBSIDIO", "AJUSTE_NETO") \
                    and l.clave_concepto not in ("HE_DOBLES", "HE_TRIPLES"):
                importes[l.clave_concepto] = importes.get(l.clave_concepto, Decimal(0)) + l.importe
        for clave, imp in importes.items():
            c = pdo.get(clave)
            if imp:
                filas.append(f"{codigo}\t{(c.contpaqi_numero if c else '') or '?'}\t{c.nombre if c else clave}\tI\t{imp:.2f}")
    return ("\r\n".join(filas) + "\r\n").encode("utf-8")


def _xmls(nombre, contenido):
    if nombre.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            for n in z.namelist():
                if n.lower().endswith(".xml"):
                    yield n, z.read(n)
    else:
        yield nombre, contenido


@transaction.atomic
def importar_cfdi(periodo, nombre, contenido, usuario=None):
    """Devuelve [(archivo, empleado o None, uuid, total CFDI, neto Zada, diferencia, mensaje)]."""
    periodo.refresh_from_db()
    from ..timbrado.servicio import guardar_archivos, registrar_cfdi
    if periodo.estatus not in ("AUTORIZADO", "CERRADO_EXTERNO", "PAGADO") or periodo.modalidad_cierre != "HIBRIDA":
        raise ValidationError("Solo se importan UUID de un periodo cerrado en modalidad híbrida.")
    pres = {}
    for p in periodo.prenominas.select_related("empleado"):
        pres[str(p.empleado.contpaqi_codigo or "")] = p
        pres[p.empleado.rfc.upper()] = p
    resultado = []
    for archivo, xml in _xmls(nombre, contenido):
        try:
            raiz = etree.fromstring(xml)
        except etree.XMLSyntaxError:
            resultado.append((archivo, None, "", None, None, None, "No es un XML válido"))
            continue
        tfd = raiz.find(".//tfd:TimbreFiscalDigital", NS)
        nrec = raiz.find(".//nomina12:Receptor", NS)
        rec = raiz.find("cfdi:Receptor", NS)
        if tfd is None or nrec is None:
            resultado.append((archivo, None, "", None, None, None, "No es un CFDI de nómina timbrado"))
            continue
        emisor = raiz.find("cfdi:Emisor", NS)
        if emisor is not None and emisor.get("Rfc") != periodo.empresa.rfc:
            resultado.append((archivo, None, tfd.get("UUID"), None, None, None, f"Emisor {emisor.get('Rfc')} no es la empresa del periodo"))
            continue
        pre = pres.get(nrec.get("NumEmpleado", "")) or pres.get((rec.get("Rfc") or "").upper())
        if not pre:
            resultado.append((archivo, None, tfd.get("UUID"), None, None, None, "Empleado no encontrado en el periodo"))
            continue
        total = Decimal(raiz.get("Total"))
        recibo, _ = ReciboNomina.objects.get_or_create(prenomina=pre, defaults={"empresa": periodo.empresa})
        recibo.origen, recibo.estatus, recibo.pac, recibo.simulado = "IMPORTADO_CONTPAQI", "TIMBRADO", "CONTPAQI", False
        recibo.serie, recibo.folio = raiz.get("Serie", ""), raiz.get("Folio", "")
        recibo.uuid = uuidlib.UUID(tfd.get("UUID"))
        recibo.fecha_timbrado = timezone.make_aware(timezone.datetime.fromisoformat(tfd.get("FechaTimbrado")[:19]))
        recibo.no_certificado_sat, recibo.total = tfd.get("NoCertificadoSAT", ""), total
        recibo.diferencia_neto = total - pre.neto
        recibo.save()
        guardar_archivos(recibo, xml, usuario)
        registrar_cfdi(recibo, total, usuario)
        recibo.save()
        msg = "Cuadra con Zada" if recibo.diferencia_neto == 0 else "Diferencia contra el neto de Zada: revisar"
        resultado.append((archivo, pre.empleado, str(recibo.uuid).upper(), total, pre.neto, recibo.diferencia_neto, msg))
    return resultado
