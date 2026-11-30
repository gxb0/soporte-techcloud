import time

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from proyectos.cobro import descargar_uf
from proyectos.models import ValorUF

INTENTOS = 3
ESPERA_ENTRE_INTENTOS = 30  # segundos


class Command(BaseCommand):
    help = "Descarga la UF del día desde mindicador.cl (pensado para cron)."

    def handle(self, *args, **opciones):
        hoy = timezone.localdate()
        registro = ValorUF.objects.filter(fecha=hoy).first()
        for intento in range(INTENTOS):
            if registro:
                break
            if intento:
                time.sleep(ESPERA_ENTRE_INTENTOS)
            registro = descargar_uf(hoy)
        if not registro:
            raise CommandError("No se pudo obtener la UF de hoy.")
        self.stdout.write(f"UF {registro.fecha:%d/%m/%Y}: {registro.valor} ({registro.origen})")
