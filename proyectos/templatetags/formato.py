from decimal import Decimal

from django import template

register = template.Library()


def numero_chileno(valor, decimales):
    """41439.89 -> '41.439,89' (punto para miles, coma para decimales)."""
    texto = f"{Decimal(valor):,.{decimales}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


@register.filter
def duracion(segundos):
    """3725 -> '01:02:05'"""
    horas, resto = divmod(int(segundos or 0), 3600)
    minutos, seg = divmod(resto, 60)
    return f"{horas:02d}:{minutos:02d}:{seg:02d}"


@register.filter
def clp(valor, decimales=0):
    return "—" if valor is None else "$" + numero_chileno(valor, int(decimales))


@register.filter
def uf(valor):
    return "—" if valor is None else numero_chileno(valor, 4) + " UF"
