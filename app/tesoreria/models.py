"""Bancos y tesorería: cuentas, libro auxiliar único, extractos y conciliación.

Mismo esquema que docs/tesoreria/esquema.sql (db_table idénticos). Los montos
son siempre positivos; el sentido lo da `tipo`. Cada cuenta pertenece a una
empresa (RFC) y sus movimientos heredan esa empresa.
"""
import hashlib
import re
import unicodedata
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

from contabilidad.models import CategoriaMovimiento, ComprobanteFiscal, CuentaContable, Poliza

CERO = Decimal("0.00")


class CuentaBancaria(models.Model):
    TIPOS = [("BANCO", "Cuenta bancaria"), ("CAJA_CHICA", "Caja chica"), ("TARJETA", "Tarjeta"),
             ("INVERSION", "Inversión")]
    BANCOS = [("", "—"), ("BBVA", "BBVA"), ("BANORTE", "Banorte"), ("SANTANDER", "Santander"),
              ("BANAMEX", "Banamex"), ("HSBC", "HSBC"), ("SCOTIABANK", "Scotiabank"), ("BANBAJIO", "BanBajío"),
              ("INBURSA", "Inbursa"), ("AFIRME", "Afirme"), ("OTRO", "Otro")]

    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="cuentas_bancarias")
    nombre = models.CharField(max_length=80, help_text='Ej. "BBVA Operativa", "Caja chica Apodaca"')
    tipo = models.CharField(max_length=12, choices=TIPOS)
    banco = models.CharField(max_length=20, choices=BANCOS, blank=True, default="")
    clave_banco_sat = models.CharField(max_length=3, blank=True, default="",
                                       help_text="Catálogo de bancos SAT: 012 BBVA, 072 Banorte, 014 Santander, 002 Banamex")
    numero_cuenta = models.CharField(max_length=20, blank=True, default="")
    clabe = models.CharField(max_length=18, null=True, blank=True,
                             validators=[RegexValidator(r"^\d{18}$", "La CLABE tiene 18 dígitos")])
    moneda = models.CharField(max_length=3, default="MXN")
    saldo_inicial = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    fecha_saldo_inicial = models.DateField()
    cuenta_contable = models.OneToOneField(CuentaContable, on_delete=models.PROTECT, related_name="cuenta_bancaria")
    sucursal = models.ForeignKey("personal.Sucursal", on_delete=models.PROTECT, null=True, blank=True)
    responsable = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    formato_extracto = models.CharField(max_length=20, blank=True, default="", help_text="Parser: BBVA_CSV, BANORTE_XLSX...")
    limite_caja = models.DecimalField("Fondo fijo", max_digits=14, decimal_places=2, null=True, blank=True)
    color = models.CharField(max_length=9, blank=True, default="")
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "cuentas_bancarias"
        verbose_name = "cuenta bancaria o caja"
        verbose_name_plural = "cuentas bancarias y cajas"
        ordering = ["nombre"]
        unique_together = [("empresa", "nombre")]
        constraints = [models.UniqueConstraint(fields=["clabe"], condition=Q(clabe__isnull=False),
                                               name="cuentas_bancarias_clabe_uq")]

    def __str__(self):
        return self.nombre

    def saldo_libros(self):
        s = (self.movimientos.exclude(estatus="cancelado").filter(fecha__gte=self.fecha_saldo_inicial)
             .aggregate(t=models.Sum("importe_firmado"))["t"])
        return self.saldo_inicial + (s or CERO)

    def saldo_banco(self):
        """Último saldo corrido que reportó el banco (None si sus archivos no lo traen)."""
        return (self.renglones_extracto.exclude(saldo__isnull=True).order_by("-fecha", "-id")
                .values_list("saldo", flat=True).first())


