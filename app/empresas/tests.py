from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase

from empresas.models import DocumentoGenerado, Empresa, PlantillaDocumento


class PlantillasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.zada = Empresa.objects.create(rfc="ZAD010101AB1", razon_social="Zada Demo SA de CV", prefijo="ZAD")
        cls.otra = Empresa.objects.create(rfc="OTR010101AB2", razon_social="Otra Demo SA de CV", prefijo="OTR")
        # La migración 0002 ya trae el diseño base de Zada para cada formato.
        cls.base = PlantillaDocumento.objects.get(empresa=None, tipo_documento="POLIZA", salida="PDF")

    def test_empresa_sin_diseno_propio_usa_el_de_zada(self):
        self.assertEqual(PlantillaDocumento.para(self.otra, "POLIZA"), self.base)
        propia = PlantillaDocumento.objects.create(empresa=self.otra, tipo_documento="POLIZA",
                                                   codigo_formato="ZD-CON-01", nombre="Póliza (Otra)",
                                                   salida="PDF", plantilla_ruta="formatos/poliza.html",
                                                   estilos={"acento": "#0B6E4F"})
        self.assertEqual(PlantillaDocumento.para(self.otra, "POLIZA"), propia)
        self.assertEqual(PlantillaDocumento.para(self.zada, "POLIZA"), self.base)

    def test_una_version_base_por_formato(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlantillaDocumento.objects.create(tipo_documento="POLIZA", codigo_formato="ZD-CON-01", nombre="Dup",
                                              salida="PDF", plantilla_ruta="x.html")

    def test_nombre_de_archivo_distingue_empresa_y_formato(self):
        nombre = DocumentoGenerado.nombre_archivo(self.base, self.otra, "E-15", date(2026, 12, 12))
        self.assertEqual(nombre, "OTR_ZD-CON-01_E-15_20261212.pdf")

    def test_codigo_de_verificacion_unico(self):
        a = DocumentoGenerado.objects.create(empresa=self.zada, plantilla=self.base, archivo_ruta="a.pdf",
                                             archivo_sha256="a" * 64)
        b = DocumentoGenerado.objects.create(empresa=self.zada, plantilla=self.base, archivo_ruta="b.pdf",
                                             archivo_sha256="b" * 64)
        self.assertEqual(len(a.codigo_verificacion), 10)
        self.assertNotEqual(a.codigo_verificacion, b.codigo_verificacion)

    def test_rfc_de_12_o_13_caracteres(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Empresa.objects.create(rfc="ABC", razon_social="Mala", prefijo="MAL")


class FormatosPdfTests(TestCase):
    """Generación real de PDF con WeasyPrint y el logo de la empresa (no el de Zada)."""

    @classmethod
    def setUpTestData(cls):
        cls.emp = Empresa.objects.create(rfc="CDE010101AB1", razon_social="Comercializadora Demo, S.A. de C.V.",
                                         prefijo="CDN")

    def test_importe_con_letra(self):
        from empresas.servicios.documentos import importe_con_letra
        self.assertEqual(importe_con_letra("12760"), "DOCE MIL SETECIENTOS SESENTA PESOS 00/100 M.N.")
        self.assertEqual(importe_con_letra("21.5"), "VEINTIUN PESOS 50/100 M.N.")
        self.assertEqual(importe_con_letra("1"), "UN PESO 00/100 M.N.")

    def test_cuenta_destino_enmascarada_e_iniciales(self):
        from empresas.servicios.documentos import _iniciales, enmascarar_cuenta
        self.assertEqual(enmascarar_cuenta("012580001234567891"), "•••• 7891")
        self.assertEqual(_iniciales(self.emp), "CD")

    def test_genera_pdf_con_logo_de_la_empresa_y_lo_registra(self):
        import tempfile
        from pathlib import Path

        from django.test import override_settings
        from PIL import Image

        from contabilidad.models import CuentaContable, Poliza, PolizaDetalle
        from empresas.servicios import documentos as docs

        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            Image.new("RGB", (120, 40), "#C2410C").save(Path(media) / "logo.png")
            self.emp.logo_ruta = "logo.png"
            self.emp.save()
            a = CuentaContable.objects.create(empresa=self.emp, codigo="601.01", nombre="Sueldos", naturaleza="D",
                                              tipo="GASTO")
            b = CuentaContable.objects.create(empresa=self.emp, codigo="210.01", nombre="Sueldos por pagar",
                                              naturaleza="A", tipo="PASIVO")
            p = Poliza.objects.create(empresa=self.emp, tipo="D", ejercicio=2026, mes=12, folio=1,
                                      fecha=date(2026, 12, 15), concepto="Provisión de nómina")
            PolizaDetalle.objects.create(poliza=p, renglon=1, cuenta=a, debe=100)
            PolizaDetalle.objects.create(poliza=p, renglon=2, cuenta=b, haber=100)
            p.recalcular_totales()

            ctx = docs.contexto_base(self.emp, PlantillaDocumento.para(self.emp, "POLIZA"), "D-1", "ABC")
            self.assertTrue(ctx["logo_uri"].endswith("logo.png"))

            doc = docs.generar_documento(self.emp, "POLIZA", "D-1", docs.contexto_poliza(p),
                                         origen=("CONTABILIDAD", "poliza", p.pk))
            archivo = Path(media) / doc.archivo_ruta
            self.assertTrue(archivo.read_bytes().startswith(b"%PDF"))
            self.assertEqual(archivo.name, f"CDN_ZD-CON-01_D-1_{date.today():%Y%m%d}.pdf")
            self.assertEqual(doc.plantilla.codigo_formato, "ZD-CON-01")
            self.assertEqual(len(doc.archivo_sha256), 64)

    def test_formato_sin_diseno_terminado_no_se_genera(self):
        from empresas.servicios import documentos as docs
        with self.assertRaises(docs.FormatoNoDisponible):
            docs.renderizar_pdf(self.emp, "BALANZA", "1", {})

    def test_catalogo_base_de_formatos_zd(self):
        codigos = set(PlantillaDocumento.objects.filter(empresa=None).values_list("codigo_formato", flat=True))
        self.assertEqual(len(codigos), 15)  # 14 de PR #5 + ZD-NOM-03 recibo de nómina (nomina_fiscal)
        vigentes = set(PlantillaDocumento.objects.filter(empresa=None, vigente=True)
                       .values_list("codigo_formato", flat=True))
        self.assertEqual(vigentes, {"ZD-CON-01", "ZD-TES-01", "ZD-NOM-01", "ZD-NOM-03"})

    def test_el_logo_de_zada_esta_en_la_interfaz(self):
        from django.urls import reverse
        html = self.client.get(reverse("login")).content.decode()
        self.assertIn("zada-logo", html)
