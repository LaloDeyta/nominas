"""Pruebas de navegador (Playwright) contra un servidor ya levantado con los datos de `cargar_demo`.

    python manage.py cargar_demo --password "$E2E_PASSWORD"
    python manage.py runserver 8000
    pytest --base-url http://localhost:8000            # Chromium de Playwright
    pytest --base-url http://localhost:8000 --headed   # para ver el navegador

Sirven igual contra el entorno Docker (gunicorn + PostgreSQL) de deploy/.
Las pruebas crean sus propios datos con nombres únicos, así que se pueden repetir sin recargar la demo.
"""
import os
import uuid

import pytest
from playwright.sync_api import Page, expect

PASSWORD = os.environ.get("E2E_PASSWORD", "prueba-e2e-123")


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    # Cámara y permiso falsos para el kiosco y la selfie; Chrome los acepta sin preguntar.
    args = list(browser_type_launch_args.get("args", []))
    args += ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]
    return {**browser_type_launch_args, "args": args}


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args, base_url):
    return {**browser_context_args, "locale": "es-MX", "timezone_id": "America/Monterrey",
            "accept_downloads": True, "viewport": {"width": 1366, "height": 900}}


@pytest.fixture(autouse=True)
def sin_errores_js(page: Page):
    """Falla la prueba si alguna página lanza un error de JavaScript o el servidor responde 500."""
    errores = []
    page.on("pageerror", lambda e: errores.append(f"JS: {e}"))
    page.on("response", lambda r: errores.append(f"HTTP {r.status} {r.url}") if r.status >= 500 else None)
    yield
    assert not errores, "\n".join(errores)


def entrar(page: Page, usuario="rh", password=PASSWORD):
    page.goto("/entrar/")
    page.get_by_label("Usuario").fill(usuario)
    page.get_by_label("Contraseña").fill(password)
    page.get_by_role("button", name="Entrar").click()


@pytest.fixture
def rh(page: Page):
    entrar(page, "rh")
    expect(page.get_by_role("heading", name="Tablero del día")).to_be_visible()
    return page


@pytest.fixture
def supervisor(page: Page):
    entrar(page, "supervisor")
    expect(page.get_by_role("heading", name="Tablero del día")).to_be_visible()
    return page


@pytest.fixture
def unico():
    """Sufijo para que cada corrida cree datos distintos."""
    return uuid.uuid4().hex[:6].upper()
