#!/bin/bash
# Instala o actualiza el sistema en el servidor. Ejecutar con:
#   sudo bash deploy/instalar.sh
# desde una copia del repositorio (o del paquete) fuera de /srv/soporte.
#
# No modifica Moodle: usa su propio sitio de Nginx, su propia base de datos y
# usuario en MariaDB, y el puerto local 8010. Si la configuración de Nginx
# tiene errores, se deshace el cambio antes de recargar. Si la actualización
# falla después de cambiar el código, se vuelve a la versión anterior.
set -Eeuo pipefail

DOMINIO="soporte.techcloud.cl"
RAIZ="/srv/soporte"
USUARIO="soporte"
PUERTO="8010"
REPO_AUTO="/opt/soporte-techcloud"   # copia del repositorio que usa la actualización automática
ORIGEN="$(cd "$(dirname "$0")/.." && pwd)"

paso() { echo; echo "==> $*"; }

[ "$(id -u)" -eq 0 ] || { echo "Ejecuta con sudo."; exit 1; }
[ -f "$ORIGEN/manage.py" ] || { echo "No encuentro manage.py en $ORIGEN"; exit 1; }
case "$ORIGEN" in "$RAIZ"*)
    echo "Ejecuta el script desde una copia fuera de $RAIZ (por ejemplo $REPO_AUTO)."; exit 1;;
esac

PRIMERA_VEZ=0
[ -f "$RAIZ/.env" ] || PRIMERA_VEZ=1

CODIGO_CAMBIADO=0
revertir() {
    if [ "$CODIGO_CAMBIADO" -eq 1 ] && [ -d "$RAIZ/app.anterior" ]; then
        echo "ERROR: la actualización falló. Se vuelve a la versión anterior."
        rm -rf "$RAIZ/app.fallida"
        mv "$RAIZ/app" "$RAIZ/app.fallida"
        mv "$RAIZ/app.anterior" "$RAIZ/app"
        systemctl restart soporte || true
        CODIGO_CAMBIADO=0
    fi
}
trap revertir ERR

if [ "$PRIMERA_VEZ" -eq 1 ] && ss -ltnH "sport = :$PUERTO" | grep -q .; then
    echo "El puerto $PUERTO ya está en uso por otro programa. Cambia PUERTO en este"
    echo "script y en deploy/soporte.service y deploy/nginx-soporte.conf."
    exit 1
fi

paso "Paquetes del sistema"
apt-get update -qq
apt-get install -y -qq python3-venv python3-dev build-essential pkg-config libmariadb-dev > /dev/null

paso "Usuario y carpetas"
id "$USUARIO" > /dev/null 2>&1 || useradd --system --home-dir "$RAIZ" --shell /usr/sbin/nologin "$USUARIO"
install -d -m 755 "$RAIZ" "$RAIZ/static"
install -d -m 750 -o "$USUARIO" -g "$USUARIO" "$RAIZ/media"
chown "$USUARIO" "$RAIZ/static"

if [ "$PRIMERA_VEZ" -eq 1 ]; then
    paso "Base de datos y configuración (.env)"
    CLAVE_BD="$(openssl rand -hex 24)"
    CLAVE_DJANGO="$(openssl rand -base64 48 | tr -d '\n/+=')"
    mariadb <<SQL
CREATE DATABASE IF NOT EXISTS soporte CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'soporte'@'localhost' IDENTIFIED BY '$CLAVE_BD';
ALTER USER 'soporte'@'localhost' IDENTIFIED BY '$CLAVE_BD';
GRANT ALL PRIVILEGES ON soporte.* TO 'soporte'@'localhost';
FLUSH PRIVILEGES;
SQL
    umask 077
    cat > "$RAIZ/.env" <<ENV
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=$CLAVE_DJANGO
DJANGO_ALLOWED_HOSTS=$DOMINIO
DJANGO_CONFIAR_X_REAL_IP=1
DJANGO_MEDIA_ROOT=$RAIZ/media
DJANGO_STATIC_ROOT=$RAIZ/static
DB_MOTOR=mariadb
DB_NAME=soporte
DB_USER=soporte
DB_PASSWORD=$CLAVE_BD
DB_HOST=localhost
ENV
    umask 022
    chown "$USUARIO:$USUARIO" "$RAIZ/.env"
    chmod 600 "$RAIZ/.env"
fi

paso "Preparar el código nuevo"
rm -rf "$RAIZ/app.nuevo"
mkdir "$RAIZ/app.nuevo"
tar -C "$ORIGEN" --exclude=.git --exclude=.github --exclude=dist --exclude=__pycache__ -cf - . \
    | tar -C "$RAIZ/app.nuevo" -xf -
chown -R root:root "$RAIZ/app.nuevo"
chmod -R u=rwX,go=rX "$RAIZ/app.nuevo"

paso "Entorno de Python"
[ -d "$RAIZ/venv" ] || python3 -m venv "$RAIZ/venv"
"$RAIZ/venv/bin/pip" install --quiet --upgrade pip
"$RAIZ/venv/bin/pip" install --quiet -r "$RAIZ/app.nuevo/requirements-servidor.txt"

