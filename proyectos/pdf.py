"""Resumen del proyecto en PDF: actividades, tiempos, costos y firma del cliente."""

from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import DatosBancarios
from .templatetags.formato import clp, duracion, numero_chileno, uf

AZUL = colors.HexColor("#0e7490")
GRIS = colors.HexColor("#475569")
LINEA = colors.HexColor("#dbe3ee")
FONDO = colors.HexColor("#f1f5f9")

_base = getSampleStyleSheet()
ESTILOS = {
    "titulo": ParagraphStyle("titulo", parent=_base["Title"], alignment=0, fontSize=18, spaceAfter=4),
    "marca": ParagraphStyle("marca", parent=_base["Normal"], textColor=AZUL, fontName="Helvetica-Bold", fontSize=9),
    "h2": ParagraphStyle("h2", parent=_base["Heading2"], fontSize=12, textColor=AZUL, spaceBefore=14, spaceAfter=6),
    "normal": ParagraphStyle("normal", parent=_base["Normal"], fontSize=9.5, leading=13),
    "tenue": ParagraphStyle("tenue", parent=_base["Normal"], fontSize=8, leading=11, textColor=GRIS),
    "celda": ParagraphStyle("celda", parent=_base["Normal"], fontSize=8.5, leading=11),
    "derecha": ParagraphStyle("derecha", parent=_base["Normal"], fontSize=8.5, leading=11, alignment=TA_RIGHT),
}


def _p(texto, estilo="normal"):
    return Paragraph(escape(str(texto)).replace("\n", "<br/>"), ESTILOS[estilo])


def _tabla(filas, anchos, encabezado=True, alinear_desde=1):
    tabla = Table(filas, colWidths=anchos, repeatRows=1 if encabezado else 0)
    estilo = [
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINEA),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if alinear_desde is not None:
        estilo.append(("ALIGN", (alinear_desde, 0), (-1, -1), "RIGHT"))
    if encabezado:
        estilo += [
            ("BACKGROUND", (0, 0), (-1, 0), FONDO),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("TEXTCOLOR", (0, 0), (-1, 0), GRIS),
        ]
    tabla.setStyle(TableStyle(estilo))
    return tabla


