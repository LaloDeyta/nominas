import io
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook

from .models import (Ausencia, Checada, ConceptoCONTPAQi, EnlaceChecada, Empleado, Horario, PeriodoNomina, RegistroReloj,
                     RelojZK, SitioCampo, SolicitudHorasExtra, Sucursal)
from .servicios import checado, importacion, prenomina, vacaciones
from .servicios import parametros as P
from .servicios.jornada import jornadas

GIF = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP////////////////////////////////////////////////////////////////////////////////////8AAAAL"


def aware(d, h, m=0):
    return timezone.make_aware(datetime.combine(d, time(h, m)))


@override_settings(ALLOWED_HOSTS=["testserver"])
class Base(TestCase):
    def setUp(self):
        self.suc = Sucursal.objects.create(nombre="Monterrey Centro", lat=25.6714, lng=-100.3094, radio_m=120)
        self.sitio = SitioCampo.objects.create(nombre="Obra Cumbres", lat=25.7395, lng=-100.3940, radio_m=200)
        self.reloj = RelojZK.objects.create(sucursal=self.suc, numero_serie="SERIE001")
        self.h = Horario.objects.create(nombre="L-S 9-18", hora_entrada=time(9), hora_salida=time(18), minutos_comida=60)
        self.rh = User.objects.create_user("rh", password="x" * 10)
        self.rh.groups.add(Group.objects.create(name="RH"))

    def emp(self, **kw):
        datos = dict(nombre="Ana", apellidos="Prueba Ficticia", salario_diario=Decimal("450"), fecha_ingreso=date(2023, 1, 10),
                     horario=self.h, sucursal=self.suc)
        datos.update(kw)
        e = Empleado(**datos)
        e.save()
        return e


class AltaTests(Base):
    def test_id_consecutivo_y_movimiento_alta(self):
        a, b = self.emp(), self.emp(nombre="Luis")
        self.assertEqual((a.numero, b.numero), ("EMP-001", "EMP-002"))
        self.assertEqual(a.movimientos.first().tipo, "ALTA")

    def test_importacion_mapea_descarta_y_valida(self):
        Empleado.objects.create(nombre="X", apellidos="Y", salario_diario=400, fecha_ingreso=date(2024, 1, 1),
                                curp="PRUA900215MNLRNN01")
        csv_txt = ("Código;Apellido paterno;Apellido materno;Nombre(s);F. alta;Salario diario;Departameto;Sucursal;CURP;Talla de playera\n"
                   "501;Prueba;Uno;Andrea;05/01/2026;420;Ventas;Monterrey Centro;FIDB880310HNLCSR02;M\n"
                   "502;Prueba;Dos;Bruno;46023;250;Ventas;Monterrey Centro;MALA;G\n"
                   "503;Prueba;Tres;Carla;10/03/2026;400;Ventas;Otra;PRUA900215MNLRNN01;S\n")
        res = importacion.analizar("x.csv", csv_txt.encode("cp1252"))
        campos = {m["encabezado"]: m["campo"] for m in res["mapeo"].values()}
        self.assertEqual(campos["Código"], "contpaqi_codigo")
        self.assertEqual(campos["Departameto"], "departamento")  # por similitud
        self.assertIn("Talla de playera", res["ignoradas"])
        f1, f2, f3 = res["filas"]
        self.assertNotEqual(f1["estado"], "error")
        self.assertEqual(f1["datos"]["apellidos"], "Prueba Uno")
        self.assertEqual(f2["datos"]["fecha_ingreso"], "2026-01-01")  # número de serie de Excel
        self.assertTrue(any("CURP" in x for x in f2["errores"]))
        self.assertTrue(any("mínimo" in x for x in f2["errores"]))
        self.assertTrue(any("Sucursal" in x for x in f3["errores"]))
        self.assertTrue(any("ya existe" in x for x in f3["errores"]))

    def test_importacion_confirma_en_vista(self):
        self.client.force_login(self.rh)
        csv_txt = "Nombre,Apellidos,Fecha de ingreso,Salario diario,Sucursal\nMaría,Demo Uno,2026-01-02,400,Monterrey Centro\n"
        r = self.client.post("/empleados/importar/", {"archivo": SimpleUploadedFile("a.csv", csv_txt.encode())})
        self.assertEqual(r.status_code, 302)
        r = self.client.post(r.url, {"accion": "confirmar"})
        self.assertTrue(Empleado.objects.filter(nombre="María", numero="EMP-001").exists())


