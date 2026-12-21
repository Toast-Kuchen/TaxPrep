@echo off
setlocal
cd /d "%~dp0"
title Steuerdokumente (lokal)
set "TAXDOCS_DATA_DIR=%~dp0data"
set "PYTHONUTF8=1"
set "PATH=%~dp0runtime\tesseract;%PATH%"

if not exist "runtime\python.exe" (
  echo Erster Start: Die benoetigte Laufzeitumgebung wird einmalig heruntergeladen und eingerichtet.
  echo Dafuer wird einmalig eine Internetverbindung benoetigt. Das dauert wenige Minuten.
  echo.
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\bootstrap.ps1"
  if errorlevel 1 (
    echo.
    echo Die Einrichtung ist fehlgeschlagen. Bitte Internetverbindung pruefen und erneut starten.
    pause
    exit /b 1
  )
)

echo Starte Anwendung auf http://127.0.0.1:8501 ...
echo Zum Beenden: in der Anwendung "Anwendung beenden" klicken oder dieses Fenster schliessen.
start "" /min cmd /c "timeout /t 4 /nobreak >nul & start "" http://127.0.0.1:8501"
"runtime\python.exe" -m streamlit run "src\taxdocs\ui\app.py" --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
if errorlevel 1 pause
