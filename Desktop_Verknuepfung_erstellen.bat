@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Desktop'),'Steuerdokumente.lnk')); $s.TargetPath='%~dp0Start_Steuerdokumente.bat'; $s.WorkingDirectory='%~dp0'; $s.Save()"
echo Verknuepfung auf dem Desktop erstellt.
pause
