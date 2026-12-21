@echo off
REM Actualiza toda la base del BCB en esta compu y sube los datos nuevos a GitHub.
REM La llama la tarea programada "BCB" (ver instalar_tarea.ps1); tambien se puede
REM ejecutar a mano con doble clic. Cada corrida queda en logs\actualizar.log.
chcp 65001 >nul
cd /d "%~dp0"
if not exist logs mkdir logs
set PYTHONIOENCODING=utf-8
set "LOG=logs\actualizar.log"
set FALLO=0

where python >nul 2>nul
if %errorlevel%==0 (set "PY=python") else (set "PY=py")

echo. >> "%LOG%"
echo ===== %date% %time% ===== >> "%LOG%"
git pull --ff-only >> "%LOG%" 2>&1

echo --- bcb_tasas >> "%LOG%"
%PY% bcb_tasas.py >> "%LOG%" 2>&1 || set FALLO=1
echo --- bcb_oma >> "%LOG%"
%PY% bcb_oma.py >> "%LOG%" 2>&1 || set FALLO=1
echo --- bcb_estadisticas >> "%LOG%"
%PY% bcb_estadisticas.py >> "%LOG%" 2>&1 || set FALLO=1
echo --- bcb_semanal >> "%LOG%"
%PY% bcb_semanal.py >> "%LOG%" 2>&1 || set FALLO=1
echo --- bcb_tc >> "%LOG%"
%PY% bcb_tc.py >> "%LOG%" 2>&1 || set FALLO=1
echo --- exportar_excel >> "%LOG%"
%PY% exportar_excel.py >> "%LOG%" 2>&1 || set FALLO=1
echo --- validar >> "%LOG%"
%PY% validar.py >> "%LOG%" 2>&1 || set FALLO=1

echo --- git >> "%LOG%"
git add data/ >> "%LOG%" 2>&1
git diff --cached --quiet || git commit -m "Datos BCB %date%" >> "%LOG%" 2>&1
git push >> "%LOG%" 2>&1 || set FALLO=1

echo resultado: %FALLO% (0 = todo bien) >> "%LOG%"
if %FALLO%==1 start "" powershell -NoProfile -WindowStyle Hidden -Command "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('La actualizacion del BCB tuvo errores. Revisa logs\actualizar.log en la carpeta BCB.', 'Scraper BCB') | Out-Null"
exit /b %FALLO%
