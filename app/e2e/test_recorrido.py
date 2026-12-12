"""Recorrido de cada submódulo en un navegador real, como lo haría RH o un supervisor."""
import io
import random
import re
from datetime import date, timedelta
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import Page, expect

from .conftest import PASSWORD, entrar

EJEMPLO_CSV = Path(__file__).resolve().parent.parent / "personal/static/personal/ejemplos/empleados_ejemplo.csv"
SERIE_RELOJ = "CQZ7231060001"  # reloj de "Monterrey Centro" en cargar_demo


def test_entrar_y_salir(page: Page):
    page.goto("/")
    expect(page).to_have_url(re.compile(r"/entrar/"))
    entrar(page, "rh", "clave-equivocada")
    expect(page.get_by_text("Usuario o contraseña incorrectos")).to_be_visible()
    entrar(page, "rh", PASSWORD)
    expect(page.get_by_role("heading", name="Tablero del día")).to_be_visible()
    page.get_by_role("button", name="Salir").click()
    expect(page).to_have_url(re.compile(r"/entrar/"))


def test_menu_completo_de_rh(rh: Page):
    """Cada opción del menú abre sin error (el fixture revisa errores JS y respuestas 500)."""
    nav = rh.get_by_role("navigation", name="Secciones")
    etiquetas = [a.inner_text() for a in nav.get_by_role("link").all() if a.get_attribute("href").startswith("/")]
    for etiqueta in ["Tablero", "Por autorizar", "Checadas", "Mapa de ubicaciones", "Empleados", "Vacaciones y permisos",
                     "Relojes ZKTeco", "Reportes", "Prenómina", "Simulador WhatsApp"]:
        assert etiqueta in etiquetas
        nav.get_by_role("link", name=etiqueta, exact=True).click()
        expect(rh.locator("main h1")).to_be_visible()


def test_supervisor_ve_solo_lo_suyo(supervisor: Page):
    nav = supervisor.get_by_role("navigation", name="Secciones")
    expect(nav.get_by_role("link", name="Prenómina")).to_have_count(0)
    expect(nav.get_by_role("link", name="Relojes ZKTeco")).to_have_count(0)
    r = supervisor.goto("/prenomina/")
    assert r.status == 403
    supervisor.goto("/empleados/")
    filas = supervisor.locator("table.tbl tr").count() - 1
    assert 0 < filas <= 20  # su equipo de campo, no los 50


def test_alta_de_empleado_con_id_automatico(rh: Page, unico):
    rh.goto("/empleados/alta/")
    rh.locator("[name=nombre]").fill("Prueba")
    rh.locator("[name=apellidos]").fill(f"Navegador {unico}")
    rh.locator("[name=fecha_ingreso]").fill(date.today().isoformat())
    rh.locator("[name=sucursal]").select_option(label="Monterrey Centro")
    rh.locator("[name=horario]").select_option(index=1)
    rh.locator("[name=salario_diario]").fill("100")  # menor al mínimo: se rechaza
    rh.get_by_role("button", name="Guardar").click()
    expect(rh.get_by_text("Menor al salario mínimo")).to_be_visible()
    rh.locator("[name=salario_diario]").fill("450")
    rh.locator("[name=pin_kiosco_nuevo]").fill("2468")
    rh.get_by_role("button", name="Guardar").click()
    aviso = rh.locator(".msg.success")
    expect(aviso).to_contain_text(re.compile(r"ID asignado: EMP-\d{3}"))
    numero = re.search(r"EMP-\d{3,}", aviso.inner_text()).group(0)
    expect(rh).to_have_url(re.compile(rf"/empleados/{numero}/$"))
    expect(rh.locator("main h1")).to_have_text(f"Prueba Navegador {unico}")

    # Expediente: editar el salario deja el movimiento en el historial
    rh.get_by_role("link", name="Editar").click()
    rh.locator("[name=salario_diario]").fill("480")
    rh.get_by_role("button", name="Guardar").click()
    expect(rh.get_by_text("Cambios guardados")).to_be_visible()
    expect(rh.locator(".card", has=rh.get_by_role("heading", name="Historial"))).to_contain_text("Aumento")


