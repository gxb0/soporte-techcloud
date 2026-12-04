from collections import Counter
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Count
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from . import cobro
from .forms import (
    EXTENSIONES_PERMITIDAS,
    ActividadForm, ComentarioForm, DatosBancariosForm, EvidenciaForm, ProyectoForm,
    ValorUFForm,
)
from .models import (
    Actividad, Comentario, DatosBancarios, Evidencia, Proyecto, Tramo, ValorUF,
)
from .pdf import resumen_pdf

solo_admin = user_passes_test(lambda u: u.is_active and u.is_staff)


def porcentaje(parte, total):
    return round(parte * 100 / total) if total else 0


def contar_estados(conteo):
    """Cantidad por estado, con ceros incluidos, más el total."""
    totales = {estado.value: conteo[estado.value] for estado in Actividad.Estado}
    totales["total"] = sum(totales.values())
    return totales


def actividad_reciente(actividades, comentarios, limite=4):
    """Últimos términos, archivos y comentarios, del más nuevo al más antiguo."""
    eventos = [
        {"tipo": "terminada", "fecha": a.terminada, "texto": f"Terminada: {a.titulo}"}
        for a in actividades if a.terminada
    ]
    eventos += [
        {"tipo": "archivo", "fecha": e.subida, "texto": f"Archivo: {e.nombre}"}
        for a in actividades for e in a.evidencias.all()
    ]
    eventos += [
        {
            "tipo": "comentario",
            "fecha": c.creado,
            "texto": "Comentario del cliente" if c.autor == Comentario.Autor.CLIENTE
            else "Respuesta de TechCloud",
        }
        for c in comentarios
    ]
    return sorted(eventos, key=lambda e: e["fecha"], reverse=True)[:limite]


def volver_a_actividad(actividad):
    url = reverse("proyectos:detalle", args=[actividad.proyecto_id])
    return redirect(f"{url}#a{actividad.pk}")


@solo_admin
def lista(request):
    uf = cobro.valor_uf()
    ahora = timezone.now()
    proyectos = list(Proyecto.objects.prefetch_related("actividades__tramos"))
    no_leidos = dict(
        Comentario.objects.filter(leido=False)
        .values_list("proyecto").annotate(Count("pk"))
    )
    for p in proyectos:
        p.no_leidos = no_leidos.get(p.pk, 0)
        actividades = list(p.actividades.all())
        p.conteo = Counter(a.estado for a in actividades)
        p.seg = sum(a.segundos(ahora) for a in actividades)
        p.monto = cobro.calcular(p, p.seg, uf)
        p.avance = porcentaje(p.conteo["terminado"], len(actividades))
    totales = contar_estados(sum((p.conteo for p in proyectos), Counter()))
    en_curso = (
        Tramo.objects.filter(fin__isnull=True)
        .select_related("actividad__proyecto").first()
    )
    return render(request, "proyectos/lista.html", {
        "proyectos": proyectos, "en_curso": en_curso,
        "totales": totales,
        "avance": porcentaje(totales["terminado"], totales["total"]),
        "total_seg": sum(p.seg for p in proyectos),
        "total_no_leidos": sum(no_leidos.values()),
    })


@solo_admin
def proyecto_form(request, pk=None):
    proyecto = get_object_or_404(Proyecto, pk=pk) if pk else None
    form = ProyectoForm(request.POST or None, instance=proyecto)
    if request.method == "POST" and form.is_valid():
        guardado = form.save()
        messages.success(request, "Proyecto guardado.")
        return redirect("proyectos:detalle", pk=guardado.pk)
    return render(request, "proyectos/formulario.html", {
        "form": form,
        "titulo": "Editar proyecto" if pk else "Nuevo proyecto",
        "volver": "proyectos:detalle" if pk else "proyectos:lista",
        "volver_pk": pk,
    })


