from django.urls import reverse

from .permisos import es_rh


def navegacion(request):
    if not request.user.is_authenticated:
        return {}
    rh = es_rh(request.user)
    items = [("tablero", "Tablero", True), ("autorizaciones", "Por autorizar", True),
             ("checadas", "Checadas", True), ("mapa", "Mapa de ubicaciones", True),
             ("empleados", "Empleados", True), ("vacaciones", "Vacaciones y permisos", True),
             ("relojes", "Relojes ZKTeco", rh), ("reporte_asistencia", "Reportes", True),
             ("periodos", "Prenómina", rh), ("simulador_whatsapp", "Simulador WhatsApp", True),
             ("kiosco", "Kiosco web", True)]
    actual = request.resolver_match.url_name if request.resolver_match else ""
    nav = [{"url": reverse(n), "label": l, "activo": actual == n or (actual or "").startswith(n.rstrip("s"))}
           for n, l, ver in items if ver]
    return {"nav": nav, "es_rh": rh}