def resumen_pdf(datos, ver_montos):
    """Devuelve los bytes del PDF. `datos` es el resultado de resumen_proyecto()."""
    proyecto = datos["proyecto"]
    ahora = timezone.localtime()
    salida = BytesIO()
    doc = SimpleDocTemplate(
        salida, pagesize=letter, title=f"Resumen {proyecto.nombre}",
        author="TechCloud", leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=1.8 * cm, bottomMargin=1.8 * cm,
    )
    ancho = doc.width
    h = []

    h.append(_p("TECHCLOUD · RESUMEN DEL PROYECTO", "marca"))
    h.append(_p(proyecto.nombre, "titulo"))
    h.append(_p(
        f"Cliente: {proyecto.cliente}\n"
        f"Emitido el {ahora:%d/%m/%Y} a las {ahora:%H:%M} · Avance {datos['avance']}% "
        f"({datos['totales']['terminado']} de {datos['totales']['total']} actividades terminadas)"
    ))
    if proyecto.descripcion:
        h.append(Spacer(1, 4))
        h.append(_p(proyecto.descripcion, "tenue"))

    # Actividades
    h.append(_p("Actividades realizadas", "h2"))
    encabezado = ["Actividad", "Estado", "Tiempo"] + (["Monto"] if ver_montos else [])
    filas = [encabezado]
    for a in datos["actividades"]:
        detalle = escape(a.titulo)
        if a.descripcion:
            detalle += f'<br/><font size="7.5" color="#475569">{escape(a.descripcion)}</font>'
        if a.terminada:
            detalle += (
                f'<br/><font size="7.5" color="#047857">Terminada el '
                f'{timezone.localtime(a.terminada):%d/%m/%Y %H:%M}</font>'
            )
        fila = [
            Paragraph(detalle.replace("\n", "<br/>"), ESTILOS["celda"]),
            a.get_estado_display(), duracion(a.seg),
        ]
        if ver_montos:
            fila.append(clp(a.monto.clp))
        filas.append(fila)
    if len(filas) == 1:
        filas.append(["Sin actividades registradas."] + [""] * (len(encabezado) - 1))
    if ver_montos:
        anchos = [ancho - 7.6 * cm, 2.4 * cm, 2.4 * cm, 2.8 * cm]
    else:
        anchos = [ancho - 4.8 * cm, 2.4 * cm, 2.4 * cm]
    h.append(_tabla(filas, anchos, alinear_desde=2))

    # Totales
    h.append(_p("Tiempo y costo", "h2"))
    filas = [["Tiempo total", duracion(datos["total_seg"])]]
    if ver_montos:
        tasa = numero_chileno(proyecto.retencion_boleta, 2)
        monto, boleta = datos["total_monto"], datos["total_boleta"]
        filas += [
            ["Valor hora", clp(proyecto.valor_hora) if proyecto.moneda == "CLP" else uf(proyecto.valor_hora)],
            ["Total sin boleta (líquido)", clp(monto.clp)],
            ["Total sin boleta en UF", uf(monto.uf)],
            [f"Retención boleta de honorarios ({tasa}%)", clp(datos["retencion_clp"])],
            ["Total con boleta de honorarios (bruto)", clp(boleta.clp)],
            ["Total con boleta en UF", uf(boleta.uf)],
        ]
    tabla = _tabla(filas, [ancho - 5 * cm, 5 * cm], encabezado=False)
    if ver_montos:
        tabla.setStyle(TableStyle([
            ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
            ("FONTNAME", (0, 5), (-1, 5), "Helvetica-Bold"),
            ("BACKGROUND", (0, 5), (-1, 5), FONDO),
        ]))
    h.append(tabla)
    if ver_montos:
        nota = (
            f"El total con boleta es el monto bruto: al descontar la retención del {tasa}% "
            f"queda el total sin boleta."
        )
        if datos["uf"]:
            nota += f" UF del {datos['uf'].fecha:%d/%m/%Y}: {clp(datos['uf'].valor, 2)}."
        h.append(Spacer(1, 4))
        h.append(_p(nota, "tenue"))

    # Datos bancarios
    banco = DatosBancarios.actuales()
    if banco:
        h.append(_p("Datos para la transferencia", "h2"))
        h.append(_tabla(
            [[etiqueta, valor] for etiqueta, valor in banco.lineas()],
            [5 * cm, ancho - 5 * cm], encabezado=False, alinear_desde=None,
        ))

    # Firma
    h.append(_p("Conformidad del cliente", "h2"))
    firma = datos["firma"]
    if firma:
        cuando = timezone.localtime(firma.creada)
        texto = (
            f"{firma.decision.upper()} por RUT {firma.rut} el {cuando:%d/%m/%Y} "
            f"a las {cuando:%H:%M}."
        )
        if ver_montos and firma.total_clp is not None:
            texto += (
                f"\nAl firmar: tiempo {duracion(firma.segundos)}, total sin boleta "
                f"{clp(firma.total_clp)}, total con boleta {clp(firma.total_con_boleta_clp)}."
            )
        h.append(_p(texto))
        h.append(_p(f"Registro electrónico desde la IP {firma.ip or 'desconocida'}.", "tenue"))
    else:
        h.append(_p("Pendiente: el cliente aún no ha aceptado ni rechazado este resumen."))

    doc.build(h, onFirstPage=_pie, onLaterPages=_pie)
    return salida.getvalue()


def _pie(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GRIS)
    canvas.drawString(doc.leftMargin, 1 * cm, "TechCloud · Soporte")
    canvas.drawRightString(doc.leftMargin + doc.width, 1 * cm, f"Página {doc.page}")
    canvas.restoreState()
