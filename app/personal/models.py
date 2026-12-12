"""Modelos de la demo.

Sigue el diseño de docs/arquitectura-v0.3.md (sección 2) en versión reducida:
las checadas y los registros de reloj solo se insertan; las decisiones del
supervisor se guardan aparte, sin borrar la evidencia original.
"""
import hashlib
import json
from datetime import timedelta

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.utils import timezone


# --------------------------------------------------------------- Organización
class Sucursal(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    direccion = models.CharField(max_length=200, blank=True)
    lat = models.FloatField()
    lng = models.FloatField()
    radio_m = models.PositiveIntegerField(default=150, help_text="Geocerca circular en metros")

    class Meta:
        verbose_name_plural = "sucursales"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class SitioCampo(models.Model):
    """Obra, cliente o ruta donde checa el personal de campo."""
    nombre = models.CharField(max_length=80, unique=True)
    lat = models.FloatField()
    lng = models.FloatField()
    radio_m = models.PositiveIntegerField(default=200)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "sitio de campo"
        verbose_name_plural = "sitios de campo"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Departamento(models.Model):
    nombre = models.CharField(max_length=80, unique=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Puesto(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    departamento = models.ForeignKey(Departamento, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Horario(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    hora_entrada = models.TimeField()
    hora_salida = models.TimeField()
    minutos_comida = models.PositiveIntegerField(default=60)
    tolerancia_min = models.PositiveIntegerField(default=10)
    # 0 = lunes ... 6 = domingo, separados por coma
    dias_laborales = models.CharField(max_length=20, default="0,1,2,3,4,5",
                                      help_text="0=lunes … 6=domingo, separados por coma")

    def __str__(self):
        return self.nombre

    def es_laboral(self, fecha):
        return str(fecha.weekday()) in self.dias_laborales.split(",")

    @property
    def horas_jornada(self):
        ent = self.hora_entrada.hour * 60 + self.hora_entrada.minute
        sal = self.hora_salida.hour * 60 + self.hora_salida.minute
        return max((sal - ent - self.minutos_comida) / 60, 1)


class DiaFestivo(models.Model):
    fecha = models.DateField(unique=True)
    descripcion = models.CharField(max_length=120)
    obligatorio_lft = models.BooleanField(default=True)

    class Meta:
        verbose_name = "día festivo"
        verbose_name_plural = "días festivos"
        ordering = ["fecha"]

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} {self.descripcion}"


# ------------------------------------------------------------------ Expediente
class SecuenciaID(models.Model):
    """Formato del ID de empleado. Se bloquea la fila al asignar (select_for_update)."""
    prefijo = models.CharField(max_length=10, default="EMP")
    separador = models.CharField(max_length=2, default="-", blank=True)
    relleno = models.PositiveSmallIntegerField(default=3)
    siguiente = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "secuencia de ID"
        verbose_name_plural = "secuencia de ID"

    def __str__(self):
        return f"{self.prefijo}{self.separador}{str(self.siguiente).zfill(self.relleno)}"

    @classmethod
    def asignar(cls):
        """Devuelve el siguiente ID. Debe llamarse dentro de transaction.atomic()."""
        seq = cls.objects.select_for_update().order_by("id").first()
        if seq is None:
            seq = cls.objects.create()
            seq = cls.objects.select_for_update().get(pk=seq.pk)
        numero = f"{seq.prefijo}{seq.separador}{str(seq.siguiente).zfill(seq.relleno)}"
        seq.siguiente += 1
        seq.save(update_fields=["siguiente"])
        return numero


class Empleado(models.Model):
    MODALIDADES = [("SUCURSAL", "Sucursal"), ("CAMPO", "Campo (WhatsApp)"), ("MIXTO", "Mixto")]
    ESTATUS = [("ACTIVO", "Activo"), ("BAJA", "Baja")]
    ESQUEMAS = [("SEMANAL", "Semanal"), ("QUINCENAL", "Quincenal")]
    TIPO_MONTO = [("PORCENTAJE", "Porcentaje"), ("MONTO", "Monto fijo")]
    TIPOS_CONTRATO = [("01", "01 Tiempo indeterminado"), ("02", "02 Obra determinada"), ("03", "03 Tiempo determinado"),
                      ("04", "04 Por temporada"), ("05", "05 Sujeto a prueba"), ("06", "06 Capacitación inicial"),
                      ("09", "09 Sin relación de trabajo"), ("10", "10 Jubilación/pensión"), ("99", "99 Otro")]
    TIPOS_REGIMEN = [("02", "02 Sueldos"), ("03", "03 Jubilados"), ("09", "09 Asimilados honorarios"),
                     ("99", "99 Otro")]
    TIPOS_JORNADA = [("01", "01 Diurna"), ("02", "02 Nocturna"), ("03", "03 Mixta"), ("04", "04 Por hora"),
                     ("05", "05 Reducida"), ("06", "06 Continuada"), ("07", "07 Partida"), ("08", "08 Por turnos"),
                     ("99", "99 Otra")]
    RIESGOS_PUESTO = [("1", "Clase I"), ("2", "Clase II"), ("3", "Clase III"), ("4", "Clase IV"), ("5", "Clase V")]
    ZONAS_SALARIO = [("GENERAL", "Resto del país"), ("FRONTERA", "Zona libre de la frontera norte")]

    numero = models.CharField("ID de empleado", max_length=20, unique=True, editable=False)
    nombre = models.CharField(max_length=80)
    apellidos = models.CharField(max_length=120)
    curp = models.CharField("CURP", max_length=18, blank=True)
    rfc = models.CharField("RFC", max_length=13, blank=True)
    nss = models.CharField("NSS", max_length=11, blank=True)
    fecha_nacimiento = models.DateField(null=True, blank=True)
    telefono_whatsapp = models.CharField(max_length=16, blank=True, help_text="Formato E.164, ej. +528100000000")
    email = models.EmailField(blank=True)
    contpaqi_codigo = models.PositiveIntegerField("Código CONTPAQi", null=True, blank=True, unique=True)
    pin_reloj = models.PositiveIntegerField("PIN en relojes ZK", null=True, blank=True, unique=True)
    pin_kiosco = models.CharField("PIN kiosco (hash)", max_length=128, blank=True)
    modalidad = models.CharField(max_length=10, choices=MODALIDADES, default="SUCURSAL")
    sucursal = models.ForeignKey(Sucursal, on_delete=models.PROTECT, null=True, blank=True)
    sitio_campo = models.ForeignKey(SitioCampo, on_delete=models.SET_NULL, null=True, blank=True,
                                    verbose_name="sitio de campo asignado")
    departamento = models.ForeignKey(Departamento, on_delete=models.PROTECT, null=True, blank=True)
    puesto = models.ForeignKey(Puesto, on_delete=models.PROTECT, null=True, blank=True)
    horario = models.ForeignKey(Horario, on_delete=models.PROTECT, null=True, blank=True)
    supervisor = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="equipo")
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    salario_diario = models.DecimalField(max_digits=10, decimal_places=2)
    # Parámetros de nómina. CONTPAQi calcula ISR e IMSS oficiales: aquí solo son referencia para revisar.
    sdi = models.DecimalField("Salario diario integrado (SDI)", max_digits=10, decimal_places=2, null=True, blank=True)
    esquema_pago = models.CharField("Esquema de pago", max_length=10, choices=ESQUEMAS, default="QUINCENAL")
    isr_tipo = models.CharField("Retención ISR (tipo)", max_length=10, choices=TIPO_MONTO, blank=True)
    isr_valor = models.DecimalField("Retención ISR de referencia", max_digits=10, decimal_places=2, null=True, blank=True,
                                    help_text="Porcentaje o monto por periodo de pago. Referencia: el oficial lo calcula CONTPAQi")
    imss_cuota = models.DecimalField("Cuota obrera IMSS de referencia", max_digits=10, decimal_places=2, null=True, blank=True,
                                     help_text="Monto por periodo de pago. Referencia: el oficial lo calcula CONTPAQi")
    caja_ahorro_tipo = models.CharField("Caja de ahorro (tipo)", max_length=10, choices=TIPO_MONTO, blank=True)
    caja_ahorro_valor = models.DecimalField("Aportación a caja de ahorro", max_digits=10, decimal_places=2, null=True,
                                            blank=True, help_text="Porcentaje del sueldo o monto por periodo de pago")
    fecha_ingreso = models.DateField()
    fecha_antiguedad = models.DateField(null=True, blank=True,
                                        help_text="Si difiere del ingreso (recontratación o sustitución patronal)")
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="ACTIVO")
    creado_en = models.DateTimeField(auto_now_add=True)

    # ---- Datos fiscales para CFDI 4.0 + Complemento de Nómina 1.2 (catálogos del SAT)
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, null=True, blank=True,
                                related_name="empleados", help_text="Empresa patrón (RFC que timbra su nómina)")
    nombre_fiscal = models.CharField(max_length=254, blank=True, default="",
                                     help_text="Tal como aparece en la Constancia de Situación Fiscal")
    codigo_postal_fiscal = models.CharField("CP fiscal", max_length=5, blank=True, default="",
                                            validators=[RegexValidator(r"^\d{5}$", "5 dígitos")])
    regimen_fiscal = models.CharField(max_length=3, default="605", help_text="c_RegimenFiscal: 605 Sueldos y salarios")
    tipo_contrato = models.CharField(max_length=2, choices=TIPOS_CONTRATO, default="01")
    tipo_regimen = models.CharField(max_length=2, choices=TIPOS_REGIMEN, default="02")
    tipo_jornada = models.CharField(max_length=2, choices=TIPOS_JORNADA, default="01")
    sindicalizado = models.BooleanField(default=False)
    riesgo_puesto = models.CharField(max_length=1, choices=RIESGOS_PUESTO, blank=True, default="",
                                     help_text="Vacío = el de la empresa")
    entidad_federativa = models.CharField("Entidad (c_Estado)", max_length=3, blank=True, default="",
                                          help_text="Donde presta el servicio, ej. NLE")
    zona_salario = models.CharField(max_length=8, choices=ZONAS_SALARIO, default="GENERAL")
    factor_integracion = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True,
                                             help_text="Vacío = se calcula por antigüedad y prestaciones de la empresa")
    sdi_manual = models.BooleanField("SDI fijo a mano", default=False,
                                     help_text="Si está marcado, se usa el SDI capturado y no el calculado")
    banco_sat = models.CharField("Banco (c_Banco)", max_length=3, blank=True, default="")
    cuenta_bancaria = models.CharField(max_length=20, blank=True, default="")
    clabe = models.CharField("CLABE", max_length=18, blank=True, default="",
                             validators=[RegexValidator(r"^\d{18}$", "18 dígitos")])

    class Meta:
        ordering = ["numero"]

    @property
    def periodicidad_sat(self):
        """c_PeriodicidadPago: 02 semanal, 04 quincenal."""
        return "02" if self.esquema_pago == "SEMANAL" else "04"

    def __str__(self):
        return f"{self.numero} · {self.nombre_completo}"

    @property
    def nombre_completo(self):
        return f"{self.nombre} {self.apellidos}".strip()

    @property
    def iniciales(self):
        partes = (self.nombre + " " + self.apellidos).split()
        return "".join(p[0] for p in partes[:2]).upper()

    @property
    def inicio_antiguedad(self):
        return self.fecha_antiguedad or self.fecha_ingreso

    def save(self, *args, **kwargs):
        if not self.numero:
            with transaction.atomic():
                self.numero = SecuenciaID.asignar()
                super().save(*args, **kwargs)
                Movimiento.objects.create(empleado=self, tipo="ALTA", fecha=self.fecha_ingreso,
                                          detalle={"puesto": str(self.puesto or ""),
                                                   "salario_diario": str(self.salario_diario)})
            return
        super().save(*args, **kwargs)


