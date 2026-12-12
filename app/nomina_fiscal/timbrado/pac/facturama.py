"""Facturama: su API arma el CFDI desde JSON y sella con el CSD que se sube a su portal, así que
no recibe el XML ya sellado. Para conectarlo se traduce datos_recibo() a su esquema JSON de nómina.
Queda como punto de extensión: elegir Facturama hoy muestra este mensaje en lugar de fallar en silencio.
"""
from .base import ProveedorTimbrado


class Facturama(ProveedorTimbrado):
    clave = "FACTURAMA"
    URLS = {"PRUEBAS": "https://apisandbox.facturama.mx", "PRODUCCION": "https://api.facturama.mx"}

    def timbrar(self, xml_sellado):
        raise NotImplementedError("El adaptador de Facturama (API JSON) aún no está implementado. Use Finkok, "
                                  "SW Sapien o el simulador, o implemente Facturama.timbrar() con su API de nómina.")
