#!/bin/bash
# Revisa la rama "produccion" en GitHub y, si hay una versión nueva, la instala.
# La ejecuta cada 5 minutos soporte-actualizar.timer. Manual:
#   sudo bash /opt/soporte-techcloud/deploy/actualizar.sh [--forzar]
# La rama "produccion" solo recibe commits de main que pasaron las pruebas
# (ver .github/workflows/pruebas.yml).
set -euo pipefail

REPO="/opt/soporte-techcloud"
RAMA="produccion"

cd "$REPO"
git fetch --quiet origin "$RAMA"
ACTUAL="$(git rev-parse HEAD)"
NUEVA="$(git rev-parse "origin/$RAMA")"

if [ "$ACTUAL" = "$NUEVA" ] && [ "${1:-}" != "--forzar" ]; then
    exit 0
fi

echo "Actualizando ${ACTUAL:0:7} -> ${NUEVA:0:7}: $(git log -1 --format=%s "$NUEVA")"
git checkout --quiet --force -B "$RAMA" "origin/$RAMA"
git clean -fdq
# Si falla, instalar.sh vuelve a la versión anterior. El repositorio queda en
# la versión fallida para no reintentarla cada 5 minutos; se corrige subiendo
# un arreglo o con --forzar.
bash "$REPO/deploy/instalar.sh"
