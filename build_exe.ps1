# Baut eine standalone .exe mit PyInstaller
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Lege venv an…"
    python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pip.exe install "pyinstaller>=6.3.0"

Write-Host "Starte PyInstaller…"
.\.venv\Scripts\pyinstaller.exe --noconfirm it-kundenverwaltung.spec

Write-Host ""
Write-Host "Fertig. EXE liegt unter: dist\IT-Kundenverwaltung.exe"
Write-Host "Hinweis: data\ (DB, Logs, Exports) wird neben der EXE zur Laufzeit angelegt,"
Write-Host "sofern die App schreibbaren Zugriff hat. Vorlagen liegen im Bundle."
