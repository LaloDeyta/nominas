"""Carga masiva con los datos de prueba (20 válidos + 2 erróneos) y deducciones de referencia."""
from datetime import date, time
from decimal import Decimal

from django.test import TestCase

from .management.commands import generar_datos_prueba as G
from .models import Empleado, Horario, LoteImportacion, PeriodoNomina, Prestamo, SitioCampo, Sucursal
from .servicios import importacion, prenomina


class DatosPruebaTests(TestCase):
    def setUp(self):
        for n in ("Monterrey Centro", "San Nicolás", "Guadalupe"):
            Sucursal.objects.create(nombre=n, lat=25.67, lng=-100.31)
        for n in ("Obra Cumbres", "Cliente Apodaca", "Ruta Santa Catarina"):
            SitioCampo.objects.create(nombre=n, lat=25.7, lng=-100.3)
        for n, h in ((G.H_SUC, 9), (G.H_DOM, 9), (G.H_CAMPO, 8)):
            Horario.objects.create(nombre=n, hora_entrada=time(h), hora_salida=time(h + 9))

    def _cargar(self, nombre, contenido):
        res = importacion.analizar(nombre, contenido)
        lote = LoteImportacion.objects.create(archivo_nombre=nombre, sha256=res["sha256"], mapeo=res["mapeo"],
                                              filas=res["filas"], filas_ok=res["ok"], filas_error=res["error"])
        return res, importacion.confirmar(lote)

    def test_csv_da_de_alta_20_y_descarta_2(self):
        res, creados = self._cargar("empleados_prueba.csv", G.escribir_csv(G.filas()))
        self.assertEqual(res["ignoradas"], [])
        self.assertEqual(len(res["mapeo"]), len(G.COLUMNAS))
        self.assertEqual((res["ok"], res["error"]), (20, 2))
        self.assertEqual([f["fila"] for f in res["filas"] if f["estado"] == "error"], [22, 23])
        self.assertEqual([e.numero for e in creados], [f"EMP-{i:03d}" for i in range(1, 21)])
        self.assertEqual(Prestamo.objects.filter(estatus="ACTIVO", saldo__gt=0).count(), 6)
        self.assertFalse(Empleado.objects.filter(nombre__in=["Tomás", "Lucía"]).exists())
        campo = Empleado.objects.get(curp=G.curp("Joaquín", "Cárdenas", "Rocha", "H", date(1990, 6, 6)))
        self.assertEqual((campo.modalidad, campo.esquema_pago, campo.sitio_campo.nombre), ("CAMPO", "SEMANAL", "Obra Cumbres"))
        self.assertEqual(campo.horario.nombre, G.H_CAMPO)
        self.assertEqual(Empleado.objects.get(nombre="Ana Sofía").horario.dias_laborales, "0,1,2,3,4")
        jorge = Empleado.objects.get(nombre="Jorge Luis")
        self.assertEqual((jorge.isr_tipo, jorge.caja_ahorro_tipo, jorge.caja_ahorro_valor), ("MONTO", "MONTO", Decimal("250")))
        self.assertTrue(jorge.telefono_whatsapp.startswith("+5281"))
        malas = {f["fila"]: " ".join(f["errores"]) for f in res["filas"] if f["errores"]}
        for texto in ("fecha de ingreso", "salario diario", "sin saldo"):
            self.assertIn(texto, malas[22])
        for texto in ("CURP repetido", "no coincide con la CURP", "SDI menor", "Saltillo Norte", "Mensual", "Correo"):
            self.assertIn(texto, malas[23])

    def test_xlsx_igual_que_csv(self):
        res, creados = self._cargar("empleados_prueba.xlsx", G.escribir_xlsx(G.filas()))
        self.assertEqual((res["ok"], res["error"], len(creados)), (20, 2, 20))

    def test_digitos_verificadores(self):
        for f in G.filas()[:20]:
            c, r, n = f[9], f[10], f[11]
            self.assertRegex(c, importacion.RE_CURP)
            self.assertRegex(r, importacion.RE_RFC)
            self.assertEqual(c[:10], r[:10])
            self.assertEqual(len(n), 11)

    def test_deducciones_de_referencia_en_prenomina(self):
        h = Horario.objects.first()
        e = Empleado(nombre="Ana", apellidos="Prueba", salario_diario=Decimal("400"), fecha_ingreso=date(2020, 1, 1),
                     horario=h, esquema_pago="SEMANAL", caja_ahorro_tipo="PORCENTAJE", caja_ahorro_valor=Decimal("5"),
                     isr_tipo="MONTO", isr_valor=Decimal("70"), imss_cuota=Decimal("70"))
        e.save()
        Prestamo.objects.create(empleado=e, monto_original=1000, saldo=300, descuento_periodo=200)
        per = PeriodoNomina.objects.create(ejercicio=2026, numero=23, fecha_inicio=date(2026, 12, 1), fecha_fin=date(2026, 12, 15))
        lineas = {c: imp for c, _, _, _, imp, _ in prenomina.deducciones_referencia(per, e, Decimal("6000"), Decimal(15))}
        self.assertEqual(lineas["Préstamo"], Decimal("300"))          # 200 × 2.14 semanas pasa del saldo: solo el saldo
        self.assertEqual(lineas["Caja de ahorro"], Decimal("300"))    # 5 % de 400 × 15
        self.assertEqual(lineas["ISR (referencia)"], Decimal("150"))  # 70 × 15/7
        # Periodo aún por transcurrir: sin faltas, así el neto alcanza para préstamo y caja (si no, se recortan)
        pre = prenomina.calcular_periodo(per, hoy=date(2026, 11, 30)).get(empleado=e)
        self.assertGreater(pre.total_deducciones, 0)
        self.assertTrue(pre.lineas.filter(tipo="D", concepto="Préstamo").exists())