class LoteDispersion(models.Model):
    """Pago de una nómina: desde la nómina aprobada en Zada (o un archivo externo durante la migración)."""
    FUENTES = [("NOMINA", "Nómina aprobada en Zada"), ("ARCHIVO", "Archivo externo")]
    ESTATUS = [("BORRADOR", "Borrador"), ("APROBADO", "Aprobado"), ("PAGADO", "Pagado"), ("CANCELADO", "Cancelado")]
    periodo_nomina = models.ForeignKey("personal.PeriodoNomina", on_delete=models.PROTECT, related_name="dispersiones")
    cuenta_bancaria = models.ForeignKey(CuentaBancaria, on_delete=models.PROTECT)
    fuente = models.CharField(max_length=10, choices=FUENTES)
    archivo_nombre = models.CharField(max_length=255, blank=True, default="")
    archivo_sha256 = models.CharField(max_length=64, null=True, blank=True)
    fecha_pago = models.DateField()
    total = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    empleados = models.PositiveIntegerField(default=0)
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="BORRADOR")
    aprobado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    aprobado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "lotes_dispersion"
        verbose_name = "lote de dispersión de nómina"
        verbose_name_plural = "lotes de dispersión de nómina"
        constraints = [models.UniqueConstraint(fields=["periodo_nomina", "cuenta_bancaria"],
                                               condition=~Q(estatus="CANCELADO"), name="lotes_dispersion_vivo_uq")]


class DetalleDispersion(models.Model):
    lote = models.ForeignKey(LoteDispersion, on_delete=models.CASCADE, related_name="detalles")
    empleado = models.ForeignKey("personal.Empleado", on_delete=models.PROTECT)
    prenomina = models.ForeignKey("personal.Prenomina", on_delete=models.PROTECT, null=True, blank=True)
    neto = models.DecimalField(max_digits=14, decimal_places=2)
    neto_prenomina = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                         help_text="Para mostrar diferencias si el lote viene de archivo")
    descuento_prestamos = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)

    class Meta:
        db_table = "detalle_dispersion"
        unique_together = [("lote", "empleado")]
        constraints = [models.CheckConstraint(condition=Q(neto__gte=0), name="detalle_dispersion_neto_pos")]