def resumen_proyecto(proyecto):
    """Actividades por estado con su tiempo y monto, más los totales.

    Lo usan tanto tu vista como la del cliente.
    """
    uf = cobro.valor_uf()
    ahora = timezone.now()
    actividades = list(proyecto.actividades.prefetch_related("tramos", "evidencias"))
    for a in actividades:
        a.seg = a.segundos(ahora)
        a.monto = cobro.calcular(proyecto, a.seg, uf)
    total_seg = sum(a.seg for a in actividades)
    total_monto = cobro.calcular(proyecto, total_seg, uf)
    total_boleta = cobro.con_boleta(total_monto, proyecto.retencion_boleta)
    totales = contar_estados(Counter(a.estado for a in actividades))
    return {
        "proyecto": proyecto,
        "totales": totales,
        "avance": porcentaje(totales["terminado"], totales["total"]),
        "estados_avance": [
            {
                "estado": estado,
                "nombre": estado.label,
                "porcentaje": porcentaje(totales[estado.value], totales["total"]),
            }
            for estado in Actividad.Estado
        ],
        "recientes": actividad_reciente(actividades, proyecto.comentarios.all()),
        "columnas": [
            {
                "estado": estado,
                "nombre": estado.label,
                "actividades": [a for a in actividades if a.estado == estado],
            }
            for estado in Actividad.Estado
        ],
        "uf": uf,
        "hoy": timezone.localdate(),
        "tarifa": cobro.tarifas(proyecto, uf),
        "actividades": actividades,
        "total_seg": total_seg,
        "total_monto": total_monto,
        "total_boleta": total_boleta,
        "retencion_clp": (
            total_boleta.clp - total_monto.clp if total_monto.clp is not None else None
        ),
        "firma": proyecto.ultima_firma,
    }


def nombre_pdf(proyecto):
    return f"resumen-{slugify(proyecto.nombre) or proyecto.pk}-{timezone.localdate():%Y%m%d}.pdf"


@solo_admin
def proyecto_pdf(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    contenido = resumen_pdf(resumen_proyecto(proyecto), ver_montos=True)
    return HttpResponse(contenido, content_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{nombre_pdf(proyecto)}"',
    })


def servir_evidencia(evidencia):
    try:
        archivo = evidencia.archivo.open("rb")
    except FileNotFoundError:
        raise Http404("El archivo ya no existe.")
    # Solo las imágenes se abren en el navegador; lo demás se descarga.
    return FileResponse(
        archivo, as_attachment=not evidencia.es_imagen, filename=evidencia.nombre
    )


