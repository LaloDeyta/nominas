"""Carga datos FICTICIOS para la demo: catálogos, 50 empleados, checadas, ausencias y periodos.

Uso: python manage.py cargar_demo [--password CLAVE]
Las fechas se generan alrededor de hoy, así la demo siempre tiene datos recientes.
"""
import io
import os
import random
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, User
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from personal.models import (Ausencia, Checada, ConceptoCONTPAQi, Departamento, DiaFestivo, EnlaceChecada, Empleado,
                             Horario, PeriodoNomina, Puesto, RelojZK, Revision, SecuenciaID, SitioCampo,
                             SolicitudHorasExtra, Sucursal)
from personal.servicios import checado, prenomina

NOMBRES_M = ["Ana", "Lucía", "Mariana", "Sofía", "Daniela", "Paola", "Fernanda", "Valeria", "Karla", "Rosa", "Laura",
             "Diana", "Gabriela", "Claudia", "Mónica", "Patricia", "Elena", "Andrea", "Brenda", "Carmen"]
NOMBRES_H = ["Luis", "Carlos", "Jorge", "Miguel", "José", "Juan", "Ricardo", "Fernando", "Alejandro", "Raúl", "Óscar",
             "Héctor", "Roberto", "Eduardo", "Sergio", "Arturo", "Iván", "Pablo", "Diego", "Manuel"]
APELLIDOS = ["García", "Martínez", "López", "Hernández", "González", "Pérez", "Rodríguez", "Sánchez", "Ramírez", "Cruz",
             "Flores", "Gómez", "Morales", "Vázquez", "Reyes", "Jiménez", "Torres", "Díaz", "Gutiérrez", "Ruiz",
             "Mendoza", "Aguilar", "Ortiz", "Castillo", "Treviño", "Garza", "Salinas", "Villarreal", "Cantú", "Elizondo"]


def _sin_acento(t):
    import unicodedata
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper()


def curp_ficticia(nombre, ap, am, nac, sexo, rnd):
    a, b, n = _sin_acento(ap), _sin_acento(am), _sin_acento(nombre)
    vocal = next((c for c in a[1:] if c in "AEIOU"), "X")
    cons = lambda s: next((c for c in s[1:] if c.isalpha() and c not in "AEIOU"), "X")
    return f"{a[0]}{vocal}{b[0]}{n[0]}{nac:%y%m%d}{sexo}NL{cons(a)}{cons(b)}{cons(n)}{rnd.choice('0A')}{rnd.randint(0, 9)}"


def selfie(iniciales, color):
    img = Image.new("RGB", (120, 160), color)
    d = ImageDraw.Draw(img)
    d.ellipse((30, 30, 90, 90), fill=(231, 243, 242))
    d.rectangle((25, 100, 95, 160), fill=(231, 243, 242))
    d.text((48, 52), iniciales, fill=(11, 110, 105))
    d.text((4, 4), "DEMO", fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=60)
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def quincena(fecha):
    if fecha.day <= 15:
        return date(fecha.year, fecha.month, 1), date(fecha.year, fecha.month, 15), (fecha.month - 1) * 2 + 1
    ultimo = (date(fecha.year + (fecha.month == 12), fecha.month % 12 + 1, 1) - timedelta(days=1))
    return date(fecha.year, fecha.month, 16), ultimo, (fecha.month - 1) * 2 + 2


def recargar_catalogos_de_migraciones():
    """flush borra también lo que sembraron las migraciones (formatos ZD, tablas fiscales): se repone."""
    from importlib import import_module
    for app, modulo in (("empresas", "empresas.migrations.0002_plantillas_base_zada"),
                        ("nomina_fiscal", "nomina_fiscal.migrations.0003_plantilla_recibo")):
        if apps.is_installed(app):
            import_module(modulo).crear(apps, None)
    if apps.is_installed("nomina_fiscal"):
        from nomina_fiscal.servicios.tablas import asegurar_datos_base
        asegurar_datos_base()