class Prestamo(models.Model):
    """Préstamo al empleado. El descuento de cada periodo se propone en la prenómina (sin pasar del saldo)."""
    ESTATUS = [("ACTIVO", "Vigente"), ("LIQUIDADO", "Liquidado"), ("CANCELADO", "Cancelado")]
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="prestamos")
    concepto = models.CharField(max_length=80, default="Préstamo personal")
    monto_original = models.DecimalField(max_digits=10, decimal_places=2)
    saldo = models.DecimalField("Saldo pendiente", max_digits=10, decimal_places=2)
    descuento_periodo = models.DecimalField("Descuento por periodo", max_digits=10, decimal_places=2)
    fecha_otorgado = models.DateField(null=True, blank=True)
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="ACTIVO")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "préstamo"
        ordering = ["empleado__numero", "-creado_en"]

    def __str__(self):
        return f"{self.empleado.numero} {self.concepto} saldo ${self.saldo}"


class Movimiento(models.Model):
    TIPOS = [("ALTA", "Alta"), ("CAMBIO_PUESTO", "Cambio de puesto"), ("AUMENTO", "Aumento"),
             ("CAMBIO_HORARIO", "Cambio de horario"), ("CAMBIO_SUCURSAL", "Cambio de sucursal"),
             ("BAJA", "Baja"), ("REINGRESO", "Reingreso")]
    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE, related_name="movimientos")
    tipo = models.CharField(max_length=20, choices=TIPOS)
    fecha = models.DateField()
    detalle = models.JSONField(default=dict, blank=True)
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-id"]


