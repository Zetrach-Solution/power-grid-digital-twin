# One command for docs/runbook/docker_socket_recovery.md: its four steps, in order,
# then proof that the engine and the warehouse answer (IWA-96).
#
#   NEVER choose "Reset to factory defaults" in Docker Desktop. It deletes every
#   Docker volume on this host, including the warehouse's data volume (the working database).
#
# Run it from an ordinary PowerShell, as the user Docker Desktop belongs to, not
# from an elevated one:
#     powershell -ExecutionPolicy Bypass -File governance\safe_start_docker.ps1
#
# It changes nothing when the engine and the warehouse already answer. When the
# engine answers but the warehouse does not, the socket defect is not the problem, so
# it stops and says what to do rather than killing a working engine. -Force runs
# the four steps anyway, after stopping the warehouse container cleanly and then every
# other running container with its grace, so no database on the host is hard-killed. Before any of
# that it needs the container's name from the host settings and refuses (exit 3) without
# it, or when the engine answers and does not know the container it names.
#
# What it changes, and only this: it stops the Docker Desktop processes, shuts WSL
# down, renames two directories under %LOCALAPPDATA% aside (nothing is deleted),
# and starts Docker Desktop. Every call to docker and pg_isready has a time limit.
#
# ASCII only: Windows PowerShell 5.1 reads a BOM-less .ps1 as the ANSI codepage.

param([switch]$Force, [int]$WaitSeconds = 300)

$ErrorActionPreference = 'Continue'
$DockerExe  = 'C:\Program Files\Docker\Docker\resources\bin\docker.exe'
$DesktopExe = 'C:\Program Files\Docker\Docker\Docker Desktop.exe'
$PgIsReady  = 'C:\Program Files\PostgreSQL\16\bin\pg_isready.exe'
# The database by role and port: pg_isready asks the port, never a container name.
$Databases  = [ordered]@{ 'pgdt-db' = 5432 }
# Its container by the name this host gives it (conf/deploy/host.env.template), asked of dt/paths.py in this checkout: the
# environment first, then the host env file. There is no default: a guessed name could name no container, Stop-DatabasesCleanly
# would then find nothing to stop, and -Force would kill Docker with the real warehouse running. Test-DatabaseNames refuses,
# before anything is stopped, when the setting does not resolve or, with an engine that answers, names no container.
$Repo = Split-Path -Parent $PSScriptRoot
function Get-HostSetting([string]$Name) {
  $py = Join-Path $Repo '.venv\Scripts\python.exe'
  if (-not (Test-Path -LiteralPath $py)) { return $null }
  $value = & $py -I (Join-Path $Repo 'dt\paths.py') $Name
  if ($LASTEXITCODE -ne 0) { return $null }
  return ($value | Select-Object -First 1)
}
$NameSettings = [ordered]@{
  'PGDT_DB_CONTAINER_NAME'     = (Get-HostSetting 'PGDT_DB_CONTAINER_NAME')
}
$Warehouse = $NameSettings['PGDT_DB_CONTAINER_NAME']
$Containers = @(@($Warehouse) | Where-Object { $_ })