class MovimientoTesoreria(models.Model):
    """El libro auxiliar único: todo ingreso o egreso de dinero cae aquí."""
    TIPOS = [("I", "Ingreso"), ("E", "Egreso")]
    OPERACIONES = [("COBRO", "Cobro"), ("PAGO_PROVEEDOR", "Pago a proveedor"), ("GASTO", "Gasto"),
                   ("DISPERSION_NOMINA", "Dispersión de nómina"), ("PRESTAMO_EMPLEADO", "Préstamo a empleado"),
                   ("ABONO_PRESTAMO", "Abono de préstamo"), ("TRASPASO_SALIDA", "Traspaso (sale)"),
                   ("TRASPASO_ENTRADA", "Traspaso (entra)"), ("COMISION_BANCARIA", "Comisión bancaria"),
                   ("INTERES", "Intereses"), ("IMPUESTOS", "Impuestos"), ("AJUSTE", "Ajuste"), ("OTRO", "Otro")]
    ESTATUS = [("pendiente", "Pendiente"), ("en_transito", "En tránsito"), ("conciliado", "Conciliado"),
               ("cancelado", "Cancelado")]

    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="movimientos_tesoreria",
                                editable=False, help_text="La de la cuenta; se llena sola")
    cuenta_bancaria = models.ForeignKey(CuentaBancaria, on_delete=models.PROTECT, related_name="movimientos")
    fecha = models.DateField()
    tipo = models.CharField(max_length=1, choices=TIPOS)
    monto = models.DecimalField(max_digits=14, decimal_places=2)
    importe_firmado = models.GeneratedField(
        expression=models.Case(models.When(tipo="I", then=models.F("monto")), default=-models.F("monto")),
        output_field=models.DecimalField(max_digits=14, decimal_places=2), db_persist=True)
    operacion = models.CharField(max_length=20, choices=OPERACIONES)
    estatus = models.CharField(max_length=12, choices=ESTATUS, default="pendiente")
    categoria = models.ForeignKey(CategoriaMovimiento, on_delete=models.PROTECT, null=True, blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    iva = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    retencion_isr = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    referencia = models.CharField(max_length=60, blank=True, default="", help_text="Folio, referencia SPEI o cheque")
    descripcion = models.CharField(max_length=300, blank=True, default="")
    forma_pago = models.CharField(max_length=2, default="03", help_text="c_FormaPago SAT: 01 efectivo, 02 cheque, 03 transferencia")
    contraparte_nombre = models.CharField(max_length=254, blank=True, default="")
    contraparte_rfc = models.CharField(max_length=13, blank=True, default="")
    contraparte_clabe = models.CharField(max_length=18, blank=True, default="")
    comprobante = models.ForeignKey(ComprobanteFiscal, on_delete=models.PROTECT, null=True, blank=True)
    origen_sistema = models.CharField(max_length=20, default="TESORERIA", help_text="TESORERIA | PERSONAL | ZADA")
    origen_tipo = models.CharField(max_length=40, blank=True, default="")
    origen_id = models.CharField(max_length=64, blank=True, default="")
    lote_dispersion = models.ForeignKey(LoteDispersion, on_delete=models.PROTECT, null=True, blank=True,
                                        related_name="movimientos")
    prestamo = models.ForeignKey("personal.Prestamo", on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="movimientos_tesoreria")
    traspaso_par = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True)
    poliza = models.ForeignKey(Poliza, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")
    clave_idempotencia = models.CharField(max_length=80, unique=True, null=True, blank=True,
                                          help_text="Ej. PERSONAL:lote_dispersion:15; evita registrar dos veces")
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "movimientos_tesoreria"
        verbose_name = "movimiento de tesorería"
        verbose_name_plural = "movimientos de tesorería"
        ordering = ["-fecha", "-id"]
        indexes = [
            models.Index(fields=["cuenta_bancaria", "fecha"], name="mov_cuenta_fecha_idx"),
            models.Index(fields=["empresa", "fecha"], name="mov_empresa_fecha_idx"),
            models.Index(fields=["cuenta_bancaria", "tipo", "monto", "fecha"], name="mov_por_conciliar_idx",
                         condition=Q(estatus__in=["pendiente", "en_transito"])),
            models.Index(fields=["origen_sistema", "origen_tipo", "origen_id"], name="mov_origen_idx"),
            models.Index(fields=["cuenta_bancaria", "referencia"], name="mov_referencia_idx", condition=~Q(referencia="")),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(monto__gt=0), name="mov_monto_positivo"),
            models.CheckConstraint(condition=Q(operacion__in=["TRASPASO_SALIDA", "TRASPASO_ENTRADA"])
                                   | Q(traspaso_par__isnull=True), name="mov_par_solo_traspasos"),
            models.CheckConstraint(condition=~Q(operacion="DISPERSION_NOMINA") | Q(lote_dispersion__isnull=False),
                                   name="mov_dispersion_con_lote"),
        ]

    def save(self, *args, **kwargs):
        # Igual que el trigger de PostgreSQL: el movimiento es de la empresa de su cuenta.
        self.empresa_id = CuentaBancaria.objects.values_list("empresa_id", flat=True).get(pk=self.cuenta_bancaria_id)
        if self.categoria_id and self.categoria.empresa_id != self.empresa_id:
            raise ValidationError("La categoría es de otra empresa.")
        super().save(*args, **kwargs)

    def __str__(self):
        signo = "+" if self.tipo == "I" else "−"
        return f"{self.fecha:%d/%m/%Y} {signo}${self.monto} {self.get_operacion_display()}"