def test_importacion_csv_con_vista_previa(rh: Page, tmp_path, unico):
    # Mismos encabezados "difíciles" que el ejemplo del repo, con datos nuevos en cada corrida
    encabezado = EJEMPLO_CSV.read_text(encoding="utf-8").splitlines()[0]
    assert "Departameto" in encabezado and "Talla de playera" in encabezado
    archivo = tmp_path / "alta_masiva.csv"
    archivo.write_text(
        "Código;Apellido paterno;Apellido materno;Nombre(s);F. alta;Salario diario;Departameto;Sucursal;Talla de playera\n"
        f";Importado;{unico};Uno;05/01/2026;420.00;Ventas;Monterrey Centro;M\n"
        f";Importado;{unico};Dos;2026-02-10;380;Ventas;San Nicolás;G\n"
        f";Importado;{unico};Tres;10/03/2026;100;Ventas;Sucursal Inexistente;CH\n", encoding="cp1252")
    rh.goto("/empleados/importar/")
    rh.locator("input[type=file]").set_input_files(str(archivo))
    rh.get_by_role("button", name="Analizar archivo").click()
    expect(rh.get_by_role("heading", name="Mapeo de columnas")).to_be_visible()
    # "Departameto" (mal escrito) se mapea solo y "Talla de playera" se descarta
    fila_depto = rh.locator("tr", has=rh.get_by_text("Departameto", exact=True))
    expect(fila_depto.locator("select")).to_have_value("departamento")
    expect(rh.locator("main")).to_contain_text("Talla de playera")
    expect(rh.locator("tr", has=rh.get_by_text("Talla de playera", exact=True))).to_have_count(0)
    expect(rh.locator("tr", has_text=f"{unico}").filter(has_text="Con error")).to_have_count(1)
    rh.get_by_role("button", name="Confirmar alta de 2 empleados").click()
    expect(rh.locator(".msg.success")).to_contain_text(re.compile(r"Se dieron de alta 2 empleados \(EMP-\d+ a EMP-\d+\)"))
    rh.goto(f"/empleados/?q={unico}")
    expect(rh.locator("table.tbl tr", has_text=unico)).to_have_count(2)


def test_checadas_filtrar_y_exportar(rh: Page):
    rh.goto("/checadas/")
    rh.locator("[name=canal]").select_option("RELOJ_ZK")
    rh.get_by_role("button", name="Filtrar").click()
    expect(rh).to_have_url(re.compile(r"canal=RELOJ_ZK"))
    with rh.expect_download() as d:
        rh.get_by_role("link", name="Excel").click()
    ws = load_workbook(io.BytesIO(Path(d.value.path()).read_bytes())).active
    assert ws["A1"].value == "Fecha"
    assert all(c.value == "Reloj ZKTeco" or c.value is None for c in ws["F"][1:])
    with rh.expect_download() as d:
        rh.get_by_role("link", name="CSV").click()
    assert Path(d.value.path()).read_text(encoding="utf-8-sig").startswith("Fecha,Hora,ID")
    rh.goto("/mapa/")
    expect(rh.locator(".leaflet-container")).to_be_visible()


