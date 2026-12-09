from functools import wraps

from django.core.exceptions import PermissionDenied

from .models import Empleado


def es_rh(user):
    return user.is_superuser or user.groups.filter(name="RH").exists()


def empleados_visibles(user):
    """RH ve a todos; un supervisor ve a su equipo (directo)."""
    qs = Empleado.objects.all()
    if es_rh(user):
        return qs
    propio = getattr(user, "empleado", None)
    if propio is None:
        return qs.none()
    return qs.filter(supervisor=propio)


def solo_rh(vista):
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not es_rh(request.user):
            raise PermissionDenied("Solo RH")
        return vista(request, *args, **kwargs)
    return envoltura