def normalizar_texto(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", s).strip()


class ExtractoBancario(models.Model):
    """Archivo del banco importado. El mismo archivo (sha256) no entra dos veces en la misma cuenta."""
    cuenta_bancaria = models.ForeignKey(CuentaBancaria, on_delete=models.PROTECT, related_name="extractos")
    archivo_nombre = models.CharField(max_length=255)
    archivo_sha256 = models.CharField(max_length=64)
    formato = models.CharField(max_length=20)
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_fin = models.DateField(null=True, blank=True)
    saldo_inicial = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    saldo_final = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    filas_leidas = models.PositiveIntegerField(default=0)
    filas_nuevas = models.PositiveIntegerField(default=0)
    filas_duplicadas = models.PositiveIntegerField(default=0)
    importado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    importado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "extractos_bancarios"
        verbose_name = "estado de cuenta importado"
        verbose_name_plural = "estados de cuenta importados"
        unique_together = [("cuenta_bancaria", "archivo_sha256")]
        ordering = ["-importado_en"]


class DetalleExtracto(models.Model):
    """Renglón del estado de cuenta. `huella` evita duplicados aunque se traslapen periodos."""
    TIPOS = [("C", "Cargo"), ("A", "Abono")]
    ESTATUS = [("sin_cruce", "Sin cruce en Zada"), ("sugerido", "Sugerencia por confirmar"),
               ("conciliado", "Conciliado"), ("ignorado", "Ignorado")]
    extracto = models.ForeignKey(ExtractoBancario, on_delete=models.PROTECT, related_name="renglones")
    cuenta_bancaria = models.ForeignKey(CuentaBancaria, on_delete=models.PROTECT, related_name="renglones_extracto")
    fecha = models.DateField()
    tipo = models.CharField(max_length=1, choices=TIPOS)
    monto = models.DecimalField(max_digits=14, decimal_places=2)
    saldo = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    descripcion = models.CharField(max_length=300, blank=True, default="")
    referencia = models.CharField(max_length=60, blank=True, default="")
    ocurrencia = models.PositiveSmallIntegerField(default=1, help_text="n-ésimo renglón idéntico del mismo día")
    huella = models.CharField(max_length=64)
    estatus = models.CharField(max_length=12, choices=ESTATUS, default="sin_cruce")
    datos_originales = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "detalle_extracto"
        ordering = ["fecha", "id"]
        unique_together = [("cuenta_bancaria", "huella")]
        indexes = [
            models.Index(fields=["cuenta_bancaria", "tipo", "monto", "fecha"], name="det_ext_por_conciliar_idx",
                         condition=Q(estatus__in=["sin_cruce", "sugerido"])),
            models.Index(fields=["extracto"], name="det_ext_extracto_idx"),
        ]
        constraints = [models.CheckConstraint(condition=Q(monto__gt=0), name="det_ext_monto_positivo")]

    @staticmethod
    def calcular_huella(cuenta_id, fecha, tipo, monto, saldo, referencia, descripcion, ocurrencia):
        """Mismos datos normalizados → misma huella, sin importar el archivo del que vengan.

        El saldo corrido (si el banco lo da) distingue dos cargos idénticos del mismo día;
        si no lo da, `ocurrencia` numera los renglones repetidos dentro del día.
        """
        partes = [str(cuenta_id), fecha.isoformat(), tipo, f"{Decimal(monto):.2f}",
                  "" if saldo is None else f"{Decimal(saldo):.2f}", normalizar_texto(referencia),
                  normalizar_texto(descripcion), str(ocurrencia)]
        return hashlib.sha256("|".join(partes).encode()).hexdigest()


class Conciliacion(models.Model):
    """Grupo que cruza renglones del banco con movimientos del libro (1:1, N:1 o 1:N)."""
    NIVELES = [(0, "Manual"), (1, "Exacto"), (2, "Probable"), (3, "Agrupado")]
    ESTATUS = [("sugerida", "Sugerida"), ("confirmada", "Confirmada"), ("rechazada", "Rechazada"),
               ("deshecha", "Deshecha")]
    cuenta_bancaria = models.ForeignKey(CuentaBancaria, on_delete=models.PROTECT, related_name="conciliaciones")
    nivel = models.PositiveSmallIntegerField(choices=NIVELES)
    confianza = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("100"))
    estatus = models.CharField(max_length=12, choices=ESTATUS, default="sugerida")
    total_banco = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    total_libros = models.DecimalField(max_digits=14, decimal_places=2, default=CERO)
    motivo = models.CharField(max_length=200, blank=True, default="",
                              help_text='Ej. "Monto exacto, 2 días hábiles de diferencia"')
    sugerida_en = models.DateTimeField(auto_now_add=True)
    confirmada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    confirmada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "conciliaciones"
        verbose_name = "conciliación"
        verbose_name_plural = "conciliaciones"
        indexes = [models.Index(fields=["cuenta_bancaria", "estatus"], name="conciliaciones_estatus_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(nivel__lte=3), name="conciliacion_nivel_rango"),
            models.CheckConstraint(condition=~Q(estatus="confirmada") | Q(total_banco=models.F("total_libros")),
                                   name="conciliacion_confirmada_cuadra"),
        ]

    @property
    def vigente(self):
        return self.estatus in ("sugerida", "confirmada")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Igual que el trigger de PostgreSQL: la partida sabe si su grupo sigue vigente.
        self.partidas.exclude(vigente=self.vigente).update(vigente=self.vigente)


class ConciliacionPartida(models.Model):
    conciliacion = models.ForeignKey(Conciliacion, on_delete=models.CASCADE, related_name="partidas")
    detalle_extracto = models.ForeignKey(DetalleExtracto, on_delete=models.PROTECT, null=True, blank=True,
                                         related_name="partidas")
    movimiento = models.ForeignKey(MovimientoTesoreria, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="partidas")
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    vigente = models.BooleanField(default=True)

    class Meta:
        db_table = "conciliacion_partidas"
        indexes = [models.Index(fields=["conciliacion"], name="conc_part_conc_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(importe__gt=0), name="conc_part_importe_positivo"),
            models.CheckConstraint(
                condition=(Q(detalle_extracto__isnull=False, movimiento__isnull=True)
                           | Q(detalle_extracto__isnull=True, movimiento__isnull=False)),
                name="conc_part_un_lado"),
            models.UniqueConstraint(fields=["detalle_extracto"], name="conc_part_extracto_uq",
                                    condition=Q(vigente=True, detalle_extracto__isnull=False)),
            models.UniqueConstraint(fields=["movimiento"], name="conc_part_mov_uq",
                                    condition=Q(vigente=True, movimiento__isnull=False)),
        ]


class EventoIntegracion(models.Model):
    """Bandeja de entrada de eventos de Zada y de Personal. La clave evita procesar dos veces."""
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, related_name="eventos_integracion")
    ESTATUS = [("RECIBIDO", "Recibido"), ("PROCESADO", "Procesado"), ("ERROR", "Error"), ("IGNORADO", "Ignorado")]
    clave_idempotencia = models.CharField(max_length=80, unique=True, help_text="Ej. ZADA:venta:F-1023:cobro:1")
    sistema_origen = models.CharField(max_length=20)
    evento = models.CharField(max_length=40, help_text="COBRO_VENTA, PAGO_COMPRA, NOMINA_AUTORIZADA, NOMINA_PAGADA...")
    payload = models.JSONField()
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="RECIBIDO")
    error = models.TextField(blank=True, default="")
    movimiento = models.ForeignKey(MovimientoTesoreria, on_delete=models.SET_NULL, null=True, blank=True)
    poliza = models.ForeignKey(Poliza, on_delete=models.SET_NULL, null=True, blank=True)
    recibido_en = models.DateTimeField(auto_now_add=True)
    procesado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "eventos_integracion"
        verbose_name = "evento de integración"
        verbose_name_plural = "eventos de integración"
        indexes = [models.Index(fields=["recibido_en"], name="eventos_pendientes_idx",
                                condition=Q(estatus__in=["RECIBIDO", "ERROR"]))]
