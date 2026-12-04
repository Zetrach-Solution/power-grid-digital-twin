<#
Bring the lab database stack up after a Windows restart, and say plainly whether it worked.

Why this exists. An unclean shutdown leaves Docker Desktop's AF_UNIX socket endpoints
behind as zero-byte reparse points that Windows can no longer resolve -- they cannot be
renamed or deleted. On the next start Docker tries to rename each one to *.stale, fails,
and the backend crashes with "The file cannot be accessed by the system". By 2026-10-06
this had happened more than a dozen times, each fixed by hand by moving a directory aside.
Docker's own AutoStart is off, so after a restart nothing came back -- and the 02:00 backup
then failed silently because the database was down.

What it does:
  1. If the engine already answers, do nothing.
  2. If Docker Desktop is running, wait for it. "Not answering yet" is not "broken": it may
     still be booting, and killing it mid-boot would itself leave fresh dead sockets. Only a
     crash recorded in the backend log since that process started sends it to recovery.
  3. Recovery (Docker not running, or crashed): stop it, then under %LOCALAPPDATA% find every
     directory whose name contains "docker" and that holds ONLY zero-byte reparse points
     (socket endpoints, nothing of value) and move it aside as <name>.stale-<timestamp>.
     It never deletes. A directory that also holds a real file is left alone and reported.
     Directories whose name already carries a dotted suffix (run.stale-*, run.q-*, ...) are
     quarantine copies from earlier recoveries and are skipped, or every boot would rename
     them again. The rule is derived from what is on disk rather than from a list of known
     paths, because a list is exactly what missed docker-secrets-engine.
  4. Start Docker Desktop, wait for the engine, fail fast if the backend logs a crash.
  5. Wait for the warehouse container to report healthy: by the name the host setting PGDT_DB_CONTAINER_NAME gives it in the
     host env file ($env:PGDT_HOST_ENV, or .config\pgdt\host.env in the user profile), read as dt/paths.py reads that file; pgdt-db
     when it is unset.
  6. Append one line to stack_status.log, beside this script, either way.