class LoteImportacion(models.Model):
    ESTATUS = [("VISTA_PREVIA", "Vista previa"), ("CONFIRMADO", "Confirmado"), ("CANCELADO", "Cancelado")]
    archivo_nombre = models.CharField(max_length=200)
    sha256 = models.CharField(max_length=64)
    mapeo = models.JSONField(default=dict)
    columnas_ignoradas = models.JSONField(default=list)
    filas = models.JSONField(default=list, help_text="Filas normalizadas con sus errores y advertencias")
    filas_ok = models.PositiveIntegerField(default=0)
    filas_error = models.PositiveIntegerField(default=0)
    estatus = models.CharField(max_length=15, choices=ESTATUS, default="VISTA_PREVIA")
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "lote de importación"
        verbose_name_plural = "lotes de importación"
        ordering = ["-creado_en"]


# ------------------------------------------------------------------ Asistencia
class RelojZK(models.Model):
    sucursal = models.ForeignKey(Sucursal, on_delete=models.PROTECT, related_name="relojes")
    numero_serie = models.CharField(max_length=40, unique=True)
    modelo = models.CharField(max_length=40, blank=True)
    forma = models.CharField(max_length=10, choices=[("ADMS", "Push ADMS"), ("AGENTE", "Agente pyzk"),
                                                     ("USB", "Archivo USB")], default="ADMS")
    ultima_conexion = models.DateTimeField(null=True, blank=True)
    desfase_seg = models.IntegerField(default=0)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "reloj ZKTeco"
        verbose_name_plural = "relojes ZKTeco"

    def __str__(self):
        return f"{self.numero_serie} ({self.sucursal})"


