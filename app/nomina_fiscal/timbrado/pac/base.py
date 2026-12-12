"""Capa de integración con PACs (patrón Adapter). Cada PAC implementa timbrar() y cancelar()."""
import os
from dataclasses import dataclass, field

from django.core.exceptions import ImproperlyConfigured


class ErrorTimbrado(Exception):
    def __init__(self, mensaje, codigo=""):
        super().__init__(f"{codigo} {mensaje}".strip())
        self.codigo = codigo


@dataclass
class ResultadoTimbrado:
    uuid: str
    xml: bytes
    fecha_timbrado: str
    no_certificado_sat: str = ""
    sello_sat: str = ""
    simulado: bool = False
    extra: dict = field(default_factory=dict)


class ProveedorTimbrado:
    clave = ""
    simulado = False
    URLS = {"PRUEBAS": "", "PRODUCCION": ""}

    def __init__(self, config):
        self.config = config

    @property
    def url(self):
        return self.URLS[self.config.ambiente]

    def secreto(self):
        nombre = self.config.variable_secreto_pac
        valor = os.environ.get(nombre or "", "")
        if not valor:
            raise ImproperlyConfigured(f"Define la variable de entorno {nombre or '(sin nombre)'} con la contraseña o "
                                       f"API key de {self.config.get_pac_display()}.")
        return valor

    def timbrar(self, xml_sellado: bytes) -> ResultadoTimbrado:
        raise NotImplementedError

    def cancelar(self, uuid, rfc_emisor, motivo="02", folio_sustitucion=""):
        raise NotImplementedError


def obtener(config):
    from .finkok import Finkok
    from .simulador import Simulador
    from .sw_sapien import SWSapien
    from .facturama import Facturama
    clases = {c.clave: c for c in (Simulador, Finkok, SWSapien, Facturama)}
    return clases[config.pac](config)
