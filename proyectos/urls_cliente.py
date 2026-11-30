from django.urls import path

from . import views_cliente as v

app_name = "cliente"

urlpatterns = [
    path("", v.ingresar, name="ingresar"),
    path("proyecto/", v.proyecto, name="proyecto"),
    path("archivo/<int:pk>/", v.archivo, name="archivo"),
    path("salir/", v.salir, name="salir"),
]
