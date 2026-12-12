"""Carga masiva de empleados desde Excel o CSV (sección 2.2c).

Leer → mapear encabezados (sinónimos y similitud) → descartar columnas sin
campo → validar fila por fila → vista previa → confirmar en una transacción.
"""
import csv
import difflib
import hashlib
import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from openpyxl import Workbook, load_workbook

from ..models import Departamento, Empleado, Horario, Prestamo, Puesto, SitioCampo, Sucursal
from . import parametros as P

MAX_FILAS = 2000
MAX_BYTES = 5 * 1024 * 1024
UMBRAL_SIMILITUD = 0.85

CAMPOS = {
    "nombre": "Nombre(s)",
    "apellido_paterno": "Apellido paterno",
    "apellido_materno": "Apellido materno",
    "apellidos": "Apellidos",
    "nombre_completo": "Nombre completo",
    "curp": "CURP", "rfc": "RFC", "nss": "NSS",
    "fecha_nacimiento": "Fecha de nacimiento",
    "fecha_ingreso": "Fecha de ingreso",
    "salario_diario": "Salario diario",
    "puesto": "Puesto", "departamento": "Departamento", "sucursal": "Sucursal",
    "modalidad": "Modalidad", "telefono_whatsapp": "WhatsApp", "email": "Correo",
    "contpaqi_codigo": "Código CONTPAQi", "pin_reloj": "PIN reloj",
    "sdi": "SDI", "esquema_pago": "Esquema de pago",
    "isr": "Retención ISR (% o monto)", "imss_cuota": "Cuota IMSS", "caja_ahorro": "Caja de ahorro (% o monto)",
    "prestamo_activo": "Préstamo activo", "prestamo_monto": "Monto del préstamo",
    "prestamo_saldo": "Saldo del préstamo", "prestamo_descuento": "Descuento por periodo",
    "horario": "Horario", "sitio_campo": "Sitio de campo",
}

# Sinónimos ya normalizados (minúsculas, sin acentos ni espacios ni signos)
SINONIMOS = {
    "nombre": ["nombre", "nombres", "nombre(s)", "primernombre"],
    "apellido_paterno": ["apellidopaterno", "paterno", "apaterno", "appaterno", "primerapellido"],
    "apellido_materno": ["apellidomaterno", "materno", "amaterno", "apmaterno", "segundoapellido"],
    "apellidos": ["apellidos", "apellido"],
    "nombre_completo": ["nombrecompleto", "empleado", "nombredelempleado", "trabajador", "colaborador"],
    "curp": ["curp"],
    "rfc": ["rfc", "registrofederaldecontribuyentes"],
    "nss": ["nss", "imss", "numerodeseguridadsocial", "numeroseguridadsocial", "nosegurosocial", "numimss", "afiliacion"],
    "fecha_nacimiento": ["fechadenacimiento", "fechanacimiento", "fnacimiento", "nacimiento", "fechanac"],
    "fecha_ingreso": ["fechadeingreso", "fechaingreso", "fingreso", "fechadealta", "falta", "fechaalta", "ingreso", "alta", "fechainicio"],
    "salario_diario": ["salariodiario", "sueldodiario", "sd", "salario", "sueldo", "salariobase"],
    "puesto": ["puesto", "cargo", "posicion"],
    "departamento": ["departamento", "depto", "area"],
    "sucursal": ["sucursal", "plaza", "centrodetrabajo", "tienda"],
    "modalidad": ["modalidad", "tipodechecado", "checado", "modalidaddechecado", "formadechecado"],
    "telefono_whatsapp": ["whatsapp", "celular", "telefono", "movil", "telefonocelular", "telefonowhatsapp"],
    "email": ["email", "correo", "correoelectronico", "mail"],
    "contpaqi_codigo": ["codigo", "codigocontpaqi", "clave", "numempleado", "numerodeempleado", "noempleado", "codigoempleado"],
    "pin_reloj": ["pinreloj", "pin", "idreloj", "numeroreloj"],
    "sdi": ["sdi", "salariodiariointegrado", "sbc", "salariobasedecotizacion", "salariointegrado"],
    "esquema_pago": ["esquemadepago", "periodicidad", "periododepago", "tipodeperiodo", "frecuenciadepago", "tiponomina"],
    "isr": ["retencionisr", "isr", "retenciondeisr", "isrreferencia", "isrretencion"],
    "imss_cuota": ["cuotaimss", "imsscuota", "cuotaobreraimss", "cuotaobrera", "retencionimss"],
    "caja_ahorro": ["cajadeahorro", "cajaahorro", "aportacioncajadeahorro", "fondodeahorro", "ahorro"],
    "prestamo_activo": ["prestamoactivo", "prestamovigente", "tieneprestamo", "estatusprestamo", "prestamo"],
    "prestamo_monto": ["montodelprestamo", "montoprestamo", "importeprestamo", "prestamooriginal"],
    "prestamo_saldo": ["saldodelprestamo", "saldoprestamo", "saldopendiente", "saldo"],
    "prestamo_descuento": ["descuentoporperiodo", "descuentoprestamo", "abonoporperiodo", "descuentoperiodo", "abono"],
    "horario": ["horario", "horarioteorico", "horarioasignado", "turno", "jornada"],
    "sitio_campo": ["sitiodecampo", "sitio", "obra", "ruta"],
}

