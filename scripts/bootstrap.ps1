# Richtet eine portable Python-Laufzeit im Ordner "runtime" ein (einmalig, benötigt Internet).
# Wird von Start_Steuerdokumente.bat automatisch aufgerufen, falls "runtime" fehlt.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $PSScriptRoot
$rt   = Join-Path $root 'runtime'
$ver  = '3.11.9'
$zip  = Join-Path $env:TEMP "python-$ver-embed.zip"

Write-Host "[1/4] Python $ver (portabel) herunterladen ..."
Invoke-WebRequest "https://www.python.org/ftp/python/$ver/python-$ver-embed-amd64.zip" -OutFile $zip
if (Test-Path $rt) { Remove-Item $rt -Recurse -Force }
Expand-Archive $zip -DestinationPath $rt
Remove-Item $zip

Write-Host "[2/4] Python konfigurieren ..."
$pth = Get-ChildItem $rt -Filter 'python*._pth' | Select-Object -First 1
$stdlib = ($pth.BaseName -replace '\._pth$','') + '.zip'
Set-Content -Path $pth.FullName -Value @($stdlib, '.', '..\src', 'Lib\site-packages', 'import site') -Encoding ASCII

Write-Host "[3/4] pip einrichten ..."
$gp = Join-Path $env:TEMP 'get-pip.py'
Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile $gp
& (Join-Path $rt 'python.exe') $gp --no-warn-script-location
if ($LASTEXITCODE -ne 0) { throw 'pip-Installation fehlgeschlagen' }
Remove-Item $gp

Write-Host "[4/4] Abhängigkeiten installieren ..."
& (Join-Path $rt 'python.exe') -m pip install --no-warn-script-location -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Installation der Abhängigkeiten fehlgeschlagen' }

Write-Host 'Einrichtung abgeschlossen.'
