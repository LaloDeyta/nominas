"""Recibo de nómina en PDF: formato ZD-NOM-03 con el diseño base de los formatos ZD
(empresas/templates/formatos/recibo_nomina.html). Lleva el logo de la empresa que timbra;
la marca de Zada solo va en la interfaz."""
from decimal import Decimal

import segno
from lxml import etree

from empresas import marca
from empresas.servicios.documentos import importe_con_letra, renderizar_pdf

from .cfdi import datos_recibo

NS_TFD = "{http://www.sat.gob.mx/TimbreFiscalDigital}TimbreFiscalDigital"


def url_verificacion(uuid, rfc_e, rfc_r, total, sello):
    return (f"https://verificacfdi.facturaelectronica.sat.gob.mx/default.aspx?id={uuid}&re={rfc_e}&rr={rfc_r}"
            f"&tt={Decimal(total):.6f}&fe={sello[-8:]}")


def generar(recibo, xml_bytes, codigo_verificacion):
    pre = recibo.prenomina
    raiz = etree.fromstring(xml_bytes)
    tfd_el = raiz.find(f".//{NS_TFD}")
    tfd = dict(tfd_el.attrib) if tfd_el is not None else None
    total = Decimal(raiz.get("Total"))
    d = datos_recibo(pre)
    ctx = {"recibo": recibo, "pre": pre, "emp": pre.empleado, "periodo": pre.periodo,
           "percepciones": [(c, g, e, g + e) for c, g, e, _ in sorted(d["percepciones"], key=lambda r: r[0].orden)],
           "deducciones": sorted(d["deducciones"], key=lambda r: r[0].orden), "otros_pagos": d["otros_pagos"],
           "subtotal": Decimal(raiz.get("SubTotal")), "descuento": Decimal(raiz.get("Descuento") or "0"), "total": total,
           "importe_letra": importe_con_letra(total), "tfd": tfd, "sello_cfd": raiz.get("Sello"),
           "no_certificado": raiz.get("NoCertificado")}
    if tfd:
        url = url_verificacion(tfd["UUID"], recibo.empresa.rfc, pre.empleado.rfc, total, raiz.get("Sello"))
        ctx["qr_sat"] = segno.make(url, error="m").svg_inline(scale=2, dark=marca.PALETA["tinta"], border=0)
    _, _, contenido = renderizar_pdf(recibo.empresa, "RECIBO_NOMINA", f"{recibo.serie}-{recibo.folio}", ctx,
                                     codigo_verificacion=codigo_verificacion)
    return contenido
