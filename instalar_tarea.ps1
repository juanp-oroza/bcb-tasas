# Registra la tarea programada "\Scraping\BCB": corre actualizar.bat todos los dias a las 23:45
# (despues de que el BCB publica el TCO del dia siguiente, hacia las 23:30).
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

# La ruta tiene espacios, '.06' y tilde: va entre comillas dobles
$accion = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"`"$bat`"`"" -WorkingDirectory $dir
$disparador = New-ScheduledTaskTrigger -Daily -At '23:45'
# StartWhenAvailable: si la PC estaba apagada a esa hora, corre apenas se encienda.
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3)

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
try { python estado.py registrar } catch { py estado.py registrar }
Pop-Location
