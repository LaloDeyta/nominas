"""Recepción de checadas: relojes ZKTeco (push ADMS o archivo USB), WhatsApp y kiosco web."""
import base64
import hashlib
import re
import secrets
from datetime import datetime, timedelta

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import Checada, EnlaceChecada, Empleado, RegistroReloj
from . import parametros as P
from .geo import distancia_m

SECUENCIA = ["ENTRADA", "SALIDA_COMIDA", "REGRESO_COMIDA", "SALIDA"]
VERIFICACION_ZK = {"0": "CONTRASEÑA", "1": "HUELLA", "2": "TARJETA", "4": "TARJETA", "15": "ROSTRO"}
LINEA_ZK = re.compile(r"^\s*(\d+)\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)\s*(.*)$")
PALABRAS_WA = {
    "entrada": "ENTRADA", "hola": None, "comida": "SALIDA_COMIDA", "comer": "SALIDA_COMIDA",
    "regreso": "REGRESO_COMIDA", "salida": "SALIDA",
}


def checadas_del_dia(empleado, momento):
    local = timezone.localtime(momento)
    inicio = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return Checada.objects.filter(empleado=empleado, ocurrida_en__gte=inicio,
                                  ocurrida_en__lt=inicio + timedelta(days=1)).exclude(estatus="RECHAZADA")


def siguiente_tipo(empleado, momento):
    """Deduce el tipo por la secuencia del día (los empleados no siempre presionan la tecla correcta)."""
    previas = checadas_del_dia(empleado, momento).filter(ocurrida_en__lt=momento).count()
    secuencia = SECUENCIA if (empleado.horario is None or empleado.horario.minutos_comida) else ["ENTRADA", "SALIDA"]
    if previas < len(secuencia):
        return secuencia[previas], False
    return "SALIDA", True  # más marcas de las esperadas: a revisión


# ---------------------------------------------------------------- Relojes ZK
def procesar_lineas_reloj(reloj, texto, recibido_en=None):
    """Procesa líneas ATTLOG (push ADMS) o attlog.dat (USB).

    Formato: PIN<tab>AAAA-MM-DD HH:MM:SS<tab>estado<tab>verificación<tab>...
    Regresa un resumen con cuántas se guardaron, duplicadas, sin asignar o inválidas.
    """
    recibido_en = recibido_en or timezone.now()
    resumen = {"procesadas": 0, "duplicadas": 0, "sin_asignar": 0, "invalidas": 0, "checadas": []}
    for linea in texto.splitlines():
        if not linea.strip():
            continue
        m = LINEA_ZK.match(linea)
        if not m:
            resumen["invalidas"] += 1
            continue
        pin, fecha_txt, resto = m.group(1), m.group(2), m.group(3).split()
        fmt = "%Y-%m-%d %H:%M:%S" if fecha_txt.count(":") == 2 else "%Y-%m-%d %H:%M"
        try:
            hora = timezone.make_aware(datetime.strptime(re.sub(r"\s+", " ", fecha_txt), fmt))
        except ValueError:  # fecha imposible (ej. 2026-13-45): se cuenta como inválida y sigue el lote
            resumen["invalidas"] += 1
            continue
        if len(pin) > 9:  # no cabe en el PIN del reloj ni en el campo del empleado
            resumen["invalidas"] += 1
            continue
        estado = resto[0] if resto else ""
        verif = VERIFICACION_ZK.get(resto[1], resto[1]) if len(resto) > 1 else ""
        empleado = Empleado.objects.filter(pin_reloj=int(pin), estatus="ACTIVO").first()
        if RegistroReloj.objects.filter(reloj=reloj, pin=pin, hora_reloj=hora).exists():
            resumen["duplicadas"] += 1  # los relojes reenvían: se descarta
            continue
        with transaction.atomic():
            registro = RegistroReloj.objects.create(
                reloj=reloj, pin=pin, hora_reloj=hora, estado_reloj=estado, verificacion=verif,
                linea_original=linea, recibido_en=recibido_en,
                estatus="PROCESADO" if empleado else "SIN_ASIGNAR")
            if not empleado:
                resumen["sin_asignar"] += 1
                continue
            checada = crear_checada_reloj(registro, empleado)
        resumen["procesadas"] += 1
        resumen["checadas"].append(checada)
    if reloj.ultima_conexion is None or recibido_en > reloj.ultima_conexion:
        reloj.ultima_conexion = recibido_en
        reloj.save(update_fields=["ultima_conexion"])
    return resumen