It never touches the data disk (Docker\wsl\disk\docker_data.vhdx) and never resets Docker.
Source of truth: governance/start_lab_stack.ps1 in the PGDT repository; the installed copy
(lab_database/start_lab_stack.ps1 beside the data, run by the task PGDT_StartLabStack) must match it byte for byte.
#>
$ErrorActionPreference = 'Stop'
$logDir = Split-Path -Parent $PSCommandPath   # the log lives beside the script, in the same directory as backup.ps1
$status = Join-Path $logDir 'stack_status.log'
# A failure before the first log line would leave no trace -- the silent failure this script
# exists to end. So any terminating error is written to the log before the script exits.
trap { Add-Content -Path $status -Encoding utf8 -Value ("{0}  FAIL script error at line {1}: {2}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $_.InvocationInfo.ScriptLineNumber, $_.Exception.Message); exit 9 }
# Resolve docker.exe by path: a scheduled task's PATH is not guaranteed to match a shell's.
$docker = [IO.Path]::Combine($env:ProgramFiles, 'Docker', 'Docker', 'resources', 'bin', 'docker.exe')
if (-not (Test-Path $docker)) { $docker = (Get-Command docker -ErrorAction Stop).Source }
$self = (Get-FileHash -Algorithm SHA256 -LiteralPath $PSCommandPath).Hash.Substring(0,12)
function Say($m) { $line = "{0}  [{1}] {2}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $self, $m; Add-Content -Path $status -Value $line -Encoding utf8; Write-Output $line }
# docker.exe writes to stderr when the engine is absent. Under $ErrorActionPreference = 'Stop' Windows PowerShell 5.1 turns
# that stderr line into a terminating error, so the script died here on 2026-10-13, 10-17 and 10-31 and never reached recovery.
# This runs docker as a plain process: only its exit code counts, and a daemon that hangs is killed after 30 s (by pid) instead of waited for.
function EngineUp {
  try {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $docker; $psi.Arguments = 'info'
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $null = $p.StandardOutput.ReadToEndAsync(); $null = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit(30000)) { try { $p.Kill() } catch {}; return $false }
    return ($p.ExitCode -eq 0)
  } catch { return $false }
}
# The same rule for `docker inspect`: `& $docker inspect ... 2>$null` redirects native stderr, which under 'Stop' ends the script through trap
# instead of retrying the health loop. Plain process, exit code and stdout only, 30 s limit; $null for anything but a clean answer.
function ContainerHealth($name) {
  try {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $docker; $psi.Arguments = 'inspect -f {{.State.Health.Status}} ' + $name
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $out = $p.StandardOutput.ReadToEndAsync(); $null = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit(30000)) { try { $p.Kill() } catch {}; return $null }
    if ($p.ExitCode -ne 0) { return $null }
    return $out.Result.Trim()
  } catch { return $null }
}
$desktopExe = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
$backendLog = Join-Path $env:LOCALAPPDATA 'Docker\log\host\com.docker.backend.exe.log'
function CrashSince([datetime]$since) {
  if (-not (Test-Path $backendLog)) { return $null }
  $s = $since.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
  Get-Content $backendLog -Tail 600 -ErrorAction SilentlyContinue |
    Where-Object { $_ -match 'backend crashed' -and $_.Length -gt 20 -and $_.Substring(1,19) -ge $s } | Select-Object -Last 1
}
function WaitEngine([datetime]$since, [int]$minutes) {
  $deadline = (Get-Date).AddMinutes($minutes)
  while ((Get-Date) -lt $deadline) {
    if (EngineUp) { return 'up' }
    $c = CrashSince $since; if ($c) { return "crash: " + $c.Substring(0,[Math]::Min(300,$c.Length)) }
    Start-Sleep -Seconds 4
  }
  return 'timeout'
}

if (EngineUp) { Say 'OK   engine already up; nothing to do'; exit 0 }

$needRecovery = $true
$running = Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue | Sort-Object StartTime | Select-Object -First 1
if ($running) {
  $r = WaitEngine $running.StartTime 4
  if ($r -eq 'up') { $needRecovery = $false }
  elseif ($r -like 'crash:*') { Say "recovering: Docker Desktop was running but its backend $r" }
  else { Say 'FAIL Docker Desktop is running but the engine did not answer in 4 minutes and no crash was logged; left it alone for a person to look at'; exit 1 }
}

if ($needRecovery) {
  Get-Process -Name 'Docker Desktop','com.docker.backend','com.docker.build' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 2
  $ts = Get-Date -Format 'yyyyMMdd-HHmmss'
  Get-ChildItem -LiteralPath $env:LOCALAPPDATA -Directory -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match 'docker' -and $_.Name -notmatch '\.' } |
    ForEach-Object { $_; Get-ChildItem -LiteralPath $_.FullName -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch '\.' } } |
    ForEach-Object {
      $files = @(Get-ChildItem -LiteralPath $_.FullName -File -Force -ErrorAction SilentlyContinue)
      if ($files.Count -eq 0) { return }
      $sockets = @($files | Where-Object { $_.Attributes -match 'ReparsePoint' -and $_.Length -eq 0 })
      if ($sockets.Count -eq 0) { return }
      if ($sockets.Count -ne $files.Count) { Say "WARN left alone (holds real files beside sockets): $($_.FullName)"; return }
      $new = $_.Name + '.stale-' + $ts
      try { Rename-Item -LiteralPath $_.FullName -NewName $new; Say "moved aside: $($_.FullName) -> $new ($($sockets.Count) dead sockets)" }
      catch { Say "FAIL could not move $($_.FullName): $($_.Exception.Message)" }
    }
  $launched = Get-Date
  Start-Process -FilePath $desktopExe
  $r = WaitEngine $launched 6
  if ($r -ne 'up') { Say "FAIL after recovery, engine $r"; exit 2 }
}

$deadline = (Get-Date).AddMinutes(4)
# The warehouse container's name on this host (conf/deploy/host.env.template). The environment first, then the host env file, as dt/paths.py
# reads them; this copy runs beside the data, outside any checkout, so it reads the file itself. pgdt-db when neither sets it.
$hostEnv = if ($env:PGDT_HOST_ENV) { $env:PGDT_HOST_ENV } else { Join-Path $env:USERPROFILE '.config\pgdt\host.env' }
$db = $env:PGDT_DB_CONTAINER_NAME
if (-not $db -and (Test-Path -LiteralPath $hostEnv)) {
  foreach ($line in [IO.File]::ReadAllLines($hostEnv)) {
    if ($line.Trim().TrimStart([char]0xFEFF) -cmatch '^PGDT_DB_CONTAINER_NAME=(.*)$') { $v = ($Matches[1] -split '\s#', 2)[0].Trim(); if ($v) { $db = $v } }
  }
}
if (-not $db) { $db = 'pgdt-db' }
do { $h = ContainerHealth $db; if ($h -eq 'healthy') { break }; Start-Sleep -Seconds 4 } while ((Get-Date) -lt $deadline)
if ($h -ne 'healthy') { Say "FAIL $db not healthy (status: $h)"; exit 3 }
Say $(if ($needRecovery) { "OK   recovered: engine up and $db healthy" } else { "OK   engine came up on its own and $db is healthy" })
exit 0
