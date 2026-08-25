$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing PyInstaller..." -ForegroundColor Cyan
python -m pip install --upgrade pyinstaller

Write-Host "Building Yamlist.exe..." -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean yamlist_gui.spec

$exePath = Join-Path $PSScriptRoot "dist\Yamlist.exe"
if (Test-Path $exePath) {
    Write-Host ""
    Write-Host "Done! Your app is here:" -ForegroundColor Green
    Write-Host $exePath
} else {
    throw "Build finished but Yamlist.exe was not found."
}
