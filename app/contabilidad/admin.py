from django.contrib import admin

from . import models


class PolizaDetalleInline(admin.TabularInline):
    model = models.PolizaDetalle
    extra = 0


@admin.register(models.Poliza)
class PolizaAdmin(admin.ModelAdmin):
    list_display = ("tipo", "folio", "fecha", "concepto", "total_debe", "total_haber", "estatus")
    list_filter = ("empresa", "tipo", "estatus", "ejercicio", "mes")
    inlines = [PolizaDetalleInline]


class ReglaLineaInline(admin.TabularInline):
    model = models.ReglaContableLinea
    extra = 0


@admin.register(models.ReglaContable)
class ReglaAdmin(admin.ModelAdmin):
    list_display = ("evento", "nombre", "prioridad", "tipo_poliza", "activa")
    inlines = [ReglaLineaInline]


@admin.register(models.CuentaContable)
class CuentaContableAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "naturaleza", "tipo", "afectable", "activa")
    search_fields = ("codigo", "nombre")


admin.site.register([models.PeriodoContable, models.ComprobanteFiscal, models.CategoriaMovimiento])
