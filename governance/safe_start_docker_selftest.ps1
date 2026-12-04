# Self-test of Stop-DatabasesCleanly in governance/safe_start_docker.ps1: the stop result must gate the kill.
#
# Runs throwaway containers (python:3.12-slim, no network, removed at the end), never the warehouse or
# the frozen baseline, and fails (exit 1) unless every case behaves as the recovery script needs:
#   A  a container that shuts down on SIGTERM and says so          -> Ok
#   B  a container that ignores SIGTERM and is killed at the grace  -> NOT Ok (stopped, but no shutdown line)
#   C  nothing running                                              -> Ok (nothing to stop)
#   D  a stop that outlasts its bound (the docker CLI is killed)    -> NOT Ok
#   E  one clean container and one deaf one                         -> NOT Ok, and the reason names the deaf one
#   F  the container state cannot be read                           -> NOT Ok (an unreadable state is not "not running")
# Cases A to E use throwaway containers; F uses no container at all. Not part of CI (it needs Docker Desktop and the python:3.12-slim image): run it by hand after changing
# the function.      powershell -ExecutionPolicy Bypass -File governance\safe_start_docker_selftest.ps1
# ASCII only (Windows PowerShell 5.1 reads a BOM-less .ps1 as the ANSI codepage).

$ErrorActionPreference = 'Continue'
$env:PGDT_SS_FUNCTIONS_ONLY = '1'
. (Join-Path $PSScriptRoot 'safe_start_docker.ps1')
$img = 'python:3.12-slim'
$docker = $DockerExe
function Start-Probe($name, $code) {
  & $docker rm -f $name *> $null
  & $docker run -d --name $name --entrypoint python $img -c $code *> $null
  if ((& $docker inspect -f '{{.State.Running}}' $name) -ne 'true') { throw "probe container $name did not start" }
}
$ok   = "import signal,sys,time; signal.signal(signal.SIGTERM, lambda *a: (print('database system is shut down', flush=True), sys.exit(0))); time.sleep(1000)"
$deaf = "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(1000)"
$slow = "import signal,sys,time; signal.signal(signal.SIGTERM, lambda *a: (time.sleep(6), print('database system is shut down', flush=True), sys.exit(0))); time.sleep(1000)"
$failures = @()
function Expect([string]$case, [bool]$want, $got, [string]$mustMention = '') {
  $mentions = ($mustMention -eq '') -or ($got.Why -like "*$mustMention*")
  $pass = ($got.Ok -eq $want) -and $mentions
  Write-Output ("{0} {1}: Ok={2} ({3})" -f $(if ($pass) { 'pass' } else { 'FAIL' }), $case, $got.Ok, $got.Why)
  if (-not $pass) { $script:failures += $case }
}
try {
  Start-Probe 'pgdt_ss_a' $ok;  Start-Sleep -Seconds 2
  Expect 'A clean stop' $true (Stop-DatabasesCleanly @('pgdt_ss_a') $docker 20 60)

  Start-Probe 'pgdt_ss_b' $deaf; Start-Sleep -Seconds 2
  Expect 'B killed at the grace' $false (Stop-DatabasesCleanly @('pgdt_ss_b') $docker 2 60) 'shut down'

  Expect 'C nothing running' $true (Stop-DatabasesCleanly @('pgdt_ss_nonexistent') $docker 5 30)

  Start-Probe 'pgdt_ss_d' $slow; Start-Sleep -Seconds 2
  Expect 'D stop outlasts the bound' $false (Stop-DatabasesCleanly @('pgdt_ss_d') $docker 30 2) 'did not complete'

  Start-Probe 'pgdt_ss_e1' $ok; Start-Probe 'pgdt_ss_e2' $deaf; Start-Sleep -Seconds 2
  Expect 'E one deaf container' $false (Stop-DatabasesCleanly @('pgdt_ss_e1', 'pgdt_ss_e2') $docker 2 60) 'pgdt_ss_e2'

  # F  the container state cannot be read (the docker CLI fails with an error that is not "no such
  #    container"; cmd.exe stands in for a docker that answers with an error)  -> NOT Ok, "could not be read"
  Expect 'F unreadable state' $false (Stop-DatabasesCleanly @('pgdt-db') (Join-Path $env:SystemRoot 'System32\cmd.exe') 5 30) 'could not be read'
}
finally {
  foreach ($n in 'pgdt_ss_a', 'pgdt_ss_b', 'pgdt_ss_d', 'pgdt_ss_e1', 'pgdt_ss_e2') { & $docker rm -f $n *> $null }
}
if ($failures.Count) { Write-Output ("SELF-TEST FAILED: " + ($failures -join ', ')); exit 1 }
Write-Output 'self-test passed: the stop result gates the kill in all six cases'