RE_CURP = re.compile(r"^[A-Z]{4}\d{6}[HMX][A-Z]{5}[A-Z0-9]\d$")
RE_RFC = re.compile(r"^[A-ZÑ&]{4}\d{6}[A-Z0-9]{3}$")
RE_NSS = re.compile(r"^\d{11}$")
RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
RE_HORARIO = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(?:-|–|a)\s*(\d{1,2})(?::(\d{2}))?")
DIAS_HORARIO = {"lv": "0,1,2,3,4", "ls": "0,1,2,3,4,5", "ld": "0,1,2,3,4,5,6", "mad": "1,2,3,4,5,6", "mado": "1,2,3,4,5,6"}
FACTOR_INTEGRACION_MIN = Decimal("1.0493")  # 15 días de aguinaldo + 25 % de prima sobre 12 días de vacaciones
SI = {"si", "s", "x", "1", "true", "vigente", "activo"}
NO = {"no", "n", "0", "false", "liquidado", "ninguno", ""}


def normalizar(texto):
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9()]", "", t).replace("(", "").replace(")", "")


def mapear_encabezado(encabezado, usados=()):
    """Regresa (campo, cómo se reconoció) o (None, '')."""
    n = normalizar(encabezado)
    if not n:
        return None, ""
    for campo, sins in SINONIMOS.items():
        if n in (normalizar(s) for s in sins) and campo not in usados:
            return campo, "Sinónimo"
    mejor, puntaje = None, 0
    for campo, sins in SINONIMOS.items():
        if campo in usados:
            continue
        for s in sins:
            r = difflib.SequenceMatcher(None, n, normalizar(s)).ratio()
            if r > puntaje:
                mejor, puntaje = campo, r
    if puntaje >= UMBRAL_SIMILITUD:
        return mejor, f"Similitud {round(puntaje * 100)}%"
    return None, ""


def leer_archivo(nombre, contenido):
    """Regresa (encabezados, filas) con valores crudos."""
    if len(contenido) > MAX_BYTES:
        raise ValueError("El archivo pasa de 5 MB.")
    if nombre.lower().endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        filas = [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        try:
            texto = contenido.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = contenido.decode("cp1252")
        try:
            dialecto = csv.Sniffer().sniff(texto[:4096], delimiters=",;\t|")
        except csv.Error:
            dialecto = csv.excel
        filas = list(csv.reader(io.StringIO(texto), dialecto))
    filas = [f for f in filas if any(str(v or "").strip() for v in f)]
    if not filas:
        raise ValueError("El archivo está vacío.")
    if len(filas) - 1 > MAX_FILAS:
        raise ValueError(f"El archivo tiene más de {MAX_FILAS} filas.")
    return [str(h or "").strip() for h in filas[0]], filas[1:]


def parse_fecha(v):
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d{5}(\.0+)?", v.strip())):
        return date(1899, 12, 30) + timedelta(days=int(float(v)))  # número de serie de Excel
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"fecha no reconocida: {s}")


def _decimal(v):
    """Regresa Decimal o None si viene vacío. Lanza InvalidOperation si no es número."""
    t = _txt(v).replace("$", "").replace(",", "").strip()
    return Decimal(t) if t else None


def _porcentaje_o_monto(v):
    """'10.5%' → ('PORCENTAJE', 10.5); '$250' o 250 → ('MONTO', 250); vacío → ('', None)."""
    t = _txt(v)
    if not t:
        return "", None
    if t.endswith("%"):
        return "PORCENTAJE", Decimal(t[:-1].strip().replace(",", ""))
    return "MONTO", _decimal(t)


