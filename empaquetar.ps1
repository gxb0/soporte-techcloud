# Crea dist\soporte.tar.gz con lo necesario para instalar en el servidor.
# No incluye .env, la base de datos local ni los archivos adjuntos.
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force dist | Out-Null
tar -czf dist/soporte.tar.gz --exclude=__pycache__ --exclude=*.pyc `
    config proyectos templates static deploy manage.py requirements.txt requirements-servidor.txt
if ($LASTEXITCODE -eq 0) { Write-Host "Paquete listo: $PSScriptRoot\dist\soporte.tar.gz" }
