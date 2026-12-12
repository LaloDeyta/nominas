from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path, re_path
from django.views.decorators.cache import never_cache
from django.views.static import serve


@never_cache
def salud(request):
    """Para el healthcheck de Docker y el monitoreo del VPS: responde 200 solo si la base de datos contesta."""
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        return JsonResponse({"ok": True, "db": connection.vendor})
    except Exception:  # noqa: BLE001 - cualquier falla de BD es "no sano"
        return JsonResponse({"ok": False}, status=503)


admin.site.site_header = "Personal y Asistencia · Administración"

urlpatterns = [
    path("salud/", salud, name="salud"),
    path("admin/", admin.site.urls),
    path("entrar/", auth_views.LoginView.as_view(template_name="personal/login.html"), name="login"),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("nomina_fiscal.urls")),
    path("", include("personal.urls")),
    # Demo: Django sirve las selfies solo a usuarios con sesión. En producción: almacenamiento privado.
    re_path(r"^media/(?P<path>.*)$", login_required(serve), {"document_root": settings.MEDIA_ROOT}),
]
