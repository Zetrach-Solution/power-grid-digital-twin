<#
Start (or stop) the lineage view: Marquez, its graph and its own database, in the Docker compose project `pgdt_lineage`.

    powershell -File orchestration\lineage\start.ps1            # starts it and waits until the API answers
    powershell -File orchestration\lineage\start.ps1 -Stop      # stops it; the volume (the recorded lineage) stays

The graph is at http://127.0.0.1:13000 and the API at http://127.0.0.1:15000, on this host only (Marquez has no login). The database
password is made once, at random, and kept in <state folder>\control_plane\lineage\.env, outside the repository; the state folder is
$env:PGDT_STATE_DIR, or PGDT_state beside the repository checkout. Nothing here touches another container, network or volume.
To remove everything including the recorded lineage: `docker compose -p pgdt_lineage down -v`, deliberately and by hand.
#>
param([switch]$Stop)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSCommandPath
$repo = Split-Path -Parent (Split-Path -Parent $here)
$state = if ($env:PGDT_STATE_DIR) { $env:PGDT_STATE_DIR } else { Join-Path (Split-Path -Parent $repo) 'PGDT_state' }
$dir = Join-Path $state 'control_plane\lineage'
$envFile = Join-Path $dir '.env'
$compose = Join-Path $here 'docker-compose.yml'

if (-not (Test-Path $envFile)) {
    if ($Stop) { Write-Host 'nothing to stop: no password file, so it was never started from here'; exit 0 }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $password = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    [System.IO.File]::WriteAllText($envFile, "MARQUEZ_DB_PASSWORD=$password`n", (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "wrote $envFile (the database password; not printed, not in git)"
}

if ($Stop) {
    docker compose -f $compose --env-file $envFile stop
    exit $LASTEXITCODE
}

docker compose -f $compose --env-file $envFile up -d
if ($LASTEXITCODE -ne 0) { Write-Host 'docker compose up failed'; exit 1 }

$deadline = (Get-Date).AddMinutes(3)
do {
    Start-Sleep -Seconds 3
    try { $ok = (Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:15001/healthcheck' -TimeoutSec 3).StatusCode -eq 200 } catch { $ok = $false }
} until ($ok -or (Get-Date) -gt $deadline)
if (-not $ok) { Write-Host 'Marquez did not report healthy within 3 minutes: docker compose -p pgdt_lineage logs api'; exit 2 }
Write-Host 'lineage view is up: graph http://127.0.0.1:13000, API http://127.0.0.1:15000'
exit 0
