"""Genera 20 empleados ficticios + 2 filas erróneas para probar la carga masiva.

    python manage.py generar_datos_prueba --salida ../datos_prueba

Escribe empleados_prueba.csv (UTF-8 con BOM, para Excel) y empleados_prueba.xlsx
con los encabezados que reconoce personal/servicios/importacion.py. Todo es
inventado: CURP, RFC y NSS tienen formato y dígito verificador válidos pero no
corresponden a nadie. Los catálogos (sucursales, puestos, horarios, sitios)
son los de cargar_demo. ISR e IMSS son valores de referencia: el cálculo
oficial lo hace CONTPAQi.
"""
import csv
import io
import random
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from personal.servicios import parametros as P

HOY = date(2026, 12, 12)
UMA = Decimal("117.31")  # UMA diaria de referencia para el excedente IMSS; actualizar al publicarse
C = Decimal("0.01")

COLUMNAS = [
    "Nombre(s)", "Apellido paterno", "Apellido materno", "Fecha de nacimiento", "WhatsApp", "Correo electrónico",
    "Sucursal", "Puesto", "Departamento", "CURP", "RFC", "NSS", "Fecha de ingreso",
    "Salario diario", "SDI", "Esquema de pago", "Retención ISR", "Cuota IMSS", "Caja de ahorro",
    "Préstamo activo", "Monto del préstamo", "Saldo del préstamo", "Descuento por periodo",
    "Modalidad de checado", "Sitio de campo", "Horario", "Código CONTPAQi", "PIN reloj",
]

H_SUC, H_DOM, H_CAMPO = "Sucursal L-S 9:00-18:00", "Sucursal Ma-Do 9:00-18:00 (descansa lunes)", "Campo L-S 8:00-17:00"
PC, BOT = "PC en sucursal", "Bot WhatsApp con GPS"

