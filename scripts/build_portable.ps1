# Baut ein vollständig vorkonfiguriertes Windows-Paket (Python + Abhängigkeiten + Tesseract).
# Läuft in GitHub Actions (windows-latest). Ergebnis: dist\LocalTaxDocumentManager.zip
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

& "$PSScriptRoot\bootstrap.ps1"

# Tesseract OCR (wird erst ab Phase 2 genutzt). Fehler hier brechen den Build nicht ab.
try {
    Write-Host 'Tesseract OCR einbinden ...'
    choco install tesseract --no-progress -y | Out-Host
    $tess = 'C:\Program Files\Tesseract-OCR'
    if (-not (Test-Path "$tess\tesseract.exe")) { throw 'tesseract.exe nicht gefunden' }
    $dest = Join-Path $root 'runtime\tesseract'
    Copy-Item $tess $dest -Recurse
    $deu = Join-Path $dest 'tessdata\deu.traineddata'
    Invoke-WebRequest 'https://github.com/tesseract-ocr/tessdata_fast/raw/main/deu.traineddata' -OutFile $deu
} catch {
    Write-Warning "Tesseract konnte nicht eingebunden werden: $_"
}

$stage = Join-Path $root 'dist\LocalTaxDocumentManager'
if (Test-Path (Join-Path $root 'dist')) { Remove-Item (Join-Path $root 'dist') -Recurse -Force }
New-Item $stage -ItemType Directory | Out-Null
foreach ($item in 'runtime','src','.streamlit','scripts','requirements.txt','README.md','Kurzanleitung.md','ARCHITECTURE.md','ROADMAP.md',
                  'Start_Steuerdokumente.bat','Desktop_Verknuepfung_erstellen.bat') {
    Copy-Item (Join-Path $root $item) $stage -Recurse
}
Get-ChildItem $stage -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Compress-Archive -Path $stage -DestinationPath (Join-Path $root 'dist\LocalTaxDocumentManager.zip')
Write-Host 'Paket erstellt: dist\LocalTaxDocumentManager.zip'
