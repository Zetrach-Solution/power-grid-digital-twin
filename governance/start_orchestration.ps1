# Start PGDT's Airflow and MLflow inside WSL2 Ubuntu at logon (project lead approved 2026-10-06).
# Registered as the scheduled task PGDT_StartOrchestration. The reference copy is this file; the copy the task runs is
# lab_database\start_orchestration.ps1, and if they differ this one is the intended one (docs/runbook/airflow_wsl.md).
#
# The decision is not made here. It is made in Ubuntu by orchestration/wsl/autostart.sh, which asks each status script
# (--require-running) and starts only what is cleanly not running, then waits up to five minutes for both to be running
# and healthy (exit 0), or says why not (exit 2). The old text-matching of "not running" and the `status || start` line,
# which never started anything after a WSL shutdown (2026-10-13, 2026-10-17), are gone. Both servers listen on 127.0.0.1
# only, and their own start scripts check every socket and stop if one is not on loopback.
# Log: lab_database\orchestration_status.log
$ErrorActionPreference = 'Continue'
$log = [IO.Path]::Combine($PSScriptRoot, 'orchestration_status.log')
function Say($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Out-File -FilePath $log -Append -Encoding utf8 }
trap { Say "error: $_"; exit 1 }

$distro = 'Ubuntu-24.04'
$wsl = [IO.Path]::Combine($env:SystemRoot, 'System32', 'wsl.exe')
Say "start: autostart.sh in $distro"

& $wsl -d $distro --cd '~' -- bash -lc 'bash ~/pgdt/repo/orchestration/wsl/autostart.sh' 2>&1 | ForEach-Object { Say "  $_" }
$code = $LASTEXITCODE
if ($code -eq 0) { Say "ok"; exit 0 }
Say "not both running and healthy (autostart.sh exit $code)"
exit 2