# nombre, paterno, materno, sexo, nacimiento, sucursal, puesto, depto, ingreso, salario, modalidad, sitio, horario,
# préstamo (monto, saldo, descuento) o None, caja de ahorro, ISR como monto (True) o porcentaje
EMPLEADOS = [
    ("Valeria", "Montemayor", "Cantú", "M", date(1988, 4, 12), "Monterrey Centro", "Gerente de sucursal", "Ventas",
     date(2014, 3, 3), "780.00", PC, "", H_SUC, None, "5%", False),
    ("Rodrigo", "Elizondo", "Treviño", "H", date(1995, 9, 30), "Monterrey Centro", "Vendedor", "Ventas",
     date(2021, 6, 14), "420.00", PC, "", H_SUC, ("8000", "5200", "650"), "3%", False),
    ("Daniela", "Garza", "Villarreal", "M", date(1999, 1, 22), "Monterrey Centro", "Cajero", "Ventas",
     date(2023, 2, 1), "380.00", PC, "", H_DOM, None, "", False),
    ("Jorge Luis", "Salinas", "Benavides", "H", date(1979, 11, 5), "Monterrey Centro", "Almacenista", "Operaciones",
     date(2010, 8, 16), "450.00", PC, "", H_SUC, ("12000", "9600", "1200"), "$250", True),
    ("Ana Sofía", "Cavazos", "Leal", "M", date(2001, 6, 18), "Monterrey Centro", "Auxiliar administrativo",
     "Administración", date(2025, 9, 1), "400.00", PC, "", "L-V 08:00-17:00", None, "", False),
    ("Héctor", "Quintanilla", "Ramos", "H", date(1985, 2, 9), "San Nicolás", "Gerente de sucursal", "Ventas",
     date(2016, 1, 11), "760.00", PC, "", H_SUC, None, "5%", False),
    ("Paola", "Zambrano", "Ibarra", "M", date(1993, 12, 1), "San Nicolás", "Vendedor", "Ventas",
     date(2020, 10, 5), "430.00", PC, "", H_DOM, ("6000", "1800", "500"), "", False),
    ("Luis Ángel", "Tamez", "Flores", "H", date(1997, 7, 27), "San Nicolás", "Cajero", "Ventas",
     date(2024, 4, 22), "380.00", PC, "", H_SUC, None, "$150", False),
    ("Mariana", "De la Fuente", "Sepúlveda", "M", date(1990, 3, 3), "San Nicolás", "Almacenista", "Operaciones",
     date(2019, 7, 1), "440.00", PC, "", H_SUC, None, "3%", True),
    ("Emilio", "Martínez", "Guajardo", "H", date(2003, 5, 15), "San Nicolás", "Vendedor", "Ventas",
     date(2026, 3, 9), "315.04", PC, "", H_SUC, None, "", False),
    ("Fernanda", "Rodríguez", "Saldaña", "M", date(1987, 10, 10), "Guadalupe", "Gerente de sucursal", "Ventas",
     date(2015, 5, 18), "740.00", PC, "", H_SUC, ("15000", "11250", "1250"), "5%", False),
    ("Arturo", "Hinojosa", "Lozano", "H", date(1992, 8, 21), "Guadalupe", "Vendedor", "Ventas",
     date(2022, 11, 7), "410.00", PC, "", H_DOM, None, "", False),
    ("Karla", "Villanueva", "Chapa", "M", date(1998, 2, 14), "Guadalupe", "Cajero", "Ventas",
     date(2023, 8, 28), "380.00", PC, "", H_SUC, None, "$100", True),
    ("Ricardo", "Peña", "Garza", "H", date(1982, 4, 4), "Monterrey Centro", "Supervisor de campo", "Operaciones",
     date(2013, 2, 4), "650.00", BOT, "Obra Cumbres", H_CAMPO, None, "5%", False),
    ("Joaquín", "Cárdenas", "Rocha", "H", date(1990, 6, 6), "Monterrey Centro", "Técnico instalador", "Operaciones",
     date(2018, 9, 10), "520.00", BOT, "Obra Cumbres", H_CAMPO, ("10000", "7000", "500"), "", False),
    ("Brenda", "Solís", "Arredondo", "M", date(1996, 12, 24), "Monterrey Centro", "Técnico instalador", "Operaciones",
     date(2021, 1, 18), "480.00", BOT, "Cliente Apodaca", H_CAMPO, None, "$120", False),
    ("Óscar", "Mendoza", "Tijerina", "H", date(1988, 9, 2), "Monterrey Centro", "Chofer", "Operaciones",
     date(2017, 4, 3), "500.00", BOT, "Ruta Santa Catarina", H_CAMPO, ("5000", "350", "400"), "", True),
    ("Gabriela", "Ochoa", "Lara", "M", date(2000, 10, 19), "Monterrey Centro", "Técnico instalador", "Operaciones",
     date(2025, 2, 17), "450.00", BOT, "Cliente Apodaca", H_CAMPO, None, "", False),
    ("Iván", "Reyna", "Escamilla", "H", date(1994, 3, 28), "Monterrey Centro", "Chofer", "Operaciones",
     date(2022, 5, 30), "480.00", BOT, "Ruta Santa Catarina", H_CAMPO, None, "3%", False),
    ("Diana", "Aguirre", "Moreno", "M", date(1991, 7, 8), "Monterrey Centro", "Técnico instalador", "Operaciones",
     date(2019, 12, 2), "315.04", BOT, "Obra Cumbres", H_CAMPO, None, "", False),
]

VALOR_CURP = {c: i for i, c in enumerate("0123456789ABCDEFGHIJKLMNÑOPQRSTUVWXYZ")}
VALOR_RFC = {c: i for i, c in enumerate("0123456789ABCDEFGHIJKLMN&OPQRSTUVWXYZ Ñ")}
PARTICULAS = {"DA", "DAS", "DE", "DEL", "DER", "DI", "DIE", "DD", "EL", "LA", "LOS", "LAS", "LE", "LES", "MAC", "MC",
              "VAN", "VON", "Y"}


def _limpio(s):
    s = unicodedata.normalize("NFKD", s.upper().replace("Ñ", "X")).encode("ascii", "ignore").decode()
    palabras = [p for p in s.split() if p not in PARTICULAS]
    return palabras


def _nombre_curp(nombre):
    p = _limpio(nombre)
    return p[1] if len(p) > 1 and p[0] in ("MARIA", "MA", "JOSE", "J") else p[0]


def curp(nombre, ap, am, sexo, nac):
    a, b, n = " ".join(_limpio(ap)), " ".join(_limpio(am)), _nombre_curp(nombre)
    vocal = next((c for c in a[1:] if c in "AEIOU"), "X")
    cons = lambda s: next((c for c in s[1:] if c.isalpha() and c not in "AEIOU "), "X")
    base = f"{a[0]}{vocal}{b[0]}{n[0]}{nac:%y%m%d}{sexo}NL{cons(a)}{cons(b)}{cons(n)}{'0' if nac.year < 2000 else 'A'}"
    suma = sum(VALOR_CURP[c] * (18 - i) for i, c in enumerate(base))
    return base + str((10 - suma % 10) % 10)


