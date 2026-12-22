@echo off
REM Actualiza toda la base del BCB en esta compu y sube los datos nuevos a GitHub.
REM La llama la tarea programada "\Scraping\BCB" a las 03:40 (ver instalar_tarea.ps1); tambien se puede
REM ejecutar a mano con doble clic. Cada corrida queda en logs\actualizar.log y su
REM resultado en status.json (y en ..\scrapers_registry.json).
chcp 65001 >nul
cd /d "%~dp0"
if not exist logs mkdir logs
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
set "LOG=logs\actualizar.log"

REM La tarea programada pasa la ruta absoluta de python.exe como primer argumento.
REM Si se ejecuta a mano (sin argumento), se usa el python del PATH.
if "%~1"=="" goto py_del_path
set "PY="%~1""
goto py_listo
:py_del_path
set "PY=python"
where python >nul 2>nul || set "PY=py"
:py_listo

REM Si el log pasa de 5 MB se archiva con la fecha y se empieza uno nuevo
%PY% estado.py rotar
echo. >> "%LOG%"
echo ===== %date% %time% ===== >> "%LOG%"
%PY% estado.py inicio >> "%LOG%" 2>&1
git pull --ff-only >> "%LOG%" 2>&1

echo --- bcb_tasas >> "%LOG%"
%PY% bcb_tasas.py >> "%LOG%" 2>&1
set E_TASAS=%errorlevel%
echo --- bcb_oma >> "%LOG%"
%PY% bcb_oma.py >> "%LOG%" 2>&1
set E_OMA=%errorlevel%
echo --- bcb_estadisticas >> "%LOG%"
%PY% bcb_estadisticas.py >> "%LOG%" 2>&1
set E_EST=%errorlevel%
echo --- bcb_semanal >> "%LOG%"
%PY% bcb_semanal.py >> "%LOG%" 2>&1
set E_SEM=%errorlevel%
echo --- bcb_tc >> "%LOG%"
%PY% bcb_tc.py >> "%LOG%" 2>&1
set E_TC=%errorlevel%
echo --- exportar_excel >> "%LOG%"
%PY% exportar_excel.py >> "%LOG%" 2>&1
set E_XLS=%errorlevel%
echo --- validar >> "%LOG%"
%PY% validar.py > logs\validar.txt 2>&1
set E_VAL=%errorlevel%
type logs\validar.txt >> "%LOG%"

echo --- git >> "%LOG%"
git add data/ >> "%LOG%" 2>&1
git diff --cached --quiet || git commit -m "Datos BCB %date%" >> "%LOG%" 2>&1
git push >> "%LOG%" 2>&1
set E_GIT=%errorlevel%

echo --- estado >> "%LOG%"
%PY% estado.py fin tasas=%E_TASAS% oma=%E_OMA% estadisticas=%E_EST% semanal=%E_SEM% tc=%E_TC% excel=%E_XLS% validar=%E_VAL% git=%E_GIT% >> "%LOG%" 2>&1
set E_FIN=%errorlevel%

if not %E_FIN%==0 start "" powershell -NoProfile -WindowStyle Hidden -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('La actualizacion del BCB termino con errores o datos incompletos. Revisa status.json y logs\actualizar.log en la carpeta BCB.', 'Scraper BCB') | Out-Null"
exit /b %E_FIN%
