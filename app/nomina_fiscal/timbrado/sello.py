"""Sellado del CFDI con el CSD de la empresa (SHA-256 con RSA sobre la cadena original).

- Producción: la cadena original se genera con el XSLT oficial del SAT (cadenaoriginal_4_0.xslt
  y sus includes, descargados a una carpeta local). Se configura en ConfiguracionTimbrado.
- Simulador: si no hay XSLT ni CSD, se usa una cadena original aproximada (valores de atributos
  en orden de documento) y un certificado de prueba generado en memoria. El resultado NO es
  válido ante el SAT y el recibo queda marcado como simulado.
"""
import base64
import datetime
import os
from functools import lru_cache

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from django.core.exceptions import ImproperlyConfigured
from lxml import etree

EXCLUIR = {"Sello", "Certificado"}


def cadena_original_aproximada(raiz):
    valores = []
    for el in raiz.iter():
        for k, v in el.attrib.items():
            if "}" in k or k in EXCLUIR or k == "NoCertificado" and not v:
                continue
            if v != "":
                valores.append(" ".join(v.split()))
    return "||" + "|".join(valores) + "||"


def cadena_original_sat(raiz, xslt_ruta):
    transform = etree.XSLT(etree.parse(xslt_ruta))
    return str(transform(raiz))


class Sellador:
    def __init__(self, certificado_der, llave_privada, xslt_ruta="", simulado=False):
        self.cert = x509.load_der_x509_certificate(certificado_der)
        self.llave = llave_privada
        self.xslt_ruta = xslt_ruta
        self.simulado = simulado

    @classmethod
    def desde_config(cls, cfg):
        """Carga el CSD de la empresa. La contraseña se lee de la variable de entorno configurada."""
        if not (cfg.csd_cer_ruta and cfg.csd_key_ruta):
            if cfg.pac == "SIMULADOR":
                return cls.de_prueba(cfg.empresa.rfc, cfg.empresa.razon_social)
            raise ImproperlyConfigured("Falta la ruta del CSD (.cer y .key) de la empresa.")
        password = os.environ.get(cfg.variable_password_csd or "", "")
        if not password:
            raise ImproperlyConfigured(f"La variable de entorno {cfg.variable_password_csd or '(sin nombre)'} "
                                       "con la contraseña del CSD no está definida.")
        with open(cfg.csd_cer_ruta, "rb") as f:
            cer = f.read()
        with open(cfg.csd_key_ruta, "rb") as f:
            llave = serialization.load_der_private_key(f.read(), password=password.encode())
        if cfg.pac != "SIMULADOR" and not cfg.xslt_cadena_original:
            raise ImproperlyConfigured("Configura la ruta del XSLT de cadena original del SAT para timbrar con un PAC real.")
        return cls(cer, llave, cfg.xslt_cadena_original, simulado=cfg.pac == "SIMULADOR")

    @classmethod
    def de_prueba(cls, rfc, nombre):
        cer, llave = _certificado_prueba(rfc, nombre[:60] or "PRUEBA")
        return cls(cer, llave, simulado=True)

    @property
    def no_certificado(self):
        """El SAT codifica el número de certificado (20 dígitos) como ASCII dentro del serial."""
        h = f"{self.cert.serial_number:x}"
        try:
            texto = bytes.fromhex(h if len(h) % 2 == 0 else "0" + h).decode("ascii")
            if texto.isdigit() and len(texto) == 20:
                return texto
        except (ValueError, UnicodeDecodeError):
            pass
        return str(self.cert.serial_number)[-20:].rjust(20, "0")

    @property
    def certificado_b64(self):
        return base64.b64encode(self.cert.public_bytes(serialization.Encoding.DER)).decode()

    def sellar(self, raiz):
        raiz.set("NoCertificado", self.no_certificado)
        raiz.set("Certificado", self.certificado_b64)
        if self.xslt_ruta:
            cadena = cadena_original_sat(raiz, self.xslt_ruta)
        else:
            cadena = cadena_original_aproximada(raiz)
        firma = self.llave.sign(cadena.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
        raiz.set("Sello", base64.b64encode(firma).decode())
        return cadena


@lru_cache(maxsize=8)
def _certificado_prueba(rfc, nombre):
    llave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sujeto = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{nombre} (CSD DE PRUEBA, SIN VALIDEZ)"),
                        x509.NameAttribute(NameOID.SERIAL_NUMBER, rfc)])
    serial = int.from_bytes(b"00001000000000000000", "big")  # "00001000000000000000" en ASCII
    ahora = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(sujeto).issuer_name(sujeto).public_key(llave.public_key())
            .serial_number(serial).not_valid_before(ahora - datetime.timedelta(days=1))
            .not_valid_after(ahora + datetime.timedelta(days=365)).sign(llave, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER), llave
