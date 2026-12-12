"""Finkok (SOAP). Servicio stamp: recibe el XML sellado en base64 con usuario y contraseña.

Documentación: https://wiki.finkok.com/ . Implementado contra la documentación pública y sin
probar contra su sandbox desde aquí: haga la primera prueba en ambiente PRUEBAS.
"""
import base64
import urllib.request

from lxml import etree

from .base import ErrorTimbrado, ProveedorTimbrado, ResultadoTimbrado

SOBRE = """<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:stam="http://facturacion.finkok.com/stamp">
<soapenv:Header/><soapenv:Body><stam:stamp><stam:xml>{xml}</stam:xml><stam:username>{usuario}</stam:username>
<stam:password>{password}</stam:password></stam:stamp></soapenv:Body></soapenv:Envelope>"""


def _esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Finkok(ProveedorTimbrado):
    clave = "FINKOK"
    URLS = {"PRUEBAS": "https://demo-facturacion.finkok.com/servicios/soap/stamp",
            "PRODUCCION": "https://facturacion.finkok.com/servicios/soap/stamp"}

    def timbrar(self, xml_sellado):
        cuerpo = SOBRE.format(xml=base64.b64encode(xml_sellado).decode(), usuario=_esc(self.config.usuario_pac),
                              password=_esc(self.secreto())).encode()
        req = urllib.request.Request(self.url, data=cuerpo, headers={"Content-Type": "text/xml; charset=utf-8",
                                                                     "SOAPAction": "stamp"})
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = etree.fromstring(r.read())
        def txt(nombre):
            el = resp.find(f".//{{*}}{nombre}")
            return el.text if el is not None else ""
        if not txt("UUID"):
            incid = [f"[{i.findtext('{*}CodigoError')}] {i.findtext('{*}MensajeIncidencia')}"
                     for i in resp.iter("{*}Incidencia")]
            raise ErrorTimbrado("; ".join(incid) or "Finkok no devolvió UUID")
        return ResultadoTimbrado(uuid=txt("UUID"), xml=txt("xml").encode(), fecha_timbrado=txt("Fecha"),
                                 no_certificado_sat=txt("NoCertificadoSAT"), sello_sat=txt("SatSeal"))

    def cancelar(self, uuid, rfc_emisor, motivo="02", folio_sustitucion=""):
        raise NotImplementedError("La cancelación con Finkok usa el servicio cancel con el CSD; se agrega al pasar a producción.")