class RegistroReloj(models.Model):
    """Línea original tal como la mandó el reloj. Evidencia; nunca se modifica."""
    ESTATUS = [("PROCESADO", "Procesado"), ("DUPLICADO", "Duplicado"), ("SIN_ASIGNAR", "Sin asignar")]
    reloj = models.ForeignKey(RelojZK, on_delete=models.PROTECT, related_name="registros")
    pin = models.CharField(max_length=20)
    hora_reloj = models.DateTimeField()
    estado_reloj = models.CharField(max_length=4, blank=True)
    verificacion = models.CharField(max_length=12, blank=True)
    linea_original = models.TextField()
    recibido_en = models.DateTimeField(default=timezone.now)
    estatus = models.CharField(max_length=12, choices=ESTATUS)

    class Meta:
        verbose_name = "registro de reloj"
        verbose_name_plural = "registros de reloj"
        ordering = ["-recibido_en"]


class EnlaceChecada(models.Model):
    """Enlace de un solo uso que manda el bot de WhatsApp. Vence en 2 minutos."""
    empleado = models.ForeignKey(Empleado, on_delete=models.CASCADE)
    tipo = models.CharField(max_length=20)
    token = models.CharField(max_length=64, unique=True)
    creado_en = models.DateTimeField(default=timezone.now)
    expira_en = models.DateTimeField()
    usado_en = models.DateTimeField(null=True, blank=True)

    @property
    def vigente(self):
        return self.usado_en is None and timezone.now() <= self.expira_en


