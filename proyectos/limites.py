"""Límite de intentos por IP (código del cliente y comentarios)."""

from django.conf import settings
from django.core.cache import cache


def ip_cliente(request):
    if settings.CONFIAR_X_REAL_IP:
        ip = request.META.get("HTTP_X_REAL_IP")
        if ip:
            return ip
    return request.META.get("REMOTE_ADDR", "")


def superado(clave, maximo):
    return cache.get(clave, 0) >= maximo


def registrar(clave, ventana_segundos):
    cache.add(clave, 0, ventana_segundos)
    try:
        cache.incr(clave)
    except ValueError:  # expiró justo entre add e incr
        cache.set(clave, 1, ventana_segundos)