def crear_checada_reloj(registro, empleado):
    tipo, dudoso = siguiente_tipo(empleado, registro.hora_reloj)
    motivos, val = [], {"serie_registrada": "ok", "estado_reloj": registro.estado_reloj or "-"}
    adelanto = (registro.hora_reloj - registro.recibido_en).total_seconds()
    if adelanto > P.DESFASE_MAX_SEG:
        motivos.append("RELOJ_DESFASADO")
        val["desfase_seg"] = int(adelanto)
    if dudoso:
        motivos.append("TIPO_DUDOSO")
    if registro.verificacion and registro.verificacion != "HUELLA":
        val["sin_huella"] = registro.verificacion  # va al reporte; no bloquea
    val["motivos"] = motivos
    return Checada.objects.create(
        empleado=empleado, tipo=tipo, canal="RELOJ_ZK", ocurrida_en=registro.hora_reloj,
        hora_reloj=registro.hora_reloj, hora_servidor=registro.recibido_en, reloj=registro.reloj,
        registro_reloj=registro, metodo=registro.verificacion, sucursal=registro.reloj.sucursal,
        validaciones=val, estatus="PENDIENTE" if motivos else "VALIDA")


def reasignar_sin_asignar(pin, empleado):
    """RH liga un PIN desconocido con un empleado: se crean las checadas pendientes."""
    creadas = 0
    for reg in RegistroReloj.objects.filter(pin=str(pin), estatus="SIN_ASIGNAR").order_by("hora_reloj"):
        with transaction.atomic():
            crear_checada_reloj(reg, empleado)
            reg.estatus = "PROCESADO"
            reg.save(update_fields=["estatus"])
        creadas += 1
    return creadas


# ------------------------------------------------------------------ WhatsApp
def respuesta_bot(empleado, texto):
    """Simula al bot: entiende entrada/comida/regreso/salida y responde con enlace de un solo uso."""
    palabra = (texto or "").strip().lower()
    if palabra not in PALABRAS_WA:
        return {"texto": "Hola %s. Escribe entrada, comida, regreso o salida." % empleado.nombre, "enlace": None}
    tipo = PALABRAS_WA[palabra] or siguiente_tipo(empleado, timezone.now())[0]
    enlace = EnlaceChecada.objects.create(
        empleado=empleado, tipo=tipo, token=secrets.token_urlsafe(24),
        expira_en=timezone.now() + timedelta(seconds=P.VIGENCIA_ENLACE_SEG))
    nombre_tipo = dict(Checada.TIPOS)[tipo].upper()
    sitio = empleado.sitio_campo or empleado.sucursal
    return {"texto": f"{empleado.nombre}, toca el botón para registrar tu {nombre_tipo}"
                     f"{' en ' + str(sitio) if sitio else ''}. Vence en 2 minutos.",
            "enlace": enlace}


def _guardar_foto(checada, data_url):
    if not data_url or "," not in data_url:
        return
    try:
        contenido = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except (ValueError, TypeError):
        raise ValueError("La foto llegó dañada. Toma la selfie de nuevo.")
    checada.foto_sha256 = hashlib.sha256(contenido).hexdigest()
    checada.foto.save(f"{checada.empleado.numero}-{secrets.token_hex(4)}.jpg", ContentFile(contenido), save=False)


