# Build the Windows app:  .\build.ps1   (run from the repo root, venv python is used)
$py = "C:\venvs\virtual-mouse\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $py -m PyInstaller VirtualMouse.spec --noconfirm
if ($LASTEXITCODE -ne 0) { Write-Error "Build failed"; exit 1 }
Write-Host "Done: $(Resolve-Path dist\VirtualMouse\VirtualMouse.exe)"