class RelojTests(Base):
    def test_adms_recibe_deduce_tipo_y_descarta_duplicados(self):
        e = self.emp(pin_reloj=23)
        hoy = timezone.localdate()
        cuerpo = f"23\t{hoy} 08:52:00\t0\t1\t0\t0\n23\t{hoy} 14:01:00\t0\t1\t0\t0\n23\t{hoy} 08:52:00\t0\t1\t0\t0\n99\t{hoy} 09:00:00\t0\t1\n"
        with mock.patch("django.utils.timezone.now", return_value=aware(hoy, 23)):
            r = self.client.post("/iclock/cdata?SN=SERIE001&table=ATTLOG", cuerpo, content_type="text/plain")
        self.assertEqual(r.status_code, 200)
        tipos = list(e.checadas.order_by("ocurrida_en").values_list("tipo", flat=True))
        self.assertEqual(tipos, ["ENTRADA", "SALIDA_COMIDA"])
        self.assertEqual(RegistroReloj.objects.filter(estatus="SIN_ASIGNAR").count(), 1)
        self.assertEqual(e.checadas.first().metodo, "HUELLA")

    def test_serie_no_registrada_se_rechaza(self):
        r = self.client.post("/iclock/cdata?SN=OTRA&table=ATTLOG", "1\t2026-01-01 08:00:00\t0\t1", content_type="text/plain")
        self.assertEqual(r.status_code, 403)

    def test_ligar_pin_sin_asignar(self):
        checado.procesar_lineas_reloj(self.reloj, "777\t2026-12-01 09:00:00\t0\t1", recibido_en=aware(date(2026, 12, 1), 9, 1))
        e = self.emp()
        self.assertEqual(checado.reasignar_sin_asignar("777", e), 1)
        self.assertEqual(e.checadas.count(), 1)