class Checada(models.Model):
    TIPOS = [("ENTRADA", "Entrada"), ("SALIDA_COMIDA", "Salida a comer"),
             ("REGRESO_COMIDA", "Regreso de comer"), ("SALIDA", "Salida")]
    CANALES = [("RELOJ_ZK", "Reloj ZKTeco"), ("WHATSAPP", "WhatsApp"), ("WEB", "Kiosco web"),
               ("PANEL_RH", "Panel RH")]
    ESTATUS = [("VALIDA", "Válida"), ("PENDIENTE", "Pendiente de autorización"), ("RECHAZADA", "Rechazada")]

    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="checadas")
    tipo = models.CharField(max_length=20, choices=TIPOS)
    canal = models.CharField(max_length=10, choices=CANALES)
    ocurrida_en = models.DateTimeField(help_text="Hora oficial: la del reloj en sucursal, la del servidor en campo")
    hora_reloj = models.DateTimeField(null=True, blank=True)
    hora_servidor = models.DateTimeField(default=timezone.now)
    reloj = models.ForeignKey(RelojZK, on_delete=models.PROTECT, null=True, blank=True)
    registro_reloj = models.OneToOneField(RegistroReloj, on_delete=models.PROTECT, null=True, blank=True)
    metodo = models.CharField(max_length=12, blank=True, help_text="HUELLA, CONTRASEÑA, TARJETA, SELFIE, PIN")
    sucursal = models.ForeignKey(Sucursal, on_delete=models.PROTECT, null=True, blank=True)
    sitio = models.ForeignKey(SitioCampo, on_delete=models.PROTECT, null=True, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    precision_m = models.FloatField(null=True, blank=True)
    distancia_m = models.FloatField(null=True, blank=True)
    dentro_geocerca = models.BooleanField(null=True)
    foto = models.ImageField(upload_to="selfies/%Y/%m/", null=True, blank=True)
    foto_sha256 = models.CharField(max_length=64, blank=True)
    validaciones = models.JSONField(default=dict, blank=True)
    motivo_empleado = models.CharField(max_length=200, blank=True)
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="VALIDA")
    folio = models.CharField(max_length=8, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True)
    hash = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-ocurrida_en"]
        indexes = [models.Index(fields=["empleado", "ocurrida_en"])]

    def __str__(self):
        return f"{self.empleado.numero} {self.get_tipo_display()} {timezone.localtime(self.ocurrida_en):%d/%m %H:%M}"

    def save(self, *args, **kwargs):
        if not self.pk:
            ultimo = Checada.objects.order_by("-id").values_list("hash", flat=True).first() or ""
            self.prev_hash = ultimo
            datos = json.dumps({
                "e": self.empleado.numero, "t": self.tipo, "c": self.canal,
                "o": self.ocurrida_en.isoformat(), "lat": self.lat, "lng": self.lng,
                "f": self.foto_sha256, "prev": ultimo,
            }, sort_keys=True)
            self.hash = hashlib.sha256(datos.encode()).hexdigest()
            if not self.folio:
                self.folio = self.hash[:4].upper()
        super().save(*args, **kwargs)

    @property
    def motivos_revision(self):
        return self.validaciones.get("motivos", [])


class Revision(models.Model):
    """Decisión del supervisor sobre una checada pendiente."""
    checada = models.OneToOneField(Checada, on_delete=models.PROTECT, related_name="revision")
    decision = models.CharField(max_length=10, choices=[("APROBADA", "Aprobada"), ("RECHAZADA", "Rechazada")])
    comentario = models.CharField(max_length=300, blank=True)
    revisado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    decidido_en = models.DateTimeField(default=timezone.now)


class SolicitudHorasExtra(models.Model):
    ESTATUS = [("PENDIENTE", "Pendiente"), ("APROBADA", "Aprobada"), ("RECHAZADA", "Rechazada")]
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="horas_extra")
    fecha = models.DateField()
    horas_solicitadas = models.DecimalField(max_digits=4, decimal_places=2)
    motivo = models.CharField(max_length=200)
    origen = models.CharField(max_length=12, choices=[("WHATSAPP", "WhatsApp"), ("RELOJ", "Reloj"),
                                                      ("SUPERVISOR", "Supervisor")], default="RELOJ")
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="PENDIENTE")
    horas_aprobadas = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    comentario = models.CharField(max_length=300, blank=True)
    decidido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    decidido_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "solicitud de horas extra"
        verbose_name_plural = "solicitudes de horas extra"
        ordering = ["-fecha"]


