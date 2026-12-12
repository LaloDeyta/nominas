"""Valores oficiales 2026 que se precargan (migración 0002). Los de otros años se capturan en el admin.

Fuentes:
- ISR: Anexo 8 de la RMF para 2026, DOF 28/12/2025 (SAT), tarifas del art. 96 LISR.
  https://www.sat.gob.mx/minisitio/NormatividadRMFyRGCE/documentos2026/rmf/anexos/Anexo-8-RMF-2026_DOF-28122025.pdf
- Subsidio para el empleo: Decreto DOF 31/12/2025. 15.59% de la UMA mensual en enero (UMA 2025)
  y 15.02% de febrero a diciembre; aplica si el ingreso mensual no pasa de $11,492.66.
  https://dof.gob.mx/nota_detalle.php?codigo=5777649&fecha=31/12/2025
- UMA: $113.14 (2025, vigente en enero 2026) y $117.31 desde el 1/02/2026 (INEGI, DOF 09/01/2026).
- Salario mínimo 2026: $315.04 general y $440.87 zona libre de la frontera norte (CONASAMI, DOF dic. 2025).
- IMSS: arts. 25, 106, 107, 147, 168, 211 LSS; CEAV patronal 2026 del art. cuarto transitorio
  (reforma DOF 16/12/2020). INFONAVIT 5% (art. 29 Ley INFONAVIT).
"""
from datetime import date
from decimal import Decimal
from decimal import Decimal as D

FUENTE_ISR = "Anexo 8 RMF 2026, DOF 28/12/2025"
FUENTE_PARAM = "UMA INEGI DOF 09/01/2026; SM CONASAMI 2026; subsidio decreto DOF 31/12/2025"

PARAMETROS = [
    # vigente_desde, UMA, SM general, SM frontera, % subsidio, tope subsidio
    (date(2026, 1, 1), D("113.14"), D("315.04"), D("440.87"), D("15.59"), D("11492.66")),
    (date(2026, 2, 1), D("117.31"), D("315.04"), D("440.87"), D("15.02"), D("11492.66")),
]

# (límite inferior, límite superior o None, cuota fija, % sobre excedente)
TARIFAS_ISR = {
    "SEMANAL": [
        ("0.01", "194.46", "0.00", "1.92"), ("194.47", "1650.67", "3.71", "6.40"),
        ("1650.68", "2900.87", "96.95", "10.88"), ("2900.88", "3372.11", "232.96", "16.00"),
        ("3372.12", "4037.32", "308.35", "17.92"), ("4037.33", "8142.75", "427.56", "21.36"),
        ("8142.76", "12834.08", "1304.45", "23.52"), ("12834.09", "24502.45", "2407.86", "30.00"),
        ("24502.46", "32669.91", "5908.35", "32.00"), ("32669.92", "98009.66", "8521.94", "34.00"),
        ("98009.67", None, "30737.49", "35.00")],
    "DECENAL": [
        ("0.01", "277.80", "0.00", "1.92"), ("277.81", "2358.10", "5.30", "6.40"),
        ("2358.11", "4144.10", "138.50", "10.88"), ("4144.11", "4817.30", "332.80", "16.00"),
        ("4817.31", "5767.60", "440.50", "17.92"), ("5767.61", "11632.50", "610.80", "21.36"),
        ("11632.51", "18334.40", "1863.50", "23.52"), ("18334.41", "35003.50", "3439.80", "30.00"),
        ("35003.51", "46671.30", "8440.50", "32.00"), ("46671.31", "140013.80", "12174.20", "34.00"),
        ("140013.81", None, "43910.70", "35.00")],
    "QUINCENAL": [
        ("0.01", "416.70", "0.00", "1.92"), ("416.71", "3537.15", "7.95", "6.40"),
        ("3537.16", "6216.15", "207.75", "10.88"), ("6216.16", "7225.95", "499.20", "16.00"),
        ("7225.96", "8651.40", "660.75", "17.92"), ("8651.41", "17448.75", "916.20", "21.36"),
        ("17448.76", "27501.60", "2795.25", "23.52"), ("27501.61", "52505.25", "5159.70", "30.00"),
        ("52505.26", "70006.95", "12660.75", "32.00"), ("70006.96", "210020.70", "18261.30", "34.00"),
        ("210020.71", None, "65866.05", "35.00")],
    "MENSUAL": [
        ("0.01", "844.59", "0.00", "1.92"), ("844.60", "7168.51", "16.22", "6.40"),
        ("7168.52", "12598.02", "420.95", "10.88"), ("12598.03", "14644.64", "1011.68", "16.00"),
        ("14644.65", "17533.64", "1339.14", "17.92"), ("17533.65", "35362.83", "1856.84", "21.36"),
        ("35362.84", "55736.68", "5665.16", "23.52"), ("55736.69", "106410.50", "10457.09", "30.00"),
        ("106410.51", "141880.66", "25659.23", "32.00"), ("141880.67", "425641.99", "37009.69", "34.00"),
        ("425642.00", None, "133488.54", "35.00")],
}

