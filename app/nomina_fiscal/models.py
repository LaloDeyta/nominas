"""Nómina fiscal: parámetros por año (SAT, IMSS), catálogo de conceptos con claves SAT,
configuración de nómina y de timbrado por empresa, recibos CFDI y abonos a préstamos.

Ningún secreto vive en la base de datos: la API key del PAC y la contraseña del CSD se
leen de variables de entorno cuyo NOMBRE se guarda aquí.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

CERO = Decimal("0.00")
PERIODICIDADES_TARIFA = [("SEMANAL", "Semanal (7 días)"), ("DECENAL", "Decenal (10 días)"),
                         ("QUINCENAL", "Quincenal (15 días)"), ("MENSUAL", "Mensual")]


class ParametroFiscal(models.Model):
    """UMA, salarios mínimos y subsidio para el empleo con vigencia por fecha (la UMA cambia el 1 de febrero)."""
    vigente_desde = models.DateField(unique=True)
    uma_diaria = models.DecimalField(max_digits=10, decimal_places=2)
    salario_minimo_general = models.DecimalField(max_digits=10, decimal_places=2)
    salario_minimo_frontera = models.DecimalField(max_digits=10, decimal_places=2)
    subsidio_porcentaje_uma = models.DecimalField(max_digits=6, decimal_places=4,
                                                  help_text="Porcentaje de la UMA mensual, ej. 15.02")
    subsidio_tope_mensual = models.DecimalField("Tope de ingreso para subsidio", max_digits=12, decimal_places=2)
    dias_mes = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("30.4"))
    tope_sbc_umas = models.PositiveSmallIntegerField(default=25)
    fuente = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "parametros_fiscales"
        ordering = ["-vigente_desde"]
        verbose_name = "parámetro fiscal"
        verbose_name_plural = "parámetros fiscales (UMA, salario mínimo, subsidio)"

    def __str__(self):
        return f"Desde {self.vigente_desde:%d/%m/%Y}: UMA {self.uma_diaria}"

    @property
    def uma_mensual(self):
        return (self.uma_diaria * self.dias_mes).quantize(Decimal("0.01"))

    @property
    def subsidio_mensual(self):
        return (self.uma_mensual * self.subsidio_porcentaje_uma / 100).quantize(Decimal("0.01"))

    def salario_minimo(self, zona="GENERAL"):
        return self.salario_minimo_frontera if zona == "FRONTERA" else self.salario_minimo_general


class TarifaISR(models.Model):
    """Tarifa del Anexo 8 de la RMF (art. 96 LISR) para una periodicidad."""
    ejercicio = models.PositiveSmallIntegerField()
    periodicidad = models.CharField(max_length=10, choices=PERIODICIDADES_TARIFA)
    fuente = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "tarifas_isr"
        unique_together = [("ejercicio", "periodicidad")]
        ordering = ["-ejercicio", "periodicidad"]
        verbose_name = "tarifa de ISR"
        verbose_name_plural = "tarifas de ISR"

    def __str__(self):
        return f"ISR {self.ejercicio} {self.get_periodicidad_display()}"


class TarifaISRRenglon(models.Model):
    tarifa = models.ForeignKey(TarifaISR, on_delete=models.CASCADE, related_name="renglones")
    limite_inferior = models.DecimalField(max_digits=14, decimal_places=2)
    limite_superior = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                          help_text="Vacío = en adelante")
    cuota_fija = models.DecimalField(max_digits=14, decimal_places=2)
    porcentaje = models.DecimalField("% sobre excedente", max_digits=6, decimal_places=2)

    class Meta:
        db_table = "tarifas_isr_renglones"
        unique_together = [("tarifa", "limite_inferior")]
        ordering = ["tarifa", "limite_inferior"]


class TasaIMSS(models.Model):
    """Cuota obrero-patronal por rama (LSS). CEAV patronal va en TramoCEAV."""
    RAMAS = [("RT", "Riesgos de trabajo (prima de la empresa)"), ("EYM_FIJA", "E y M cuota fija"),
             ("EYM_EXCEDENTE", "E y M excedente de 3 UMA"), ("EYM_DINERO", "E y M prestaciones en dinero"),
             ("EYM_GMP", "E y M gastos médicos pensionados"), ("IV", "Invalidez y vida"),
             ("GUARDERIAS", "Guarderías y prestaciones sociales"), ("RETIRO", "Retiro"),
             ("CEAV", "Cesantía en edad avanzada y vejez"), ("INFONAVIT", "INFONAVIT")]
    BASES = [("UMA", "UMA"), ("EXCEDENTE_3UMA", "SBC menos 3 UMA"), ("SBC", "SBC")]
    vigente_desde = models.DateField()
    rama = models.CharField(max_length=14, choices=RAMAS)
    base = models.CharField(max_length=14, choices=BASES, default="SBC")
    patron = models.DecimalField("% patrón", max_digits=7, decimal_places=4, null=True, blank=True,
                                 help_text="Vacío en CEAV (tabla por tramo) y RT (prima de la empresa)")
    obrero = models.DecimalField("% trabajador", max_digits=7, decimal_places=4, default=Decimal("0"))
    dias_por_ausentismo = models.BooleanField(default=False, help_text="Sí = las faltas no restan días (E y M, art. 31 LSS)")

    class Meta:
        db_table = "tasas_imss"
        unique_together = [("vigente_desde", "rama")]
        ordering = ["-vigente_desde", "rama"]
        verbose_name = "tasa IMSS"
        verbose_name_plural = "tasas IMSS"


class TramoCEAV(models.Model):
    """Cuota patronal de cesantía y vejez escalonada por SBC (reforma LSS DOF 16/12/2020)."""
    ejercicio = models.PositiveSmallIntegerField()
    desde_umas = models.DecimalField(max_digits=6, decimal_places=2, help_text="0 = salario mínimo")
    hasta_umas = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    porcentaje = models.DecimalField(max_digits=7, decimal_places=4)
    solo_salario_minimo = models.BooleanField(default=False)

    class Meta:
        db_table = "tramos_ceav_patronal"
        ordering = ["ejercicio", "desde_umas"]
        verbose_name = "tramo CEAV patronal"
        verbose_name_plural = "tramos CEAV patronal"


class ConceptoNomina(models.Model):
    """Catálogo de conceptos con su clave SAT y su número en CONTPAQi."""
    TIPOS = [("P", "Percepción"), ("D", "Deducción"), ("O", "Otro pago")]
    EXENCIONES = [("", "Gravado al 100%"), ("HORAS_EXTRA", "Horas extra (art. 93-I LISR)"),
                  ("PRIMA_DOMINICAL", "Prima dominical: 1 UMA por domingo"),
                  ("PRIMA_VACACIONAL", "Prima vacacional: 15 UMA al año"), ("AGUINALDO", "Aguinaldo: 30 UMA"),
                  ("EXENTO", "Exento al 100%")]
    clave_interna = models.CharField(max_length=30, unique=True)
    tipo = models.CharField(max_length=1, choices=TIPOS)
    clave_sat = models.CharField(max_length=3, help_text="c_TipoPercepcion / c_TipoDeduccion / c_TipoOtroPago")
    clave = models.CharField(max_length=15, help_text="Clave del concepto en el CFDI, ej. P001")
    nombre = models.CharField(max_length=100)
    exencion = models.CharField(max_length=20, choices=EXENCIONES, blank=True, default="")
    contpaqi_numero = models.CharField(max_length=6, blank=True, default="")
    orden = models.PositiveSmallIntegerField(default=100)

    class Meta:
        db_table = "conceptos_nomina"
        ordering = ["tipo", "orden"]
        verbose_name = "concepto de nómina"
        verbose_name_plural = "conceptos de nómina (claves SAT)"

    def __str__(self):
        return f"{self.clave} {self.nombre} (SAT {self.clave_sat})"


class ConfiguracionNomina(models.Model):
    """Prestaciones y reglas de nómina de cada empresa patrón."""
    REDONDEOS = [("NINGUNO", "Sin ajuste"), ("DECIMOS", "Ajuste al neto a décimos"), ("PESOS", "Ajuste al neto a pesos")]
    empresa = models.OneToOneField("empresas.Empresa", on_delete=models.CASCADE, related_name="config_nomina")
    dias_aguinaldo = models.PositiveSmallIntegerField(default=15)
    prima_vacacional = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal("0.25"))
    prima_riesgo_trabajo = models.DecimalField("Prima de riesgo de trabajo %", max_digits=8, decimal_places=5,
                                               default=Decimal("0.54355"))
    riesgo_puesto_default = models.CharField(max_length=1, default="1")
    entidad_federativa = models.CharField(max_length=3, default="NLE")
    modalidad_cierre_default = models.CharField(max_length=8, choices=[("NATIVA", "Timbrar en Zada ERP"),
                                                                       ("HIBRIDA", "Exportar a CONTPAQi")],
                                                default="NATIVA")
    redondeo_neto = models.CharField(max_length=8, choices=REDONDEOS, default="DECIMOS")
    cuenta_dispersion = models.ForeignKey("tesoreria.CuentaBancaria", on_delete=models.PROTECT, null=True, blank=True,
                                          help_text="Cuenta de la que sale la nómina")

    class Meta:
        db_table = "configuracion_nomina"
        verbose_name = "configuración de nómina"
        verbose_name_plural = "configuración de nómina por empresa"

    def __str__(self):
        return f"Nómina de {self.empresa}"


class ConfiguracionTimbrado(models.Model):
    """PAC y CSD de la empresa. Los secretos van en variables de entorno, nunca en la BD."""
    PACS = [("SIMULADOR", "Simulador local (sin validez fiscal)"), ("FINKOK", "Finkok"),
            ("SW_SAPIEN", "SW Sapien"), ("FACTURAMA", "Facturama")]
    empresa = models.OneToOneField("empresas.Empresa", on_delete=models.CASCADE, related_name="config_timbrado")
    pac = models.CharField(max_length=12, choices=PACS, default="SIMULADOR")
    ambiente = models.CharField(max_length=10, choices=[("PRUEBAS", "Pruebas / sandbox"), ("PRODUCCION", "Producción")],
                                default="PRUEBAS")
    usuario_pac = models.CharField(max_length=120, blank=True, default="")
    variable_secreto_pac = models.CharField(max_length=60, blank=True, default="",
                                            help_text="Nombre de la variable de entorno con la contraseña o API key")
    csd_cer_ruta = models.CharField("Ruta del .cer", max_length=255, blank=True, default="",
                                    help_text="Fuera del repositorio, ej. /etc/zada/csd/EKU9003173C9.cer")
    csd_key_ruta = models.CharField("Ruta del .key", max_length=255, blank=True, default="")
    variable_password_csd = models.CharField(max_length=60, blank=True, default="",
                                             help_text="Nombre de la variable de entorno con la contraseña del .key")
    xslt_cadena_original = models.CharField(max_length=255, blank=True, default="",
                                            help_text="cadenaoriginal_4_0.xslt del SAT descargado localmente")
    serie = models.CharField(max_length=10, default="NOM")
    folio_siguiente = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "configuracion_timbrado"
        verbose_name = "configuración de timbrado"
        verbose_name_plural = "configuración de timbrado (PAC y CSD)"

    def __str__(self):
        return f"{self.empresa} · {self.get_pac_display()} ({self.get_ambiente_display()})"


class ReciboNomina(models.Model):
    """CFDI de nómina de un empleado en un periodo: timbrado en Zada o importado de CONTPAQi."""
    ORIGENES = [("ZADA", "Timbrado en Zada"), ("IMPORTADO_CONTPAQI", "Importado de CONTPAQi")]
    ESTATUS = [("PENDIENTE", "Pendiente"), ("TIMBRADO", "Timbrado"), ("ERROR", "Error"), ("CANCELADO", "Cancelado")]
    prenomina = models.OneToOneField("personal.Prenomina", on_delete=models.PROTECT, related_name="recibo")
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="recibos_nomina")
    origen = models.CharField(max_length=20, choices=ORIGENES, default="ZADA")
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="PENDIENTE")
    serie = models.CharField(max_length=10, blank=True, default="")
    folio = models.CharField(max_length=20, blank=True, default="")
    uuid = models.UUIDField("UUID (folio fiscal)", null=True, blank=True)
    fecha_timbrado = models.DateTimeField(null=True, blank=True)
    no_certificado_sat = models.CharField(max_length=20, blank=True, default="")
    total = models.DecimalField(max_digits=12, decimal_places=2, default=CERO)
    xml_ruta = models.CharField(max_length=255, blank=True, default="")
    pdf_ruta = models.CharField(max_length=255, blank=True, default="")
    pac = models.CharField(max_length=12, blank=True, default="")
    simulado = models.BooleanField(default=False, help_text="Emitido por el simulador: no tiene validez fiscal")
    diferencia_neto = models.DecimalField(max_digits=12, decimal_places=2, default=CERO,
                                          help_text="Total del CFDI menos el neto calculado en Zada")
    error = models.TextField(blank=True, default="")
    comprobante = models.ForeignKey("contabilidad.ComprobanteFiscal", on_delete=models.PROTECT, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "recibos_nomina"
        verbose_name = "recibo de nómina (CFDI)"
        verbose_name_plural = "recibos de nómina (CFDI)"
        constraints = [models.UniqueConstraint(fields=["empresa", "uuid"], condition=Q(uuid__isnull=False),
                                               name="recibos_nomina_uuid_uq")]

    def __str__(self):
        return f"{self.serie}{self.folio} {self.uuid or self.get_estatus_display()}"


class AbonoPrestamo(models.Model):
    """Descuento de préstamo aplicado al autorizar una nómina. Se reversa si el periodo se reabre."""
    prestamo = models.ForeignKey("personal.Prestamo", on_delete=models.PROTECT, related_name="abonos")
    prenomina = models.ForeignKey("personal.Prenomina", on_delete=models.PROTECT, related_name="abonos_prestamo")
    importe = models.DecimalField(max_digits=12, decimal_places=2)
    saldo_anterior = models.DecimalField(max_digits=12, decimal_places=2)
    saldo_nuevo = models.DecimalField(max_digits=12, decimal_places=2)
    reversado = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "abonos_prestamo"
        verbose_name = "abono a préstamo"
        verbose_name_plural = "abonos a préstamos"
        constraints = [models.CheckConstraint(condition=Q(importe__gt=0), name="abono_prestamo_positivo")]
