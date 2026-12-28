$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

python -m pip install --upgrade pyinstaller

python -m PyInstaller `
  --noconfirm `
  --onefile `
  --windowed `
  --name "ShareByPULSE" `
  --paths "$here" `
  --collect-all tkinter `
  "$here\app.py"

Write-Host "Done: $here\dist\ShareByPULSE.exe"