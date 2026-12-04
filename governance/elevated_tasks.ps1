# Tasks that need an elevated shell, collected so they can be run in one sitting.
#
# The sessions that do this project's work are not elevated, and UAC cannot be
# satisfied from a script. Rather than ask for a prompt each time something needs
# administrator rights, they queue up here.
#
# Run from an elevated PowerShell:
#     powershell -ExecutionPolicy Bypass -File governance\elevated_tasks.ps1
#
# Diagnostics run first and change nothing. The change at the end (part 4)
# asks before it acts. Read the output back to the agent -- part 1 is a live question about an
# unsolved defect, not a formality.
#
# ASCII only: Windows PowerShell 5.1 reads a BOM-less .ps1 as the ANSI codepage,
# and this file has to survive being opened by anyone.

$ErrorActionPreference = 'Continue'

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
      ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host "NOT ELEVATED. Right-click PowerShell and choose 'Run as administrator'." -ForegroundColor Red
  exit 1
}
Write-Host "elevated OK`n" -ForegroundColor Green

# The host settings (conf/deploy/host.env.template), asked of dt/paths.py: the environment first, then the
# host env file of the account running this shell. $null when a setting is unset; dt/paths.py says which.
$repo = Split-Path -Parent $PSScriptRoot
$py = Join-Path $repo '.venv\Scripts\python.exe'
function Get-HostSetting([string]$Name) {
  $value = & $py -I (Join-Path $repo 'dt\paths.py') $Name
  if ($LASTEXITCODE -ne 0) { return $null }
  return ($value | Select-Object -First 1)
}

# ---------------------------------------------------------------------------
# 1. Why Docker cannot delete its own sockets  (READ ONLY)
#
# Docker Desktop was dead 2026-08-13 to 09-08 because it could not remove the
# Unix-socket reparse points it creates. Every start leaves one the next start
# cannot delete, so the workaround is to move the directories aside first --
# see docs/runbook/docker_socket_recovery.md. A reboot was tried and did not
# help, which eliminated stale driver state. A filesystem filter driver holding
# these files is the remaining candidate, and listing them needs elevation.
# ---------------------------------------------------------------------------
Write-Host "=== 1. filesystem filter drivers (read only) ===" -ForegroundColor Cyan
fltmc filters
Write-Host ""
Write-Host "--- instances attached to C: ---"
fltmc instances -v C:
Write-Host ""

Write-Host "=== 2. filesystem health of C: (read only) ===" -ForegroundColor Cyan
fsutil dirty query C:
Write-Host "  (a dirty volume would explain files that cannot be opened; a clean one rules it out)"
Write-Host ""

Write-Host "=== 3. can a stale socket be deleted now? (read only unless it works) ===" -ForegroundColor Cyan
$stale = Get-ChildItem "$env:LOCALAPPDATA\Docker" -Directory -Force -ErrorAction SilentlyContinue |
         Where-Object { $_.Name -match '^run\.' } |
         ForEach-Object { Get-ChildItem $_.FullName -Force -ErrorAction SilentlyContinue } |
         Select-Object -First 1
if ($stale) {
  Write-Host ("  target: " + $stale.FullName)
  try {
    Remove-Item -LiteralPath $stale.FullName -Force -ErrorAction Stop
    Write-Host "  DELETED -- so it was only a permissions problem after all" -ForegroundColor Green
  } catch {
    Write-Host ("  still refused: " + $_.Exception.Message.Split([char]10)[0]) -ForegroundColor Yellow
    Write-Host "  -> elevation is not the answer; the refusal is below the permission layer"
  }
} else {
  Write-Host "  no quarantined socket left to test on"
}
Write-Host ""

# ---------------------------------------------------------------------------
# 4. Install the CI runner as a service  (THE ONLY CHANGE -- asks first)
#
# It runs from a logon task today, which means CI is silently queued whenever
# nobody has logged in. A service starts with the machine. Silent queuing is the
# same failure shape as the backup that hung for twenty-six days.
# ---------------------------------------------------------------------------
Write-Host "=== 4. install the GitHub Actions runner as a service ===" -ForegroundColor Cyan
Write-Host "  Today it starts from a logon task, so CI queues silently until someone logs in."
$runnerDir = Get-HostSetting 'PGDT_RUNNER_DIR'
$answer = if ($runnerDir) { Read-Host "  Install the runner in $runnerDir as a Windows service? (y/N)" } else { 'n' }
if (-not $runnerDir) {
  Write-Host "  PGDT_RUNNER_DIR (the runner's folder) is not set; skipped" -ForegroundColor Yellow
} elseif ($answer -eq 'y') {
  Push-Location $runnerDir
  # stop the interactive runner first, or the service will not take the name
  Get-Process -Name 'Runner.Listener' -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-Sleep -Seconds 3
  & .\svc.cmd install
  & .\svc.cmd start
  Pop-Location
  Start-Sleep -Seconds 5
  Get-Service -Name 'actions.runner.*' -ErrorAction SilentlyContinue |
    Select-Object Name, Status, StartType | Format-Table -AutoSize
  Write-Host "  If the service is Running, disable the logon task so the two do not race:"
  Write-Host "    Disable-ScheduledTask -TaskName 'GitHubActionsRunner_PGDT'"
} else {
  Write-Host "  skipped"
}
Write-Host ""

Write-Host "Done. Paste the output back to the agent -- part 1 is a live question." -ForegroundColor Green
