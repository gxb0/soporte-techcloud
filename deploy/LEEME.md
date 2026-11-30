# Instalación y actualización en el servidor

El sistema queda en `/srv/soporte`, con su propio sitio de Nginx, su propia base de datos `soporte` en MariaDB y el puerto local 8010. No modifica Moodle.

## Cómo llegan los cambios al servidor
1. Subes cambios a la rama `main` en GitHub.
2. GitHub Actions corre las pruebas. Si pasan, copia ese commit a la rama `produccion`.
3. El servidor revisa `produccion` cada 5 minutos y, si hay una versión nueva, la instala.
4. Si la instalación falla, vuelve sola a la versión anterior.

## Configuración inicial (una sola vez)

### 1. DNS
En el panel del dominio `techcloud.cl`, crea:
- Registro **A**: `soporte` → `51.91.100.43`
- Registro **AAAA**: `soporte` → `2001:41d0:404:200::2a69`

### 2. Llave de solo lectura para GitHub (si el repositorio es privado)
En el servidor:
```bash
sudo ssh-keygen -t ed25519 -N "" -C "servidor soporte (solo lectura)" -f /root/.ssh/soporte_github
sudo cat /root/.ssh/soporte_github.pub
printf 'Host github.com\n  IdentityFile /root/.ssh/soporte_github\n  IdentitiesOnly yes\n' | sudo tee -a /root/.ssh/config
```
Copia la línea que muestra el segundo comando. En GitHub, entra al repositorio, abre **Settings → Deploy keys → Add deploy key**, pega la línea y **no** marques "Allow write access".

### 3. Descargar el repositorio e instalar
```bash
sudo git clone -b produccion git@github.com:gxb0/soporte-techcloud.git /opt/soporte-techcloud
sudo bash /opt/soporte-techcloud/deploy/instalar.sh
```
Al conectarse por primera vez, el servidor pregunta si confía en github.com. La huella correcta es `SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`, publicada en docs.github.com. Si el repositorio es público, puedes usar `https://github.com/gxb0/soporte-techcloud.git` y saltarte el paso 2.

### 4. HTTPS y usuario administrador (con el DNS ya funcionando)
```bash
sudo certbot --nginx -d soporte.techcloud.cl
sudo -u soporte /srv/soporte/manage.sh createsuperuser
```

## Tareas automáticas
| Tarea | Horario |
|---|---|
| Revisar si hay una versión nueva en GitHub | cada 5 minutos |
| Descargar la UF del día | 00:15, 06:15, 12:15 y 18:15 |
| Respaldo de base de datos, adjuntos y `.env` | 03:30, se guardan 14 días en `/var/backups/soporte` |
| Limpiar sesiones vencidas | domingos 04:00 |

Los respaldos quedan en el mismo servidor. Conviene copiarlos periódicamente a otro lugar.

## Comandos útiles
```bash
sudo journalctl -u soporte-actualizar -n 50   # historial de actualizaciones
sudo bash /opt/soporte-techcloud/deploy/actualizar.sh            # actualizar ahora
sudo bash /opt/soporte-techcloud/deploy/actualizar.sh --forzar   # reinstalar la versión actual
sudo systemctl status soporte                 # estado del sistema
sudo journalctl -u soporte -n 100             # errores del sistema
sudo journalctl -t soporte -n 50              # UF y respaldos
sudo -u soporte /srv/soporte/manage.sh changepassword USUARIO
sudo bash /srv/soporte/app/deploy/respaldar.sh   # respaldo manual
```

## Si una actualización falla
El sistema vuelve solo a la versión anterior, y el detalle queda en `journalctl -u soporte-actualizar`. Para corregirlo, sube un arreglo a `main` y se instalará al pasar las pruebas.

La vuelta automática restaura el código, pero no deshace cambios ya aplicados a la base de datos. Si una actualización con cambios en la base de datos falla a medias, restaura el respaldo de esa madrugada.

## Restaurar un respaldo
```bash
sudo systemctl stop soporte
zcat /var/backups/soporte/bd-AAAA-MM-DD.sql.gz | sudo mariadb soporte
sudo tar -xzf /var/backups/soporte/archivos-AAAA-MM-DD.tar.gz -C /srv/soporte media
sudo systemctl start soporte
```
