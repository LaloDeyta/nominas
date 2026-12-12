from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase

from empresas.models import DocumentoGenerado, Empresa, PlantillaDocumento


class PlantillasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.zada = Empresa.objects.create(rfc="ZAD010101AB1", razon_social="Zada Demo SA de CV", prefijo="ZAD")
        cls.otra = Empresa.objects.create(rfc="OTR010101AB2", razon_social="Otra Demo SA de CV", prefijo="OTR")
        cls.base = PlantillaDocumento.objects.create(tipo_documento="POLIZA", codigo_formato="ZD-CON-01",
                                                     nombre="Póliza contable", salida="PDF",
                                                     plantilla_ruta="formatos/poliza.html")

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
