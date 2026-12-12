import base64
import shutil
import tempfile
from datetime import date, time
from decimal import Decimal as D

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from lxml import etree

from contabilidad.models import ComprobanteFiscal, Poliza, PolizaComprobante
from personal.models import Empleado, Horario, PeriodoNomina, Prestamo
from personal.servicios import prenomina
from tesoreria.models import MovimientoTesoreria

from .models import AbonoPrestamo, ReciboNomina
from .servicios import cierre, contpaqi, demo, imss, tablas
from .servicios.isr import isr_tarifa, subsidio_periodo
from .timbrado import cfdi, servicio
from .timbrado.sello import Sellador, cadena_original_aproximada

NS = {"cfdi": "http://www.sat.gob.mx/cfd/4", "nomina12": "http://www.sat.gob.mx/nomina12",
      "tfd": "http://www.sat.gob.mx/TimbreFiscalDigital"}
MEDIA = tempfile.mkdtemp(prefix="nomina_fiscal_tests_")


class TablasTests(TestCase):
    """Valores contra las tablas oficiales 2026 (cálculos hechos a mano)."""

    def test_isr_quincenal_2026(self):
        _, r = tablas.tarifa_isr(date(2026, 12, 15), "04")
        self.assertEqual(isr_tarifa(D("6000"), r)[0], D("475.71"))        # 207.75 + (6000 − 3537.16) × 10.88 %
        self.assertEqual(isr_tarifa(D("10115.62"), r)[0], D("1228.96"))   # 916.20 + (10115.62 − 8651.41) × 21.36 %
        self.assertEqual(isr_tarifa(D("300"), r)[0], D("5.76"))           # 300 × 1.92 %

    def test_isr_semanal_y_mensual(self):
        _, sem = tablas.tarifa_isr(date(2026, 6, 1), "02")
        self.assertEqual(isr_tarifa(D("2000"), sem)[0], D("134.96"))      # 96.95 + (2000 − 1650.68) × 10.88 %
        _, mes = tablas.tarifa_isr(date(2026, 6, 1), "05")
        self.assertEqual(isr_tarifa(D("20000"), mes)[0], D("2383.65"))    # 1856.84 + (20000 − 17533.65) × 21.36 %

    def test_subsidio_2026(self):
        feb = tablas.parametros(date(2026, 6, 1))
        self.assertEqual(feb.uma_diaria, D("117.31"))
        self.assertEqual(feb.subsidio_mensual, D("535.65"))
        self.assertEqual(subsidio_periodo(feb, D("4000"), 15), D("264.30"))
        self.assertEqual(subsidio_periodo(feb, D("6000"), 15), D("0.00"))  # 6000/15×30.4 = 12,160 > 11,492.66
        ene = tablas.parametros(date(2026, 1, 15))
        self.assertEqual((ene.uma_diaria, ene.subsidio_mensual), (D("113.14"), D("536.21")))

    def test_ceav_y_tope(self):
        p = tablas.parametros(date(2026, 6, 1))
        tramos = tablas.tramos_ceav(date(2026, 6, 1))
        self.assertEqual(imss.porcentaje_ceav(D("315.04"), p, "GENERAL", tramos), D("3.150"))
        self.assertEqual(imss.porcentaje_ceav(D("330.57"), p, "GENERAL", tramos), D("6.026"))  # 2.82 UMA
        self.assertEqual(imss.porcentaje_ceav(D("600"), p, "GENERAL", tramos), D("7.513"))
        self.assertEqual(imss.sbc(D("5000"), p, "GENERAL"), D("2932.75"))   # 25 UMA
        self.assertEqual(imss.sbc(D("300"), p, "GENERAL"), D("315.04"))     # nunca bajo el mínimo


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = demo.preparar_empresa_demo(asignar_empleados=False)
        cls.horario = Horario.objects.create(nombre="L-S", hora_entrada=time(9), hora_salida=time(18))

    def empleado(self, sd="650", ingreso=date(2020, 1, 1), **kw):
        datos = dict(nombre="Ana", apellidos="Prueba Ficticia", salario_diario=D(sd), fecha_ingreso=ingreso,
                     horario=self.horario, empresa=self.empresa, rfc="PUFA800101AB1", curp="PUFA800101MNLRCN09",
                     nss="12345678901", nombre_fiscal="ANA PRUEBA FICTICIA", codigo_postal_fiscal="64000",
                     contpaqi_codigo=7)
        datos.update(kw)
        e = Empleado(**datos)
        e.save()
        return e

    def periodo(self, numero=24):
        return PeriodoNomina.objects.create(ejercicio=2026, numero=numero, fecha_inicio=date(2026, 12, 16),
                                            fecha_fin=date(2026, 12, 31), empresa=self.empresa)

    def calcular(self, p):
        prenomina.calcular_periodo(p, hoy=date(2026, 12, 15))  # periodo por transcurrir: sin faltas
        return p.prenominas.get()