def test_reloj_zkteco_push_adms_y_pin_sin_asignar(rh: Page):
    # El reloj saluda y manda una huella de un PIN que nadie tiene
    saludo = rh.request.get(f"/iclock/cdata?SN={SERIE_RELOJ}&options=all")
    assert saludo.ok and f"GET OPTION FROM: {SERIE_RELOJ}" in saludo.text()
    assert rh.request.get("/iclock/cdata?SN=NO-REGISTRADO").status == 403
    pin = str(random.randint(500000, 999999))  # nadie en la demo tiene un PIN así
    hora = (date.today() - timedelta(days=1)).isoformat() + " 08:55:00"
    r = rh.request.post(f"/iclock/cdata?SN={SERIE_RELOJ}&table=ATTLOG", data=f"{pin}\t{hora}\t0\t1\t0\t0\n",
                        headers={"Content-Type": "text/plain"})
    assert r.ok, r.text()

    rh.goto("/relojes/")
    fila = rh.locator("tr", has=rh.get_by_role("button", name="Ligar")).filter(
        has=rh.locator("td.mono", has_text=re.compile(rf"^{pin}$")))
    expect(fila).to_be_visible()
    fila.get_by_role("button", name="Ligar").click()
    expect(rh.locator(".msg.success")).to_contain_text(f"PIN {pin} ligado")

    # Simular una huella desde la pantalla
    rh.locator("form", has_text="Simular una huella").locator("[name=empleado]").select_option(index=1)
    rh.locator("form", has_text="Simular una huella").get_by_role("button", name="Checar").click()
    expect(rh.locator(".msg.success")).to_contain_text("Procesadas")


def test_kiosco_web_con_pin_y_webcam(rh: Page):
    rh.goto("/kiosco/")
    if rh.get_by_role("button", name="Registrar esta PC").count():
        rh.locator("[name=sucursal]").select_option(label="Monterrey Centro")
        rh.locator("[name=nombre]").fill("PC pruebas automáticas")
        rh.get_by_role("button", name="Registrar esta PC").click()
    rh.locator("[name=numero]").fill("emp-001")
    rh.locator("[name=pin]").fill("0000")
    rh.locator("#f button").first.click()
    expect(rh.get_by_text("ID o PIN incorrecto")).to_be_visible()
    rh.locator("[name=numero]").fill("EMP-002")
    rh.locator("[name=pin]").fill("1234")
    rh.wait_for_function("document.getElementById('vid').readyState >= 2")  # cámara falsa de Chrome lista
    rh.locator("#f button").first.click()
    expect(rh.locator(".msg.success")).to_contain_text("Folio")  # verde = llegó la foto de la webcam
    expect(rh.get_by_role("link", name="Siguiente")).to_be_visible()


def test_whatsapp_fuera_de_geocerca_y_autorizacion(supervisor: Page):
    p = supervisor
    p.goto("/simulador/whatsapp/")
    empleado = p.locator("select[name=e] option").first.inner_text().split(" · ")[1]
    p.locator("[name=texto]").fill("entrada")
    p.get_by_role("button", name="Enviar").click()
    with p.context.expect_page() as nueva:
        p.get_by_role("link", name="Registrar checada").last.click()
    cap = nueva.value
    cap.on("pageerror", lambda e: (_ for _ in ()).throw(AssertionError(f"JS en captura: {e}")))
    expect(cap.get_by_role("heading", name=re.compile("Registrar"))).to_be_visible()
    cap.get_by_role("button", name="A 640 m del sitio").click()
    cap.get_by_role("button", name="Sin cámara: selfie de prueba").click()
    cap.locator("#motivo").fill("Prueba automática: me mandaron a otra obra")
    cap.locator("#enviar").click()
    expect(cap.locator("#res")).to_contain_text("Folio")
    texto = cap.locator("#res").inner_text()
    cap.reload()
    expect(cap.get_by_text("ya se usó o venció")).to_be_visible()
    cap.close()

    assert "supervisor la revisará" in texto  # a 640 m de la geocerca: queda pendiente

    p.goto("/autorizaciones/")
    tarjeta = p.locator(".card", has_text=empleado).filter(has_text="Prueba automática").first
    expect(tarjeta).to_be_visible()
    tarjeta.get_by_role("button", name="Rechazar").click()
    expect(p.get_by_text("Para rechazar escribe el motivo.")).to_be_visible()
    tarjeta = p.locator(".card", has_text=empleado).filter(has_text="Prueba automática").first
    tarjeta.get_by_role("button", name="Aprobar").click()
    expect(p.locator(".msg.success")).to_contain_text("aprobada")