def rfc(curp_, rnd):
    base = curp_[:10] + rnd.choice("ABCDEFGHJKLMNPRSTUVWXYZ123456789") + rnd.choice("ABCDEFGHJKLMNPRSTUVWXYZ123456789")
    suma = sum(VALOR_RFC[c] * (13 - i) for i, c in enumerate(base))
    r = 11 - suma % 11
    return base + ("0" if r == 11 else "A" if r == 10 else str(r))


def nss(ingreso, nac, consecutivo):
    base = f"43{ingreso:%y}{nac:%y}{consecutivo:04d}"
    suma = 0
    for i, c in enumerate(base):
        x = int(c) * (2 if i % 2 else 1)
        suma += x // 10 + x % 10
    return base + str((10 - suma % 10) % 10)


def sdi(salario, ingreso):
    anios = HOY.year - ingreso.year - ((HOY.month, HOY.day) < (ingreso.month, ingreso.day))
    vac = P.dias_vacaciones(anios + 1)
    factor = (Decimal(365) + 15 + Decimal(vac) * P.PRIMA_VACACIONAL) / 365
    return (salario * factor).quantize(C, ROUND_HALF_UP)


def cuota_imss(salario, sdi_, dias):
    """Cuota obrera aproximada (referencia). Salario mínimo: la paga el patrón (art. 36 LSS)."""
    if salario <= P.salario_minimo(2026):
        return Decimal("0.00")
    cuota = sdi_ * dias * Decimal("0.02375") + max(sdi_ - 3 * UMA, 0) * dias * Decimal("0.004")
    return cuota.quantize(C, ROUND_HALF_UP)


def isr_porcentaje(salario):
    """Tasa efectiva aproximada, solo como referencia para revisar contra CONTPAQi."""
    for tope, tasa in ((P.salario_minimo(2026), "0"), (400, "4.5"), (500, "7.2"), (650, "9.8"), (800, "12.1")):
        if salario <= Decimal(tope):
            return Decimal(tasa)
    return Decimal("14.6")


def filas(rnd=None):
    rnd = rnd or random.Random(2026)
    salida, curps = [], []
    for i, (nom, ap, am, sexo, nac, suc, puesto, depto, ingreso, sal, modo, sitio, horario, prest, caja, isr_monto) \
            in enumerate(EMPLEADOS, start=1):
        salario = Decimal(sal)
        semanal = modo == BOT
        dias = 7 if semanal else 15
        c = curp(nom, ap, am, sexo, nac)
        curps.append((c, nac))
        s = sdi(salario, ingreso)
        tasa = isr_porcentaje(salario)
        isr = f"${(salario * dias * tasa / 100).quantize(C, ROUND_HALF_UP)}" if isr_monto else f"{tasa}%"
        usuario = _limpio(nom)[0].lower() + "." + "".join(_limpio(ap)).lower()
        codigo = 900 + i
        salida.append([
            nom, ap, am, nac, f"+52 81 5550 {100 + i:04d}", f"{usuario}@correo-prueba.test", suc, puesto, depto,
            c, rfc(c, rnd), nss(ingreso, nac, 1000 + i * 37), ingreso, sal, str(s), "Semanal" if semanal else "Quincenal",
            isr, str(cuota_imss(salario, s, dias)), caja, "Sí" if prest else "No",
            prest[0] if prest else "", prest[1] if prest else "", prest[2] if prest else "",
            modo, sitio, horario, codigo, codigo if modo == PC else "",
        ])
    # Fila 22 (21 de datos): incompleta. Sin fecha de ingreso ni salario; préstamo activo sin saldo ni descuento.
    salida.append(["Tomás", "Benítez", "Cruz", date(1994, 5, 5), "+52 81 5550 0199", "tomas.benitez@correo-prueba.test",
                   "San Nicolás", "Vendedor", "Ventas", "", "", "", "", "", "", "Quincenal", "", "", "",
                   "Sí", "4000", "", "", PC, "", H_SUC, 921, 921])
    # Fila 23: errónea y no coincidente. CURP repetida de la fila 4 con otra fecha de nacimiento, RFC y NSS
    # inválidos, sucursal que no existe, SDI menor al salario, esquema mensual, correo sin @, ISR 45 %,
    # modalidad y horario desconocidos.
    repetida = curps[2][0]
    salida.append(["Lucía", "Garza", "Villarreal", date(1999, 2, 23), "81 5550 01", "lucia.garza-correo-prueba.test",
                   "Saltillo Norte", "Cajero", "Ventas", repetida, "GAVL99", "1234567890", date(2026, 11, 2),
                   "400.00", "380.00", "Mensual", "45%", "-10", "", "No", "", "", "",
                   "Tarjeta RFID", "", "Turno nocturno", 922, 922])
    return salida


