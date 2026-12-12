"""Contabilidad invisible: catálogo, reglas y pólizas de partida doble.

Mismo esquema que docs/tesoreria/esquema.sql (db_table idénticos). Todo es por
empresa (RFC): catálogo, periodos, categorías, reglas y folios de pólizas. En
PostgreSQL las migraciones 0002 instalan los triggers de cuadre, inmutabilidad
y misma empresa; en SQLite (demo) la validación vive en `Poliza.contabilizar()`.
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q, Sum
from django.utils import timezone

CERO = Decimal("0.00")


class CuentaContable(models.Model):
    NATURALEZA = [("D", "Deudora"), ("A", "Acreedora")]
    TIPOS = [("ACTIVO", "Activo"), ("PASIVO", "Pasivo"), ("CAPITAL", "Capital"), ("INGRESO", "Ingreso"),
             ("COSTO", "Costo"), ("GASTO", "Gasto"), ("ORDEN", "Orden")]

    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="cuentas_contables")
    codigo = models.CharField(max_length=30)
    nombre = models.CharField(max_length=150)
    codigo_agrupador_sat = models.CharField("Código agrupador SAT", max_length=10, blank=True, default="")
    naturaleza = models.CharField(max_length=1, choices=NATURALEZA)
    tipo = models.CharField(max_length=10, choices=TIPOS)
    nivel = models.PositiveSmallIntegerField(default=1)
    padre = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="hijas")
    afectable = models.BooleanField(default=True, help_text="Solo las de último nivel reciben movimientos")
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "catalogo_cuentas"
        unique_together = [("empresa", "codigo")]
        verbose_name = "cuenta contable"
        verbose_name_plural = "catálogo de cuentas"
        ordering = ["codigo"]
        constraints = [models.CheckConstraint(condition=Q(nivel__gte=1, nivel__lte=9), name="catalogo_nivel_rango")]

    def __str__(self):
        return f"{self.codigo} {self.nombre}"


class PeriodoContable(models.Model):
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="periodos_contables")
    ejercicio = models.PositiveSmallIntegerField()
    mes = models.PositiveSmallIntegerField(help_text="13 = ajustes de cierre")
    cerrado = models.BooleanField(default=False)
    cerrado_en = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        db_table = "periodos_contables"
        unique_together = [("empresa", "ejercicio", "mes")]
        constraints = [models.CheckConstraint(condition=Q(mes__gte=1, mes__lte=13), name="periodo_mes_rango")]


class ComprobanteFiscal(models.Model):
    """CFDI (XML) emitido o recibido. Se guarda la ruta del XML, no el archivo."""
    TIPOS = [("I", "Ingreso"), ("E", "Egreso"), ("P", "Pago"), ("N", "Nómina"), ("T", "Traslado")]
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="comprobantes")
    uuid = models.UUIDField("UUID (folio fiscal)")
    tipo = models.CharField(max_length=1, choices=TIPOS)
    rfc_emisor = models.CharField(max_length=13)
    rfc_receptor = models.CharField(max_length=13)
    nombre_emisor = models.CharField(max_length=254, blank=True, default="")
    fecha = models.DateTimeField()
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    iva = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    total = models.DecimalField(max_digits=14, decimal_places=2)
    moneda = models.CharField(max_length=3, default="MXN")
    tipo_cambio = models.DecimalField(max_digits=12, decimal_places=6, default=Decimal("1"))
    xml_ruta = models.CharField(max_length=255, blank=True, default="")
    origen_sistema = models.CharField(max_length=20, blank=True, default="")
    origen_tipo = models.CharField(max_length=40, blank=True, default="")
    origen_id = models.CharField(max_length=64, blank=True, default="")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "comprobantes_fiscales"
        unique_together = [("empresa", "uuid")]
        verbose_name = "comprobante fiscal (CFDI)"
        verbose_name_plural = "comprobantes fiscales (CFDI)"
        indexes = [models.Index(fields=["rfc_emisor", "fecha"], name="comprobantes_rfc_fecha_idx")]


class CategoriaMovimiento(models.Model):
    """Lo que el usuario elige ("Gasolina", "Comisión bancaria"); aquí vive la cuenta contable."""
    TIPOS = [("I", "Ingreso"), ("E", "Egreso")]
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="categorias")
    nombre = models.CharField(max_length=80)
    tipo = models.CharField(max_length=1, choices=TIPOS)
    cuenta_contable = models.ForeignKey(CuentaContable, on_delete=models.PROTECT)
    requiere_cfdi = models.BooleanField(default=False)
    tasa_iva = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal("0"))
    icono = models.CharField(max_length=30, blank=True, default="")
    activa = models.BooleanField(default=True)

    class Meta:
        db_table = "categorias_movimiento"
        verbose_name = "categoría de movimiento"
        verbose_name_plural = "categorías de movimiento"
        unique_together = [("empresa", "nombre", "tipo")]
        ordering = ["tipo", "nombre"]

    def __str__(self):
        return self.nombre


class ReglaContable(models.Model):
    """Traduce un evento de negocio a una póliza. El usuario nunca la ve; la configura el contador."""
    TIPO_POLIZA = [("I", "Ingreso"), ("E", "Egreso"), ("D", "Diario")]
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="reglas_contables")
    evento = models.CharField(max_length=40, help_text="DISPERSION_NOMINA, NOMINA_PROVISION, COBRO, GASTO...")
    nombre = models.CharField(max_length=120)
    condiciones = models.JSONField(default=dict, blank=True, help_text='Ej. {"categoria_id": 7}')
    prioridad = models.PositiveSmallIntegerField(default=100, help_text="Menor = se evalúa primero")
    tipo_poliza = models.CharField(max_length=1, choices=TIPO_POLIZA)
    concepto_plantilla = models.CharField(max_length=200, help_text="Ej. Dispersión nómina {periodo}")
    vigente_desde = models.DateField(default=timezone.localdate)
    vigente_hasta = models.DateField(null=True, blank=True)
    activa = models.BooleanField(default=True)

    class Meta:
        db_table = "reglas_contables"
        verbose_name = "regla contable"
        verbose_name_plural = "reglas contables"
        ordering = ["evento", "prioridad"]
        indexes = [models.Index(fields=["empresa", "evento", "prioridad"], condition=Q(activa=True), name="reglas_evento_idx")]
        constraints = [models.CheckConstraint(
            condition=Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=models.F("vigente_desde")),
            name="reglas_vigencia_valida")]

    def __str__(self):
        return f"{self.evento}: {self.nombre}"


class ReglaContableLinea(models.Model):
    LADOS = [("D", "Debe"), ("H", "Haber")]
    FUENTES = [("FIJA", "Cuenta fija"), ("CUENTA_BANCARIA", "Cuenta contable del banco"),
               ("CUENTA_DESTINO", "Cuenta contable del banco destino (traspasos)"),
               ("CATEGORIA", "Cuenta de la categoría elegida")]
    regla = models.ForeignKey(ReglaContable, on_delete=models.CASCADE, related_name="lineas")
    orden = models.PositiveSmallIntegerField()
    lado = models.CharField(max_length=1, choices=LADOS)
    fuente_cuenta = models.CharField(max_length=20, choices=FUENTES)
    cuenta = models.ForeignKey(CuentaContable, on_delete=models.PROTECT, null=True, blank=True)
    campo_importe = models.CharField(max_length=60, default="monto",
                                     help_text="monto | iva | nomina.percepciones.sueldo | nomina.deducciones.isr ...")
    factor = models.DecimalField(max_digits=8, decimal_places=6, default=Decimal("1"))
    concepto_plantilla = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        db_table = "reglas_contables_lineas"
        unique_together = [("regla", "orden")]
        ordering = ["regla", "orden"]
        constraints = [models.CheckConstraint(
            condition=(Q(fuente_cuenta="FIJA", cuenta__isnull=False) | (~Q(fuente_cuenta="FIJA") & Q(cuenta__isnull=True))),
            name="regla_linea_cuenta_fija")]


class Poliza(models.Model):
    TIPOS = [("I", "Ingreso"), ("E", "Egreso"), ("D", "Diario")]
    ESTATUS = [("BORRADOR", "Borrador"), ("CONTABILIZADA", "Contabilizada"), ("CANCELADA", "Cancelada")]
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="polizas")
    tipo = models.CharField(max_length=1, choices=TIPOS)
    ejercicio = models.PositiveSmallIntegerField()
    mes = models.PositiveSmallIntegerField()
    folio = models.PositiveIntegerField()
    fecha = models.DateField()
    concepto = models.CharField(max_length=300)
    estatus = models.CharField(max_length=14, choices=ESTATUS, default="BORRADOR")
    generada_por = models.CharField(max_length=10, choices=[("REGLA", "Regla"), ("MANUAL", "Manual")], default="REGLA")
    regla = models.ForeignKey(ReglaContable, on_delete=models.PROTECT, null=True, blank=True)
    origen_sistema = models.CharField(max_length=20, blank=True, default="")
    origen_tipo = models.CharField(max_length=40, blank=True, default="")
    origen_id = models.CharField(max_length=64, blank=True, default="")
    reversa_de = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversa")
    total_debe = models.DecimalField(max_digits=16, decimal_places=2, default=CERO)
    total_haber = models.DecimalField(max_digits=16, decimal_places=2, default=CERO)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    contabilizada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "polizas_contables"
        verbose_name = "póliza"
        unique_together = [("empresa", "tipo", "ejercicio", "mes", "folio")]
        ordering = ["-fecha", "tipo", "-folio"]
        indexes = [models.Index(fields=["fecha"], name="polizas_fecha_idx"),
                   models.Index(fields=["origen_sistema", "origen_tipo", "origen_id"], name="polizas_origen_idx")]
        constraints = [models.CheckConstraint(
            condition=Q(estatus="BORRADOR") | Q(total_debe=models.F("total_haber")), name="poliza_cuadrada")]

    def __str__(self):
        return f"{self.tipo}-{self.folio} {self.fecha:%d/%m/%Y} {self.concepto}"

    @property
    def cuadrada(self):
        return self.total_debe == self.total_haber and self.total_debe > 0

    def recalcular_totales(self):
        t = self.detalles.aggregate(d=Sum("debe"), h=Sum("haber"))
        self.total_debe, self.total_haber = t["d"] or CERO, t["h"] or CERO

    @classmethod
    def siguiente_folio(cls, empresa, tipo, ejercicio, mes):
        """Cada empresa lleva sus propios folios por tipo y mes."""
        ultimo = (cls.objects.select_for_update().filter(empresa=empresa, tipo=tipo, ejercicio=ejercicio, mes=mes)
                  .order_by("-folio").values_list("folio", flat=True).first())
        return (ultimo or 0) + 1

    @transaction.atomic
    def contabilizar(self):
        """Valida Debe = Haber, renglones y cuentas. En PostgreSQL el trigger repite la validación."""
        if self.estatus != "BORRADOR":
            raise ValidationError(f"La póliza ya está {self.get_estatus_display().lower()}.")
        if PeriodoContable.objects.filter(empresa_id=self.empresa_id, ejercicio=self.ejercicio, mes=self.mes,
                                          cerrado=True).exists():
            raise ValidationError(f"El periodo {self.mes}/{self.ejercicio} está cerrado.")
        detalles = list(self.detalles.select_related("cuenta"))
        if len(detalles) < 2:
            raise ValidationError("La póliza necesita al menos dos renglones.")
        if any(d.cuenta.empresa_id != self.empresa_id for d in detalles):
            raise ValidationError("La póliza usa una cuenta contable de otra empresa.")
        if any(not (d.cuenta.afectable and d.cuenta.activa) for d in detalles):
            raise ValidationError("La póliza usa una cuenta acumulativa o inactiva.")
        self.recalcular_totales()
        if not self.cuadrada:
            raise ValidationError(f"Póliza descuadrada: Debe {self.total_debe} ≠ Haber {self.total_haber}.")
        self.estatus = "CONTABILIZADA"
        self.contabilizada_en = timezone.now()
        self.save()

    @transaction.atomic
    def reversar(self, usuario=None, fecha=None):
        """Las pólizas contabilizadas no se editan: se crea su espejo (Debe ↔ Haber)."""
        if self.estatus != "CONTABILIZADA":
            raise ValidationError("Solo se reversa una póliza contabilizada.")
        fecha = fecha or timezone.localdate()
        espejo = Poliza.objects.create(
            empresa=self.empresa, tipo="D", ejercicio=fecha.year, mes=fecha.month, fecha=fecha,
            folio=Poliza.siguiente_folio(self.empresa, "D", fecha.year, fecha.month),
            concepto=f"Reversa de {self.tipo}-{self.folio}: {self.concepto}"[:300], generada_por="MANUAL",
            origen_sistema=self.origen_sistema, origen_tipo=self.origen_tipo, origen_id=self.origen_id,
            reversa_de=self, creado_por=usuario)
        for d in self.detalles.all():
            PolizaDetalle.objects.create(poliza=espejo, renglon=d.renglon, cuenta=d.cuenta, debe=d.haber,
                                         haber=d.debe, concepto=d.concepto, referencia=d.referencia,
                                         rfc_tercero=d.rfc_tercero, sucursal=d.sucursal)
        espejo.contabilizar()
        return espejo


class PolizaDetalle(models.Model):
    poliza = models.ForeignKey(Poliza, on_delete=models.CASCADE, related_name="detalles")
    renglon = models.PositiveSmallIntegerField()
    cuenta = models.ForeignKey(CuentaContable, on_delete=models.PROTECT)
    debe = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    haber = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    concepto = models.CharField(max_length=200, blank=True, default="")
    referencia = models.CharField(max_length=60, blank=True, default="")
    rfc_tercero = models.CharField(max_length=13, blank=True, default="")
    sucursal = models.ForeignKey("personal.Sucursal", on_delete=models.PROTECT, null=True, blank=True,
                                 help_text="Centro de costo")
    comprobantes = models.ManyToManyField(ComprobanteFiscal, through="PolizaComprobante", blank=True)

    class Meta:
        db_table = "poliza_detalles"
        unique_together = [("poliza", "renglon")]
        ordering = ["poliza", "renglon"]
        indexes = [models.Index(fields=["cuenta"], name="poliza_detalles_cuenta_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(debe__gte=0) & Q(haber__gte=0), name="poliza_det_no_negativo"),
            models.CheckConstraint(condition=(Q(debe__gt=0, haber=0) | Q(haber__gt=0, debe=0)),
                                   name="poliza_det_un_lado"),
        ]


class PolizaComprobante(models.Model):
    """CFDI ligado a un renglón de póliza (nodo CompNal de la contabilidad electrónica)."""
    poliza_detalle = models.ForeignKey(PolizaDetalle, on_delete=models.CASCADE)
    comprobante = models.ForeignKey(ComprobanteFiscal, on_delete=models.PROTECT)
    monto = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        db_table = "poliza_comprobantes"
        unique_together = [("poliza_detalle", "comprobante")]
        indexes = [models.Index(fields=["comprobante"], name="poliza_comprobantes_cfdi_idx")]