class Command(BaseCommand):
    help = "Borra la base de la demo y carga datos ficticios"

    def add_arguments(self, parser):
        parser.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", "demo1234"))
        parser.add_argument("--semilla", type=int, default=7)

    def handle(self, *args, **o):
        rnd = random.Random(o["semilla"])
        call_command("flush", interactive=False, verbosity=0)
        recargar_catalogos_de_migraciones()
        ahora = timezone.localtime()
        hoy = ahora.date()
        self.stdout.write("Catálogos…")
        rh_grupo, _ = Group.objects.get_or_create(name="RH")
        sup_grupo, _ = Group.objects.get_or_create(name="Supervisor")
        rh = User.objects.create_superuser("rh", "", o["password"], first_name="Daniela", last_name="Ortiz (RH)")
        rh.groups.add(rh_grupo)
        sup_user = User.objects.create_user("supervisor", "", o["password"], first_name="Raúl", last_name="Treviño")
        sup_user.groups.add(sup_grupo)

        SecuenciaID.objects.create(prefijo="EMP", separador="-", relleno=3, siguiente=1)
        sucs = [Sucursal.objects.create(nombre="Monterrey Centro", direccion="Centro, Monterrey, N.L.", lat=25.6714, lng=-100.3094, radio_m=120),
                Sucursal.objects.create(nombre="San Nicolás", direccion="San Nicolás de los Garza, N.L.", lat=25.7417, lng=-100.2830, radio_m=120),
                Sucursal.objects.create(nombre="Guadalupe", direccion="Guadalupe, N.L.", lat=25.6775, lng=-100.2597, radio_m=120)]
        sitios = [SitioCampo.objects.create(nombre="Obra Cumbres", lat=25.7395, lng=-100.3940, radio_m=200),
                  SitioCampo.objects.create(nombre="Cliente Apodaca", lat=25.7820, lng=-100.1880, radio_m=250),
                  SitioCampo.objects.create(nombre="Ruta Santa Catarina", lat=25.6730, lng=-100.4580, radio_m=300)]
        for s, serie in zip(sucs, ["CQZ7231060001", "CQZ7231060002", "BOCK194960003"]):
            RelojZK.objects.create(sucursal=s, numero_serie=serie, modelo="ZKTeco MB360", forma="ADMS")
        h_suc = Horario.objects.create(nombre="Sucursal L-S 9:00-18:00", hora_entrada=time(9), hora_salida=time(18), minutos_comida=60, dias_laborales="0,1,2,3,4,5")
        h_dom = Horario.objects.create(nombre="Sucursal Ma-Do 9:00-18:00 (descansa lunes)", hora_entrada=time(9), hora_salida=time(18), minutos_comida=60, dias_laborales="1,2,3,4,5,6")
        h_campo = Horario.objects.create(nombre="Campo L-S 8:00-17:00", hora_entrada=time(8), hora_salida=time(17), minutos_comida=60, dias_laborales="0,1,2,3,4,5")
        deps = {n: Departamento.objects.create(nombre=n) for n in ["Ventas", "Operaciones", "Administración"]}
        pu = {}
        for n, d in [("Gerente de sucursal", "Ventas"), ("Vendedor", "Ventas"), ("Cajero", "Ventas"), ("Almacenista", "Operaciones"),
                     ("Técnico instalador", "Operaciones"), ("Supervisor de campo", "Operaciones"), ("Chofer", "Operaciones"),
                     ("Auxiliar administrativo", "Administración")]:
            pu[n] = Puesto.objects.create(nombre=n, departamento=deps[d])
        anio = hoy.year
        for f, dsc in [(date(anio, 1, 1), "Año Nuevo"), (date(anio, 5, 1), "Día del Trabajo"), (date(anio, 9, 16), "Independencia"),
                       (date(anio, 12, 25), "Navidad"), (date(anio + 1, 1, 1), "Año Nuevo")]:
            DiaFestivo.objects.get_or_create(fecha=f, defaults={"descripcion": dsc})
        # Tercer lunes de noviembre y primer lunes de febrero (art. 74 LFT)
        for mes, n, dsc in [(11, 3, "Revolución Mexicana"), (2, 1, "Constitución"), (3, 3, "Natalicio de Benito Juárez")]:
            d = date(anio, mes, 1)
            d += timedelta(days=(0 - d.weekday()) % 7 + 7 * (n - 1))
            DiaFestivo.objects.get_or_create(fecha=d, defaults={"descripcion": dsc})
        for clave, arch, num, nom, modo, conf in [
            ("SUELDO", "PDO", "001", "Sueldo", "IMPORTE", True), ("SUBSIDIO", "PDO", "035", "Subs al Empleo mes", "IMPORTE", True),
            ("AJUSTE_NETO", "PDO", "099", "Ajuste al neto", "IMPORTE", True),
            ("FALTAS", "DYH", "?", "Faltas", "VALOR", False), ("INCAPACIDAD", "DYH", "?", "Incapacidad", "VALOR", False),
            ("VACACIONES", "DYH", "?", "Vacaciones", "VALOR", False), ("PERMISO_SIN_GOCE", "DYH", "?", "Permiso sin goce", "VALOR", False),
            ("HE_DOBLES", "DYH", "?", "Horas extra dobles", "VALOR", False), ("HE_TRIPLES", "DYH", "?", "Horas extra triples", "VALOR", False),
            ("DOMINGOS", "DYH", "?", "Domingos trabajados", "VALOR", False), ("PRIMA_DOMINICAL", "PDO", "?", "Prima dominical", "IMPORTE", False),
            ("DESCANSO_LABORADO", "PDO", "?", "Descanso laborado", "IMPORTE", False), ("FESTIVO_LABORADO", "PDO", "?", "Festivo laborado", "IMPORTE", False),
            ("PRIMA_VACACIONAL", "PDO", "?", "Prima vacacional", "IMPORTE", False),
            ("PRESTAMO", "PDO", "?", "Préstamo", "IMPORTE", False), ("CAJA_AHORRO", "PDO", "?", "Caja de ahorro", "IMPORTE", False)]:
            ConceptoCONTPAQi.objects.create(clave_interna=clave, archivo=arch, numero=num, nombre=nom, modo=modo, confirmado=conf)

        ini_prev, fin_prev, n_prev = quincena(quincena(hoy)[0] - timedelta(days=1))
        ini_act, fin_act, n_act = quincena(hoy)
        ini_sig, fin_sig, n_sig = quincena(fin_act + timedelta(days=1))
        for i, f, n in [(ini_prev, fin_prev, n_prev), (ini_act, fin_act, n_act), (ini_sig, fin_sig, n_sig)]:
            PeriodoNomina.objects.create(ejercicio=i.year, numero=n, fecha_inicio=i, fecha_fin=f)

        self.stdout.write("Empleados ficticios…")
        pin_hash = make_password("1234")
        usados = set()

        def nombre_unico():
            while True:
                sexo = rnd.choice("HM")
                nom = rnd.choice(NOMBRES_H if sexo == "H" else NOMBRES_M)
                ap, am = rnd.sample(APELLIDOS, 2)
                if (nom, ap, am) not in usados:
                    usados.add((nom, ap, am))
                    return sexo, nom, ap, am

        def crear(puesto, horario, modalidad, sucursal=None, sitio=None, supervisor=None, salario=None, codigo=None):
            sexo, nom, ap, am = nombre_unico()
            nac = date(rnd.randint(1970, 2003), rnd.randint(1, 12), rnd.randint(1, 28))
            ingreso = hoy - timedelta(days=rnd.choice([rnd.randint(40, 360), rnd.randint(366, 3000), rnd.randint(3000, 6000)]))
            curp = curp_ficticia(nom, ap, am, nac, sexo, rnd)
            e = Empleado(nombre=nom, apellidos=f"{ap} {am}", fecha_nacimiento=nac, curp=curp, rfc=curp[:10] + "AB" + str(rnd.randint(0, 9)),
                         nss=f"{rnd.randint(10, 99)}{nac:%y}{rnd.randint(1000000, 9999999)}", telefono_whatsapp=f"+5281{rnd.randint(10000000, 99999999)}",
                         modalidad=modalidad, sucursal=sucursal, sitio_campo=sitio, departamento=puesto.departamento, puesto=puesto,
                         horario=horario, supervisor=supervisor, salario_diario=Decimal(salario or rnd.choice([330, 350, 380, 400, 420, 450, 480, 520])),
                         fecha_ingreso=ingreso, contpaqi_codigo=codigo, pin_kiosco=pin_hash)
            e.save()
            e.pin_reloj = e.contpaqi_codigo
            e.save(update_fields=["pin_reloj"])
            return e

        codigo = iter(range(101, 300))
        emps = []
        sup_campo = crear(pu["Supervisor de campo"], h_campo, "MIXTO", sucursal=sucs[0], sitio=sitios[0], salario=650, codigo=next(codigo))
        sup_campo.usuario = sup_user
        sup_campo.save(update_fields=["usuario"])
        emps.append(sup_campo)
        for s in sucs:
            ger = crear(pu["Gerente de sucursal"], h_suc, "SUCURSAL", sucursal=s, salario=720, codigo=next(codigo))
            emps.append(ger)
            n = 11 if s != sucs[2] else 9
            for i in range(n):
                p = rnd.choice([pu["Vendedor"], pu["Vendedor"], pu["Cajero"], pu["Almacenista"], pu["Auxiliar administrativo"]])
                emps.append(crear(p, h_dom if i % 4 == 0 else h_suc, "SUCURSAL", sucursal=s, supervisor=ger, codigo=next(codigo)))
        for i in range(15):
            p = pu["Chofer"] if i % 5 == 0 else pu["Técnico instalador"]
            sal = 315.04 if i == 3 else None  # uno con salario mínimo (art. 36 LSS)
            emps.append(crear(p, h_campo, "CAMPO", sucursal=sucs[0], sitio=sitios[i % 3], supervisor=sup_campo, salario=sal, codigo=next(codigo)))
        Empleado.objects.filter(pk=emps[5].pk).update(contpaqi_codigo=None)  # alta reciente: aún sin código CONTPAQi

        self.stdout.write(f"{len(emps)} empleados. Generando checadas desde {ini_prev:%d/%m/%Y}…")
        festivos = set(DiaFestivo.objects.values_list("fecha", flat=True))
        eventos = []  # (momento, empleado, tipo_evento, extra)
        extras = []
        ausentes = {}
        # Ausencias ficticias
        vac1, vac2, inc1, psg1 = emps[8], emps[20], emps[30], emps[14]
        for e, tipo, d0, d1, est, folio in [
            (vac1, "VAC", ini_prev + timedelta(days=2), ini_prev + timedelta(days=6), "APROBADA", ""),
            (vac2, "VAC", max(ini_act, hoy - timedelta(days=4)), max(ini_act, hoy - timedelta(days=4)) + timedelta(days=2), "APROBADA", ""),
            (inc1, "INC", hoy - timedelta(days=6), hoy - timedelta(days=4), "APROBADA", "AB123456"),
            (psg1, "PSG", hoy - timedelta(days=3), hoy - timedelta(days=3), "APROBADA", ""),
            (emps[11], "VAC", hoy + timedelta(days=10), hoy + timedelta(days=14), "PENDIENTE", ""),
            (emps[40], "PCG", hoy + timedelta(days=2), hoy + timedelta(days=2), "PENDIENTE", "")]:
            if tipo == "VAC" and Empleado.objects.get(pk=e.pk).fecha_ingreso > hoy - timedelta(days=366):
                Empleado.objects.filter(pk=e.pk).update(fecha_ingreso=hoy - timedelta(days=800))
            Ausencia.objects.create(empleado=e, tipo=tipo, fecha_inicio=d0, fecha_fin=d1, estatus=est, folio_incapacidad=folio,
                                    motivo="Dato ficticio de demo", decidido_por=rh if est == "APROBADA" else None)
            if est == "APROBADA":
                d = d0
                while d <= d1:
                    ausentes[(e.pk, d)] = True
                    d += timedelta(days=1)
        emps = list(Empleado.objects.select_related("horario", "sitio_campo", "sucursal").order_by("numero"))
        d = ini_prev
        while d <= hoy:
            for e in emps:
                if d < e.fecha_ingreso or (e.pk, d) in ausentes:
                    continue
                h = e.horario
                laboral = h.es_laboral(d) and d not in festivos
                if not laboral:
                    if rnd.random() > 0.03:  # casi nadie trabaja en descanso o festivo
                        continue
                elif rnd.random() < 0.035:
                    continue  # falta
                base = timezone.make_aware(datetime.combine(d, h.hora_entrada))
                ent = base + timedelta(minutes=rnd.randint(-12, 6))
                if rnd.random() < 0.09:
                    ent = base + timedelta(minutes=rnd.randint(16, 45))
                com = base.replace(hour=14) + timedelta(minutes=rnd.randint(-25, 20))
                reg = com + timedelta(minutes=rnd.randint(52, 72))
                sal = timezone.make_aware(datetime.combine(d, h.hora_salida)) + timedelta(minutes=rnd.randint(0, 18))
                if rnd.random() < 0.08:
                    sal += timedelta(minutes=rnd.choice([60, 90, 120, 150, 180]))
                    horas = Decimal((sal - timezone.make_aware(datetime.combine(d, h.hora_salida))).seconds // 1800) / 2
                    extras.append((e, d, horas))
                marcas = [("ENTRADA", ent), ("SALIDA_COMIDA", com), ("REGRESO_COMIDA", reg), ("SALIDA", sal)]
                if rnd.random() < 0.04:
                    marcas = marcas[:1] + marcas[3:]  # no checó comida
                for tipo, momento in marcas:
                    if momento < ahora:
                        eventos.append((momento, e, tipo))
            d += timedelta(days=1)
        eventos.sort(key=lambda x: x[0])
        relojes = {r.sucursal_id: r for r in RelojZK.objects.all()}
        colores = [(11, 110, 105), (29, 78, 137), (180, 83, 9), (30, 107, 52), (91, 100, 112)]
        fotos = {e.pk: selfie(e.iniciales, colores[e.pk % 5]) for e in emps}
        with transaction.atomic():
            for i, (momento, e, tipo) in enumerate(eventos):
                if e.modalidad == "SUCURSAL":
                    verif = "1" if rnd.random() > 0.04 else "0"
                    linea = f"{e.pin_reloj or 999}\t{timezone.localtime(momento):%Y-%m-%d %H:%M:%S}\t{['0', '2', '3', '1'][['ENTRADA', 'SALIDA_COMIDA', 'REGRESO_COMIDA', 'SALIDA'].index(tipo)]}\t{verif}\t0\t0"
                    checado.procesar_lineas_reloj(relojes[e.sucursal_id], linea, recibido_en=momento + timedelta(seconds=rnd.randint(2, 40)))
                else:
                    destino = e.sitio_campo or e.sucursal
                    dist = rnd.uniform(5, destino.radio_m * 0.7)
                    if tipo in ("ENTRADA", "SALIDA") and rnd.random() < 0.12:
                        dist = rnd.uniform(destino.radio_m + 150, 900)
                    ang = rnd.uniform(0, 6.28)
                    import math
                    lat = destino.lat + dist * math.cos(ang) / 111320
                    lng = destino.lng + dist * math.sin(ang) / (111320 * math.cos(math.radians(destino.lat)))
                    enlace = EnlaceChecada.objects.create(empleado=e, tipo=tipo, token=secrets.token_urlsafe(24),
                                                          creado_en=momento - timedelta(seconds=40), expira_en=momento + timedelta(seconds=80))
                    motivo = rnd.choice(["Me mandaron a la bodega del cliente", "Material en otra obra", "Tráfico, checé en el camino"]) if dist > destino.radio_m else ""
                    checado.registrar_checada_campo(enlace, lat, lng, round(rnd.uniform(6, 35), 1), fotos[e.pk], motivo, ahora=momento)
            # Registros de un PIN que nadie tiene (bandeja Sin asignar)
            r0 = relojes[sucs[1].pk]
            for k in range(2):
                m = timezone.make_aware(datetime.combine(hoy - timedelta(days=k + 1), time(9, 3 + k)))
                checado.procesar_lineas_reloj(r0, f"777\t{timezone.localtime(m):%Y-%m-%d %H:%M:%S}\t0\t1\t0\t0", recibido_en=m)
            # Decisiones del supervisor sobre lo pendiente de días anteriores (lo reciente queda en la bandeja)
            for c in Checada.objects.filter(estatus="PENDIENTE", ocurrida_en__lt=timezone.make_aware(datetime.combine(hoy - timedelta(days=2), time()))):
                dec = "APROBADA" if rnd.random() < 0.8 else "RECHAZADA"
                Revision.objects.create(checada=c, decision=dec, revisado_por=sup_user if c.canal == "WHATSAPP" else rh,
                                        comentario="Confirmado con el cliente" if dec == "APROBADA" else "No estaba asignado a ese lugar",
                                        decidido_en=c.hora_servidor + timedelta(hours=rnd.randint(1, 20)))
                c.estatus = "VALIDA" if dec == "APROBADA" else "RECHAZADA"
                c.save(update_fields=["estatus"])
            for e, dia, horas in extras:
                if dia >= hoy:
                    continue
                pendiente = dia >= hoy - timedelta(days=2)
                aprobada = not pendiente and rnd.random() < 0.85
                SolicitudHorasExtra.objects.create(
                    empleado=e, fecha=dia, horas_solicitadas=horas, motivo=rnd.choice(["Inventario", "Cierre de instalación", "Entrega urgente", "Cubrir turno"]),
                    origen="WHATSAPP" if e.modalidad == "CAMPO" else "RELOJ",
                    estatus="PENDIENTE" if pendiente else ("APROBADA" if aprobada else "RECHAZADA"),
                    horas_aprobadas=horas if aprobada else 0, decidido_por=None if pendiente else (sup_user if e.modalidad == "CAMPO" else rh),
                    decidido_en=None if pendiente else timezone.now())
        self.stdout.write("Calculando prenómina de los periodos…")
        for p in PeriodoNomina.objects.all():
            if p.fecha_inicio <= hoy:
                prenomina.calcular_periodo(p)
        prev = PeriodoNomina.objects.get(fecha_inicio=ini_prev)
        if apps.is_installed("nomina_fiscal"):
            # Empresa ficticia con timbrado simulado; el periodo anterior se autoriza con pólizas y tesorería
            from nomina_fiscal.servicios import cierre, demo
            demo.preparar_empresa_demo()
            cierre.autorizar(prev, "NATIVA", rh)
        else:
            prev.estatus = "AUTORIZADO"
            prev.save()
        self.stdout.write(self.style.SUCCESS(
            f"Listo: {Empleado.objects.count()} empleados, {Checada.objects.count()} checadas, "
            f"{Checada.objects.filter(estatus='PENDIENTE').count()} por autorizar. Usuarios: rh / supervisor (contraseña: la indicada)."))
