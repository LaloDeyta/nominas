"""Pruebas del modelo de datos (Paso 1). Corren en SQLite y en PostgreSQL.

    python manage.py test tesoreria
    DATABASE_URL=postgres://... python manage.py test tesoreria   # incluye triggers
"""
from datetime import date
from decimal import Decimal
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from contabilidad.models import CategoriaMovimiento, CuentaContable, PeriodoContable, Poliza, PolizaDetalle
from empresas.models import Empresa
from personal.models import PeriodoNomina
from tesoreria.models import (Conciliacion, ConciliacionPartida, CuentaBancaria, DetalleExtracto,
                              ExtractoBancario, LoteDispersion, MovimientoTesoreria)

D = Decimal
ES_PG = connection.vendor == "postgresql"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(rfc="ZAD010101AB1", razon_social="Zada Demo SA de CV", prefijo="ZAD")
        cls.otra = Empresa.objects.create(rfc="OTR010101AB2", razon_social="Otra Demo SA de CV", prefijo="OTR")
        cls.bancos = CuentaContable.objects.create(empresa=cls.empresa, codigo="102", nombre="Bancos", naturaleza="D",
                                                   tipo="ACTIVO", afectable=False)
        cls.bbva = CuentaContable.objects.create(empresa=cls.empresa, codigo="102.01", nombre="BBVA", naturaleza="D", tipo="ACTIVO",
                                                 padre=cls.bancos, nivel=2)
        cls.sueldos = CuentaContable.objects.create(empresa=cls.empresa, codigo="210.01", nombre="Sueldos por pagar", naturaleza="A",
                                                    tipo="PASIVO")
        cls.cuenta = CuentaBancaria.objects.create(empresa=cls.empresa, nombre="BBVA Operativa", tipo="BANCO", banco="BBVA",
                                                   saldo_inicial=D("10000"), fecha_saldo_inicial=date(2026, 12, 1),
                                                   cuenta_contable=cls.bbva)

    def poliza(self, debe, haber, cuenta_haber=None):
        p = Poliza.objects.create(empresa=self.empresa, tipo="E", ejercicio=2026, mes=12,
                                  folio=Poliza.siguiente_folio(self.empresa, "E", 2026, 12),
                                  fecha=date(2026, 12, 12), concepto="Dispersión nómina N 23")
        PolizaDetalle.objects.create(poliza=p, renglon=1, cuenta=self.sueldos, debe=debe)
        PolizaDetalle.objects.create(poliza=p, renglon=2, cuenta=cuenta_haber or self.bbva, haber=haber)
        return p

    def mov(self, monto, tipo="E", **kw):
        return MovimientoTesoreria.objects.create(cuenta_bancaria=self.cuenta, fecha=kw.pop("fecha", date(2026, 12, 12)),
                                                  tipo=tipo, monto=D(monto), operacion=kw.pop("operacion", "GASTO"), **kw)

    def renglon(self, monto, ocurrencia=1, extracto=None, tipo="C", saldo=None):
        extracto = extracto or ExtractoBancario.objects.create(
            cuenta_bancaria=self.cuenta, archivo_nombre="dic.csv", archivo_sha256="a" * 64, formato="BBVA_CSV")
        f = date(2026, 12, 12)
        huella = DetalleExtracto.calcular_huella(self.cuenta.id, f, tipo, monto, saldo, "", "SPEI ENVIADO", ocurrencia)
        return DetalleExtracto.objects.create(extracto=extracto, cuenta_bancaria=self.cuenta, fecha=f, tipo=tipo,
                                              monto=D(monto), saldo=saldo, descripcion="SPEI ENVIADO",
                                              ocurrencia=ocurrencia, huella=huella)


