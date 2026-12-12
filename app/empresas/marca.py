"""Identidad visual de Zada ERP para los formatos impresos y archivos.

Colores tomados del logotipo de Zada (degradado de azul marino a cian sobre
blanco). `TINTA` es un azul marino más oscuro derivado del logo para texto
largo, porque los azules del logo no tienen contraste suficiente en letra chica.
"""

PALETA = {
    "marino": "#1A6297",      # barras oscuras del logo
    "azul": "#226DBA",        # letras ZADA
    "azul_medio": "#2D76AB",
    "celeste": "#3FA0C7",
    "cian": "#6BC9E9",
    "cian_claro": "#B2E4F3",
    "hielo": "#ECF8FC",       # fondos de tabla y bandas
    "tinta": "#0F3550",       # texto principal (derivado del marino)
    "gris": "#5B6B78",        # texto secundario
    "linea": "#D5E3EC",
}

# Cada familia de formatos lleva su color de acento en la franja superior,
# el código y los encabezados de tabla: así se distinguen de un vistazo.
FAMILIAS = {
    "TES": {"nombre": "Tesorería", "acento": PALETA["azul"], "suave": "#E6F0FA"},
    "NOM": {"nombre": "Nómina", "acento": PALETA["celeste"], "suave": "#E8F6FB"},
    "CON": {"nombre": "Contabilidad", "acento": PALETA["marino"], "suave": "#E5EEF5"},
}

TIPOGRAFIA = "Inter, 'Helvetica Neue', Arial, sans-serif"


def familia(codigo_formato):
    """ZD-TES-01 → datos de la familia TES."""
    clave = codigo_formato.split("-")[1] if codigo_formato.count("-") >= 2 else "CON"
    return FAMILIAS.get(clave, FAMILIAS["CON"])
