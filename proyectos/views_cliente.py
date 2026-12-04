"""Vistas del cliente: acceso solo con el código del proyecto, sin usuario."""

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import limites
from .forms import CodigoForm, ComentarioForm, FirmaForm
from .models import Comentario, DatosBancarios, Evidencia, Firma, Proyecto
from .pdf import resumen_pdf
from .views import nombre_pdf, resumen_proyecto, servir_evidencia

CLAVE_SESION = "codigo_cliente"
INTENTOS_CODIGO = 10          # intentos fallidos permitidos por IP...
VENTANA_CODIGO = 15 * 60      # ...en este tiempo (segundos)
COMENTARIOS_POR_HORA = 20
FIRMAS_POR_HORA = 10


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
        "form_firma": FirmaForm(),
    })


@require_POST
def firmar(request):
    proyecto = proyecto_de_sesion(request)
    if proyecto is None:
        return redirect("cliente:ingresar")
    volver = redirect(reverse("cliente:proyecto") + "#firma")
    clave = f"firmas-{proyecto.pk}-{limites.ip_cliente(request)}"
    if limites.superado(clave, FIRMAS_POR_HORA):
        messages.error(request, "Demasiados intentos de firma. Intenta más tarde.")
        return volver
    form = FirmaForm(request.POST)
    if not form.is_valid():
        errores = form.errors.get("rut") or ["Elige «Acepto» o «No acepto»."]
        messages.error(request, " ".join(errores))
        return volver

    datos = resumen_proyecto(proyecto)
    firma = Firma.objects.create(
        proyecto=proyecto,
        rut=form.cleaned_data["rut"],
        acepta=form.cleaned_data["decision"] == "acepto",
        ip=limites.ip_cliente(request)[:45],
        navegador=request.META.get("HTTP_USER_AGENT", "")[:255],
        segundos=datos["total_seg"],
        total_clp=datos["total_monto"].clp,
        total_uf=datos["total_monto"].uf,
        retencion=proyecto.retencion_boleta,
        total_con_boleta_clp=datos["total_boleta"].clp,
    )
    limites.registrar(clave, 3600)
    messages.success(request, f"Quedó registrado: {firma.decision.lower()} (RUT {firma.rut}).")
    if firma.acepta:
        return redirect("cliente:pago")
    return volver


def pago(request):
    """Datos para transferir, una vez que el cliente aceptó el resumen."""
    proyecto = proyecto_de_sesion(request)
    if proyecto is None:
        return redirect("cliente:ingresar")
    firma = proyecto.ultima_firma
    if firma is None or not firma.acepta:
        return redirect(reverse("cliente:proyecto") + "#firma")
    return render(request, "cliente/pago.html", {
        "proyecto": proyecto,
        "firma": firma,
        "banco": DatosBancarios.actuales(),
    })


def descargar_pdf(request):
    proyecto = proyecto_de_sesion(request)
    if proyecto is None:
        return redirect("cliente:ingresar")
    contenido = resumen_pdf(resumen_proyecto(proyecto), ver_montos=proyecto.mostrar_montos)
    return HttpResponse(contenido, content_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{nombre_pdf(proyecto)}"',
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
