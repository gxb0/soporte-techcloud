"""Valor de la UF y cálculo de montos a cobrar."""

import json
import logging
import threading
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from django.core.cache import cache
from django.db import connection
from django.utils import timezone

from .models import Proyecto, ValorUF

logger = logging.getLogger(__name__)

URL_MINDICADOR = "https://mindicador.cl/api/uf"
HORA = Decimal(3600)
# Tras pedir la UF a la API, no se vuelve a pedir durante este tiempo (segundos).
ESPERA_TRAS_FALLO = 600


@dataclass
class Tarifa:
    clp: Optional[Decimal]
    uf: Optional[Decimal]


@dataclass
class Monto:
    clp: Optional[Decimal]
    uf: Optional[Decimal]


def consultar_mindicador():
    """Valores UF del último mes como {fecha: valor}.

    Se usa la consulta general porque la consulta por fecha de mindicador.cl
    suele no responder; aun así puede tardar más de 20 segundos.
    """
    pedido = urllib.request.Request(URL_MINDICADOR, headers={"User-Agent": "techcloud"})
    with urllib.request.urlopen(pedido, timeout=90) as respuesta:
        datos = json.loads(respuesta.read().decode("utf-8"))
    valores = {}
    for punto in datos.get("serie") or []:
        # "2026-11-30T03:00:00.000Z" es la medianoche de Chile de ese día.
        instante = datetime.fromisoformat(punto["fecha"].replace("Z", "+00:00"))
        fecha = timezone.localtime(instante).date()
        valores[fecha] = Decimal(str(punto["valor"])).quantize(Decimal("0.01"))
    return valores


def descargar_uf(fecha):
    """Guarda los valores que entregue la API (sin pisar ingresos manuales).

    Devuelve el registro de `fecha`, o None si no se obtuvo.
    """
    try:
        valores = consultar_mindicador()
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        logger.warning("No se pudo consultar la UF en mindicador.cl", exc_info=True)
        return None
    for dia, valor in valores.items():
        ValorUF.objects.get_or_create(
            fecha=dia, defaults={"valor": valor, "origen": ValorUF.Origen.API}
        )
    return ValorUF.objects.filter(fecha=fecha).first()


def _descargar_en_hilo(fecha):
    try:
        descargar_uf(fecha)
    finally:
        connection.close()


def lanzar_descarga(fecha):
    threading.Thread(target=_descargar_en_hilo, args=(fecha,), daemon=True).start()


def valor_uf(fecha=None):
    """UF del día, o la última registrada (o None) si aún no está.

    Nunca espera a la API: si falta la del día, la pide en segundo plano.
    """
    fecha = fecha or timezone.localdate()
    registro = ValorUF.objects.filter(fecha=fecha).first()
    if registro:
        return registro
    if cache.add(f"uf-consultando-{fecha.isoformat()}", True, ESPERA_TRAS_FALLO):
        lanzar_descarga(fecha)
    return ValorUF.objects.filter(fecha__lte=fecha).order_by("-fecha").first()


def tarifas(proyecto, uf):
    """Valor hora en CLP y en UF, sin redondear. Lo que depende de la UF queda en None si falta."""
    v = Decimal(proyecto.valor_hora)
    if proyecto.moneda == Proyecto.Moneda.UF:
        return Tarifa(clp=v * uf.valor if uf else None, uf=v)
    return Tarifa(clp=v, uf=v / uf.valor if uf else None)


def _redondear(valor, paso):
    if valor is None:
        return None
    return valor.quantize(Decimal(paso), rounding=ROUND_HALF_UP)


def calcular(proyecto, segundos, uf):
    t = tarifas(proyecto, uf)
    horas = Decimal(segundos) / HORA
    return Monto(
        clp=_redondear(t.clp * horas if t.clp is not None else None, "1"),
        uf=_redondear(t.uf * horas if t.uf is not None else None, "0.0001"),
    )


def con_boleta(monto, retencion):
    """Monto bruto de la boleta de honorarios para recibir `monto` líquido.

    Al bruto se le descuenta la retención (`retencion` en %), así que se
    divide por (1 - retención): con 15,25%, $100.000 líquidos son $117.994.
    """
    factor = 1 - Decimal(retencion) / 100
    if factor <= 0:
        raise ValueError("La retención debe ser menor que 100%.")

    def bruto(valor, paso):
        return None if valor is None else _redondear(valor / factor, paso)

    return Monto(clp=bruto(monto.clp, "1"), uf=bruto(monto.uf, "0.0001"))