# rama, base, % patrón (None = tabla/prima), % obrero, ¿las faltas no restan días?
TASAS_IMSS = [
    ("RT", "SBC", None, "0", False),
    ("EYM_FIJA", "UMA", "20.40", "0", True),
    ("EYM_EXCEDENTE", "EXCEDENTE_3UMA", "1.10", "0.40", True),
    ("EYM_DINERO", "SBC", "0.70", "0.25", True),
    ("EYM_GMP", "SBC", "1.05", "0.375", True),
    ("IV", "SBC", "1.75", "0.625", False),
    ("GUARDERIAS", "SBC", "1.00", "0", False),
    ("RETIRO", "SBC", "2.00", "0", False),
    ("CEAV", "SBC", None, "1.125", False),
    ("INFONAVIT", "SBC", "5.00", "0", False),
]

# desde (veces UMA), hasta, % patrón 2026, solo salario mínimo
TRAMOS_CEAV_2026 = [
    ("0", "1.00", "3.150", True),
    ("1.00", "1.50", "3.676", False), ("1.51", "2.00", "4.851", False), ("2.01", "2.50", "5.556", False),
    ("2.51", "3.00", "6.026", False), ("3.01", "3.50", "6.361", False), ("3.51", "4.00", "6.613", False),
    ("4.01", None, "7.513", False),
]

# clave interna, tipo, clave SAT, clave CFDI, nombre, exención, número CONTPAQi, orden
CONCEPTOS = [
    ("SUELDO", "P", "001", "P001", "Sueldo", "", "001", 1),
    ("HE_DOBLES", "P", "019", "P019D", "Horas extra dobles", "HORAS_EXTRA", "", 10),
    ("HE_TRIPLES", "P", "019", "P019T", "Horas extra triples", "", "", 11),
    ("PRIMA_DOMINICAL", "P", "020", "P020", "Prima dominical", "PRIMA_DOMINICAL", "", 20),
    ("PRIMA_VACACIONAL", "P", "021", "P021", "Prima vacacional", "PRIMA_VACACIONAL", "", 21),
    ("DESCANSO_LABORADO", "P", "038", "P038D", "Descanso laborado", "", "", 30),
    ("FESTIVO_LABORADO", "P", "038", "P038F", "Festivo laborado", "", "", 31),
    ("AGUINALDO", "P", "002", "P002", "Aguinaldo", "AGUINALDO", "", 40),
    ("SUBSIDIO", "O", "002", "OP002", "Subsidio para el empleo", "", "035", 1),
    ("IMSS", "D", "001", "D001", "Seguridad social (IMSS)", "", "", 1),
    ("ISR", "D", "002", "D002", "ISR", "", "", 2),
    ("CAJA_AHORRO", "D", "018", "D018", "Caja de ahorro", "", "", 10),
    ("PRESTAMO", "D", "004", "D004P", "Préstamo personal", "", "", 11),
    ("AJUSTE_NETO", "D", "004", "D004", "Ajuste al neto", "", "099", 99),
]


def cargar(P, T, R, I, C, K):
    """Carga (o actualiza) los valores 2026. Recibe los modelos para servir también en migraciones."""
    import sys
    d = sys.modules[__name__]
    for desde, uma, smg, smf, pct, tope in d.PARAMETROS:
        P.objects.update_or_create(vigente_desde=desde, defaults=dict(
            uma_diaria=uma, salario_minimo_general=smg, salario_minimo_frontera=smf, subsidio_porcentaje_uma=pct,
            subsidio_tope_mensual=tope, fuente=d.FUENTE_PARAM))
    for per, renglones in d.TARIFAS_ISR.items():
        t, _ = T.objects.update_or_create(ejercicio=2026, periodicidad=per, defaults={"fuente": d.FUENTE_ISR})
        t.renglones.all().delete()
        R.objects.bulk_create([R(tarifa=t, limite_inferior=Decimal(li), limite_superior=Decimal(ls) if ls else None,
                                 cuota_fija=Decimal(cf), porcentaje=Decimal(p)) for li, ls, cf, p in renglones])
    for rama, base, patron, obrero, ausentismo in d.TASAS_IMSS:
        I.objects.update_or_create(vigente_desde="2026-01-01", rama=rama, defaults=dict(
            base=base, patron=Decimal(patron) if patron else None, obrero=Decimal(obrero),
            dias_por_ausentismo=ausentismo))
    C.objects.filter(ejercicio=2026).delete()
    C.objects.bulk_create([C(ejercicio=2026, desde_umas=Decimal(a), hasta_umas=Decimal(b) if b else None,
                             porcentaje=Decimal(p), solo_salario_minimo=sm) for a, b, p, sm in d.TRAMOS_CEAV_2026])
    for clave, tipo, sat, cfdi, nombre, exe, ctp, orden in d.CONCEPTOS:
        K.objects.update_or_create(clave_interna=clave, defaults=dict(
            tipo=tipo, clave_sat=sat, clave=cfdi, nombre=nombre, exencion=exe, contpaqi_numero=ctp, orden=orden))