def _hora(h, m):
    from datetime import time
    return time(int(h), int(m or 0))


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _nomina(crudo, d, errores, avisos):
    """SDI, esquema de pago, ISR/IMSS de referencia, caja de ahorro y préstamo."""
    sd = Decimal(d["salario_diario"]) if d.get("salario_diario") else None
    try:
        sdi = _decimal(crudo.get("sdi"))
        if sdi is not None and sd is not None:
            if sdi < sd:
                errores.append("SDI menor que el salario diario")
            elif sdi < (sd * FACTOR_INTEGRACION_MIN).quantize(Decimal("0.01")):
                avisos.append(f"SDI con factor menor a {FACTOR_INTEGRACION_MIN}: revisa la integración")
        d["sdi"] = str(sdi) if sdi is not None else ""
    except InvalidOperation:
        errores.append("SDI no es número")
        d["sdi"] = ""
    esq = normalizar(crudo.get("esquema_pago"))
    if esq.startswith(("sem", "02")):
        d["esquema_pago"] = "SEMANAL"
    elif not esq or esq.startswith(("quin", "04")):
        d["esquema_pago"] = "QUINCENAL"
    else:
        errores.append(f"Esquema de pago '{_txt(crudo.get('esquema_pago'))}' no válido (semanal o quincenal)")
        d["esquema_pago"] = ""
    for campo, etiqueta, tope in (("isr", "Retención ISR", Decimal(35)), ("caja_ahorro", "Caja de ahorro", Decimal(13))):
        try:
            tipo, valor = _porcentaje_o_monto(crudo.get(campo))
            if valor is not None and valor < 0:
                errores.append(f"{etiqueta} negativa")
            elif tipo == "PORCENTAJE" and valor > tope:
                errores.append(f"{etiqueta} mayor a {tope}%")
            d[campo + "_tipo"], d[campo + "_valor"] = tipo, str(valor) if valor is not None else ""
        except InvalidOperation:
            errores.append(f"{etiqueta} no es número ni porcentaje")
            d[campo + "_tipo"], d[campo + "_valor"] = "", ""
    try:
        imss = _decimal(crudo.get("imss_cuota"))
        if imss is not None and imss < 0:
            errores.append("Cuota IMSS negativa")
        d["imss_cuota"] = str(imss) if imss is not None else ""
    except InvalidOperation:
        errores.append("Cuota IMSS no es número")
        d["imss_cuota"] = ""
    # Préstamo
    activo = normalizar(crudo.get("prestamo_activo"))
    d["prestamo"] = None
    try:
        monto, saldo, desc = (_decimal(crudo.get(c)) for c in ("prestamo_monto", "prestamo_saldo", "prestamo_descuento"))
    except InvalidOperation:
        errores.append("Montos del préstamo deben ser números")
        return
    if activo in SI:
        if not saldo or saldo <= 0:
            errores.append("Préstamo activo sin saldo pendiente")
        if not desc or desc <= 0:
            errores.append("Préstamo activo sin descuento por periodo")
        if monto is not None and saldo is not None and saldo > monto:
            errores.append("Saldo del préstamo mayor que el monto prestado")
        if saldo and desc and desc > saldo:
            avisos.append("El descuento es mayor que el saldo: se descontará solo el saldo")
        if saldo and saldo > 0 and desc and desc > 0:
            d["prestamo"] = {"monto": str(monto if monto is not None else saldo), "saldo": str(saldo), "descuento": str(desc)}
    elif activo in NO:
        if saldo:
            errores.append("Tiene saldo de préstamo pero 'Préstamo activo' dice No")
    else:
        errores.append(f"Préstamo activo '{_txt(crudo.get('prestamo_activo'))}' debe ser Sí o No")