class CalculoTests(Base):
    def test_salario_minimo_sin_isr_y_patron_paga_imss_obrero(self):
        self.empleado(sd="315.04", ingreso=date(2026, 1, 5))
        pre = self.calcular(self.periodo())
        self.assertEqual(pre.factor_integracion, D("1.0493"))   # 1 + (15 + 12 × 25 %) / 365
        self.assertEqual(pre.isr_retenido, D("0.00"))
        self.assertEqual(pre.imss_obrero, D("0.00"))
        self.assertGreater(pre.imss_patronal, 0)
        self.assertEqual(len(pre.notas_fiscales), 2)

    def test_sueldo_normal_isr_imss_prestamo_caja_y_neto(self):
        e = self.empleado(caja_ahorro_tipo="MONTO", caja_ahorro_valor=D("100"))
        Prestamo.objects.create(empleado=e, monto_original=1000, saldo=D("300"), descuento_periodo=D("200"))
        pre = self.calcular(self.periodo())
        self.assertEqual(pre.total_percepciones, D("9750.00"))      # 650 × 15
        self.assertEqual(pre.isr_retenido, D("1150.86"))            # 916.20 + (9750 − 8651.41) × 21.36 %
        self.assertEqual(pre.subsidio_causado, D("0.00"))
        self.assertEqual(pre.sdi, D("686.53"))                      # 650 × 1.0562 (7.º año: 22 días)
        lineas = {l.clave_concepto: l.importe for l in pre.lineas.all() if l.tipo == "D"}
        self.assertEqual((lineas["PRESTAMO"], lineas["CAJA_AHORRO"]), (D("200.00"), D("100.00")))
        self.assertEqual(pre.neto + pre.total_deducciones, pre.total_percepciones)
        self.assertEqual(pre.neto * 10 % 1, 0)                     # ajuste al neto a décimos
        self.assertFalse(pre.lineas.filter(concepto__contains="referencia").exists())


@override_settings(MEDIA_ROOT=MEDIA)
class CierreNativoTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_flujo_completo_simulador(self):
        e = self.empleado()
        pr = Prestamo.objects.create(empleado=e, monto_original=1000, saldo=D("300"), descuento_periodo=D("200"))
        p = self.periodo()
        prenomina.calcular_periodo(p, hoy=date(2026, 12, 15))
        cierre.autorizar(p, "NATIVA")
        p.refresh_from_db()
        pre = p.prenominas.get()
        self.assertEqual(p.estatus, "AUTORIZADO")
        prov = cierre.polizas(p).get()
        self.assertEqual((prov.estatus, prov.total_debe), ("CONTABILIZADA", pre.total_percepciones + pre.imss_patronal + pre.infonavit_patronal))
        ops = sorted(cierre.movimientos(p).values_list("operacion", flat=True))
        self.assertEqual(ops, ["DISPERSION_NOMINA", "IMPUESTOS", "IMPUESTOS", "IMPUESTOS"])
        disp = cierre.movimientos(p).get(operacion="DISPERSION_NOMINA")
        self.assertEqual((disp.monto, disp.estatus, disp.lote_dispersion.estatus), (pre.neto, "pendiente", "APROBADO"))
        self.assertEqual(cierre.movimientos(p).get(descripcion__startswith="ISR").monto, pre.isr_retenido)
        pr.refresh_from_db()
        self.assertEqual(pr.saldo, D("100.00"))
        with self.assertRaises(ValidationError):
            cierre.autorizar(p, "NATIVA")                          # ya no se edita

        r = servicio.timbrar_periodo(p)
        self.assertEqual((r["timbrados"], r["errores"]), (1, []))
        p.refresh_from_db()
        self.assertEqual(p.estatus, "TIMBRADO")
        recibo = ReciboNomina.objects.get(prenomina=pre)
        self.assertTrue(recibo.simulado)
        self.assertEqual(recibo.diferencia_neto, 0)
        self.assertFalse(ComprobanteFiscal.objects.exists())      # los simulados no entran a la contabilidad
        raiz = etree.parse(servicio.absoluta(recibo.xml_ruta)).getroot()
        self.assertEqual(raiz.get("TipoDeComprobante"), "N")
        self.assertEqual(D(raiz.get("Total")), pre.neto)
        nom = raiz.find(".//nomina12:Nomina", NS)
        self.assertEqual(D(nom.get("TotalDeducciones")), pre.total_deducciones)
        self.assertEqual(raiz.find(".//tfd:TimbreFiscalDigital", NS).get("UUID").lower(), str(recibo.uuid))
        claves = {d.get("TipoDeduccion") for d in raiz.iterfind(".//nomina12:Deduccion", NS)}
        self.assertEqual(claves, {"001", "002", "004"})            # IMSS, ISR, préstamo + ajuste al neto
        try:
            import weasyprint  # noqa: F401  (necesita Pango en el sistema)
        except (ImportError, OSError):
            pass
        else:
            self.assertTrue(servicio.generar_pdf(recibo).endswith(".pdf"))

        cierre.reabrir(p)                                         # todo simulado: se puede reabrir
        p.refresh_from_db()
        pr.refresh_from_db()
        self.assertEqual((p.estatus, p.revision, pr.saldo), ("CALCULADO", 1, D("300.00")))
        self.assertEqual(Poliza.objects.filter(reversa_de__isnull=False).count(), 1)
        self.assertFalse(cierre.movimientos(p).exclude(estatus="cancelado").exists())
        self.assertFalse(ReciboNomina.objects.exists())
        cierre.autorizar(p, "NATIVA")                             # se vuelve a autorizar sin choques de idempotencia
        self.assertEqual(cierre.movimientos(p).exclude(estatus="cancelado").count(), 4)

    def test_faltan_datos_fiscales(self):
        self.empleado(codigo_postal_fiscal="")
        p = self.periodo()
        with self.assertRaisesMessage(ValidationError, "CP fiscal"):
            cierre.autorizar(p, "NATIVA")
        cierre.autorizar(p, "HIBRIDA")                            # en CONTPAQi no se piden aquí

    def test_pac_rechaza_rfc_invalido(self):
        self.empleado(rfc="MAL")
        p = self.periodo()
        cierre.autorizar(p, "NATIVA")
        r = servicio.timbrar_periodo(p)
        self.assertEqual(r["timbrados"], 0)
        self.assertIn("RFC receptor", r["errores"][0][1])
        p.refresh_from_db()
        self.assertEqual(p.estatus, "AUTORIZADO")

    def test_sello_verificable_con_el_certificado(self):
        self.empleado()
        p = self.periodo()
        pre = self.calcular(p)
        recibo = ReciboNomina(prenomina=pre, empresa=self.empresa, serie="NOM", folio="1")
        raiz, _ = cfdi.construir(recibo, __import__("django.utils.timezone").utils.timezone.now())
        s = Sellador.de_prueba(self.empresa.rfc, self.empresa.razon_social)
        cadena = s.sellar(raiz)
        self.assertEqual(cadena, cadena_original_aproximada(raiz))
        s.cert.public_key().verify(base64.b64decode(raiz.get("Sello")), cadena.encode(), padding.PKCS1v15(), hashes.SHA256())
        self.assertEqual(len(raiz.get("NoCertificado")), 20)


