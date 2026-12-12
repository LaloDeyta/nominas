"""Simulador local de PAC: valida lo básico como lo haría un PAC y agrega un TimbreFiscalDigital
con UUID ficticio. Sin validez fiscal; sirve para probar el flujo completo sin credenciales."""
import base64
import hashlib
import re
import uuid
from decimal import Decimal

from django.utils import timezone
from lxml import etree

from .base import ErrorTimbrado, ProveedorTimbrado, ResultadoTimbrado

NS = {"cfdi": "http://www.sat.gob.mx/cfd/4", "nomina12": "http://www.sat.gob.mx/nomina12"}
NS_TFD = "http://www.sat.gob.mx/TimbreFiscalDigital"
RE_RFC = re.compile(r"^[A-ZÑ&]{3,4}\d{6}[A-Z\d]{3}$")
RE_CURP = re.compile(r"^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z\d]\d$")


class Simulador(ProveedorTimbrado):
    clave = "SIMULADOR"
    simulado = True
    RFC_PROV = "AAA010101AAA"

    def validar(self, raiz):
        g = raiz.get
        errores = []
        if not g("Sello"):
            errores.append(("CFDI40102", "El comprobante no está sellado"))
        emisor = raiz.find("cfdi:Emisor", NS)
        receptor = raiz.find("cfdi:Receptor", NS)
        nom = raiz.find(".//nomina12:Nomina", NS)
        nrec = raiz.find(".//nomina12:Receptor", NS)
        for nombre, valor, patron in (("RFC emisor", emisor.get("Rfc"), RE_RFC), ("RFC receptor", receptor.get("Rfc"), RE_RFC),
                                      ("CURP", nrec.get("Curp"), RE_CURP)):
            if not patron.match(valor or ""):
                errores.append(("NOM_RFC", f"{nombre} inválido: '{valor}'"))
        if not re.match(r"^\d{5}$", receptor.get("DomicilioFiscalReceptor") or ""):
            errores.append(("CFDI40147", "DomicilioFiscalReceptor debe tener 5 dígitos"))
        if not re.match(r"^\d{11}$", nrec.get("NumSeguridadSocial") or ""):
            errores.append(("NOM_NSS", "NumSeguridadSocial debe tener 11 dígitos"))
        sub, desc, total = (Decimal(g(k) or "0") for k in ("SubTotal", "Descuento", "Total"))
        if sub - desc != total:
            errores.append(("CFDI40108", f"Total {total} ≠ SubTotal {sub} − Descuento {desc}"))
        tp = Decimal(nom.get("TotalPercepciones") or "0") + Decimal(nom.get("TotalOtrosPagos") or "0")
        if tp != sub:
            errores.append(("NOM164", f"SubTotal {sub} ≠ TotalPercepciones + TotalOtrosPagos {tp}"))
        if Decimal(nom.get("TotalDeducciones") or "0") != desc:
            errores.append(("NOM165", "Descuento ≠ TotalDeducciones"))
        if errores:
            raise ErrorTimbrado("; ".join(f"[{c}] {m}" for c, m in errores), errores[0][0])

    def timbrar(self, xml_sellado):
        raiz = etree.fromstring(xml_sellado)
        self.validar(raiz)
        folio = str(uuid.uuid4()).upper()
        fecha = timezone.localtime().strftime("%Y-%m-%dT%H:%M:%S")
        sello_sat = base64.b64encode(hashlib.sha256((folio + raiz.get("Sello")).encode()).digest() * 8).decode()
        comp = raiz.find("cfdi:Complemento", NS)
        tfd = etree.SubElement(comp, f"{{{NS_TFD}}}TimbreFiscalDigital", nsmap={"tfd": NS_TFD})
        tfd.set("{http://www.w3.org/2001/XMLSchema-instance}schemaLocation",
                f"{NS_TFD} http://www.sat.gob.mx/sitio_internet/cfd/TimbreFiscalDigital/TimbreFiscalDigitalv11.xsd")
        for k, v in (("Version", "1.1"), ("UUID", folio), ("FechaTimbrado", fecha), ("RfcProvCertif", self.RFC_PROV),
                     ("Leyenda", "SIMULADO - SIN VALIDEZ FISCAL"), ("SelloCFD", raiz.get("Sello")),
                     ("NoCertificadoSAT", "00000000000000000000"), ("SelloSAT", sello_sat)):
            tfd.set(k, v)
        xml = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8")
        return ResultadoTimbrado(uuid=folio, xml=xml, fecha_timbrado=fecha, no_certificado_sat="00000000000000000000",
                                 sello_sat=sello_sat, simulado=True)

    def cancelar(self, uuid, rfc_emisor, motivo="02", folio_sustitucion=""):
        return {"uuid": uuid, "estatus": "Cancelado (simulado)", "motivo": motivo}
