"""governance/start_lab_stack.ps1: EngineUp must answer False when the engine is absent, not throw.

On 2026-10-13, 10-17 and 10-31 the scheduled task PGDT_StartLabStack died at its first `docker info`: docker.exe wrote to stderr, Windows PowerShell 5.1
turned that into a terminating error under $ErrorActionPreference = 'Stop', and the recovery path below it never ran. These tests run the function in
the real powershell.exe with a stand-in for a dead engine, and prove the old one-liner fails the same harness (so the test bites). They need Windows
PowerShell and are skipped without it; the proof against a stopped Docker Desktop is the Task Scheduler run recorded in stack_status.log.
"""
import hashlib
import pathlib
import re
import shutil
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "governance" / "start_lab_stack.ps1"
INSTALLED = pathlib.Path.home() / "Workspace" / "lab_database" / "start_lab_stack.ps1"


def runs(argv):
    """Whether `argv` can actually run and say "ok". Finding powershell.exe on the PATH is not enough from WSL: a process started in an old Windows
    session (the Airflow worker) keeps a WSL_INTEROP socket that can go stale, and then powershell.exe prints "UtilAcceptVsock ... failed 110" and
    nothing else. On 2026-11-09 that failed four tests in the nightly while the same tests passed with a live socket."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and "ok" in r.stdout


def usable_powershell():
    found = shutil.which("powershell.exe") or shutil.which("powershell")
    return found if found and runs([found, "-NoProfile", "-NonInteractive", "-Command", "Write-Output ok"]) else None


POWERSHELL = usable_powershell()
OLD_ENGINE_UP = "function EngineUp { & $docker info *> $null; return ($LASTEXITCODE -eq 0) }"


def engine_up_source():
    text = SCRIPT.read_text(encoding="ascii")
    m = re.search(r"^function EngineUp \{.*?^\}", text, re.S | re.M)
    assert m, "governance/start_lab_stack.ps1 has no multi-line EngineUp function"
    return m.group(0)


def run_with_dead_engine(tmp_path, function_source):
    """Run `function_source`, then call EngineUp, under 'Stop' with a $docker that writes to stderr and exits 1 (PowerShell given a command it does not know)."""
    harness = tmp_path / "harness.ps1"
    harness.write_text(
        "$ErrorActionPreference = 'Stop'\n"
        "trap { Write-Output ('THREW: ' + $_.Exception.Message); exit 9 }\n"
        f"$docker = '{POWERSHELL}'\n"
        f"{function_source}\n"
        "$up = EngineUp\n"
        "Write-Output ('RESULT: ' + $up)\n", encoding="ascii")
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                          capture_output=True, text=True, timeout=120)


needs_powershell = pytest.mark.skipif(not POWERSHELL, reason="Windows PowerShell is not available, or cannot run from here (a stale WSL interop socket)")


def test_script_is_ascii_so_5_1_reads_it_as_it_was_written():
    assert all(b < 128 for b in SCRIPT.read_bytes())


@needs_powershell
def test_engine_up_is_false_not_an_error_when_the_engine_is_absent(tmp_path):
    r = run_with_dead_engine(tmp_path, engine_up_source())
    assert r.returncode == 0 and "RESULT: False" in r.stdout, (r.stdout, r.stderr)


@needs_powershell
def test_the_old_one_liner_throws_in_the_same_harness(tmp_path):
    r = run_with_dead_engine(tmp_path, OLD_ENGINE_UP)
    assert r.returncode == 9 and "THREW" in r.stdout, (r.stdout, r.stderr)


def test_engine_up_bounds_the_wait_for_a_hung_daemon():
    assert "WaitForExit(" in engine_up_source()


@pytest.mark.skipif(not INSTALLED.exists(), reason="the installed copy exists only on the Windows host")
def test_installed_copy_matches_the_repository_copy():
    def digest(p):
        return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert digest(INSTALLED) == digest(SCRIPT)


OLD_HEALTH_LINE = "$h = (& $docker inspect -f '{{.State.Health.Status}}' pgdt-db 2>$null)"


def function_source(name):
    m = re.search(rf"^function {name}\b.*?^\}}", SCRIPT.read_text(encoding="ascii"), re.S | re.M)
    assert m, f"governance/start_lab_stack.ps1 has no function {name}"
    return m.group(0)


def run_health_probe(tmp_path, probe):
    """Run `probe` under 'Stop' with $docker a stand-in that writes to stderr and exits 1, as docker inspect does while the engine is starting."""
    harness = tmp_path / "health_harness.ps1"
    harness.write_text(
        "$ErrorActionPreference = 'Stop'\n"
        "trap { Write-Output ('THREW: ' + $_.Exception.Message); exit 9 }\n"
        f"$docker = '{POWERSHELL}'\n"
        f"{function_source('ContainerHealth')}\n"
        f"{probe}\n", encoding="ascii")
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                          capture_output=True, text=True, timeout=120)


@needs_powershell
def test_container_health_is_null_not_an_error_when_inspect_writes_to_stderr(tmp_path):
    r = run_health_probe(tmp_path, "$h = ContainerHealth 'pgdt-db'\nWrite-Output ('RESULT: [' + $h + '] null=' + ($null -eq $h))")
    assert r.returncode == 0 and "RESULT: [] null=True" in r.stdout, (r.stdout, r.stderr)


@needs_powershell
def test_the_old_inspect_line_throws_in_the_same_harness(tmp_path):
    r = run_health_probe(tmp_path, f"{OLD_HEALTH_LINE}\nWrite-Output 'RESULT: survived'")
    assert r.returncode == 9 and "THREW" in r.stdout, (r.stdout, r.stderr)


def test_container_health_is_bounded_and_the_loop_uses_it():
    text = SCRIPT.read_text(encoding="ascii")
    assert "WaitForExit(" in function_source("ContainerHealth")
    assert OLD_HEALTH_LINE not in text and "$h = ContainerHealth $db" in text and "PGDT_DB_CONTAINER_NAME" in text
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    assert not re.search(r"&\s*\$docker\b", code), "a native docker call is back on the PowerShell pipeline"


def test_a_command_that_prints_nothing_or_fails_does_not_count_as_a_powershell_that_runs():
    import sys
    assert runs([sys.executable, "-c", "print('ok')"]) is True
    assert runs([sys.executable, "-c", "import sys; sys.stderr.write('UtilAcceptVsock failed 110'); sys.exit(1)"]) is False
    assert runs([sys.executable, "-c", "pass"]) is False          # exit 0 with no output: the interop case
    assert runs(["/no/such/powershell"]) is False
