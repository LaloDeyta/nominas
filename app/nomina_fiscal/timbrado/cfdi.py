"""Generador del XML CFDI 4.0 con Complemento de Nómina 1.2 (revisión E) a partir de la prenómina.

El XML sale sin sello; timbrado/sello.py lo sella con el CSD y el PAC le agrega el
TimbreFiscalDigital. Las reglas de llenado siguen la Guía de llenado del SAT para el CFDI
de nómina; validar contra el XSD del SAT antes de producción (ver docs/nomina-fiscal.md).
"""
from collections import defaultdict
from decimal import Decimal

from lxml import etree

from ..models import ConceptoNomina

NS_CFDI = "http://www.sat.gob.mx/cfd/4"
NS_NOM = "http://www.sat.gob.mx/nomina12"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
SCHEMA_LOCATION = ("http://www.sat.gob.mx/cfd/4 http://www.sat.gob.mx/sitio_internet/cfd/4/cfdv40.xsd "
                   "http://www.sat.gob.mx/nomina12 http://www.sat.gob.mx/sitio_internet/cfd/nomina/nomina12.xsd")
CERO = Decimal("0.00")


def m(x):
    return f"{Decimal(x).quantize(Decimal('0.01')):.2f}"


def _antiguedad(inicio, fin):
    """Formato P{semanas}W (semanas cumplidas)."""
    return f"P{max((fin - inicio).days + 1, 0) // 7}W"


def datos_recibo(pre):
    """Agrupa las líneas de la prenómina por concepto SAT; lo comparten el XML y el PDF."""
    conceptos = {c.clave_interna: c for c in ConceptoNomina.objects.all()}
    percep, deduc, otros = defaultdict(lambda: [CERO, CERO]), defaultdict(lambda: CERO), {}
    horas = {"HE_DOBLES": ("01", pre.horas_extra_dobles), "HE_TRIPLES": ("02", pre.horas_extra_triples)}
    for l in pre.lineas.all():
        c = conceptos.get(l.clave_concepto)
        if not c:
            continue
        if l.tipo == "P":
            percep[c.clave_interna][0] += l.importe_gravado
            percep[c.clave_interna][1] += l.importe_exento
        elif l.tipo == "D":
            deduc[c.clave_interna] += l.importe
    if pre.subsidio_causado > 0:
        otros["SUBSIDIO"] = (CERO, pre.subsidio_causado)
    return {
        "percepciones": [(conceptos[k], g, e, horas.get(k)) for k, (g, e) in percep.items() if g + e > 0],
        "deducciones": [(conceptos[k], i) for k, i in deduc.items() if i > 0],
        "otros_pagos": [(conceptos[k], imp, causado) for k, (imp, causado) in otros.items()],
    }


