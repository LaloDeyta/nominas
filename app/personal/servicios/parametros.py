"""Parámetros legales de la demo.

En el diseño viven en la tabla legal_parameters con vigencia por fecha; aquí
quedan como constantes para que la demo sea fácil de leer. Validar con el
asesor laboral y el contador antes de usarlos para pagar.
"""
from decimal import Decimal

SALARIO_MINIMO = {2026: Decimal("315.04"), 2027: Decimal("315.04")}  # 2027: actualizar al publicarse

# Art. 76 LFT (vacaciones dignas, vigente desde 2023): (años desde, años hasta, días)
TABLA_VACACIONES = [
    (1, 1, 12), (2, 2, 14), (3, 3, 16), (4, 4, 18), (5, 5, 20),
    (6, 10, 22), (11, 15, 24), (16, 20, 26), (21, 25, 28), (26, 30, 30), (31, 35, 32),
]
PRIMA_VACACIONAL = Decimal("0.25")       # art. 80
PRIMA_DOMINICAL = Decimal("0.25")        # art. 71
MESES_PARA_OTORGAR = 6                    # art. 81

# Reforma 40 horas: horas extra semanales que se pagan al doble (el resto, al triple)
HORAS_DOBLES_SEMANA = {2026: 9, 2027: 9, 2028: 10, 2029: 11, 2030: 12}
JORNADA_MAX_SEMANAL = {2026: 48, 2027: 46, 2028: 44, 2029: 42, 2030: 40}

SEPTIMO_POR_FALTA = Decimal(1) / Decimal(6)
DIAS_PAGO_QUINCENA = 15                   # CONTPAQi paga 15 días por quincena
MINUTOS_MIN_HORA_EXTRA = 30               # salir 30 min o más tarde dispara la pregunta de horas extra

# Checado
VIGENCIA_ENLACE_SEG = 120
PRECISION_MAX_M = 100
VELOCIDAD_MAX_KMH = 150
DESFASE_MAX_SEG = 120


def salario_minimo(anio):
    return SALARIO_MINIMO.get(anio, SALARIO_MINIMO[max(SALARIO_MINIMO)])


def dias_vacaciones(anios_cumplidos):
    for desde, hasta, dias in TABLA_VACACIONES:
        if desde <= anios_cumplidos <= hasta:
            return dias
    if anios_cumplidos > 35:
        return 32 + 2 * ((anios_cumplidos - 31) // 5)
    return 0


def horas_dobles_semana(anio):
    return HORAS_DOBLES_SEMANA.get(anio, 12 if anio > 2030 else 9)