@solo_admin
def detalle(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    form = ActividadForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        actividad = form.save(commit=False)
        actividad.proyecto = proyecto
        actividad.save()
        messages.success(request, "Actividad agregada.")
        return redirect("proyectos:detalle", pk=proyecto.pk)

    comentarios = list(proyecto.comentarios.select_related("actividad"))
    proyecto.comentarios.filter(leido=False).update(leido=True)

    return render(request, "proyectos/detalle.html", {
        **resumen_proyecto(proyecto),
        "estados": Actividad.Estado.choices,
        "form": form,
        "comentarios": comentarios,
        "firmas": proyecto.firmas.all()[:10],
        "form_comentario": ComentarioForm(proyecto=proyecto, cliente=False),
        "extensiones": ",".join(sorted(EXTENSIONES_PERMITIDAS)),
        "enlace_cliente": request.build_absolute_uri(reverse("cliente:ingresar")),
    })


@solo_admin
@require_POST
def comentar(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    form = ComentarioForm(request.POST, proyecto=proyecto, cliente=False)
    if form.is_valid():
        comentario = form.save(commit=False)
        comentario.proyecto = proyecto
        comentario.autor = Comentario.Autor.ADMIN
        comentario.leido = True
        comentario.save()
    else:
        messages.error(request, "No se pudo guardar el comentario.")
    return redirect(reverse("proyectos:detalle", args=[pk]) + "#comentarios")


@solo_admin
@require_POST
def comentario_eliminar(request, pk):
    comentario = get_object_or_404(Comentario, pk=pk)
    comentario.delete()
    messages.success(request, "Comentario eliminado.")
    return redirect(
        reverse("proyectos:detalle", args=[comentario.proyecto_id]) + "#comentarios"
    )


@solo_admin
@require_POST
def evidencia_subir(request, pk):
    actividad = get_object_or_404(Actividad, pk=pk)
    form = EvidenciaForm(request.POST, request.FILES)
    if form.is_valid():
        archivo = form.cleaned_data["archivo"]
        evidencia = form.save(commit=False)
        evidencia.actividad = actividad
        evidencia.nombre = Path(archivo.name).name[:255]
        evidencia.tamano = archivo.size
        evidencia.save()
        messages.success(request, f"Archivo «{evidencia.nombre}» adjuntado.")
    else:
        errores = form.errors.get("archivo") or ["No se pudo adjuntar el archivo."]
        messages.error(request, " ".join(errores))
    return volver_a_actividad(actividad)


@solo_admin
def evidencia_descargar(request, pk):
    return servir_evidencia(get_object_or_404(Evidencia, pk=pk))


@solo_admin
@require_POST
def evidencia_eliminar(request, pk):
    evidencia = get_object_or_404(Evidencia.objects.select_related("actividad"), pk=pk)
    evidencia.delete()
    messages.success(request, f"Archivo «{evidencia.nombre}» eliminado.")
    return volver_a_actividad(evidencia.actividad)


@solo_admin
@require_POST
def regenerar_codigo(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    proyecto.regenerar_codigo()
    messages.success(request, "Código nuevo generado. El anterior ya no sirve.")
    return redirect("proyectos:detalle", pk=pk)


@solo_admin
def proyecto_eliminar(request, pk):
    proyecto = get_object_or_404(Proyecto, pk=pk)
    if request.method == "POST":
        proyecto.delete()
        messages.success(request, "Proyecto eliminado.")
        return redirect("proyectos:lista")
    return render(request, "proyectos/confirmar_eliminar.html", {
        "objeto": proyecto,
        "detalle": "También se eliminarán todas sus actividades y tiempos.",
        "proyecto_pk": proyecto.pk,
    })


@solo_admin
def actividad_editar(request, pk):
    actividad = get_object_or_404(Actividad, pk=pk)
    form = ActividadForm(request.POST or None, instance=actividad)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Actividad guardada.")
        return volver_a_actividad(actividad)
    return render(request, "proyectos/formulario.html", {
        "form": form,
        "titulo": "Editar actividad",
        "volver": "proyectos:detalle",
        "volver_pk": actividad.proyecto_id,
    })


@solo_admin
@require_POST
def actividad_estado(request, pk):
    actividad = get_object_or_404(Actividad, pk=pk)
    try:
        actividad.cambiar_estado(request.POST.get("estado", ""))
    except ValueError:
        return HttpResponseBadRequest("Estado no válido.")
    return volver_a_actividad(actividad)


@solo_admin
@require_POST
def actividad_iniciar(request, pk):
    actividad = get_object_or_404(Actividad, pk=pk)
    for pausada in actividad.iniciar():
        messages.info(request, f"Se pausó «{pausada}» ({pausada.proyecto}).")
    return volver_a_actividad(actividad)


@solo_admin
@require_POST
def actividad_pausar(request, pk):
    actividad = get_object_or_404(Actividad, pk=pk)
    actividad.pausar()
    return volver_a_actividad(actividad)


@solo_admin
def actividad_eliminar(request, pk):
    actividad = get_object_or_404(Actividad, pk=pk)
    proyecto_pk = actividad.proyecto_id
    if request.method == "POST":
        actividad.delete()
        messages.success(request, "Actividad eliminada.")
        return redirect("proyectos:detalle", pk=proyecto_pk)
    return render(request, "proyectos/confirmar_eliminar.html", {
        "objeto": actividad,
        "detalle": "También se eliminará su tiempo registrado.",
        "proyecto_pk": proyecto_pk,
    })


@solo_admin
def valor_uf(request):
    hoy = timezone.localdate()
    form = ValorUFForm(request.POST or None, initial={"fecha": hoy})
    if request.method == "POST" and form.is_valid():
        ValorUF.objects.update_or_create(
            fecha=form.cleaned_data["fecha"],
            defaults={"valor": form.cleaned_data["valor"], "origen": ValorUF.Origen.MANUAL},
        )
        messages.success(request, "Valor UF guardado.")
        return redirect("proyectos:valor_uf")
    return render(request, "proyectos/valor_uf.html", {
        "form": form,
        "uf": cobro.valor_uf(),
        "hoy": hoy,
        "recientes": ValorUF.objects.all()[:10],
    })


@solo_admin
def datos_bancarios(request):
    form = DatosBancariosForm(request.POST or None, instance=DatosBancarios.actuales())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Datos bancarios guardados.")
        return redirect("proyectos:datos_bancarios")
    return render(request, "proyectos/datos_bancarios.html", {"form": form})
