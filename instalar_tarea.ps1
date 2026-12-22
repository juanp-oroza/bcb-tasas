# Registra la tarea programada "\Scraping\BCB": corre actualizar.bat todos los dias a las 03:40.
# Horario elegido segun scrapers_registry.json (franja 02:00-05:00, 30 min de separacion):
# Inmuebles 01:30, SICOES 03:00, ASFI 04:20 (lunes). A esa hora el BCB ya publico el TCO
# que rige ese dia (sale hacia las 23:30 de la noche anterior).
# Uso (desde esta carpeta):
#   powershell -ExecutionPolicy Bypass -File instalar_tarea.ps1
# Para probarla al instante:  schtasks /Run /TN "\Scraping\BCB"
# Para quitarla:              schtasks /Delete /TN "\Scraping\BCB" /F

$ErrorActionPreference = 'Stop'
$dir = $PSScriptRoot
$bat = Join-Path $dir 'actualizar.bat'
if (-not (Test-Path -LiteralPath $bat)) { throw "No se encontro actualizar.bat en $dir" }

# Version anterior de esta tarea, registrada en la raiz del Programador de tareas
$vieja = Get-ScheduledTask -TaskPath '\' -TaskName 'BCB' -ErrorAction SilentlyContinue
if ($vieja) {
    Unregister-ScheduledTask -TaskPath '\' -TaskName 'BCB' -Confirm:$false
    Write-Host "Se quito la tarea anterior '\BCB'."
}

# Ruta absoluta de python.exe (la tarea no depende del PATH de la sesion)
$py = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $py -or $py -like '*WindowsApps*') {
    $py = (& py -3 -c "import sys; print(sys.executable)" 2>$null)
}
if (-not $py -or -not (Test-Path -LiteralPath $py)) { throw "No se encontro python.exe" }
Write-Host "Python: $py"

# La ruta tiene espacios, '.06' y tilde: todo va entre comillas dobles
$accion = New-ScheduledTaskAction -Execute 'cmd.exe' `
    -Argument "/c `"`"$bat`" `"$py`"`"" -WorkingDirectory $dir
$disparador = New-ScheduledTaskTrigger -Daily -At '03:40'
# StartWhenAvailable: si la PC estaba apagada a esa hora, corre apenas se encienda.
# IgnoreNew: si una corrida sigue en curso, no se lanza otra encima.
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskPath '\Scraping\' -TaskName 'BCB' -Action $accion -Trigger $disparador `
    -Settings $opciones -Description 'Actualiza la base del BCB (tasas, OMA, estadisticas, tipo de cambio), escribe status.json y sube los datos a GitHub' `
    -Force | Out-Null

$t = Get-ScheduledTask -TaskPath '\Scraping\' -TaskName 'BCB'
$info = $t | Get-ScheduledTaskInfo
Write-Host "Tarea '\Scraping\BCB' registrada. Estado: $($t.State). Proxima ejecucion: $($info.NextRunTime)"
Write-Host "Registro de cada corrida: $(Join-Path $dir 'logs\actualizar.log')"
Write-Host "Resultado de cada corrida: $(Join-Path $dir 'status.json')"

# Alta o actualizacion de la entrada en ..\scrapers_registry.json
Push-Location -LiteralPath $dir
$env:PYTHONUTF8 = '1'
& $py estado.py registrar
Pop-Location