# ------------------------------------------------------------------- Ausencias
class Ausencia(models.Model):
    TIPOS = [("VAC", "Vacaciones"), ("PCG", "Permiso con goce"), ("PSG", "Permiso sin goce"),
             ("INC", "Incapacidad IMSS")]
    ESTATUS = [("PENDIENTE", "Pendiente"), ("APROBADA", "Aprobada"), ("RECHAZADA", "Rechazada")]
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="ausencias")
    tipo = models.CharField(max_length=3, choices=TIPOS)
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    motivo = models.CharField(max_length=200, blank=True)
    folio_incapacidad = models.CharField(max_length=20, blank=True)
    estatus = models.CharField(max_length=10, choices=ESTATUS, default="PENDIENTE")
    decidido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_inicio"]

    def dias_laborales(self):
        """Días laborales del horario del empleado dentro del rango (los festivos no cuentan)."""
        festivos = set(DiaFestivo.objects.filter(fecha__range=(self.fecha_inicio, self.fecha_fin))
                       .values_list("fecha", flat=True))
        n, d = 0, self.fecha_inicio
        while d <= self.fecha_fin:
            if (self.empleado.horario is None or self.empleado.horario.es_laboral(d)) and d not in festivos:
                n += 1
            d += timedelta(days=1)
        return n


# --------------------------------------------------------------------- Nómina
class PeriodoNomina(models.Model):
    ESTATUS = [("ABIERTO", "Abierto"), ("CALCULADO", "Calculado"), ("AUTORIZADO", "Autorizado y contabilizado"),
               ("TIMBRADO", "Timbrado en Zada"), ("CERRADO_EXTERNO", "Cerrado - Enviado a Timbrado Externo"),
               ("PAGADO", "Pagado")]
    EDITABLES = ("ABIERTO", "CALCULADO")
    MODALIDADES = [("NATIVA", "Timbrar en Zada ERP"), ("HIBRIDA", "Exportar a CONTPAQi y timbrar allá")]
    PERIODICIDADES = [("02", "Semanal"), ("04", "Quincenal")]
    ejercicio = models.PositiveIntegerField()
    numero = models.PositiveIntegerField()
    tipo = models.CharField(max_length=2, default="04", help_text="Tipo de periodo CONTPAQi: 04 = quincenal")
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    estatus = models.CharField(max_length=16, choices=ESTATUS, default="ABIERTO")
    empresa = models.ForeignKey("empresas.Empresa", on_delete=models.PROTECT, null=True, blank=True,
                                related_name="periodos_nomina", help_text="Vacío = todos los empleados (demo)")
    periodicidad = models.CharField(max_length=2, choices=PERIODICIDADES, default="04",
                                    help_text="c_PeriodicidadPago del SAT")
    tipo_nomina = models.CharField(max_length=1, choices=[("O", "Ordinaria"), ("E", "Extraordinaria")], default="O")
    fecha_pago = models.DateField(null=True, blank=True, help_text="Vacío = último día del periodo")
    modalidad_cierre = models.CharField(max_length=8, choices=MODALIDADES, blank=True, default="")
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    cerrado_en = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveSmallIntegerField(default=0, help_text="Sube cada vez que se reabre y se reversa")

    class Meta:
        verbose_name = "periodo de nómina"
        verbose_name_plural = "periodos de nómina"
        unique_together = [("ejercicio", "numero", "tipo")]
        ordering = ["-fecha_inicio"]

    def __str__(self):
        return (f"N {self.numero:02d} {self.tipo} {self.get_periodicidad_display()} {self.ejercicio} "
                f"({self.fecha_inicio:%d/%m} al {self.fecha_fin:%d/%m})")

    @property
    def dias(self):
        return (self.fecha_fin - self.fecha_inicio).days + 1

    @property
    def dias_base(self):
        """Días que se pagan: 15 por quincena (como CONTPAQi) o los días naturales del periodo semanal."""
        return 15 if self.periodicidad == "04" else self.dias

    @property
    def editable(self):
        return self.estatus in self.EDITABLES

    @property
    def fecha_de_pago(self):
        return self.fecha_pago or self.fecha_fin