@override_settings(MEDIA_ROOT=MEDIA)
class CierreHibridoTests(Base):
    def test_exportar_cerrar_importar_uuid_y_pagar(self):
        self.empleado(caja_ahorro_tipo="MONTO", caja_ahorro_valor=D("100"))
        p = self.periodo()
        cierre.autorizar(p, "HIBRIDA")
        txt = contpaqi.exportar_txt(p).decode()
        self.assertIn("7\t?\tCaja de ahorro\tI\t100.00", txt)
        cierre.cerrar_externo(p)
        p.refresh_from_db()
        self.assertEqual(p.estatus, "CERRADO_EXTERNO")
        self.assertEqual(p.get_estatus_display(), "Cerrado - Enviado a Timbrado Externo")

        # XML "de CONTPAQi": lo arma el generador y lo timbra el simulador
        from .timbrado.pac.simulador import Simulador
        pre = p.prenominas.get()
        recibo = ReciboNomina(prenomina=pre, empresa=self.empresa, serie="A", folio="77")
        raiz, _ = cfdi.construir(recibo, __import__("django.utils.timezone").utils.timezone.now())
        Sellador.de_prueba(self.empresa.rfc, "X").sellar(raiz)
        xml = Simulador(None).timbrar(cfdi.a_bytes(raiz)).xml
        res = contpaqi.importar_cfdi(p, "recibo.xml", xml)
        self.assertEqual(res[0][6], "Cuadra con Zada")
        rec = ReciboNomina.objects.get(prenomina=pre)
        self.assertEqual((rec.origen, rec.simulado, rec.estatus), ("IMPORTADO_CONTPAQI", False, "TIMBRADO"))
        self.assertEqual(ComprobanteFiscal.objects.get().uuid, rec.uuid)
        self.assertTrue(PolizaComprobante.objects.filter(comprobante=rec.comprobante).exists())
        with self.assertRaises(ValidationError):
            cierre.reabrir(p)                                     # hay CFDI real: primero se cancela

        egreso = cierre.registrar_pago(p, date(2026, 12, 31))
        p.refresh_from_db()
        self.assertEqual((p.estatus, egreso.tipo, egreso.total_debe), ("PAGADO", "E", pre.neto))
        self.assertEqual(MovimientoTesoreria.objects.get(operacion="DISPERSION_NOMINA").poliza, egreso)
