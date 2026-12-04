from django.contrib import admin

from .models import (
    Actividad, Comentario, DatosBancarios, Evidencia, Firma, Proyecto, Tramo, ValorUF,
)


@admin.register(Proyecto)
class ProyectoAdmin(admin.ModelAdmin):
    list_display = ["nombre", "cliente", "codigo", "moneda", "valor_hora", "acceso_cliente"]
    search_fields = ["nombre", "cliente", "codigo"]
    readonly_fields = ["codigo"]


class TramoInline(admin.TabularInline):
    model = Tramo
    extra = 0


@admin.register(Actividad)
class ActividadAdmin(admin.ModelAdmin):
    """Aquí se corrigen los tiempos (por ejemplo, si olvidaste pausar)."""

    list_display = ["titulo", "proyecto", "estado", "creada", "terminada"]
    list_filter = ["estado", "proyecto"]
    readonly_fields = ["estado", "terminada"]
    inlines = [TramoInline]


@admin.register(Comentario)
class ComentarioAdmin(admin.ModelAdmin):
    list_display = ["proyecto", "autor", "nombre", "creado", "leido"]
    list_filter = ["autor", "leido", "proyecto"]


@admin.register(Evidencia)
class EvidenciaAdmin(admin.ModelAdmin):
    list_display = ["nombre", "actividad", "tamano", "subida"]


@admin.register(ValorUF)
class ValorUFAdmin(admin.ModelAdmin):
    list_display = ["fecha", "valor", "origen"]


@admin.register(Firma)
class FirmaAdmin(admin.ModelAdmin):
    """Registro de aceptaciones del cliente: no se edita."""

    list_display = ["proyecto", "rut", "acepta", "creada", "total_clp", "total_con_boleta_clp"]
    list_filter = ["acepta", "proyecto"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(DatosBancarios)
class DatosBancariosAdmin(admin.ModelAdmin):
    list_display = ["nombre", "banco", "numero_cuenta", "tipo_cuenta", "email"]
