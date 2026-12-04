# PGDT_SealBackups's action: runs seal_backups.ps1 beside it with the Healthchecks pings of the check seal-backups
# (orchestration/healthchecks_sync.py): start, then success or fail. Retires when the seal job pings through liveness_ping.py (review B3).
# -HostEnv is the host env file seal_backups.ps1 reads; -StateDir is the state folder (PGDT_STATE_DIR), whose secrets folder holds the
# ping URL file. The task's action gives both (conf/deploy/host_tasks.yaml); no path is written here.
param([Parameter(Mandatory = $true)][string]$HostEnv, [Parameter(Mandatory = $true)][string]$StateDir)
$u = (Get-Content -LiteralPath (Join-Path $StateDir 'secrets\healthchecks_seal-backups.url') -ErrorAction SilentlyContinue | Select-Object -First 1)
function Ping([string]$suffix) {
  if (-not $u -or -not $u.StartsWith('https://')) { return }
  try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri ($u.TrimEnd('/') + $suffix) | Out-Null } catch { }
}
Ping '/start'
# seal_backups.ps1 has no exit statement and reports failure only by throw, so: a throw is 1, a clean end is 0
try { & "$PSScriptRoot\seal_backups.ps1" -HostEnv $HostEnv; $rc = 0 } catch { $rc = 1 }
if ($rc -eq 0) { Ping '' } else { Ping '/fail' }
exit $rc
