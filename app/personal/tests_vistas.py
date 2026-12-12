"""Pruebas de integración de las vistas: permisos, cada submódulo y casos de error.

Complementan tests.py (reglas de negocio). Corren igual en SQLite y en PostgreSQL:
    python manage.py test personal
    DATABASE_URL=postgres://usuario:clave@localhost/base python manage.py test personal
"""
import csv
import io
import json
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings, tag
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .models import (Ausencia, Checada, Empleado, KioscoRegistrado, LoteImportacion, Movimiento, PeriodoNomina,
                     Prenomina, RegistroReloj, SolicitudHorasExtra)
from .servicios import checado
from .tests import GIF, Base

URLS_RH = ["/relojes/", "/prenomina/", "/empleados/alta/", "/empleados/importar/"]


@override_settings(ALLOWED_HOSTS=["testserver"])
class Equipo(Base):
    """Base con un supervisor de campo y su equipo, más un empleado de sucursal fuera de su equipo."""

    def setUp(self):
        super().setUp()
        self.jefe = self.emp(nombre="Raúl", apellidos="Supervisor Ficticio")
        self.sup = User.objects.create_user("supervisor", password="x" * 10)
        self.jefe.usuario = self.sup
        self.jefe.save()
        self.campo = self.emp(nombre="Pedro", modalidad="CAMPO", sitio_campo=self.sitio, supervisor=self.jefe,
                              pin_kiosco=make_password("1234"))
        self.otro = self.emp(nombre="Olga", pin_reloj=41, pin_kiosco=make_password("1234"))
        self.periodo = PeriodoNomina.objects.create(ejercicio=2026, numero=23, fecha_inicio=date(2026, 12, 1),
                                                    fecha_fin=date(2026, 12, 15))


