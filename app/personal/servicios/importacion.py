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

from ..models import Departamento, Empleado, Horario, Puesto, Sucursal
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
    "modalidad": ["modalidad", "tipodechecado", "checado"],
    "telefono_whatsapp": ["whatsapp", "celular", "telefono", "movil", "telefonocelular"],
    "email": ["email", "correo", "correoelectronico", "mail"],
    "contpaqi_codigo": ["codigo", "codigocontpaqi", "clave", "numempleado", "numerodeempleado", "noempleado", "codigoempleado"],
    "pin_reloj": ["pinreloj", "pin", "idreloj", "numeroreloj"],
}

RE_CURP = re.compile(r"^[A-Z]{4}\d{6}[HMX][A-Z]{5}[A-Z0-9]\d$")
RE_RFC = re.compile(r"^[A-ZÑ&]{4}\d{6}[A-Z0-9]{3}$")
RE_NSS = re.compile(r"^\d{11}$")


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


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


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
        d["modalidad"] = "CAMPO" if mod.startswith(("campo", "whats")) else "MIXTO" if mod.startswith("mixt") else "SUCURSAL"
        tel = re.sub(r"[^\d+]", "", _txt(crudo.get("telefono_whatsapp")))
        if tel and not tel.startswith("+"):
            tel = "+52" + tel[-10:]
        d["telefono_whatsapp"] = tel
        d["email"] = _txt(crudo.get("email"))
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
    creados = []
    horario = Horario.objects.order_by("id").first()
    with transaction.atomic():
        for f in lote.filas:
            if f["estado"] == "error":
                continue
            d = f["datos"]
            depto = Departamento.objects.get_or_create(nombre=d["departamento"])[0] if d.get("departamento") else None
            puesto = Puesto.objects.get_or_create(nombre=d["puesto"], defaults={"departamento": depto})[0] if d.get("puesto") else None
            emp = Empleado(
                nombre=d["nombre"], apellidos=d["apellidos"], curp=d["curp"], rfc=d["rfc"], nss=d["nss"],
                fecha_nacimiento=d["fecha_nacimiento"] or None, fecha_ingreso=d["fecha_ingreso"],
                salario_diario=Decimal(d["salario_diario"]), modalidad=d["modalidad"],
                sucursal=Sucursal.objects.filter(nombre=d.get("sucursal")).first() if d.get("sucursal") else None,
                puesto=puesto, departamento=depto, horario=horario,
                telefono_whatsapp=d["telefono_whatsapp"], email=d["email"],
                contpaqi_codigo=d["contpaqi_codigo"], pin_reloj=d["pin_reloj"])
            emp.save()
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
            "WhatsApp", "Correo", "Código CONTPAQi", "PIN reloj"]
    ws.append(cols)
    ws.append(["Mariana", "Ejemplo", "Ficticia", "EIFM900101MNLJCR01", "EIFM900101AB1", "12345678901",
               "01/01/1990", "15/01/2025", 420, "Vendedor", "Ventas", "Monterrey Centro", "Sucursal",
               "8100000000", "mariana@ejemplo.mx", 901, 901])
    for i in range(1, len(cols) + 1):
        ws.cell(row=1, column=i).font = ws.cell(row=1, column=i).font.copy(bold=True)
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