def registrar_checada_campo(enlace, lat, lng, precision, foto_data_url, motivo="", ahora=None):
    """Valida y guarda una checada de campo. Lo dudoso no se rechaza: queda pendiente."""
    ahora = ahora or timezone.now()
    with transaction.atomic():
        enlace = EnlaceChecada.objects.select_for_update().get(pk=enlace.pk)
        if enlace.usado_en:
            raise ValueError("Este enlace ya se usó. Pide uno nuevo por WhatsApp.")
        if ahora > enlace.expira_en:
            raise ValueError("El enlace venció. Escribe de nuevo al WhatsApp de la empresa.")
        if not foto_data_url:
            raise ValueError("La selfie es obligatoria.")
        enlace.usado_en = ahora
        enlace.save(update_fields=["usado_en"])
        emp = enlace.empleado
        destino = emp.sitio_campo or emp.sucursal
        motivos, val = [], {"enlace_un_solo_uso": "ok", "selfie_camara_en_vivo": "ok"}
        dist = dentro = None
        if destino:
            dist = round(distancia_m(lat, lng, destino.lat, destino.lng))
            dentro = dist <= destino.radio_m
            val["geocerca"] = "dentro" if dentro else f"fuera (radio {destino.radio_m} m)"
            # La comida puede hacerse fuera del sitio sin pasar a revisión
            if not dentro and enlace.tipo not in ("SALIDA_COMIDA", "REGRESO_COMIDA"):
                motivos.append("FUERA_GEOCERCA")
        if precision is None or precision > P.PRECISION_MAX_M:
            motivos.append("PRECISION_BAJA")
            val["precision"] = f"{precision} m"
        else:
            val["precision"] = "ok"
        ultima = Checada.objects.filter(empleado=emp, lat__isnull=False).order_by("-ocurrida_en").first()
        if ultima:
            horas = max((ahora - ultima.ocurrida_en).total_seconds() / 3600, 1 / 3600)
            vel = distancia_m(lat, lng, ultima.lat, ultima.lng) / 1000 / horas
            val["velocidad_desde_ultima_km_h"] = round(vel)
            if vel > P.VELOCIDAD_MAX_KMH:
                motivos.append("VELOCIDAD_IMPOSIBLE")
            if ultima.lat == lat and ultima.lng == lng and timezone.localdate(ultima.ocurrida_en) != timezone.localdate(ahora):
                motivos.append("COORDENADAS_REPETIDAS")
        val["motivos"] = motivos
        checada = Checada(
            empleado=emp, tipo=enlace.tipo, canal="WHATSAPP", ocurrida_en=ahora, hora_servidor=ahora,
            metodo="SELFIE", sitio=emp.sitio_campo, sucursal=None if emp.sitio_campo else emp.sucursal,
            lat=lat, lng=lng, precision_m=precision, distancia_m=dist, dentro_geocerca=dentro,
            validaciones=val, motivo_empleado=motivo[:200], estatus="PENDIENTE" if motivos else "VALIDA")
        _guardar_foto(checada, foto_data_url)
        checada.save()
    return checada


def minutos_despues_de_salida(empleado, momento):
    if not empleado.horario:
        return 0
    local = timezone.localtime(momento)
    salida = local.replace(hour=empleado.horario.hora_salida.hour, minute=empleado.horario.hora_salida.minute,
                           second=0, microsecond=0)
    return int((local - salida).total_seconds() // 60)


# -------------------------------------------------------------------- Kiosco
def registrar_checada_kiosco(kiosco, empleado, tipo, foto_data_url, ahora=None):
    ahora = ahora or timezone.now()
    motivos = [] if foto_data_url else ["SIN_FOTO"]
    checada = Checada(
        empleado=empleado, tipo=tipo, canal="WEB", ocurrida_en=ahora, hora_servidor=ahora, metodo="PIN",
        sucursal=kiosco.sucursal, validaciones={"kiosco": kiosco.nombre, "token_pc": "ok", "motivos": motivos},
        estatus="PENDIENTE" if motivos else "VALIDA")
    _guardar_foto(checada, foto_data_url)
    checada.save()
    return checada


def registrar_enlace_unico(empleado, tipo):
    """Atajo para pruebas: crea un enlace vigente."""
    try:
        return EnlaceChecada.objects.create(empleado=empleado, tipo=tipo, token=secrets.token_urlsafe(24),
                                            expira_en=timezone.now() + timedelta(seconds=P.VIGENCIA_ENLACE_SEG))
    except IntegrityError:  # pragma: no cover
        return registrar_enlace_unico(empleado, tipo)
