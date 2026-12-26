# Arrete le ComfyUI lance par start.ps1, et lui seul (PID verifie avant d'arreter).
$ici = $PSScriptRoot
$pidFile = Join-Path $ici 'comfy.pid'
if (-not (Test-Path $pidFile)) { Write-Output 'Aucun ComfyUI lance par start.ps1'; exit 0 }
$id = [int](Get-Content $pidFile -TotalCount 1)
$p = Get-CimInstance Win32_Process -Filter "ProcessId=$id"
$python = Join-Path $ici '.venv\Scripts\python.exe'
if ($p -and $p.CommandLine -like "*$python*main.py*") {      # un numero peut etre reattribue a un autre programme
    & taskkill.exe /PID $id /T /F | Out-Null                  # /T : le python du venv relance un python enfant
    for ($i = 0; $i -lt 40 -and (Get-Process -Id $id -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 250 }
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) { Write-Output "ComfyUI (PID $id) refuse de s'arreter"; exit 1 }
    Write-Output "ComfyUI arrete (PID $id)"
} else { Write-Output "ComfyUI ne tournait plus (PID $id)" }
Remove-Item $pidFile -Force
exit 0
