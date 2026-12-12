from django.contrib import admin

from . import models


@admin.register(models.Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("rfc", "razon_social", "prefijo", "activa")
    search_fields = ("rfc", "razon_social", "nombre_comercial")


@admin.register(models.PlantillaDocumento)
class PlantillaAdmin(admin.ModelAdmin):
    list_display = ("codigo_formato", "nombre", "tipo_documento", "empresa", "salida", "version", "vigente")
    list_filter = ("tipo_documento", "salida", "vigente")


@admin.register(models.DocumentoGenerado)
class DocumentoAdmin(admin.ModelAdmin):
    list_display = ("codigo_verificacion", "empresa", "plantilla", "folio", "generado_en")
    search_fields = ("codigo_verificacion", "folio")