class ConceptoCONTPAQi(models.Model):
    """Traduce cada concepto del módulo al de CONTPAQi (contpaqi_concept_map)."""
    clave_interna = models.CharField(max_length=30, unique=True)
    archivo = models.CharField(max_length=5, choices=[("DYH", "Días y horas"), ("PDO", "Percepciones y deducciones")])
    numero = models.CharField(max_length=6)
    nombre = models.CharField(max_length=80)
    modo = models.CharField(max_length=8, choices=[("VALOR", "Por valor"), ("IMPORTE", "Por importe")])
    confirmado = models.BooleanField(default=False, help_text="Número tomado del catálogo real de CONTPAQi")

    class Meta:
        verbose_name = "concepto CONTPAQi"
        verbose_name_plural = "conceptos CONTPAQi"
        ordering = ["archivo", "numero"]

    def __str__(self):
        return f"{self.numero} {self.nombre}"


class Prenomina(models.Model):
    periodo = models.ForeignKey(PeriodoNomina, on_delete=models.CASCADE, related_name="prenominas")
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT)
    salario_diario = models.DecimalField(max_digits=10, decimal_places=2)
    dias_pago = models.DecimalField(max_digits=6, decimal_places=3)
    faltas = models.PositiveIntegerField(default=0)
    dias_vacaciones = models.PositiveIntegerField(default=0)
    dias_incapacidad = models.PositiveIntegerField(default=0)
    dias_permiso_sin_goce = models.PositiveIntegerField(default=0)
    retardos = models.PositiveIntegerField(default=0)
    horas_extra_dobles = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    horas_extra_triples = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    domingos = models.PositiveIntegerField(default=0)
    descansos_laborados = models.PositiveIntegerField(default=0)
    festivos_laborados = models.PositiveIntegerField(default=0)
    total_percepciones = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_deducciones = models.DecimalField("Deducciones", max_digits=12, decimal_places=2, default=0)
    calculado_en = models.DateTimeField(auto_now=True)
    # ---- Resultado fiscal (nomina_fiscal)
    total_otros_pagos = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_gravado = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total_exento = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    factor_integracion = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)
    sdi = models.DecimalField("SDI", max_digits=10, decimal_places=2, null=True, blank=True)
    sbc = models.DecimalField("SBC", max_digits=10, decimal_places=2, null=True, blank=True)
    dias_cotizados = models.DecimalField(max_digits=6, decimal_places=3, default=0)
    isr_tarifa = models.DecimalField("ISR según tarifa", max_digits=12, decimal_places=2, default=0)
    subsidio_causado = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    isr_retenido = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    imss_obrero = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    imss_patronal = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Sin INFONAVIT")
    infonavit_patronal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    desglose_imss = models.JSONField(default=dict, blank=True)
    ajuste_neto = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    neto = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notas_fiscales = models.JSONField(default=list, blank=True)

    class Meta:
        unique_together = [("periodo", "empleado")]
        ordering = ["empleado__numero"]


class PrenominaLinea(models.Model):
    prenomina = models.ForeignKey(Prenomina, on_delete=models.CASCADE, related_name="lineas")
    tipo = models.CharField(max_length=1, choices=[("P", "Percepción"), ("D", "Deducción"), ("O", "Otro pago")],
                            default="P")
    concepto = models.CharField(max_length=40)
    clave_concepto = models.CharField(max_length=30, blank=True, default="",
                                      help_text="Clave interna del catálogo conceptos_nomina (lleva la clave SAT)")
    importe_gravado = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    importe_exento = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    detalle = models.CharField(max_length=120, blank=True)
    cantidad = models.DecimalField(max_digits=8, decimal_places=3, default=0)
    unidad = models.CharField(max_length=10, blank=True)
    importe = models.DecimalField(max_digits=12, decimal_places=2)
    origen = models.CharField(max_length=200, blank=True, help_text="De dónde sale la cifra (fechas, folios)")


class KioscoRegistrado(models.Model):
    """PC autorizada para el checado web (sin IP fija: se registra por token)."""
    sucursal = models.ForeignKey(Sucursal, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=60)
    token = models.CharField(max_length=64, unique=True)
    activo = models.BooleanField(default=True)
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "kiosco registrado"
        verbose_name_plural = "kioscos registrados"
