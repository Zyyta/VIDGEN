# Lance ComfyUI en arriere-plan, sur 127.0.0.1 seulement, et attend qu'il reponde.
#   powershell -ExecutionPolicy Bypass -File tools/comfy/start.ps1 [-Port 8188] [-Options '--disable-dynamic-vram']
# Sans accents : Windows PowerShell 5.1 lit mal l'UTF-8 sans BOM.
param([int]$Port = 8188, [string[]]$Options = @(), [int]$Attente = 180)
$ErrorActionPreference = 'Stop'
$ici = $PSScriptRoot
$pidFile = Join-Path $ici 'comfy.pid'
$python = Join-Path $ici '.venv\Scripts\python.exe'
$url = "http://127.0.0.1:$Port/api/system_stats"

if (-not (Test-Path $python)) { Write-Output "ComfyUI n'est pas installe : voir tools/comfy/VERSIONS.md"; exit 1 }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Write-Output "Le port $Port est deja utilise (ComfyUI deja lance ?). Arreter avec tools/comfy/stop.ps1"; exit 1
}
$opts = @('-u', 'main.py', '--listen', '127.0.0.1', '--port', "$Port", '--disable-auto-launch', '--offline', '--lowvram') + $Options
$p = Start-Process -FilePath $python -ArgumentList $opts -WorkingDirectory (Join-Path $ici 'ComfyUI') -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $ici 'comfy.out.log') -RedirectStandardError (Join-Path $ici 'comfy.err.log')
Set-Content -Path $pidFile -Value $p.Id -Encoding ascii

$fin = (Get-Date).AddSeconds($Attente)
while ((Get-Date) -lt $fin) {
    if ($p.HasExited) {
        Remove-Item $pidFile -Force
        Write-Output "ComfyUI s'est arrete au demarrage. Fin du journal :"
        Get-Content (Join-Path $ici 'comfy.err.log') -Tail 15
        exit 1
    }
    try {
        $s = Invoke-RestMethod -Uri $url -TimeoutSec 3
        Write-Output "ComfyUI $($s.system.comfyui_version) pret sur http://127.0.0.1:$Port (PID $($p.Id)) : $($s.devices[0].name)"
        exit 0
    } catch { Start-Sleep -Milliseconds 500 }
}
Write-Output "ComfyUI ne repond pas apres $Attente s (PID $($p.Id)). Journal : tools/comfy/comfy.err.log"
exit 1