def _asistencia(crudo, d, errores, avisos, horarios, sitios):
    """Horario teórico (del catálogo o en texto 'L-S 08:00-17:00') y sitio de campo."""
    h = _txt(crudo.get("horario"))
    d["horario"], d["horario_nuevo"] = "", None
    if h:
        if normalizar(h) in horarios:
            d["horario"] = horarios[normalizar(h)]
        else:
            m = RE_HORARIO.search(h)
            if not m:
                errores.append(f"Horario '{h}' no existe en el catálogo ni tiene formato 'L-S 08:00-17:00'")
            else:
                try:
                    ent, sal = _hora(m.group(1), m.group(2)), _hora(m.group(3), m.group(4))
                except ValueError:
                    errores.append(f"Horario '{h}' con horas inválidas")
                else:
                    if sal <= ent:
                        errores.append(f"Horario '{h}': la salida debe ser después de la entrada")
                    else:
                        dias = DIAS_HORARIO.get(normalizar(h[:m.start()]), "0,1,2,3,4,5")
                        d["horario"] = h
                        d["horario_nuevo"] = {"entrada": ent.strftime("%H:%M"), "salida": sal.strftime("%H:%M"), "dias": dias}
                        avisos.append(f"Horario '{h}' es nuevo: se agregará al catálogo")
    else:
        avisos.append("Sin horario: se asignará el primero del catálogo")
    s = _txt(crudo.get("sitio_campo"))
    d["sitio_campo"] = ""
    if s:
        if normalizar(s) in sitios:
            d["sitio_campo"] = sitios[normalizar(s)]
        else:
            errores.append(f"Sitio de campo '{s}' no existe en el catálogo")
    elif d.get("modalidad") == "CAMPO":
        avisos.append("Checa por WhatsApp sin sitio de campo: la geocerca será la de su sucursal")