class CampoTests(Base):
    def setUp(self):
        super().setUp()
        self.e = self.emp(modalidad="CAMPO", sitio_campo=self.sitio, horario=self.h)

    def test_dentro_de_geocerca_es_valida(self):
        enlace = checado.registrar_enlace_unico(self.e, "ENTRADA")
        c = checado.registrar_checada_campo(enlace, 25.7396, -100.3941, 15, GIF)
        self.assertEqual(c.estatus, "VALIDA")
        self.assertTrue(c.dentro_geocerca)
        with self.assertRaises(ValueError):  # un solo uso
            checado.registrar_checada_campo(enlace, 25.7396, -100.3941, 15, GIF)

    def test_fuera_de_geocerca_queda_pendiente_y_supervisor_aprueba(self):
        enlace = checado.registrar_enlace_unico(self.e, "ENTRADA")
        c = checado.registrar_checada_campo(enlace, 25.7342, -100.3891, 18, GIF, "Me mandaron a la bodega")
        self.assertEqual(c.estatus, "PENDIENTE")
        self.assertIn("FUERA_GEOCERCA", c.motivos_revision)
        self.assertGreater(c.distancia_m, 600)
        self.client.force_login(self.rh)
        self.client.post(f"/autorizaciones/checada/{c.pk}/", {"decision": "RECHAZADA"})  # sin comentario: no procede
        c.refresh_from_db()
        self.assertEqual(c.estatus, "PENDIENTE")
        self.client.post(f"/autorizaciones/checada/{c.pk}/", {"decision": "APROBADA"})
        c.refresh_from_db()
        self.assertEqual(c.estatus, "VALIDA")

    def test_comida_fuera_no_requiere_autorizacion(self):
        enlace = checado.registrar_enlace_unico(self.e, "SALIDA_COMIDA")
        c = checado.registrar_checada_campo(enlace, 25.7342, -100.3891, 18, GIF)
        self.assertEqual(c.estatus, "VALIDA")

    def test_enlace_vencido(self):
        enlace = checado.registrar_enlace_unico(self.e, "ENTRADA")
        with self.assertRaises(ValueError):
            checado.registrar_checada_campo(enlace, 25.7396, -100.3941, 15, GIF, ahora=timezone.now() + timedelta(minutes=3))

    def test_pagina_de_captura_por_json(self):
        enlace = checado.registrar_enlace_unico(self.e, "ENTRADA")
        r = self.client.post(f"/c/{enlace.token}/", json.dumps({"lat": 25.7396, "lng": -100.3941, "precision": 10, "foto": GIF}),
                             content_type="application/json")
        self.assertTrue(r.json()["ok"])
        self.assertEqual(Checada.objects.get().canal, "WHATSAPP")

    def test_captura_con_csrf_como_navegador(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        enlace = checado.registrar_enlace_unico(self.e, "ENTRADA")
        html = c.get(f"/c/{enlace.token}/").content.decode()
        token = html.split("'X-CSRFToken': '")[1].split("'")[0]
        r = c.post(f"/c/{enlace.token}/", json.dumps({"lat": 25.7396, "lng": -100.3941, "precision": 10, "foto": GIF}),
                   content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200)

    def test_cadena_de_hash(self):
        for t in ("ENTRADA", "SALIDA_COMIDA"):
            checado.registrar_checada_campo(checado.registrar_enlace_unico(self.e, t), 25.7396, -100.3941, 10, GIF)
        a, b = Checada.objects.order_by("id")
        self.assertEqual(b.prev_hash, a.hash)


class LeyTests(Base):
    def test_tabla_vacaciones_lft(self):
        self.assertEqual([P.dias_vacaciones(n) for n in (1, 2, 3, 4, 5, 6, 10, 11, 16, 21, 26, 31)],
                         [12, 14, 16, 18, 20, 22, 22, 24, 26, 28, 30, 32])

    def test_saldo_vacaciones(self):
        e = self.emp(fecha_ingreso=date(2023, 3, 1))
        Ausencia.objects.create(empleado=e, tipo="VAC", fecha_inicio=date(2026, 3, 2), fecha_fin=date(2026, 3, 4), estatus="APROBADA")
        s = vacaciones.saldo(e, hoy=date(2026, 6, 1))
        self.assertEqual((s.anios_cumplidos, s.dias_otorgados, s.dias_tomados, s.saldo), (3, 16, 3, 13))

    def test_prenomina_ejemplo_del_documento(self):
        """Sección 4.4: SD $450, jornada 8 h, descansa lunes; 1 falta, 3 h extra dobles, 2 domingos → $6,787.50."""
        h = Horario.objects.create(nombre="Ma-Do", hora_entrada=time(9), hora_salida=time(18), minutos_comida=60, dias_laborales="1,2,3,4,5,6")
        e = self.emp(horario=h)
        per = PeriodoNomina.objects.create(ejercicio=2027, numero=3, fecha_inicio=date(2027, 2, 1), fecha_fin=date(2027, 2, 15))
        d = per.fecha_inicio
        while d <= per.fecha_fin:
            if h.es_laboral(d) and d != date(2027, 2, 10):  # falta el miércoles 10
                salida = 21 if d == date(2027, 2, 11) else 18
                for hh, mm in ((9, 0), (14, 0), (15, 0), (salida, 0)):
                    Checada.objects.create(empleado=e, tipo="ENTRADA", canal="PANEL_RH", ocurrida_en=aware(d, hh, mm))
            d += timedelta(days=1)
        SolicitudHorasExtra.objects.create(empleado=e, fecha=date(2027, 2, 11), horas_solicitadas=3, motivo="x",
                                           estatus="APROBADA", horas_aprobadas=3)
        prenomina.calcular_periodo(per, hoy=date(2027, 2, 16))
        p = e.prenomina_set.get()
        self.assertEqual((p.faltas, p.domingos, p.horas_extra_dobles), (1, 2, Decimal("3")))
        self.assertEqual(p.total_percepciones, Decimal("6787.50"))
        self.assertEqual(p.dias_pago, Decimal("14"))

    def test_horas_extra_semanales_dobles_y_triples(self):
        e = self.emp()
        per = PeriodoNomina.objects.create(ejercicio=2026, numero=23, fecha_inicio=date(2026, 12, 1), fecha_fin=date(2026, 12, 15))
        for dia in (1, 2, 3, 4):  # semana del 30/11: 4 días × 3 h = 12 h → 9 dobles + 3 triples
            d = date(2026, 12, dia)
            for hh in (9, 14, 15, 21):
                Checada.objects.create(empleado=e, tipo="ENTRADA", canal="PANEL_RH", ocurrida_en=aware(d, hh))
            SolicitudHorasExtra.objects.create(empleado=e, fecha=d, horas_solicitadas=3, motivo="x", estatus="APROBADA", horas_aprobadas=3)
        prenomina.calcular_periodo(per, hoy=date(2026, 12, 16))
        p = e.prenomina_set.get()
        self.assertEqual((p.horas_extra_dobles, p.horas_extra_triples), (Decimal("9"), Decimal("3")))

    def test_horas_extra_sin_respaldo_de_checadas_no_cuentan(self):
        e = self.emp()
        d = date(2026, 12, 1)
        for hh in (9, 14, 15, 18):
            Checada.objects.create(empleado=e, tipo="ENTRADA", canal="PANEL_RH", ocurrida_en=aware(d, hh))
        SolicitudHorasExtra.objects.create(empleado=e, fecha=d, horas_solicitadas=3, motivo="x", estatus="APROBADA", horas_aprobadas=3)
        self.assertEqual(jornadas(e, d, d, hoy=date(2026, 12, 2))[0].horas_extra_aprobadas, 0)

    def test_exportacion_contpaqi(self):
        e = self.emp(contpaqi_codigo=182)
        ConceptoCONTPAQi.objects.create(clave_interna="FALTAS", archivo="DYH", numero="?", nombre="Faltas", modo="VALOR")
        per = PeriodoNomina.objects.create(ejercicio=2026, numero=23, fecha_inicio=date(2026, 12, 1), fecha_fin=date(2026, 12, 15))
        prenomina.calcular_periodo(per, hoy=date(2026, 12, 16))
        wb = load_workbook(io.BytesIO(prenomina.exportar_contpaqi(per)))
        self.assertEqual(wb.sheetnames, ["Dias y horas", "Percepciones y deducciones", "Conceptos"])
        ws = wb["Dias y horas"]
        self.assertEqual(ws["A5"].value, 182)
        self.assertIn("Faltas (por confirmar)", [c.value for c in ws[4]])