def _csv_valor(v):
    return v.strftime("%d/%m/%Y") if isinstance(v, date) else v


def escribir_csv(datos):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(COLUMNAS)
    for f in datos:
        w.writerow([_csv_valor(v) for v in f])
    return buf.getvalue().encode("utf-8-sig")


def escribir_xlsx(datos):
    wb = Workbook()
    ws = wb.active
    ws.title = "Empleados"
    ws.append(COLUMNAS)
    numericas = {COLUMNAS.index(c) for c in ("Salario diario", "SDI", "Cuota IMSS", "Monto del préstamo",
                                             "Saldo del préstamo", "Descuento por periodo")}
    for f in datos:
        fila = []
        for i, v in enumerate(f):
            if i in numericas and v not in ("", None):
                v = float(v)
            elif not isinstance(v, (date, int, float)):
                v = str(v)
            fila.append(v)
        ws.append(fila)
    for celda in ws[1]:
        celda.font, celda.fill = Font(bold=True), PatternFill("solid", fgColor="E3E6EA")
    for fila in ws.iter_rows(min_row=2):
        for celda in fila:
            if isinstance(celda.value, date):
                celda.number_format = "DD/MM/YYYY"
            elif isinstance(celda.value, float):
                celda.number_format = "#,##0.00"
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = max(12, min(34, max(len(str(c.value or "")) for c in col) + 2))
    ws.freeze_panes = "B2"
    notas = wb.create_sheet("Notas")
    for linea in [
        ["Datos 100 % ficticios para pruebas. CURP, RFC y NSS tienen formato y dígito verificador válidos, pero no son de nadie."],
        ["Filas 2 a 21: 20 empleados válidos. Al confirmar reciben su ID automático (EMP-###)."],
        ["Fila 22: incompleta (sin fecha de ingreso ni salario; préstamo activo sin saldo ni descuento). Debe descartarse."],
        ["Fila 23: errónea y no coincidente (CURP repetida de la fila 4 con otra fecha de nacimiento, RFC/NSS inválidos, "
         "sucursal inexistente, SDI < salario, esquema mensual, correo sin @, ISR 45 %, modalidad y horario desconocidos). Debe descartarse."],
        ["Préstamos vigentes con saldo: filas 3, 5, 8, 12, 16 y 18 (la 18 tiene descuento mayor al saldo: último pago)."],
        ["Retención ISR: '9.8%' = porcentaje sobre percepciones; '$441.00' = monto por periodo. Igual en Caja de ahorro."],
        ["Cuota IMSS = cuota obrera aproximada por periodo (15 días quincenal, 7 semanal). Salario mínimo: 0 (art. 36 LSS)."],
        ["ISR e IMSS son referencia para revisar la prenómina: el cálculo oficial lo hace CONTPAQi."],
        ["Fila 6 trae un horario en texto (L-V 08:00-17:00): el sistema lo agrega al catálogo."],
    ]:
        notas.append(linea)
    notas.column_dimensions["A"].width = 140
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class Command(BaseCommand):
    help = "Genera empleados_prueba.csv y .xlsx (20 empleados ficticios + 2 filas erróneas) para la carga masiva."

    def add_arguments(self, parser):
        parser.add_argument("--salida", default=".", help="Carpeta donde se escriben los archivos")

    def handle(self, *args, **opts):
        carpeta = Path(opts["salida"])
        carpeta.mkdir(parents=True, exist_ok=True)
        datos = filas()
        (carpeta / "empleados_prueba.csv").write_bytes(escribir_csv(datos))
        (carpeta / "empleados_prueba.xlsx").write_bytes(escribir_xlsx(datos))
        self.stdout.write(self.style.SUCCESS(f"{len(datos)} filas escritas en {carpeta.resolve()}"))
