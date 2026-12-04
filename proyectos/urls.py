from django.urls import path

from . import views

app_name = "proyectos"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("proyectos/nuevo/", views.proyecto_form, name="nuevo"),
    path("proyectos/<int:pk>/", views.detalle, name="detalle"),
    path("proyectos/<int:pk>/editar/", views.proyecto_form, name="editar"),
    path("proyectos/<int:pk>/eliminar/", views.proyecto_eliminar, name="eliminar"),
    path("proyectos/<int:pk>/resumen.pdf", views.proyecto_pdf, name="pdf"),
    path("proyectos/<int:pk>/codigo/", views.regenerar_codigo, name="regenerar_codigo"),
    path("actividades/<int:pk>/editar/", views.actividad_editar, name="actividad_editar"),
    path("actividades/<int:pk>/estado/", views.actividad_estado, name="actividad_estado"),
    path("actividades/<int:pk>/eliminar/", views.actividad_eliminar, name="actividad_eliminar"),
    path("actividades/<int:pk>/iniciar/", views.actividad_iniciar, name="actividad_iniciar"),
    path("actividades/<int:pk>/pausar/", views.actividad_pausar, name="actividad_pausar"),
    path("actividades/<int:pk>/archivos/", views.evidencia_subir, name="evidencia_subir"),
    path("archivos/<int:pk>/", views.evidencia_descargar, name="evidencia"),
    path("archivos/<int:pk>/eliminar/", views.evidencia_eliminar, name="evidencia_eliminar"),
    path("proyectos/<int:pk>/comentar/", views.comentar, name="comentar"),
    path("comentarios/<int:pk>/eliminar/", views.comentario_eliminar, name="comentario_eliminar"),
    path("uf/", views.valor_uf, name="valor_uf"),
    path("datos-bancarios/", views.datos_bancarios, name="datos_bancarios"),
]
