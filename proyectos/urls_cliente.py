from django.urls import path

from . import views_cliente as v

app_name = "cliente"

urlpatterns = [
    path("", v.ingresar, name="ingresar"),
    path("proyecto/", v.proyecto, name="proyecto"),
    path("proyecto/firmar/", v.firmar, name="firmar"),
    path("proyecto/pago/", v.pago, name="pago"),
    path("proyecto/resumen.pdf", v.descargar_pdf, name="pdf"),
    path("archivo/<int:pk>/", v.archivo, name="archivo"),
    path("salir/", v.salir, name="salir"),
]
