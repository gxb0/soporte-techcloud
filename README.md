# Soporte TechCloud

Sistema para registrar actividades por proyecto, medir el tiempo invertido y calcular el cobro en pesos o UF. Cada cliente sigue el avance de su proyecto con un código, sin usuario ni contraseña.

- Actividades en estados Pendiente, En proceso y Terminado.
- Contador con pausa, con un solo contador andando a la vez.
- Cobro por segundo en CLP o UF, con la UF del día desde mindicador.cl o ingresada a mano.
- Vista del cliente con código: puede ver el avance, comentar y descargar evidencias. Los montos se muestran o se ocultan según el proyecto.

Hecho con Django 5.2 y Python 3.12.

## Desarrollo local (Windows)
```powershell
python -m venv $env:USERPROFILE\venvs\techcloud
& "$env:USERPROFILE\venvs\techcloud\Scripts\python.exe" -m pip install -r requirements.txt
Copy-Item .env.example .env   # luego pon DJANGO_DEBUG=1 y una DJANGO_SECRET_KEY
& "$env:USERPROFILE\venvs\techcloud\Scripts\python.exe" manage.py createsuperuser
.\iniciar.ps1                 # http://127.0.0.1:8000
```
Pruebas: `python manage.py test`.

## Publicación
Cada cambio en `main` que pasa las pruebas se instala solo en el servidor. Ver [deploy/LEEME.md](deploy/LEEME.md).
