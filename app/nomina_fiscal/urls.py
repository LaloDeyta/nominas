from django.urls import path

from . import views

urlpatterns = [
    path("nomina/<int:pk>/cierre/", views.cierre_periodo, name="nomina_cierre"),
    path("nomina/<int:pk>/contpaqi.txt", views.exportar_txt, name="nomina_contpaqi_txt"),
    path("nomina/recibo/<int:pk>.<str:tipo>", views.recibo_archivo, name="nomina_recibo"),
]
