from django.contrib import admin

from . import models


@admin.register(models.MovimientoTesoreria)
class MovimientoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "cuenta_bancaria", "tipo", "monto", "operacion", "estatus", "referencia")
    list_filter = ("empresa", "cuenta_bancaria", "estatus", "operacion", "tipo")
    search_fields = ("referencia", "descripcion", "contraparte_nombre")


class PartidaInline(admin.TabularInline):
    model = models.ConciliacionPartida
    extra = 0


@admin.register(models.Conciliacion)
class ConciliacionAdmin(admin.ModelAdmin):
    list_display = ("id", "cuenta_bancaria", "nivel", "estatus", "total_banco", "total_libros", "motivo")
    list_filter = ("estatus", "nivel")
    inlines = [PartidaInline]


admin.site.register([models.CuentaBancaria, models.LoteDispersion, models.DetalleDispersion,
                     models.ExtractoBancario, models.DetalleExtracto, models.EventoIntegracion])