class PermisosTests(Equipo):
    def test_anonimo_va_al_login(self):
        for url in ["/", "/empleados/", "/checadas/", "/mapa/", "/autorizaciones/", "/vacaciones/", "/relojes/",
                    "/reportes/asistencia/", "/prenomina/", "/simulador/whatsapp/"]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r.url.startswith("/entrar/"), url)

    def test_supervisor_no_entra_a_paginas_de_rh(self):
        self.client.force_login(self.sup)
        for url in URLS_RH + [f"/prenomina/{self.periodo.pk}/", f"/prenomina/{self.periodo.pk}/contpaqi.xlsx",
                              f"/empleados/{self.campo.numero}/editar/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post("/kiosco/registrar/", {"sucursal": self.suc.pk}).status_code, 403)

    def test_supervisor_solo_ve_a_su_equipo(self):
        self.client.force_login(self.sup)
        r = self.client.get("/empleados/")
        self.assertContains(r, self.campo.numero)
        self.assertNotContains(r, self.otro.numero)
        self.assertEqual(self.client.get(f"/empleados/{self.otro.numero}/").status_code, 404)
        self.assertEqual(self.client.get(f"/empleados/{self.campo.numero}/").status_code, 200)

    def test_supervisor_no_decide_checadas_de_otro_equipo(self):
        c = Checada.objects.create(empleado=self.otro, tipo="ENTRADA", canal="WEB", ocurrida_en=timezone.now(),
                                   estatus="PENDIENTE")
        self.client.force_login(self.sup)
        r = self.client.post(f"/autorizaciones/checada/{c.pk}/", {"decision": "APROBADA"})
        self.assertEqual(r.status_code, 404)

    def test_menu_del_supervisor_no_ofrece_paginas_de_rh(self):
        RegistroReloj.objects.create(reloj=self.reloj, pin="777", hora_reloj=timezone.now(), recibido_en=timezone.now(),
                                     estatus="SIN_ASIGNAR")
        self.client.force_login(self.sup)
        html = self.client.get("/").content.decode()
        for url in URLS_RH:
            self.assertNotIn(f'href="{url}"', html, url)


class SaludTests(TestCase):
    def test_salud_sin_sesion(self):
        r = self.client.get("/salud/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertIn("no-cache", r["Cache-Control"])


class TodasLasPaginasTests(Equipo):
    """Cada pantalla abre sin error para RH y para el supervisor."""

    def test_paginas_responden_200(self):
        checado.procesar_lineas_reloj(self.reloj, f"41\t{timezone.localdate()} 09:01:00\t0\t1")
        self.client.force_login(self.rh)
        self.client.post(f"/prenomina/{self.periodo.pk}/", {"accion": "calcular"})
        pre = Prenomina.objects.first()
        comunes = ["/", "/empleados/", "/empleados/?estatus=", "/empleados/?q=Pedro", f"/empleados/{self.campo.numero}/",
                   "/checadas/", "/checadas/?canal=RELOJ_ZK&estatus=VALIDA", "/mapa/", "/autorizaciones/",
                   "/vacaciones/", "/reportes/asistencia/", "/reportes/asistencia/?modalidad=CAMPO",
                   "/simulador/whatsapp/", "/kiosco/", "/empleados/importar/plantilla.xlsx"]
        solo_rh = URLS_RH + [f"/prenomina/{self.periodo.pk}/", f"/prenomina/linea/{pre.pk}/",
                             f"/empleados/{self.otro.numero}/editar/", "/admin/"]
        self.client.force_login(self.rh)
        self.rh.is_staff = self.rh.is_superuser = True
        self.rh.save()
        for url in comunes + solo_rh:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(self.sup)
        for url in comunes:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_parametros_basura_no_tiran_el_servidor(self):
        self.client.force_login(self.rh)
        for url in ["/reportes/asistencia/?periodo=abc", "/reportes/asistencia/?sucursal=xyz",
                    "/reportes/asistencia/?desde=2026-99-99", "/checadas/?desde=ayer&hasta=", "/mapa/?empleado=NOEXISTE"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_reporte_limita_a_31_dias(self):
        self.client.force_login(self.rh)
        r = self.client.get("/reportes/asistencia/?desde=2026-01-01&hasta=2026-12-31")
        self.assertEqual(len(r.context["fechas"]), 32)


class AltaVistaTests(Equipo):
    def datos(self, **kw):
        d = {"nombre": "Nuevo", "apellidos": "Ficticio Alta", "fecha_ingreso": "2026-12-01", "salario_diario": "450",
             "modalidad": "SUCURSAL", "sucursal": self.suc.pk, "horario": self.h.pk, "curp": "", "rfc": "", "nss": "",
             "telefono_whatsapp": "", "email": "", "pin_kiosco_nuevo": "4321"}
        d.update(kw)
        return d

    def test_alta_asigna_id_y_guarda_pin_con_hash(self):
        self.client.force_login(self.rh)
        r = self.client.post("/empleados/alta/", self.datos())
        e = Empleado.objects.get(nombre="Nuevo")
        self.assertRedirects(r, f"/empleados/{e.numero}/")
        self.assertEqual(e.numero, "EMP-004")
        self.assertNotEqual(e.pin_kiosco, "4321")
        self.assertTrue(e.pin_kiosco.startswith("pbkdf2_"))

    def test_alta_valida_curp_salario_y_campo(self):
        self.client.force_login(self.rh)
        r = self.client.post("/empleados/alta/", self.datos(curp="MALA", salario_diario="100", modalidad="CAMPO",
                                                            pin_kiosco_nuevo="12"))
        errores = r.context["form"].errors
        self.assertEqual(set(errores), {"curp", "salario_diario", "sitio_campo", "pin_kiosco_nuevo"})
        self.assertFalse(Empleado.objects.filter(nombre="Nuevo").exists())

    def test_edicion_registra_movimientos(self):
        self.client.force_login(self.rh)
        e = self.otro
        datos = self.datos(nombre=e.nombre, apellidos=e.apellidos, fecha_ingreso="2023-01-10", salario_diario="500",
                           pin_reloj=41, pin_kiosco_nuevo="")
        r = self.client.post(f"/empleados/{e.numero}/editar/", datos)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Movimiento.objects.filter(empleado=e, tipo="AUMENTO").exists())
        e.refresh_from_db()
        self.assertEqual(e.salario_diario, Decimal("500"))
        self.assertTrue(e.pin_kiosco)  # dejar el PIN vacío no lo borra


class ImportacionVistaTests(Equipo):
    def test_excel_con_remapeo_y_confirmacion(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Nombre", "Apellidos", "Ingreso", "Sueldo diario", "Sucursal", "Notas"])
        ws.append(["Zoe", "Excel Uno", date(2026, 3, 1), 410, "Monterrey Centro", "x"])
        ws.append(["Yago", "Excel Dos", "2026-03-02", 420, "Monterrey Centro", "y"])
        buf = io.BytesIO()
        wb.save(buf)
        self.client.force_login(self.rh)
        r = self.client.post("/empleados/importar/", {"archivo": SimpleUploadedFile("alta.xlsx", buf.getvalue())})
        lote = LoteImportacion.objects.get()
        self.assertRedirects(r, f"/empleados/importar/{lote.pk}/")
        self.assertEqual(lote.filas_ok, 2)
        # Descartar a mano la columna de salario: las filas quedan con error
        campos = {f"campo_{i}": m["campo"] or "" for i, m in lote.mapeo.items()}
        idx = next(i for i, m in lote.mapeo.items() if m["encabezado"] == "Sueldo diario")
        campos[f"campo_{idx}"] = ""
        self.client.post(f"/empleados/importar/{lote.pk}/", {"accion": "remapear", **campos})
        lote.refresh_from_db()
        self.assertEqual(lote.filas_ok, 0)
        campos[f"campo_{idx}"] = "salario_diario"
        self.client.post(f"/empleados/importar/{lote.pk}/", {"accion": "remapear", **campos})
        r = self.client.post(f"/empleados/importar/{lote.pk}/", {"accion": "confirmar"})
        self.assertRedirects(r, "/empleados/")
        self.assertEqual(list(Empleado.objects.filter(apellidos__startswith="Excel").values_list("numero", flat=True)),
                         ["EMP-004", "EMP-005"])
        # Un lote confirmado no se confirma dos veces
        self.client.post(f"/empleados/importar/{lote.pk}/", {"accion": "confirmar"})
        self.assertEqual(Empleado.objects.filter(apellidos__startswith="Excel").count(), 2)

    def test_cancelar_y_archivo_no_soportado(self):
        self.client.force_login(self.rh)
        r = self.client.post("/empleados/importar/", {"archivo": SimpleUploadedFile("a.pdf", b"%PDF")})
        self.assertFalse(r.context["form"].is_valid())
        self.client.post("/empleados/importar/", {"archivo": SimpleUploadedFile(
            "a.csv", "Nombre,Apellidos,Fecha de ingreso,Salario diario\nA,B,2026-01-02,400\n".encode())})
        lote = LoteImportacion.objects.get()
        self.client.post(f"/empleados/importar/{lote.pk}/", {"accion": "cancelar"})
        lote.refresh_from_db()
        self.assertEqual(lote.estatus, "CANCELADO")
        self.assertFalse(Empleado.objects.filter(nombre="A").exists())

    def test_plantilla_es_excel_valido(self):
        self.client.force_login(self.rh)
        r = self.client.get("/empleados/importar/plantilla.xlsx")
        wb = load_workbook(io.BytesIO(r.content))
        self.assertIn("Nombre(s)", [c.value for c in wb.active[1]])


class ChecadasVistaTests(Equipo):
    def test_exportar_csv_y_excel(self):
        checado.procesar_lineas_reloj(self.reloj, f"41\t{timezone.localdate()} 09:01:00\t0\t1")
        self.client.force_login(self.rh)
        r = self.client.get("/checadas/?formato=csv")
        filas = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        self.assertEqual(filas[0][:3], ["Fecha", "Hora", "ID"])
        self.assertEqual(filas[1][2], self.otro.numero)
        r = self.client.get("/checadas/?formato=xlsx")
        ws = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual(ws["C2"].value, self.otro.numero)


class RelojVistaTests(Equipo):
    def test_saludo_adms_y_tablas_no_attlog(self):
        r = self.client.get("/iclock/cdata?SN=SERIE001&options=all")
        self.assertContains(r, "GET OPTION FROM: SERIE001")
        self.reloj.refresh_from_db()
        self.assertIsNotNone(self.reloj.ultima_conexion)
        r = self.client.post("/iclock/cdata?SN=SERIE001&table=OPERLOG", "OPLOG 4\t0\t2026-12-01", content_type="text/plain")
        self.assertContains(r, "OK")
        self.assertEqual(self.client.get("/iclock/getrequest?SN=SERIE001").status_code, 200)
        self.assertEqual(self.client.get("/iclock/getrequest?SN=NOEXISTE").status_code, 403)

    def test_linea_corrupta_no_tumba_el_lote(self):
        hoy = timezone.localdate()
        cuerpo = f"41\t2026-13-45 08:00:00\t0\t1\n41\t{hoy} 09:00:00\t0\t1\n"
        r = self.client.post("/iclock/cdata?SN=SERIE001&table=ATTLOG", cuerpo, content_type="text/plain")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.otro.checadas.count(), 1)

    def test_pin_gigante_va_a_sin_asignar(self):
        pin = "9" * 25
        r = self.client.post("/iclock/cdata?SN=SERIE001&table=ATTLOG", f"{pin}\t2026-12-01 08:00:00\t0\t1",
                             content_type="text/plain")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(RegistroReloj.objects.count(), 0)  # inválido: no cabe en el campo PIN

    def test_simular_usb_y_ligar(self):
        self.client.force_login(self.rh)
        self.client.post("/relojes/", {"accion": "simular", "reloj": self.reloj.pk, "empleado": self.otro.pk})
        self.assertEqual(self.otro.checadas.count(), 1)
        archivo = SimpleUploadedFile("attlog.dat", b"555\t2026-12-01 08:00:00\t0\t1\n555\t2026-12-01 18:00:00\t1\t1\n")
        self.client.post("/relojes/", {"accion": "usb", "reloj": self.reloj.pk, "archivo": archivo})
        self.assertEqual(RegistroReloj.objects.filter(estatus="SIN_ASIGNAR").count(), 2)
        nuevo = self.emp(nombre="Lalo")
        self.client.post("/relojes/", {"accion": "ligar", "pin": "555", "empleado": nuevo.pk})
        self.assertEqual(nuevo.checadas.count(), 2)
        nuevo.refresh_from_db()
        self.assertEqual(nuevo.pin_reloj, 555)

    def test_ligar_con_pin_invalido_no_truena(self):
        self.client.force_login(self.rh)
        r = self.client.post("/relojes/", {"accion": "ligar", "pin": "abc", "empleado": self.campo.pk})
        self.assertEqual(r.status_code, 302)
        self.campo.refresh_from_db()
        self.assertIsNone(self.campo.pin_reloj)


class KioscoTests(Equipo):
    def registrar(self):
        self.client.force_login(self.rh)
        r = self.client.post("/kiosco/registrar/", {"sucursal": self.suc.pk, "nombre": "PC prueba"})
        self.assertRedirects(r, "/kiosco/")
        cookie = self.client.cookies["kiosco_pc"]
        self.client.logout()  # el empleado no necesita sesión; la cookie firmada de la PC se queda
        self.client.cookies["kiosco_pc"] = cookie.value

    def test_pc_no_registrada(self):
        r = self.client.get("/kiosco/")
        self.assertTemplateUsed(r, "personal/kiosco_no_registrado.html")
        self.assertNotContains(r, "Registrar esta PC")

    def test_checar_con_pin_y_foto(self):
        self.registrar()
        r = self.client.post("/kiosco/", {"numero": self.otro.numero.lower(), "pin": "1234", "tipo": "ENTRADA", "foto": GIF})
        c = r.context["resultado"]
        self.assertEqual((c.canal, c.estatus, c.sucursal), ("WEB", "VALIDA", self.suc))
        self.assertTrue(c.foto)

    def test_sin_foto_queda_pendiente(self):
        self.registrar()
        r = self.client.post("/kiosco/", {"numero": self.otro.numero, "pin": "1234", "tipo": "ENTRADA"})
        self.assertEqual(r.context["resultado"].estatus, "PENDIENTE")

    def test_bloqueo_tras_5_intentos(self):
        self.registrar()
        for _ in range(5):
            r = self.client.post("/kiosco/", {"numero": self.otro.numero, "pin": "0000", "tipo": "ENTRADA"})
            self.assertEqual(r.context["error"], "ID o PIN incorrecto")
        r = self.client.post("/kiosco/", {"numero": self.otro.numero, "pin": "1234", "tipo": "ENTRADA"})
        self.assertIn("bloqueado", r.context["error"])
        self.assertEqual(Checada.objects.count(), 0)

    def test_tipo_inventado_no_se_guarda(self):
        self.registrar()
        r = self.client.post("/kiosco/", {"numero": self.otro.numero, "pin": "1234", "tipo": "X" * 40, "foto": GIF})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Checada.objects.get().tipo, "ENTRADA")

    def test_foto_danada_no_truena(self):
        self.registrar()
        r = self.client.post("/kiosco/", {"numero": self.otro.numero, "pin": "1234", "tipo": "ENTRADA",
                                          "foto": "data:image/jpeg;base64,@@"})
        self.assertIn("dañada", r.context["error"])
        self.assertEqual(Checada.objects.count(), 0)

    def test_cookie_falsificada_no_sirve(self):
        self.client.cookies["kiosco_pc"] = "token-inventado"
        r = self.client.get("/kiosco/")
        self.assertTemplateUsed(r, "personal/kiosco_no_registrado.html")
        self.assertEqual(KioscoRegistrado.objects.count(), 0)


class WhatsAppTests(Equipo):
    def test_simulador_entrega_enlace_y_captura_registra(self):
        self.client.force_login(self.sup)
        self.client.post("/simulador/whatsapp/", {"e": self.campo.numero, "texto": "Entrada"})
        r = self.client.get(f"/simulador/whatsapp/?e={self.campo.numero}")
        chat = r.context["chat"]
        self.assertEqual(chat[0]["texto"], "Entrada")
        token = chat[1]["token"]
        self.assertTrue(token)
        anon = Client()
        self.assertContains(anon.get(f"/c/{token}/"), "Registrar entrada")
        r = anon.post(f"/c/{token}/", json.dumps({"lat": 25.7396, "lng": -100.3941, "precision": 10, "foto": GIF}),
                      content_type="application/json")
        self.assertEqual(r.json()["estatus"], "VALIDA")
        self.assertContains(anon.get(f"/c/{token}/"), "ya se usó o venció")

    def test_texto_desconocido_no_da_enlace(self):
        self.client.force_login(self.sup)
        self.client.post("/simulador/whatsapp/", {"e": self.campo.numero, "texto": "buenos días"})
        chat = self.client.get(f"/simulador/whatsapp/?e={self.campo.numero}").context["chat"]
        self.assertEqual(chat[1]["token"], "")

    def test_coordenadas_fuera_de_rango_se_rechazan(self):
        for datos in ({"lat": 999, "lng": -100.39}, {"lat": 25.7, "lng": -500}, {"lat": "NaN", "lng": -100.39},
                      {"lat": 25.7, "lng": -100.39, "precision": -5}):
            enlace = checado.registrar_enlace_unico(self.campo, "ENTRADA")
            r = self.client.post(f"/c/{enlace.token}/", json.dumps({**datos, "foto": GIF}), content_type="application/json")
            self.assertEqual(r.status_code, 400, datos)
            enlace.refresh_from_db()
            self.assertIsNone(enlace.usado_en, "el enlace sigue vigente para reintentar")
        self.assertEqual(Checada.objects.count(), 0)

    def test_foto_corrupta_no_consume_el_enlace(self):
        enlace = checado.registrar_enlace_unico(self.campo, "ENTRADA")
        r = self.client.post(f"/c/{enlace.token}/", json.dumps({"lat": 25.7396, "lng": -100.3941, "precision": 10,
                                                                "foto": "data:image/jpeg;base64,@@@"}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)
        enlace.refresh_from_db()
        self.assertIsNone(enlace.usado_en)

    def test_salida_tarde_pide_horas_extra(self):
        enlace = checado.registrar_enlace_unico(self.campo, "SALIDA")
        r = self.client.post(f"/c/{enlace.token}/", json.dumps({"lat": 25.7396, "lng": -100.3941, "precision": 10,
                                                                "foto": GIF, "horas_extra": "2", "motivo_extra": "Cliente"}),
                             content_type="application/json")
        self.assertTrue(r.json()["ok"])
        mins = checado.minutos_despues_de_salida(self.campo, timezone.now())
        if mins > 0:
            s = SolicitudHorasExtra.objects.get()
            self.assertEqual((s.origen, s.estatus), ("WHATSAPP", "PENDIENTE"))


class AutorizacionesTests(Equipo):
    def test_horas_extra_tope_4_y_rechazo_con_motivo(self):
        s = SolicitudHorasExtra.objects.create(empleado=self.campo, fecha=date(2026, 12, 2), horas_solicitadas=6, motivo="x")
        self.client.force_login(self.sup)
        self.client.post(f"/autorizaciones/horas-extra/{s.pk}/", {"decision": "RECHAZADA"})
        s.refresh_from_db()
        self.assertEqual(s.estatus, "PENDIENTE")
        self.client.post(f"/autorizaciones/horas-extra/{s.pk}/", {"decision": "APROBADA", "horas": "6"})
        s.refresh_from_db()
        self.assertEqual((s.estatus, s.horas_aprobadas, s.decidido_por), ("APROBADA", Decimal("4"), self.sup))

    def test_decision_invalida_no_cambia_nada(self):
        s = SolicitudHorasExtra.objects.create(empleado=self.campo, fecha=date(2026, 12, 2), horas_solicitadas=2, motivo="x")
        a = Ausencia.objects.create(empleado=self.campo, tipo="PCG", fecha_inicio=date(2026, 12, 3), fecha_fin=date(2026, 12, 3))
        self.client.force_login(self.sup)
        self.assertEqual(self.client.post(f"/autorizaciones/horas-extra/{s.pk}/", {"decision": "QUIZA"}).status_code, 400)
        self.assertEqual(self.client.post(f"/autorizaciones/ausencia/{a.pk}/", {}).status_code, 400)
        s.refresh_from_db()
        a.refresh_from_db()
        self.assertEqual((s.estatus, a.estatus), ("PENDIENTE", "PENDIENTE"))

    def test_vacaciones_sin_saldo_no_se_aprueban(self):
        nuevo = self.emp(nombre="Recien", fecha_ingreso=timezone.localdate() - timedelta(days=30), supervisor=self.jefe)
        a = Ausencia.objects.create(empleado=nuevo, tipo="VAC", fecha_inicio=timezone.localdate(),
                                    fecha_fin=timezone.localdate() + timedelta(days=10))
        self.client.force_login(self.sup)
        self.client.post(f"/autorizaciones/ausencia/{a.pk}/", {"decision": "APROBADA"})
        a.refresh_from_db()
        self.assertEqual(a.estatus, "PENDIENTE")

    def test_redireccion_volver_solo_interna(self):
        a = Ausencia.objects.create(empleado=self.campo, tipo="PCG", fecha_inicio=date(2026, 12, 3), fecha_fin=date(2026, 12, 3))
        self.client.force_login(self.sup)
        r = self.client.post(f"/autorizaciones/ausencia/{a.pk}/", {"decision": "APROBADA", "volver": "https://malo.example/"})
        self.assertEqual(r.url, "/autorizaciones/")


class VacacionesVistaTests(Equipo):
    def test_solicitud_y_horas_extra_quedan_pendientes(self):
        self.client.force_login(self.sup)
        r = self.client.post("/vacaciones/", {"empleado": self.campo.pk, "tipo": "VAC", "fecha_inicio": "2027-01-04",
                                              "fecha_fin": "2027-01-06", "motivo": "Viaje"})
        self.assertRedirects(r, "/vacaciones/")
        self.assertEqual(Ausencia.objects.get().estatus, "PENDIENTE")
        self.client.post("/horas-extra/nueva/", {"empleado": self.campo.pk, "fecha": "2026-12-02",
                                                 "horas_solicitadas": "2", "motivo": "Entrega"})
        self.assertEqual(SolicitudHorasExtra.objects.get().origen, "SUPERVISOR")

    def test_supervisor_no_pide_vacaciones_de_otro_equipo(self):
        self.client.force_login(self.sup)
        self.client.post("/vacaciones/", {"empleado": self.otro.pk, "tipo": "VAC", "fecha_inicio": "2027-01-04",
                                          "fecha_fin": "2027-01-06"})
        self.client.post("/horas-extra/nueva/", {"empleado": self.otro.pk, "fecha": "2026-12-02",
                                                 "horas_solicitadas": "2", "motivo": "x"})
        self.assertEqual((Ausencia.objects.count(), SolicitudHorasExtra.objects.count()), (0, 0))

    def test_incapacidad_exige_folio(self):
        self.client.force_login(self.rh)
        r = self.client.post("/vacaciones/", {"empleado": self.otro.pk, "tipo": "INC", "fecha_inicio": "2027-01-04",
                                              "fecha_fin": "2027-01-03"})
        self.assertEqual(set(r.context["form"].errors), {"fecha_fin", "folio_incapacidad"})


class PrenominaVistaTests(Equipo):
    def test_crear_calcular_autorizar_exportar_reabrir(self):
        from nomina_fiscal.servicios.demo import preparar_empresa_demo
        empresa = preparar_empresa_demo()
        self.client.force_login(self.rh)
        r = self.client.post("/prenomina/", {"ejercicio": 2026, "numero": 24, "fecha_inicio": "2026-12-16",
                                             "fecha_fin": "2026-12-31"})
        p = PeriodoNomina.objects.get(numero=24)
        self.assertRedirects(r, f"/prenomina/{p.pk}/")
        # Con la nómina fiscal, "autorizar" lleva al cierre, donde se elige la modalidad
        r = self.client.post(f"/prenomina/{p.pk}/", {"accion": "autorizar"})
        self.assertRedirects(r, f"/nomina/{p.pk}/cierre/")
        self.client.post(f"/nomina/{p.pk}/cierre/", {"accion": "autorizar", "modalidad": "HIBRIDA",
                                                     "empresa": empresa.pk, "fecha_pago": "2026-12-31"})
        p.refresh_from_db()
        self.assertEqual(p.estatus, "AUTORIZADO")
        self.assertEqual(p.prenominas.count(), Empleado.objects.filter(estatus="ACTIVO").count())
        # Autorizado: ya no se recalcula
        antes = p.prenominas.first().calculado_en
        self.client.post(f"/prenomina/{p.pk}/", {"accion": "calcular"})
        self.assertEqual(p.prenominas.first().calculado_en, antes)
        r = self.client.get(f"/prenomina/{p.pk}/contpaqi.xlsx")
        self.assertEqual(r["Content-Disposition"], 'attachment; filename="contpaqi_2026_N24.xlsx"')
        self.assertEqual(load_workbook(io.BytesIO(r.content)).sheetnames[0], "Dias y horas")
        self.client.post(f"/prenomina/{p.pk}/", {"accion": "reabrir"})
        p.refresh_from_db()
        self.assertEqual(p.estatus, "CALCULADO")

    def test_periodo_duplicado_no_truena(self):
        self.client.force_login(self.rh)
        r = self.client.post("/prenomina/", {"ejercicio": 2026, "numero": 23, "fecha_inicio": "2026-12-01",
                                             "fecha_fin": "2026-12-15"})
        self.assertContains(r, "Ya existe el periodo 23 de 2026")
        self.assertEqual(PeriodoNomina.objects.count(), 1)


@tag("lento")
class CargarDemoTests(TestCase):
    """El comando que genera los datos ficticios corre completo y deja la demo usable."""

    def test_cargar_demo(self):
        call_command("cargar_demo", password="clave-de-prueba-123", stdout=io.StringIO())
        self.assertEqual(Empleado.objects.count(), 50)
        self.assertEqual(Empleado.objects.filter(modalidad="CAMPO").count(), 15)
        self.assertTrue(Checada.objects.filter(estatus="PENDIENTE").exists())
        self.assertTrue(PeriodoNomina.objects.filter(prenominas__isnull=False).exists())
        c = Client()
        self.assertTrue(c.login(username="rh", password="clave-de-prueba-123"))
        for url in ["/", "/autorizaciones/", "/reportes/asistencia/", "/mapa/", f"/prenomina/{PeriodoNomina.objects.first().pk}/"]:
            self.assertEqual(c.get(url).status_code, 200, url)
        c = Client()
        self.assertTrue(c.login(username="supervisor", password="clave-de-prueba-123"))
        self.assertEqual(c.get("/").status_code, 200)
