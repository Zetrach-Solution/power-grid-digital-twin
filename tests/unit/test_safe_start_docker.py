"""governance/safe_start_docker.ps1: the stop result must gate the kill (the review of Zetrach-Solution/power-grid-dt-history#163).

The recovery script's -Force path stops the databases before it kills Docker Desktop and shuts WSL down.
If that stop failed or did not finish, going on would be the hard kill the stop exists to prevent. The
behaviour is proved by governance/safe_start_docker_selftest.ps1 (needs Docker, run by hand); these static
tests keep the wiring from being undone: the stop's result is read, and a failure exits before step 1.
"""
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]
SRC = (REPO / "governance" / "safe_start_docker.ps1").read_text(encoding="utf-8")


def test_the_file_is_ascii_and_has_no_control_characters():
    data = (REPO / "governance" / "safe_start_docker.ps1").read_bytes()
    assert all(b < 128 for b in data)
    assert not [b for b in data if b < 32 and b not in (9, 10, 13)]


def test_a_failed_or_unfinished_stop_exits_before_step_1_kills_docker():
    i = SRC.index("$stop = Stop-DatabasesCleanly")
    j = SRC.index("=== 1. stop every Docker process")
    block = SRC[i:j]
    assert "if (-not $stop.Ok)" in block and re.search(r"exit\s+1", block)
    assert block.index("exit 1") < len(block)           # inside the span before step 1


def test_every_other_running_container_is_stopped_with_its_grace_before_step_1():
    """No database on the host is hard-killed by step 1, named here or not: after the warehouse, every container `docker ps -q` lists is
    stopped with `docker stop --time`, and a stop that failed, or containers still running after it, exit before step 1."""
    f = SRC[SRC.index("function Stop-RunningContainers"):SRC.index("function Test-DatabaseNames")]
    assert "@('ps', '-q')" in f and "'stop', '--time', \"$GraceSec\"" in f and "GraceSec = 60" in f
    assert "if (-not $r.Ok)" in f and "if (-not ($after.Ok -and -not $after.Out))" in f
    i = SRC.index("$stop = Stop-DatabasesCleanly")
    j = SRC.index("=== 1. stop every Docker process")
    block = SRC[i:j]
    call = block.index("$others = Stop-RunningContainers $DockerExe")
    assert "if (-not $others.Ok)" in block[call:] and re.search(r"exit\s+1", block[call:])


def test_the_function_reads_every_result_it_depends_on():
    f = SRC[SRC.index("function Stop-DatabasesCleanly"):SRC.index("function Get-Health")]
    assert "if (-not $c.Ok)" in f                       # a failed CHECKPOINT stops it
    assert "if (-not $r.Ok)" in f                       # a stop that did not complete stops it
    assert "State.Running" in f and "-eq 'false'" in f  # the container is really stopped
    assert "database system is shut down" in f          # and the log says so
    assert "'-t', \"$GraceSec\"" in f and "GraceSec = 900" in f


def test_the_old_unchecked_stop_is_gone():
    assert "'stop', '-t', '60'" not in SRC
    assert "Write-Host \"  docker stop: $($r.Out) $($r.Err)\".TrimEnd()\n}\n\nWrite-Host" not in SRC


def test_there_is_a_functions_only_entry_for_the_self_test():
    assert "PGDT_SS_FUNCTIONS_ONLY" in SRC
    assert SRC.index("PGDT_SS_FUNCTIONS_ONLY") < SRC.index("$h = Get-Health")


def test_the_container_names_come_from_the_host_settings_with_no_default():
    """A guessed default named no container: Stop-DatabasesCleanly found nothing to stop and -Force killed Docker with the warehouse up."""
    top = SRC[:SRC.index("function Invoke-Bounded")]
    assert "Get-HostSetting 'PGDT_DB_CONTAINER_NAME'" in top
    assert "'pgdt-db' }" not in top and "$Warehouse = 'pgdt-db'" not in SRC          # no fallback name
    assert "if (-not (Test-Path -LiteralPath $py)) { return $null }" in top and "if ($LASTEXITCODE -ne 0) { return $null }" in top


def test_unresolved_or_unknown_names_refuse_before_anything_is_stopped():
    f = SRC[SRC.index("function Test-DatabaseNames"):SRC.index("function Get-Health")]
    assert "if (-not $Settings[$s])" in f and "does not resolve" in f                 # each setting, by name
    assert "'inspect'" in f and "if (-not $i.Ok)" in f and "docker does not know" in f   # each named container, when the engine answers
    assert "if ($EngineUp)" in f
    main = SRC[SRC.index("$h = Get-Health\nShow-Health $h"):]
    call = main.index("$named = Test-DatabaseNames $NameSettings")
    refuse = main[call:main.index("if ($h.Ok -and -not $Force)")]
    assert "if (-not $named.Ok)" in refuse and re.search(r"exit\s+3", refuse)
    for later in ("Stop-DatabasesCleanly $Containers", "=== 1. stop every Docker process", "wsl --shutdown", "Start-Process $DesktopExe"):
        assert call < main.index(later), later                                      # the refusal comes before every stop


def test_an_unreadable_container_state_is_not_treated_as_not_running():
    f = SRC[SRC.index("function Stop-DatabasesCleanly"):SRC.index("function Get-Health")]
    first_loop = f[:f.index("if ($running.Count -eq 0)")]
    assert "state of $n could not be read" in first_loop       # the first loop refuses, as the second one does
    assert "No such object" in first_loop                        # only a container that does not exist is skipped
    assert "return [pscustomobject]@{ Ok = $false" in first_loop
