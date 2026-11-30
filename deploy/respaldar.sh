#!/bin/bash
# Respaldo diario: base de datos, archivos adjuntos y configuración (.env).
# Guarda los últimos DIAS días en /var/backups/soporte (solo root puede leerlos).
set -euo pipefail

DESTINO=/var/backups/soporte
DIAS=14
FECHA="$(date +%F)"

install -d -m 700 "$DESTINO"
mariadb-dump --single-transaction soporte | gzip > "$DESTINO/bd-$FECHA.sql.gz"
tar -czf "$DESTINO/archivos-$FECHA.tar.gz" -C /srv/soporte media .env
find "$DESTINO" -type f -mtime +"$DIAS" -delete

echo "Respaldo $FECHA listo: $(du -sh "$DESTINO" | cut -f1) en total"
