# Registra la tarea programada "BCB": corre actualizar.bat todos los dias a las 23:45
# (despues de que el BCB publica el TCO del dia siguiente, hacia las 23:30).
# Uso (desde esta carpeta):
#   powershell -ExecutionPolicy Bypass -File instalar_tarea.ps1
# Para probarla al instante:  schtasks /Run /TN "BCB"
# Para quitarla:              schtasks /Delete /TN "BCB" /F

$dir = $PSScriptRoot
$bat = Join-Path $dir 'actualizar.bat'
if (-not (Test-Path $bat)) { throw "No se encontro actualizar.bat en $dir" }

$accion = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"`"$bat`"`"" -WorkingDirectory $dir
$disparador = New-ScheduledTaskTrigger -Daily -At '23:45'
# StartWhenAvailable: si la PC estaba apagada a esa hora, corre apenas se encienda.
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskName 'BCB' -Action $accion -Trigger $disparador `
    -Settings $opciones -Description 'Actualiza la base del BCB (tasas, OMA, estadisticas, tipo de cambio) y la sube a GitHub' `
    -Force | Out-Null

$t = Get-ScheduledTask -TaskName 'BCB'
$info = $t | Get-ScheduledTaskInfo
Write-Host "Tarea 'BCB' registrada. Estado: $($t.State). Proxima ejecucion: $($info.NextRunTime)"
Write-Host "Registro de cada corrida: $(Join-Path $dir 'logs\actualizar.log')"
