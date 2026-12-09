from django.urls import path

from . import views

urlpatterns = [
    path("", views.tablero, name="tablero"),
    path("empleados/", views.empleados, name="empleados"),
    path("empleados/alta/", views.empleado_alta, name="empleado_alta"),
    path("empleados/importar/", views.importar, name="importar"),
    path("empleados/importar/plantilla.xlsx", views.plantilla_importacion, name="plantilla_importacion"),
    path("empleados/importar/<int:pk>/", views.importar_vista_previa, name="importar_vista_previa"),
    path("empleados/<str:numero>/", views.empleado_detalle, name="empleado_detalle"),
    path("empleados/<str:numero>/editar/", views.empleado_editar, name="empleado_editar"),
    path("checadas/", views.checadas, name="checadas"),
    path("mapa/", views.mapa, name="mapa"),
    path("autorizaciones/", views.autorizaciones, name="autorizaciones"),
    path("autorizaciones/checada/<int:pk>/", views.decidir_checada, name="decidir_checada"),
    path("autorizaciones/horas-extra/<int:pk>/", views.decidir_horas_extra, name="decidir_horas_extra"),
    path("autorizaciones/ausencia/<int:pk>/", views.decidir_ausencia, name="decidir_ausencia"),
    path("vacaciones/", views.vacaciones_view, name="vacaciones"),
    path("horas-extra/nueva/", views.horas_extra_nueva, name="horas_extra_nueva"),
    path("relojes/", views.relojes, name="relojes"),
    path("simulador/whatsapp/", views.simulador_whatsapp, name="simulador_whatsapp"),
    path("c/<str:token>/", views.captura, name="captura"),
    path("kiosco/", views.kiosco, name="kiosco"),
    path("kiosco/registrar/", views.kiosco_registrar, name="kiosco_registrar"),
    path("reportes/asistencia/", views.reporte_asistencia, name="reporte_asistencia"),
    path("prenomina/", views.periodos, name="periodos"),
    path("prenomina/<int:pk>/", views.periodo_detalle, name="periodo_detalle"),
    path("prenomina/<int:pk>/contpaqi.xlsx", views.periodo_contpaqi, name="periodo_contpaqi"),
    path("prenomina/linea/<int:pk>/", views.prenomina_empleado, name="prenomina_empleado"),
    # Receptor push ADMS de relojes ZKTeco
    path("iclock/cdata", views.iclock_cdata),
    path("iclock/getrequest", views.iclock_getrequest),
    path("iclock/devicecmd", views.iclock_devicecmd),
]
