"""Empresas (RFC) de Zada ERP y la identidad de marca de sus formatos.

Mismo esquema que docs/tesoreria/esquema.sql. Cada tabla raíz de contabilidad
y tesorería apunta a `Empresa`; los formatos impresos o almacenados salen de
una `PlantillaDocumento` (diseño base de Zada o propio de la empresa) y quedan
registrados en `DocumentoGenerado` con su huella y un código de verificación.
"""
import secrets

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Length
from django.db.models.lookups import In


class Empresa(models.Model):
    rfc = models.CharField("RFC", max_length=13, unique=True,
                           validators=[RegexValidator(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$", "RFC no válido")])
    razon_social = models.CharField(max_length=254)
    nombre_comercial = models.CharField(max_length=120, blank=True, default="")
    regimen_fiscal = models.CharField(max_length=3, blank=True, default="", help_text="c_RegimenFiscal SAT, ej. 601")
    codigo_postal = models.CharField(max_length=5, blank=True, default="", help_text="Lugar de expedición")
    registro_patronal = models.CharField(max_length=11, blank=True, default="")
    prefijo = models.CharField(max_length=6, unique=True, help_text="Va en folios y nombres de archivo, ej. ZAD")
    logo_ruta = models.CharField(max_length=255, blank=True, default="")
    color_primario = models.CharField(max_length=9, blank=True, default="")
    color_secundario = models.CharField(max_length=9, blank=True, default="")
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "empresas"
        ordering = ["razon_social"]
        constraints = [models.CheckConstraint(condition=In(Length("rfc"), [12, 13]), name="empresas_rfc_largo")]

    def __str__(self):
        return f"{self.nombre_comercial or self.razon_social} ({self.rfc})"


class PlantillaDocumento(models.Model):
    """Diseño de un formato. empresa = None es el diseño base de Zada."""
    TIPOS = [
        ("POLIZA", "Póliza contable"), ("AUXILIAR_BANCOS", "Auxiliar de bancos"),
        ("CONCILIACION", "Conciliación bancaria"), ("ORDEN_PAGO", "Orden de pago / egreso"),
        ("RECIBO_INGRESO", "Recibo de ingreso"), ("TRASPASO", "Comprobante de traspaso"),
        ("CORTE_CAJA_CHICA", "Corte de caja chica"), ("DISPERSION_NOMINA", "Dispersión de nómina"),
        ("POLIZA_NOMINA", "Póliza de nómina"), ("RECIBO_NOMINA", "Recibo de nómina (CFDI)"),
        ("SALDOS_TESORERIA", "Saldos de tesorería"),
        ("BALANZA", "Balanza de comprobación"), ("AUXILIAR_CONTABLE", "Auxiliar contable"),
        ("ESTADO_RESULTADOS", "Estado de resultados"), ("BALANCE_GENERAL", "Balance general"),
    ]
    SALIDAS = [("PDF", "PDF"), ("XLSX", "Excel"), ("CSV", "CSV")]
    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT, null=True, blank=True, related_name="plantillas")
    tipo_documento = models.CharField(max_length=30, choices=TIPOS)
    codigo_formato = models.CharField(max_length=12, help_text="Impreso en el documento, ej. ZD-TES-03")
    nombre = models.CharField(max_length=120)
    version = models.PositiveSmallIntegerField(default=1)
    salida = models.CharField(max_length=4, choices=SALIDAS)
    plantilla_ruta = models.CharField(max_length=255, help_text="Plantilla HTML/CSS que se convierte a PDF")
    estilos = models.JSONField(default=dict, blank=True, help_text="Color de acento, orientación, márgenes")
    patron_archivo = models.CharField(max_length=120, default="{prefijo}_{codigo}_{folio}_{fecha}")
    vigente = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "plantillas_documento"
        verbose_name = "plantilla de documento"
        verbose_name_plural = "plantillas de documento"
        constraints = [
            models.UniqueConstraint(fields=["tipo_documento", "salida", "version"], condition=Q(empresa__isnull=True),
                                    name="plantillas_base_uq"),
            models.UniqueConstraint(fields=["empresa", "tipo_documento", "salida", "version"],
                                    condition=Q(empresa__isnull=False), name="plantillas_empresa_uq"),
        ]

    def __str__(self):
        return f"{self.codigo_formato} {self.nombre} v{self.version}"

    @classmethod
    def para(cls, empresa, tipo_documento, salida="PDF"):
        """La plantilla vigente de la empresa; si no tiene, la base de Zada."""
        qs = cls.objects.filter(tipo_documento=tipo_documento, salida=salida, vigente=True).order_by("-version")
        return qs.filter(empresa=empresa).first() or qs.filter(empresa__isnull=True).first()


def nuevo_codigo_verificacion():
    return secrets.token_hex(5).upper()  # 10 caracteres, ej. 3F9A0C21BE


class DocumentoGenerado(models.Model):
    empresa = models.ForeignKey(Empresa, on_delete=models.PROTECT, related_name="documentos")
    plantilla = models.ForeignKey(PlantillaDocumento, on_delete=models.PROTECT)
    folio = models.CharField(max_length=30, blank=True, default="")
    origen_sistema = models.CharField(max_length=20, blank=True, default="")
    origen_tipo = models.CharField(max_length=40, blank=True, default="")
    origen_id = models.CharField(max_length=64, blank=True, default="")
    archivo_ruta = models.CharField(max_length=255)
    archivo_sha256 = models.CharField(max_length=64)
    codigo_verificacion = models.CharField(max_length=12, unique=True, default=nuevo_codigo_verificacion)
    generado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    generado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "documentos_generados"
        verbose_name = "documento generado"
        verbose_name_plural = "documentos generados"
        indexes = [models.Index(fields=["origen_sistema", "origen_tipo", "origen_id"], name="documentos_origen_idx"),
                   models.Index(fields=["empresa", "generado_en"], name="documentos_empresa_idx")]

    @staticmethod
    def nombre_archivo(plantilla, empresa, folio, fecha):
        base = plantilla.patron_archivo.format(prefijo=empresa.prefijo, codigo=plantilla.codigo_formato,
                                               folio=folio, fecha=fecha.strftime("%Y%m%d"))
        return f"{base}.{plantilla.salida.lower()}"