paso "Cambiar al código nuevo (el anterior queda en $RAIZ/app.anterior)"
rm -rf "$RAIZ/app.anterior"
if [ -d "$RAIZ/app" ]; then
    mv "$RAIZ/app" "$RAIZ/app.anterior"
    CODIGO_CAMBIADO=1
fi
mv "$RAIZ/app.nuevo" "$RAIZ/app"

cat > "$RAIZ/manage.sh" <<'SH'
#!/bin/bash
# Uso: sudo -u soporte /srv/soporte/manage.sh <comando>
cd /srv/soporte/app
export DJANGO_ENV_FILE=/srv/soporte/.env
exec /srv/soporte/venv/bin/python manage.py "$@"
SH
chmod 755 "$RAIZ/manage.sh"

paso "Base de datos del sistema y archivos estáticos"
sudo -u "$USUARIO" "$RAIZ/manage.sh" migrate --noinput
sudo -u "$USUARIO" "$RAIZ/manage.sh" createcachetable
sudo -u "$USUARIO" "$RAIZ/manage.sh" collectstatic --noinput --clear --verbosity 0
sudo -u "$USUARIO" "$RAIZ/manage.sh" check --deploy --fail-level ERROR

paso "Servicio (Gunicorn)"
install -m 644 "$RAIZ/app/deploy/soporte.service" /etc/systemd/system/soporte.service
systemctl daemon-reload
systemctl enable --quiet soporte
systemctl restart soporte

paso "Tareas programadas (UF, respaldos, limpieza)"
install -m 644 "$RAIZ/app/deploy/cron-soporte" /etc/cron.d/soporte

if [ "$ORIGEN" = "$REPO_AUTO" ] && [ -d "$ORIGEN/.git" ]; then
    paso "Actualización automática desde GitHub (cada 5 minutos)"
    install -m 644 "$RAIZ/app/deploy/soporte-actualizar.service" /etc/systemd/system/
    install -m 644 "$RAIZ/app/deploy/soporte-actualizar.timer" /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable --quiet --now soporte-actualizar.timer
fi

paso "Nginx"
SITIO=/etc/nginx/sites-available/soporte
SNIPPET=/etc/nginx/snippets/soporte-cloudflare.conf
RESPALDO_NGINX="$(mktemp -d)"
[ -f "$SITIO" ] && cp -a "$SITIO" "$RESPALDO_NGINX/sitio"
[ -f "$SNIPPET" ] && cp -a "$SNIPPET" "$RESPALDO_NGINX/snippet"

# IP real de los visitantes detrás de Cloudflare (se actualiza en cada instalación).
install -d /etc/nginx/snippets
install -m 644 "$RAIZ/app/deploy/nginx-cloudflare.conf" "$SNIPPET"

if [ ! -f "$SITIO" ]; then
    # Solo la primera vez: después certbot agrega el HTTPS a este archivo.
    install -m 644 "$RAIZ/app/deploy/nginx-soporte.conf" "$SITIO"
    ln -sf "$SITIO" /etc/nginx/sites-enabled/soporte
elif ! grep -q 'snippets/soporte-cloudflare.conf' "$SITIO"; then
    # Sitio ya modificado por certbot: se agrega el include en cada bloque server.
    sed -i -E 's|^([[:space:]]*)server_name[[:space:]]+soporte\.techcloud\.cl;|&\n\1include snippets/soporte-cloudflare.conf;|' "$SITIO"
fi

if nginx -t 2>/dev/null; then
    systemctl reload nginx
else
    nginx -t || true
    echo "La configuración de Nginx falló; se restaura la anterior. Moodle no se tocó."
    if [ -f "$RESPALDO_NGINX/sitio" ]; then
        cp -a "$RESPALDO_NGINX/sitio" "$SITIO"
    else
        rm -f /etc/nginx/sites-enabled/soporte "$SITIO"
    fi
    if [ -f "$RESPALDO_NGINX/snippet" ]; then
        cp -a "$RESPALDO_NGINX/snippet" "$SNIPPET"
    elif ! grep -q 'snippets/soporte-cloudflare.conf' "$SITIO" 2>/dev/null; then
        rm -f "$SNIPPET"
    fi
    rm -rf "$RESPALDO_NGINX"
    exit 1
fi
rm -rf "$RESPALDO_NGINX"

sleep 3
if ! systemctl is-active --quiet soporte; then
    echo "El servicio no arrancó. Revisa: journalctl -u soporte -n 50"
    revertir
    exit 1
fi
CODIGO_CAMBIADO=0
echo; echo "Listo. El servicio está funcionando."

if [ "$PRIMERA_VEZ" -eq 1 ]; then
    cat <<TXT

Pasos que faltan (solo la primera vez):
  1. Certificado HTTPS (el dominio ya debe apuntar a este servidor):
       sudo certbot --nginx -d $DOMINIO
  2. Tu usuario administrador:
       sudo -u $USUARIO $RAIZ/manage.sh createsuperuser
  3. Entra a https://$DOMINIO
TXT
fi
