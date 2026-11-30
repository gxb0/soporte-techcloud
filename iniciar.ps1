# Inicia el sistema en este computador: http://127.0.0.1:8000
Set-Location $PSScriptRoot
$python = "$env:USERPROFILE\venvs\techcloud\Scripts\python.exe"
& $python manage.py migrate
& $python manage.py createcachetable
& $python manage.py runserver