# Run a program with a time limit. A dead engine makes docker wait forever, and a
# wait with no limit is how a backup hung for sixteen hours a night.
function Invoke-Bounded([string]$File, [string[]]$Arguments, [int]$Seconds) {
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $File
  $psi.Arguments = ($Arguments | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.UseShellExecute = $false
  $psi.CreateNoWindow = $true
  try { $p = [System.Diagnostics.Process]::Start($psi) }
  catch { return [pscustomobject]@{ Ok = $false; Out = ''; Err = "could not run $File" } }
  $out = $p.StandardOutput.ReadToEndAsync()
  $err = $p.StandardError.ReadToEndAsync()
  if (-not $p.WaitForExit($Seconds * 1000)) {
    try { $p.Kill() } catch {}
    return [pscustomobject]@{ Ok = $false; Out = ''; Err = "no answer within $Seconds s" }
  }
  $p.WaitForExit()
  [pscustomobject]@{ Ok = ($p.ExitCode -eq 0); Out = $out.Result.Trim(); Err = $err.Result.Trim() }
}

# Stop the database containers the way a database should be stopped, and say whether it worked.
# The warehouse was created with StopTimeout=1: a plain stop kills Postgres one
# second into its shutdown checkpoint. For each container that is running: CHECKPOINT first (the warehouse,
# $Warehouse), then one `docker stop -t <grace>`; then require that the
# stop succeeded, that every container is no longer running, and that its log says
# "database system is shut down". Anything else returns Ok = $false with the reason: the caller must
# NOT go on to kill Docker, because that would be the hard kill this exists to prevent.
function Stop-DatabasesCleanly([string[]]$Names, [string]$Docker, [int]$GraceSec = 900, [int]$BoundSec = 960) {
  $running = @()
  foreach ($n in $Names) {
    $i = Invoke-Bounded $Docker @('inspect', '-f', '{{.State.Running}}', $n) 30
    if ($i.Ok) {
      if ($i.Out -eq 'true') { $running += $n }
    }
    elseif ("$($i.Err)" -match 'No such object|No such container') {
      # the container does not exist, so there is nothing to stop
    }
    else {
      # A state we could not read is not "not running": a running database would be skipped, no stop would
      # be issued, and the caller would go on to kill Docker with Postgres still up.
      return [pscustomobject]@{ Ok = $false; Why = "state of $n could not be read: $($i.Err)" }
    }
  }
  if ($running.Count -eq 0) { return [pscustomobject]@{ Ok = $true; Why = 'no database container is running' } }
  if ($running -contains $Warehouse) {
    $c = Invoke-Bounded $Docker @('exec', $Warehouse, 'psql', '-U', 'postgres', '-d', 'lab_database', '-c', 'CHECKPOINT;') 300
    Write-Host "  CHECKPOINT: $($c.Out) $($c.Err)".TrimEnd()
    if (-not $c.Ok) { return [pscustomobject]@{ Ok = $false; Why = "CHECKPOINT on $Warehouse failed: $($c.Err)" } }
  }
  $r = Invoke-Bounded $Docker (@('stop', '-t', "$GraceSec") + $running) $BoundSec
  Write-Host "  docker stop: $($r.Out) $($r.Err)".TrimEnd()
  if (-not $r.Ok) { return [pscustomobject]@{ Ok = $false; Why = "docker stop did not complete: $($r.Err)" } }
  foreach ($n in $running) {
    $i = Invoke-Bounded $Docker @('inspect', '-f', '{{.State.Running}}', $n) 30
    if (-not ($i.Ok -and $i.Out -eq 'false')) { return [pscustomobject]@{ Ok = $false; Why = "$n is still running (or its state could not be read)" } }
    $l = Invoke-Bounded $Docker @('logs', '--tail', '20', $n) 60
    if (-not ($l.Ok -and (($l.Out + "`n" + $l.Err) -match 'database system is shut down'))) {
      return [pscustomobject]@{ Ok = $false; Why = "$n stopped but its log does not say 'database system is shut down': it may have been killed mid-checkpoint" }
    }
  }
  [pscustomobject]@{ Ok = $true; Why = "stopped cleanly: $($running -join ', ')" }
}

# Then every other container still running, whatever it is: a database this script does not name (another project's on the same
# engine) is stopped with its grace too, never hard-killed by step 1. One `docker stop --time <grace>` of what `docker ps -q` lists;
# Ok = $false, with the reason, unless the stop completed and `docker ps -q` then lists nothing.
function Stop-RunningContainers([string]$Docker, [int]$GraceSec = 60, [int]$BoundSec = 300) {
  $ps = Invoke-Bounded $Docker @('ps', '-q') 30
  if (-not $ps.Ok) { return [pscustomobject]@{ Ok = $false; Why = "docker ps did not answer: $($ps.Err)" } }
  $ids = @($ps.Out -split '\s+' | Where-Object { $_ })
  if ($ids.Count -eq 0) { return [pscustomobject]@{ Ok = $true; Why = 'no other container is running' } }
  $r = Invoke-Bounded $Docker (@('stop', '--time', "$GraceSec") + $ids) $BoundSec
  Write-Host "  docker stop (every other container): $($r.Out) $($r.Err)".TrimEnd()
  if (-not $r.Ok) { return [pscustomobject]@{ Ok = $false; Why = "docker stop of the other containers did not complete: $($r.Err)" } }
  $after = Invoke-Bounded $Docker @('ps', '-q') 30
  if (-not ($after.Ok -and -not $after.Out)) { return [pscustomobject]@{ Ok = $false; Why = "containers are still running (or docker ps did not answer): $($after.Out) $($after.Err)".TrimEnd() } }
  [pscustomobject]@{ Ok = $true; Why = "stopped $($ids.Count) other container(s) cleanly" }
}

# Before any stop: every setting in $Settings resolves, and, when the engine answers, docker knows the container each one names.
# Ok = $false names the setting. With the engine down the containers cannot be asked for; the settings must still resolve.
function Test-DatabaseNames($Settings, [string]$Docker, [bool]$EngineUp) {
  foreach ($s in $Settings.Keys) {
    if (-not $Settings[$s]) {
      return [pscustomobject]@{ Ok = $false; Why = "$s does not resolve (the environment, then the host env file, through dt\paths.py and this checkout's .venv): set it as RUNBOOK.md, 'Host settings', says" }
    }
  }
  if ($EngineUp) {
    foreach ($s in $Settings.Keys) {
      $i = Invoke-Bounded $Docker @('inspect', '-f', '{{.Name}}', $Settings[$s]) 30
      if (-not $i.Ok) {
        return [pscustomobject]@{ Ok = $false; Why = "$s names $($Settings[$s]), which docker does not know on this host ($($i.Err)): correct the setting to the name docker ps -a shows" }
      }
    }
  }
  [pscustomobject]@{ Ok = $true; Why = "the container named: $($Containers -join ', ')" }
}

function Get-Health {
  $engine = Invoke-Bounded $DockerExe @('version', '--format', '{{.Server.Version}}') 30
  $dbs = [ordered]@{}
  foreach ($name in $Databases.Keys) {
    $dbs[$name] = Invoke-Bounded $PgIsReady @('-h', 'localhost', '-p', "$($Databases[$name])", '-t', '5') 20
  }
  $down = @($dbs.Values | Where-Object { -not $_.Ok })
  [pscustomobject]@{ Engine = $engine; Databases = $dbs; Ok = ($engine.Ok -and $engine.Out -and $down.Count -eq 0) }
}

function Show-Health($h) {
  if ($h.Engine.Ok -and $h.Engine.Out) { $e = "answers, server $($h.Engine.Out)" }
  else { $e = "does not answer: $(($h.Engine.Err -split "`n")[-1])" }
  Write-Host "  engine              $e"
  foreach ($name in $h.Databases.Keys) {
    $r = $h.Databases[$name]
    if ($r.Ok) { $s = 'accepting connections' } else { $s = "NOT ready: $($r.Out) $($r.Err)".Trim() }
    Write-Host ("  {0,-19} {1}" -f "$name ($($Databases[$name]))", $s)
  }
}

if (([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host "ELEVATED. Run this from an ordinary PowerShell, as the user Docker Desktop belongs to." -ForegroundColor Red
  exit 1
}

# Dot-sourced by a test with PGDT_SS_FUNCTIONS_ONLY=1: define the functions and stop.
if ($env:PGDT_SS_FUNCTIONS_ONLY -eq '1') { return }

Write-Host "=== before ===" -ForegroundColor Cyan

$h = Get-Health
Show-Health $h
$named = Test-DatabaseNames $NameSettings $DockerExe ([bool]($h.Engine.Ok -and $h.Engine.Out))
if (-not $named.Ok) {
  Write-Host "`nREFUSING, nothing stopped: $($named.Why)" -ForegroundColor Red
  exit 3
}
if ($h.Ok -and -not $Force) {
  Write-Host "`nThe engine and the warehouse answer. Nothing changed." -ForegroundColor Green
  exit 0
}
if ($h.Engine.Ok -and $h.Engine.Out -and -not $Force) {
  Write-Host "`nThe engine answers, so this is not the socket defect. Nothing changed." -ForegroundColor Yellow
  Write-Host "Start the database containers instead:"
  Write-Host "    docker start $($Containers -join ' ')"
  Write-Host "Use -Force only if the engine itself misbehaves."
  exit 1
}
if ($h.Engine.Ok -and $h.Engine.Out) {
  Write-Host "`n=== -Force with a working engine: stopping the databases cleanly first ===" -ForegroundColor Cyan
  $stop = Stop-DatabasesCleanly $Containers $DockerExe
  if (-not $stop.Ok) {
    Write-Host "`nNOT going on: $($stop.Why)" -ForegroundColor Red
    Write-Host "Killing Docker now would kill Postgres mid-checkpoint. Look at 'docker logs $Warehouse --tail 50', wait, and ask."
    exit 1
  }
  Write-Host "  $($stop.Why)"
  $others = Stop-RunningContainers $DockerExe
  if (-not $others.Ok) {
    Write-Host "`nNOT going on: $($others.Why)" -ForegroundColor Red
    Write-Host "Killing Docker now would hard-kill what is still running. Look at 'docker ps', stop it, and ask."
    exit 1
  }
  Write-Host "  $($others.Why)"
}

Write-Host "`n=== 1. stop every Docker process ===" -ForegroundColor Cyan
Get-Process | Where-Object { $_.Name -match '^(Docker Desktop|com\.docker)' } |
  Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 8
$left = @(Get-Process | Where-Object { $_.Name -match '^(Docker Desktop|com\.docker)' } | ForEach-Object { $_.Name })
if ($left.Count) { Write-Host "  still running (a LocalSystem service is expected here): $($left -join ', ')" }
else { Write-Host "  none left" }

Write-Host "`n=== 2. shut the WSL VM down completely ===" -ForegroundColor Cyan
wsl --shutdown
Start-Sleep -Seconds 15
Write-Host "  done"

Write-Host "`n=== 3. move both socket directories aside (rename, never delete) ===" -ForegroundColor Cyan
$ts = Get-Date -Format 'HHmmss'
foreach ($dir in @("$env:LOCALAPPDATA\Docker\run", "$env:LOCALAPPDATA\docker-secrets-engine")) {
  if (Test-Path -LiteralPath $dir) {
    $leaf = Split-Path -Leaf $dir
    Rename-Item -LiteralPath $dir "$leaf.z-$ts" -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $dir) { Write-Host "  could NOT rename $dir" -ForegroundColor Yellow }
    else { Write-Host "  $dir -> $leaf.z-$ts" }
  } else {
    Write-Host "  $dir is not there (nothing to move)"
  }
}

Write-Host "`n=== 4. start Docker Desktop ===" -ForegroundColor Cyan
Start-Process $DesktopExe
$deadline = (Get-Date).AddSeconds($WaitSeconds)
do {
  Start-Sleep -Seconds 10
  $h = Get-Health
  $wait = [int]($deadline - (Get-Date)).TotalSeconds
  if (-not $h.Ok) { Write-Host "  waiting ($wait s left): engine $(if ($h.Engine.Ok) { 'up' } else { 'down' })" }
} until ($h.Ok -or (Get-Date) -gt $deadline)

Write-Host "`n=== after ===" -ForegroundColor Cyan
Show-Health $h
$ps = Invoke-Bounded $DockerExe @('ps', '--format', '{{.Names}}|{{.Status}}') 30
Write-Host "  docker ps:"
($ps.Out -split "`n") | ForEach-Object { if ($_) { Write-Host "    $_" } }
if ($h.Ok) {
  Write-Host "`nRecovered: the engine and the warehouse answer." -ForegroundColor Green
  exit 0
}
Write-Host "`nNOT recovered within $WaitSeconds s." -ForegroundColor Red
if ($h.Engine.Ok -and $h.Engine.Out) { Write-Host "The engine is up; start the containers: docker start $($Containers -join ' ')" }
Write-Host "Otherwise follow docs/runbook/docker_socket_recovery.md by hand. Never 'Reset to factory defaults'."
exit 1
