"""Vistas del cliente: acceso solo con el código del proyecto, sin usuario."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import limites
from .forms import CodigoForm, ComentarioForm
from .models import Comentario, Evidencia, Proyecto
from .views import resumen_proyecto, servir_evidencia

CLAVE_SESION = "codigo_cliente"
INTENTOS_CODIGO = 10          # intentos fallidos permitidos por IP...
VENTANA_CODIGO = 15 * 60      # ...en este tiempo (segundos)
COMENTARIOS_POR_HORA = 20


def proyecto_de_sesion(request):
    """El proyecto del código guardado, si sigue vigente y con acceso."""
    codigo = request.session.get(CLAVE_SESION)
    if not codigo:
        return None
    proyecto = Proyecto.objects.filter(codigo=codigo, acceso_cliente=True).first()
    if proyecto is None:
        # Código regenerado o acceso desactivado: se pierde el acceso.
        request.session.pop(CLAVE_SESION, None)
    return proyecto


def ingresar(request):
    if request.method == "GET" and proyecto_de_sesion(request):
        return redirect("cliente:proyecto")

    clave = f"intentos-codigo-{limites.ip_cliente(request)}"
    form = CodigoForm(request.POST or None)
    bloqueado = limites.superado(clave, INTENTOS_CODIGO)
    if request.method == "POST" and not bloqueado and form.is_valid():
        proyecto = Proyecto.objects.filter(
            codigo=form.cleaned_data["codigo"], acceso_cliente=True
        ).first()
        if proyecto:
            request.session.cycle_key()
            request.session[CLAVE_SESION] = proyecto.codigo
            return redirect("cliente:proyecto")
        limites.registrar(clave, VENTANA_CODIGO)
        form.add_error("codigo", "El código no es válido o el acceso está desactivado.")
        bloqueado = limites.superado(clave, INTENTOS_CODIGO)

    return render(request, "cliente/ingresar.html", {
        "form": form, "bloqueado": bloqueado,
    })


def proyecto(request):
    proyecto = proyecto_de_sesion(request)
    if proyecto is None:
        return redirect("cliente:ingresar")

    form = ComentarioForm(request.POST or None, proyecto=proyecto)
    if request.method == "POST":
        clave = f"comentarios-{proyecto.pk}-{limites.ip_cliente(request)}"
        if limites.superado(clave, COMENTARIOS_POR_HORA):
            messages.error(request, "Enviaste muchos comentarios. Intenta más tarde.")
        elif form.is_valid():
            comentario = form.save(commit=False)
            comentario.proyecto = proyecto
            comentario.autor = Comentario.Autor.CLIENTE
            comentario.save()
            limites.registrar(clave, 3600)
            messages.success(request, "Comentario enviado.")
            return redirect(reverse("cliente:proyecto") + "#comentarios")

    return render(request, "cliente/proyecto.html", {
        **resumen_proyecto(proyecto),
        "comentarios": proyecto.comentarios.select_related("actividad"),
        "form": form,
    })


def archivo(request, pk):
    proyecto = proyecto_de_sesion(request)
    if proyecto is None:
        return redirect("cliente:ingresar")
    evidencia = get_object_or_404(Evidencia, pk=pk, actividad__proyecto=proyecto)
    return servir_evidencia(evidencia)


@require_POST
def salir(request):
    request.session.pop(CLAVE_SESION, None)
    return redirect("cliente:ingresar")