def analizar(nombre, contenido, mapeo_manual=None):
    """Lee, mapea y valida. No guarda nada. Regresa un dict listo para la vista previa."""
    encabezados, filas = leer_archivo(nombre, contenido)
    mapeo, ignoradas, usados = {}, [], set()
    for i, h in enumerate(encabezados):
        if mapeo_manual and str(i) in mapeo_manual:
            campo = mapeo_manual[str(i)] or None
            como = "Elegido por RH" if campo else ""
        else:
            campo, como = mapear_encabezado(h, usados)
        if campo:
            usados.add(campo)
            mapeo[str(i)] = {"encabezado": h, "campo": campo, "como": como}
        else:
            ignoradas.append(h or f"Columna {i + 1}")

    existentes_curp = set(Empleado.objects.exclude(curp="").values_list("curp", flat=True))
    existentes_rfc = set(Empleado.objects.exclude(rfc="").values_list("rfc", flat=True))
    existentes_cod = set(Empleado.objects.exclude(contpaqi_codigo=None).values_list("contpaqi_codigo", flat=True))
    sucursales = {normalizar(s.nombre): s.nombre for s in Sucursal.objects.all()}
    puestos = {normalizar(p.nombre): p.nombre for p in Puesto.objects.all()}
    deptos = {normalizar(d.nombre): d.nombre for d in Departamento.objects.all()}
    horarios = {normalizar(h.nombre): h.nombre for h in Horario.objects.all()}
    sitios = {normalizar(x.nombre): x.nombre for x in SitioCampo.objects.all()}
    vistos_curp, vistos_rfc = set(), set()
    resultado = []
    for num, fila in enumerate(filas, start=2):
        crudo = {m["campo"]: (fila[int(i)] if int(i) < len(fila) else None) for i, m in mapeo.items()}
        d, errores, avisos = {}, [], []
        nombre_ = _txt(crudo.get("nombre"))
        apellidos = " ".join(x for x in (_txt(crudo.get("apellido_paterno")), _txt(crudo.get("apellido_materno"))) if x)
        apellidos = apellidos or _txt(crudo.get("apellidos"))
        if not nombre_ and crudo.get("nombre_completo"):
            nombre_ = _txt(crudo.get("nombre_completo"))
            if not apellidos:
                avisos.append("Nombre completo en una sola columna: revisa nombre y apellidos")
        if not nombre_:
            errores.append("Falta el nombre")
        d["nombre"], d["apellidos"] = nombre_, apellidos
        for campo, rx, etiqueta, vistos, existentes in (
                ("curp", RE_CURP, "CURP", vistos_curp, existentes_curp),
                ("rfc", RE_RFC, "RFC", vistos_rfc, existentes_rfc)):
            v = _txt(crudo.get(campo)).upper()
            if v:
                if not rx.match(v):
                    errores.append(f"{etiqueta} con formato inválido")
                elif v in existentes:
                    errores.append(f"{etiqueta} ya existe en el sistema")
                elif v in vistos:
                    errores.append(f"{etiqueta} repetido en el archivo")
                vistos.add(v)
            else:
                avisos.append(f"Sin {etiqueta}")
            d[campo] = v
        nss = re.sub(r"\D", "", _txt(crudo.get("nss")))
        if nss and not RE_NSS.match(nss):
            errores.append("NSS debe tener 11 dígitos")
        d["nss"] = nss
        for campo in ("fecha_nacimiento", "fecha_ingreso"):
            try:
                f = parse_fecha(crudo.get(campo))
                d[campo] = f.isoformat() if f else ""
            except ValueError as e:
                errores.append(f"{CAMPOS[campo]}: {e}")
                d[campo] = ""
        if not d["fecha_ingreso"]:
            errores.append("Falta la fecha de ingreso")
        try:
            sal = Decimal(_txt(crudo.get("salario_diario")).replace("$", "").replace(",", "") or "x")
            anio = int(d["fecha_ingreso"][:4]) if d["fecha_ingreso"] else 2026
            if sal < P.salario_minimo(max(anio, 2026)):
                errores.append(f"Salario menor al mínimo (${P.salario_minimo(max(anio, 2026))})")
            d["salario_diario"] = str(sal)
        except InvalidOperation:
            errores.append("Falta el salario diario o no es número")
            d["salario_diario"] = ""
        suc = _txt(crudo.get("sucursal"))
        if suc:
            if normalizar(suc) in sucursales:
                d["sucursal"] = sucursales[normalizar(suc)]
            else:
                errores.append(f"Sucursal '{suc}' no existe en el catálogo")
        for campo, cat in (("puesto", puestos), ("departamento", deptos)):
            v = _txt(crudo.get(campo))
            if v:
                d[campo] = cat.get(normalizar(v), v)
                if normalizar(v) not in cat:
                    avisos.append(f"{CAMPOS[campo]} '{v}' es nuevo: se agregará al catálogo")
        mod = normalizar(crudo.get("modalidad"))
        if mod.startswith(("campo", "whats", "bot", "gps")):
            d["modalidad"] = "CAMPO"
        elif mod.startswith("mixt"):
            d["modalidad"] = "MIXTO"
        elif not mod or mod.startswith(("sucursal", "pc", "reloj", "kiosco", "huella")):
            d["modalidad"] = "SUCURSAL"
        else:
            errores.append(f"Modalidad de checado '{_txt(crudo.get('modalidad'))}' no reconocida")
            d["modalidad"] = ""
        tel = re.sub(r"[^\d+]", "", _txt(crudo.get("telefono_whatsapp")))
        if tel and not tel.startswith("+"):
            tel = "+52" + tel[-10:]
        d["telefono_whatsapp"] = tel
        d["email"] = _txt(crudo.get("email"))
        if d["email"] and not RE_EMAIL.match(d["email"]):
            errores.append("Correo electrónico inválido")
        if tel and not re.fullmatch(r"\+\d{11,15}", tel):
            errores.append("WhatsApp debe tener 10 dígitos (se guarda como +52…)")
        # Coincidencia entre CURP, RFC y fecha de nacimiento
        if d["curp"] and RE_CURP.match(d["curp"]) and d["fecha_nacimiento"]:
            if d["curp"][4:10] != d["fecha_nacimiento"][2:4] + d["fecha_nacimiento"][5:7] + d["fecha_nacimiento"][8:10]:
                errores.append("La fecha de nacimiento no coincide con la CURP")
        if d["curp"] and d["rfc"] and RE_CURP.match(d["curp"]) and RE_RFC.match(d["rfc"]) and d["curp"][:10] != d["rfc"][:10]:
            avisos.append("Los primeros 10 caracteres de RFC y CURP no coinciden: revisa")
        _nomina(crudo, d, errores, avisos)
        _asistencia(crudo, d, errores, avisos, horarios, sitios)
        for campo in ("contpaqi_codigo", "pin_reloj"):
            v = _txt(crudo.get(campo))
            if v and not v.isdigit():
                errores.append(f"{CAMPOS[campo]} debe ser número")
                v = ""
            d[campo] = int(v) if v else None
        if d["contpaqi_codigo"] and d["contpaqi_codigo"] in existentes_cod:
            errores.append("Código CONTPAQi ya existe")
        estado = "error" if errores else ("aviso" if avisos else "ok")
        resultado.append({"fila": num, "datos": d, "errores": errores, "avisos": avisos, "estado": estado})
    return {
        "encabezados": encabezados, "mapeo": mapeo, "ignoradas": ignoradas, "filas": resultado,
        "sha256": hashlib.sha256(contenido).hexdigest(),
        "ok": sum(1 for f in resultado if f["estado"] != "error"),
        "error": sum(1 for f in resultado if f["estado"] == "error"),
    }


