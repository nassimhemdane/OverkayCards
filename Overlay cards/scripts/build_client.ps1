Param(
  [switch]$Clean
)

$ErrorActionPreference = 'Stop'

Push-Location (Split-Path -Parent $PSCommandPath)
Push-Location ..

if ($Clean) {
  if (Test-Path dist) { Remove-Item -Recurse -Force dist }
  if (Test-Path build) { Remove-Item -Recurse -Force build }
}

if (-not (Get-Command pyinstaller -ErrorAction SilentlyContinue)) {
  Write-Host 'Installing PyInstaller...'
  python -m pip install --upgrade pip
  python -m pip install pyinstaller
}

# Ensure runtime deps
python -m pip install -r requirements.txt

# Build: bundle client with assets
$addData = @(
  "assets;assets"
)
$collect = @(
  "--collect-all","PySide6"
)

pyinstaller `
  --noconfirm `
  --windowed `
  --name OverlayCards `
  @collect `
  --add-data $addData `
  client/main.py

Pop-Location
Pop-Location

Write-Host "Build complete. See dist/OverlayCards/OverlayCards.exe"

