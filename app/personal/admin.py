from django.contrib import admin

from . import models as m


@admin.register(m.Empleado)
class EmpleadoAdmin(admin.ModelAdmin):
    list_display = ("numero", "nombre", "apellidos", "puesto", "sucursal", "modalidad", "salario_diario", "estatus")
    list_filter = ("estatus", "modalidad", "sucursal", "departamento")
    search_fields = ("numero", "nombre", "apellidos", "curp", "rfc")
    readonly_fields = ("numero",)


@admin.register(m.Checada)
class ChecadaAdmin(admin.ModelAdmin):
    list_display = ("empleado", "tipo", "canal", "ocurrida_en", "estatus", "folio")
    list_filter = ("canal", "estatus", "tipo")
    search_fields = ("empleado__numero", "empleado__nombre", "folio")

    def has_delete_permission(self, request, obj=None):
        return False  # las checadas no se borran


@admin.register(m.RegistroReloj)
class RegistroRelojAdmin(admin.ModelAdmin):
    list_display = ("reloj", "pin", "hora_reloj", "verificacion", "estatus", "recibido_en")
    list_filter = ("estatus", "reloj")

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(m.ConceptoCONTPAQi)
class ConceptoAdmin(admin.ModelAdmin):
    list_display = ("clave_interna", "archivo", "numero", "nombre", "modo", "confirmado")
    list_editable = ("numero", "nombre", "confirmado")


for modelo in (m.Sucursal, m.SitioCampo, m.Departamento, m.Puesto, m.Horario, m.DiaFestivo, m.SecuenciaID,
               m.RelojZK, m.PeriodoNomina, m.Ausencia, m.SolicitudHorasExtra, m.KioscoRegistrado, m.Movimiento,
               m.LoteImportacion, m.Revision):
    admin.site.register(modelo)


@admin.register(m.Prestamo)
class PrestamoAdmin(admin.ModelAdmin):
    list_display = ("empleado", "concepto", "monto_original", "saldo", "descuento_periodo", "estatus")
    list_filter = ("estatus",)
    search_fields = ("empleado__numero", "empleado__nombre", "empleado__apellidos")