class PolizaTests(Base):
    def test_poliza_descuadrada_no_se_contabiliza(self):
        p = self.poliza(D("500"), D("400"))
        with self.assertRaisesMessage(ValidationError, "descuadrada"):
            p.contabilizar()

    def test_poliza_cuadrada_se_contabiliza_y_se_reversa(self):
        p = self.poliza(D("500"), D("500"))
        p.contabilizar()
        p.refresh_from_db()
        self.assertEqual((p.estatus, p.total_debe, p.total_haber), ("CONTABILIZADA", D("500"), D("500")))
        espejo = p.reversar()
        lados = list(espejo.detalles.values_list("debe", "haber"))
        self.assertEqual(lados, [(D("0"), D("500")), (D("500"), D("0"))])
        self.assertEqual(espejo.estatus, "CONTABILIZADA")

    def test_no_acepta_cuenta_acumulativa(self):
        p = self.poliza(D("500"), D("500"), cuenta_haber=self.bancos)
        with self.assertRaisesMessage(ValidationError, "acumulativa"):
            p.contabilizar()

    def test_periodo_cerrado(self):
        PeriodoContable.objects.create(empresa=self.empresa, ejercicio=2026, mes=12, cerrado=True)
        p = Poliza(empresa=self.empresa, tipo="E", ejercicio=2026, mes=12, folio=1, fecha=date(2026, 12, 12), concepto="x")
        if ES_PG:
            with self.assertRaises(Exception), transaction.atomic():
                p.save()
        else:
            p.save()
            with self.assertRaisesMessage(ValidationError, "cerrado"):
                p.contabilizar()

    def test_renglon_con_debe_y_haber_se_rechaza(self):
        p = self.poliza(D("1"), D("1"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            PolizaDetalle.objects.create(poliza=p, renglon=3, cuenta=self.bbva, debe=D("1"), haber=D("1"))

    @skipUnless(ES_PG, "Trigger solo en PostgreSQL")
    def test_trigger_bloquea_editar_poliza_contabilizada(self):
        p = self.poliza(D("500"), D("500"))
        p.contabilizar()
        with self.assertRaises(Exception), transaction.atomic():
            PolizaDetalle.objects.filter(poliza=p, renglon=1).update(debe=D("1"))

    @skipUnless(ES_PG, "Trigger solo en PostgreSQL")
    def test_trigger_rechaza_descuadre_aunque_se_salte_el_modelo(self):
        p = self.poliza(D("500"), D("400"))
        with self.assertRaises(Exception), transaction.atomic():
            Poliza.objects.filter(pk=p.pk).update(estatus="CONTABILIZADA", total_debe=D("500"), total_haber=D("500"))


class TesoreriaTests(Base):
    def test_saldo_en_libros_usa_importe_firmado(self):
        self.mov("2500", tipo="I", operacion="COBRO")
        self.mov("700")
        self.mov("999", estatus="cancelado")
        self.assertEqual(self.cuenta.saldo_libros(), D("11800"))

    def test_clave_de_idempotencia_impide_registrar_dos_veces(self):
        self.mov("700", clave_idempotencia="ZADA:compra:C-88:pago:1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.mov("700", clave_idempotencia="ZADA:compra:C-88:pago:1")

    def test_dispersion_requiere_lote_y_solo_un_lote_vivo_por_periodo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.mov("50000", operacion="DISPERSION_NOMINA")
        periodo = PeriodoNomina.objects.create(ejercicio=2026, numero=23, fecha_inicio=date(2026, 12, 1),
                                               fecha_fin=date(2026, 12, 15))
        lote = LoteDispersion.objects.create(periodo_nomina=periodo, cuenta_bancaria=self.cuenta, fuente="ARCHIVO",
                                             fecha_pago=date(2026, 12, 15))
        self.mov("50000", operacion="DISPERSION_NOMINA", lote_dispersion=lote)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LoteDispersion.objects.create(periodo_nomina=periodo, cuenta_bancaria=self.cuenta, fuente="NOMINA",
                                          fecha_pago=date(2026, 12, 15))
        lote.estatus = "CANCELADO"
        lote.save()
        LoteDispersion.objects.create(periodo_nomina=periodo, cuenta_bancaria=self.cuenta, fuente="NOMINA",
                                      fecha_pago=date(2026, 12, 15))


class ExtractoTests(Base):
    def test_mismo_archivo_no_entra_dos_veces(self):
        self.renglon("500")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ExtractoBancario.objects.create(cuenta_bancaria=self.cuenta, archivo_nombre="dic (copia).csv",
                                            archivo_sha256="a" * 64, formato="BBVA_CSV")

    def test_periodo_traslapado_no_duplica_renglones(self):
        r = self.renglon("500")
        otro = ExtractoBancario.objects.create(cuenta_bancaria=self.cuenta, archivo_nombre="dic-2.csv",
                                               archivo_sha256="b" * 64, formato="BBVA_CSV")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.renglon("500", extracto=otro)
        # Dos cargos legítimos idénticos el mismo día se distinguen por ocurrencia (o por saldo corrido).
        self.renglon("500", ocurrencia=2, extracto=r.extracto)
        self.assertEqual(DetalleExtracto.objects.count(), 2)

    def test_huella_normaliza_texto(self):
        f = date(2026, 12, 12)
        a = DetalleExtracto.calcular_huella(1, f, "C", "500", None, "", "Comisión  spei ", 1)
        b = DetalleExtracto.calcular_huella(1, f, "C", D("500.00"), None, "", "COMISION SPEI", 1)
        self.assertEqual(a, b)


class ConciliacionTests(Base):
    def test_muchos_a_uno_y_un_renglon_en_una_sola_conciliacion_vigente(self):
        deposito = self.renglon("1500", tipo="A")
        cobros = [self.mov(m, tipo="I", operacion="COBRO") for m in ("400", "500", "600")]
        c = Conciliacion.objects.create(cuenta_bancaria=self.cuenta, nivel=3, total_banco=D("1500"),
                                        total_libros=D("1500"), motivo="3 cobros de terminal = 1 depósito")
        ConciliacionPartida.objects.create(conciliacion=c, detalle_extracto=deposito, importe=D("1500"))
        for m in cobros:
            ConciliacionPartida.objects.create(conciliacion=c, movimiento=m, importe=m.monto)

        otra = Conciliacion.objects.create(cuenta_bancaria=self.cuenta, nivel=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConciliacionPartida.objects.create(conciliacion=otra, detalle_extracto=deposito, importe=D("1500"))

        c.estatus = "rechazada"
        c.save()
        ConciliacionPartida.objects.create(conciliacion=otra, detalle_extracto=deposito, importe=D("1500"))

    def test_partida_debe_tener_exactamente_un_lado(self):
        c = Conciliacion.objects.create(cuenta_bancaria=self.cuenta, nivel=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConciliacionPartida.objects.create(conciliacion=c, importe=D("1"))

    def test_confirmada_debe_cuadrar(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Conciliacion.objects.create(cuenta_bancaria=self.cuenta, nivel=0, estatus="confirmada",
                                        total_banco=D("100"), total_libros=D("99"))


class MultiempresaTests(Base):
    def test_cada_empresa_tiene_su_catalogo_y_sus_folios(self):
        CuentaContable.objects.create(empresa=self.otra, codigo="102.01", nombre="BBVA", naturaleza="D", tipo="ACTIVO")
        with self.assertRaises(IntegrityError), transaction.atomic():
            CuentaContable.objects.create(empresa=self.empresa, codigo="102.01", nombre="Repetida",
                                          naturaleza="D", tipo="ACTIVO")
        self.poliza(D("1"), D("1"))
        self.assertEqual(Poliza.siguiente_folio(self.empresa, "E", 2026, 12), 2)
        self.assertEqual(Poliza.siguiente_folio(self.otra, "E", 2026, 12), 1)

    def test_poliza_no_mezcla_cuentas_de_otra_empresa(self):
        ajena = CuentaContable.objects.create(empresa=self.otra, codigo="102.09", nombre="Banco ajeno",
                                              naturaleza="D", tipo="ACTIVO")
        if ES_PG:
            with self.assertRaises(Exception), transaction.atomic():
                self.poliza(D("5"), D("5"), cuenta_haber=ajena)
        else:
            p = self.poliza(D("5"), D("5"), cuenta_haber=ajena)
            with self.assertRaisesMessage(ValidationError, "otra empresa"):
                p.contabilizar()

    def test_movimiento_hereda_la_empresa_de_su_cuenta(self):
        m = self.mov("100")
        self.assertEqual(m.empresa_id, self.empresa.id)
        gasolina_ajena = CategoriaMovimiento.objects.create(
            empresa=self.otra, nombre="Gasolina", tipo="E",
            cuenta_contable=CuentaContable.objects.create(empresa=self.otra, codigo="601.01", nombre="Combustible",
                                                          naturaleza="D", tipo="GASTO"))
        with self.assertRaises(ValidationError):
            self.mov("100", categoria=gasolina_ajena)

    @skipUnless(ES_PG, "Trigger solo en PostgreSQL")
    def test_trigger_corrige_empresa_aunque_se_salte_el_modelo(self):
        m = self.mov("100")
        MovimientoTesoreria.objects.filter(pk=m.pk).update(empresa=self.otra)
        m.refresh_from_db()
        self.assertEqual(m.empresa_id, self.empresa.id)