def test_vacaciones_solicitud_y_autorizacion(rh: Page):
    rh.goto("/vacaciones/")
    form = rh.locator("form", has=rh.get_by_role("heading", name="Solicitar vacaciones o permiso"))
    form.locator("[name=empleado]").select_option(index=3)
    form.locator("[name=tipo]").select_option("PCG")
    inicio = date.today() + timedelta(days=60)
    form.locator("[name=fecha_inicio]").fill(inicio.isoformat())
    form.locator("[name=fecha_fin]").fill(inicio.isoformat())
    form.locator("[name=motivo]").fill("Prueba automática de permiso")
    form.get_by_role("button", name="Registrar solicitud").click()
    expect(rh.locator(".msg.success")).to_contain_text("Queda por autorizar")

    rh.goto("/autorizaciones/")
    caja = rh.locator(".card", has=rh.get_by_role("heading", name=re.compile("Vacaciones y permisos por autorizar")))
    solicitud = caja.locator("form", has_text="Prueba automática de permiso").first
    solicitud.get_by_role("button", name="Aprobar").click()
    expect(rh.locator(".msg.success")).to_contain_text("aprobada")


def test_reporte_de_asistencia(rh: Page):
    rh.goto("/reportes/asistencia/")
    expect(rh.locator("table.tbl").first).to_be_visible()
    rh.locator("[name=modalidad]").select_option("CAMPO")
    rh.get_by_role("button", name="Generar").click()
    expect(rh).to_have_url(re.compile("modalidad=CAMPO"))
    expect(rh.get_by_role("button", name="Imprimir / PDF")).to_be_visible()
    rh.emulate_media(media="print")
    expect(rh.locator("nav.side")).to_be_hidden()  # el menú no sale en la impresión
    rh.emulate_media(media="screen")


def test_prenomina_desglose_autorizar_y_excel_contpaqi(rh: Page):
    rh.goto("/prenomina/")
    rh.locator("table.tbl a").first.click()
    expect(rh.locator("main h1")).to_contain_text("Prenómina")
    if rh.get_by_role("button", name="Reabrir").count():
        rh.get_by_role("button", name="Reabrir").click()
    rh.get_by_role("button", name="Recalcular").click()
    expect(rh.locator(".msg.success")).to_contain_text("Prenómina recalculada")

    url_periodo = rh.url
    rh.locator("table.tbl td a").first.click()
    expect(rh.get_by_role("heading", name=re.compile("Desglose"))).to_be_visible()
    rh.goto(url_periodo)

    # Cierre: modalidad A (timbrar en Zada con el simulador), pólizas y tesorería
    rh.get_by_role("link", name="Cierre y timbrado").click()
    rh.get_by_text("A · Timbrar en Zada ERP").click()
    rh.get_by_role("button", name="Autorizar y contabilizar").click()
    expect(rh.locator(".msg.success")).to_contain_text("Nómina autorizada")
    expect(rh.get_by_role("heading", name="Pólizas contables")).to_be_visible()
    rh.get_by_role("button", name=re.compile(r"Timbrar \d+ recibos")).click()
    expect(rh.locator(".msg.success")).to_contain_text("recibos timbrados")
    expect(rh.locator(".badge", has_text="simulado").first).to_be_visible()
    rh.get_by_role("link", name="Volver a la prenómina").click()
    expect(rh.get_by_role("button", name="Recalcular")).to_have_count(0)
    with rh.expect_download() as d:
        rh.get_by_role("link", name="Excel para CONTPAQi").click()
    assert re.match(r"contpaqi_\d{4}_N\d{2}\.xlsx", d.value.suggested_filename)
    wb = load_workbook(io.BytesIO(Path(d.value.path()).read_bytes()))
    assert wb.sheetnames == ["Dias y horas", "Percepciones y deducciones", "Conceptos"]
    assert isinstance(wb["Dias y horas"]["A5"].value, int)  # código de empleado CONTPAQi numérico
    rh.get_by_role("button", name="Reabrir").click()
    expect(rh.locator(".msg.success")).to_contain_text("Periodo reabierto")
    expect(rh.get_by_role("link", name="Cierre y timbrado")).to_be_visible()