def confirmar(lote):
    """Da de alta las filas válidas en una sola transacción, cada una con su ID consecutivo."""
    from datetime import time
    creados = []
    por_defecto = Horario.objects.order_by("id").first()
    with transaction.atomic():
        for f in lote.filas:
            if f["estado"] == "error":
                continue
            d = f["datos"]
            depto = Departamento.objects.get_or_create(nombre=d["departamento"])[0] if d.get("departamento") else None
            puesto = Puesto.objects.get_or_create(nombre=d["puesto"], defaults={"departamento": depto})[0] if d.get("puesto") else None
            horario = por_defecto
            if d.get("horario_nuevo"):
                hn = d["horario_nuevo"]
                horario = Horario.objects.get_or_create(nombre=d["horario"], defaults=dict(
                    hora_entrada=time.fromisoformat(hn["entrada"]), hora_salida=time.fromisoformat(hn["salida"]),
                    dias_laborales=hn["dias"]))[0]
            elif d.get("horario"):
                horario = Horario.objects.get(nombre=d["horario"])
            dec = lambda k: Decimal(d[k]) if d.get(k) else None
            emp = Empleado(
                nombre=d["nombre"], apellidos=d["apellidos"], curp=d["curp"], rfc=d["rfc"], nss=d["nss"],
                fecha_nacimiento=d["fecha_nacimiento"] or None, fecha_ingreso=d["fecha_ingreso"],
                salario_diario=Decimal(d["salario_diario"]), modalidad=d["modalidad"],
                sucursal=Sucursal.objects.filter(nombre=d.get("sucursal")).first() if d.get("sucursal") else None,
                sitio_campo=SitioCampo.objects.filter(nombre=d["sitio_campo"]).first() if d.get("sitio_campo") else None,
                puesto=puesto, departamento=depto, horario=horario,
                telefono_whatsapp=d["telefono_whatsapp"], email=d["email"],
                contpaqi_codigo=d["contpaqi_codigo"], pin_reloj=d["pin_reloj"],
                sdi=dec("sdi"), esquema_pago=d.get("esquema_pago") or "QUINCENAL",
                isr_tipo=d.get("isr_tipo", ""), isr_valor=dec("isr_valor"), imss_cuota=dec("imss_cuota"),
                caja_ahorro_tipo=d.get("caja_ahorro_tipo", ""), caja_ahorro_valor=dec("caja_ahorro_valor"))
            emp.save()
            if d.get("prestamo"):
                p = d["prestamo"]
                Prestamo.objects.create(empleado=emp, monto_original=Decimal(p["monto"]), saldo=Decimal(p["saldo"]),
                                        descuento_periodo=Decimal(p["descuento"]), fecha_otorgado=None)
            f["empleado"] = emp.numero
            creados.append(emp)
        lote.estatus = "CONFIRMADO"
        lote.save()
    return creados


def plantilla_excel():
    wb = Workbook()
    ws = wb.active
    ws.title = "Empleados"
    cols = ["Nombre(s)", "Apellido paterno", "Apellido materno", "CURP", "RFC", "NSS", "Fecha de nacimiento",
            "Fecha de ingreso", "Salario diario", "Puesto", "Departamento", "Sucursal", "Modalidad",
            "WhatsApp", "Correo", "Código CONTPAQi", "PIN reloj", "SDI", "Esquema de pago", "Retención ISR",
            "Cuota IMSS", "Caja de ahorro", "Préstamo activo", "Monto del préstamo", "Saldo del préstamo",
            "Descuento por periodo", "Horario", "Sitio de campo"]
    ws.append(cols)
    ws.append(["Mariana", "Ejemplo", "Ficticia", "EIFM900101MNLJCR01", "EIFM900101AB1", "12345678901",
               "01/01/1990", "15/01/2025", 420, "Vendedor", "Ventas", "Monterrey Centro", "Sucursal",
               "8100000000", "mariana@ejemplo.mx", 901, 901, "440.69", "Quincenal", "4.5%", "95.50", "5%",
               "Sí", "6000", "4500", "500", "Sucursal L-S 9:00-18:00", ""])
    for i in range(1, len(cols) + 1):
        ws.cell(row=1, column=i).font = ws.cell(row=1, column=i).font.copy(bold=True)
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