def construir(recibo, fecha_emision):
    pre, emp, periodo, empresa = recibo.prenomina, recibo.prenomina.empleado, recibo.prenomina.periodo, recibo.empresa
    cfg_nomina = getattr(empresa, "config_nomina", None)
    d = datos_recibo(pre)
    total_sueldos = sum((g + e for c, g, e, _ in d["percepciones"]), CERO)
    total_gravado = sum((g for c, g, e, _ in d["percepciones"]), CERO)
    total_exento = sum((e for c, g, e, _ in d["percepciones"]), CERO)
    total_isr = sum((i for c, i in d["deducciones"] if c.clave_sat == "002"), CERO)
    total_otras = sum((i for c, i in d["deducciones"] if c.clave_sat != "002"), CERO)
    total_ded = total_isr + total_otras
    total_otros = sum((imp for c, imp, _ in d["otros_pagos"]), CERO)
    subtotal = total_sueldos + total_otros

    nsmap = {"cfdi": NS_CFDI, "nomina12": NS_NOM, "xsi": NS_XSI}
    raiz = etree.Element(f"{{{NS_CFDI}}}Comprobante", nsmap=nsmap)
    raiz.set(f"{{{NS_XSI}}}schemaLocation", SCHEMA_LOCATION)
    for k, v in [("Version", "4.0"), ("Serie", recibo.serie), ("Folio", recibo.folio),
                 ("Fecha", fecha_emision.strftime("%Y-%m-%dT%H:%M:%S")), ("Sello", ""), ("NoCertificado", ""),
                 ("Certificado", ""), ("SubTotal", m(subtotal))] + ([("Descuento", m(total_ded))] if total_ded else []) + [
                 ("Moneda", "MXN"), ("Total", m(subtotal - total_ded)), ("TipoDeComprobante", "N"),
                 ("Exportacion", "01"), ("MetodoPago", "PUE"), ("LugarExpedicion", empresa.codigo_postal)]:
        raiz.set(k, v)
    sub = etree.SubElement
    sub(raiz, f"{{{NS_CFDI}}}Emisor", Rfc=empresa.rfc, Nombre=empresa.razon_social, RegimenFiscal=empresa.regimen_fiscal)
    sub(raiz, f"{{{NS_CFDI}}}Receptor", Rfc=emp.rfc, Nombre=emp.nombre_fiscal or emp.nombre_completo.upper(),
        DomicilioFiscalReceptor=emp.codigo_postal_fiscal, RegimenFiscalReceptor=emp.regimen_fiscal, UsoCFDI="CN01")
    conceptos = sub(raiz, f"{{{NS_CFDI}}}Conceptos")
    concepto = sub(conceptos, f"{{{NS_CFDI}}}Concepto", ClaveProdServ="84111505", Cantidad="1", ClaveUnidad="ACT",
                   Descripcion="Pago de nómina", ValorUnitario=m(subtotal), Importe=m(subtotal), ObjetoImp="01")
    if total_ded:
        concepto.set("Descuento", m(total_ded))

    comp = sub(raiz, f"{{{NS_CFDI}}}Complemento")
    nom = sub(comp, f"{{{NS_NOM}}}Nomina", Version="1.2", TipoNomina=periodo.tipo_nomina,
              FechaPago=periodo.fecha_de_pago.isoformat(), FechaInicialPago=periodo.fecha_inicio.isoformat(),
              FechaFinalPago=periodo.fecha_fin.isoformat(), NumDiasPagados=f"{Decimal(pre.dias_pago):.3f}",
              TotalPercepciones=m(total_sueldos))
    if total_ded:
        nom.set("TotalDeducciones", m(total_ded))
    if d["otros_pagos"]:
        nom.set("TotalOtrosPagos", m(total_otros))
    sub(nom, f"{{{NS_NOM}}}Emisor", RegistroPatronal=empresa.registro_patronal)
    receptor = sub(nom, f"{{{NS_NOM}}}Receptor", Curp=emp.curp, NumSeguridadSocial=emp.nss,
                   FechaInicioRelLaboral=emp.inicio_antiguedad.isoformat(),
                   **{"Antigüedad": _antiguedad(emp.inicio_antiguedad, periodo.fecha_fin)},
                   TipoContrato=emp.tipo_contrato, Sindicalizado="Sí" if emp.sindicalizado else "No",
                   TipoJornada=emp.tipo_jornada, TipoRegimen=emp.tipo_regimen,
                   NumEmpleado=str(emp.contpaqi_codigo or emp.numero), PeriodicidadPago=periodo.periodicidad,
                   SalarioBaseCotApor=m(pre.sbc or 0), SalarioDiarioIntegrado=m(pre.sdi or 0),
                   ClaveEntFed=emp.entidad_federativa or (cfg_nomina.entidad_federativa if cfg_nomina else "NLE"),
                   RiesgoPuesto=emp.riesgo_puesto or (cfg_nomina.riesgo_puesto_default if cfg_nomina else "1"))
    if emp.departamento_id:
        receptor.set("Departamento", emp.departamento.nombre)
    if emp.puesto_id:
        receptor.set("Puesto", emp.puesto.nombre)
    if emp.clabe:
        receptor.set("CuentaBancaria", emp.clabe)  # Con CLABE no se pone Banco
    elif emp.cuenta_bancaria and emp.banco_sat:
        receptor.set("Banco", emp.banco_sat)
        receptor.set("CuentaBancaria", emp.cuenta_bancaria)

    percs = sub(nom, f"{{{NS_NOM}}}Percepciones", TotalSueldos=m(total_sueldos), TotalGravado=m(total_gravado),
                TotalExento=m(total_exento))
    for c, g, e, horas in sorted(d["percepciones"], key=lambda x: x[0].orden):
        p = sub(percs, f"{{{NS_NOM}}}Percepcion", TipoPercepcion=c.clave_sat, Clave=c.clave, Concepto=c.nombre,
                ImporteGravado=m(g), ImporteExento=m(e))
        if horas and horas[1]:
            sub(p, f"{{{NS_NOM}}}HorasExtra", Dias=str(max(1, int(Decimal(horas[1]) // 3 + (Decimal(horas[1]) % 3 > 0)))),
                TipoHoras=horas[0], HorasExtra=str(int(Decimal(horas[1]).to_integral_value())), ImportePagado=m(g + e))
    if d["deducciones"]:
        deds = sub(nom, f"{{{NS_NOM}}}Deducciones")
        if total_otras:
            deds.set("TotalOtrasDeducciones", m(total_otras))
        if total_isr:
            deds.set("TotalImpuestosRetenidos", m(total_isr))
        for c, i in sorted(d["deducciones"], key=lambda x: x[0].orden):
            sub(deds, f"{{{NS_NOM}}}Deduccion", TipoDeduccion=c.clave_sat, Clave=c.clave, Concepto=c.nombre, Importe=m(i))
    if d["otros_pagos"]:
        ops = sub(nom, f"{{{NS_NOM}}}OtrosPagos")
        for c, imp, causado in d["otros_pagos"]:
            op = sub(ops, f"{{{NS_NOM}}}OtroPago", TipoOtroPago=c.clave_sat, Clave=c.clave, Concepto=c.nombre,
                     Importe=m(imp))
            sub(op, f"{{{NS_NOM}}}SubsidioAlEmpleo", SubsidioCausado=m(causado))
    return raiz, subtotal - total_ded


def a_bytes(raiz):
    return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8")
