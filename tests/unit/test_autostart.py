"""The autostart decision: start what is cleanly not running, never a second copy, and judge the result by exit codes only.

2026-10-13 and 2026-10-17: the PGDT_StartOrchestration task ran `status_airflow.sh || start_airflow.sh`, and the status script answered 0 for
"cleanly not running", so after a WSL shutdown nothing was started. The wait then called a status line "running" whenever it did not contain the
words "not running", so a failing status counted as fine. The decision now lives in orchestration/wsl/autostart.sh and goes by the status
scripts' exit codes (--require-running: 0 healthy, 4 cleanly not running, 1 stray or beyond loopback, 3 nothing proved).

Most of these tests run the real shell scripts with bash: the decision against stub status and start scripts, and the two real status scripts
on a sandbox home with nothing running. Those skip where no POSIX bash is found. The two tests of the Windows startup script only read its
bytes, so they run on every runner.
"""
import hashlib
import os
import pathlib
import shutil
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
WSL = REPO / "orchestration" / "wsl"


def _bash():
    if os.name == "nt":
        for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
            if os.path.exists(p):
                return p
        return None                                  # the WSL launcher (System32\bash.exe) is not a POSIX bash for these paths
    return shutil.which("bash")


BASH = _bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")


def _posix(p):
    return pathlib.Path(p).as_posix()


def _stub_dir(tmp_path, airflow, mlflow):
    """Stub status and start scripts. A status script exits with the code in its .code file; a start script writes a marker and
    makes the matching status exit 0, as a real start would."""
    d = tmp_path / "stubs"
    d.mkdir()
    for name, code in (("airflow", airflow), ("mlflow", mlflow)):
        (d / f"{name}.code").write_text(str(code), encoding="utf-8")
        (d / f"status_{name}.sh").write_text(f'#!/usr/bin/env bash\n[ "$1" = "--require-running" ] || exit 99\nexit "$(cat "{_posix(d)}/{name}.code")"\n',
                                             encoding="utf-8", newline="\n")
        (d / f"start_{name}.sh").write_text(f'#!/usr/bin/env bash\necho started > "{_posix(d)}/{name}.started"\necho 0 > "{_posix(d)}/{name}.code"\n',
                                            encoding="utf-8", newline="\n")
    _systemctl(d, enabled=(), active=())
    return d


def _systemctl(d, enabled, active):
    """A stand-in for systemctl: `is-enabled --quiet <unit>` and `is-active --quiet <unit>` exit 0 for the units named, 1 for any other, so
    the tests never ask the real systemd of the host they run on (where the service account's units may well be enabled)."""
    cases = "".join(f'  "is-enabled --quiet {u}") exit 0 ;;\n' for u in enabled) + "".join(f'  "is-active --quiet {u}") exit 0 ;;\n' for u in active)
    (d / "systemctl").write_text(f'#!/usr/bin/env bash\ncase "$*" in\n{cases}  *) exit 1 ;;\nesac\n', encoding="utf-8", newline="\n")
    (d / "systemctl").chmod(0o755)


def _run_autostart(tmp_path, d):
    env = dict(os.environ, PGDT_WSL_DIR=_posix(d), PGDT_WAIT_SECONDS="2", PGDT_POLL_SECONDS="1", PGDT_AUTOSTART_OUT=_posix(tmp_path / "out"),
               PGDT_SYSTEMCTL=_posix(d / "systemctl"))
    r = subprocess.run([BASH, _posix(WSL / "autostart.sh")], capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, r.stdout


def _started(d, name):
    return (d / f"{name}.started").exists()


@needs_bash
def test_cleanly_not_running_is_started_and_the_wait_ends_ok_once_both_report_healthy(tmp_path):
    d = _stub_dir(tmp_path, airflow=4, mlflow=4)
    rc, out = _run_autostart(tmp_path, d)
    assert rc == 0 and "ok" in out
    assert _started(d, "airflow") and _started(d, "mlflow")                 # the 2026-10-17 failure: status said fine, so nothing started


@needs_bash
def test_a_healthy_component_is_left_alone(tmp_path):
    d = _stub_dir(tmp_path, airflow=0, mlflow=0)
    rc, out = _run_autostart(tmp_path, d)
    assert rc == 0 and not _started(d, "airflow") and not _started(d, "mlflow")


@needs_bash
def test_only_the_component_that_is_not_running_is_started(tmp_path):
    d = _stub_dir(tmp_path, airflow=0, mlflow=4)
    rc, _ = _run_autostart(tmp_path, d)
    assert rc == 0 and _started(d, "mlflow") and not _started(d, "airflow")


@needs_bash
@pytest.mark.parametrize("code", [1, 3])
def test_stray_processes_or_a_server_still_coming_up_never_get_a_second_copy_and_the_wait_fails_loudly(tmp_path, code):
    d = _stub_dir(tmp_path, airflow=code, mlflow=0)
    rc, out = _run_autostart(tmp_path, d)
    assert rc == 2 and not _started(d, "airflow")
    assert f"Airflow status exit {code}" in out                             # the reason is in the log line, not a bare "failed"


@needs_bash
def test_a_component_whose_system_unit_is_enabled_gets_no_personal_copy_and_is_judged_by_systemd(tmp_path):
    """After the cut-over to the service account pgdt, systemd runs Airflow as pgdt-airflow.service; the logon task's call must not start a
    personal copy beside it (the second would find the port taken), whatever the personal status script says."""
    d = _stub_dir(tmp_path, airflow=4, mlflow=4)
    _systemctl(d, enabled=["pgdt-airflow.service"], active=["pgdt-airflow.service"])
    rc, out = _run_autostart(tmp_path, d)
    assert rc == 0 and out.splitlines()[-1].startswith("ok"), out
    assert not _started(d, "airflow") and _started(d, "mlflow")
    assert "Airflow: the service account's system unit pgdt-airflow.service is enabled" in out
    _systemctl(d, enabled=["pgdt-airflow.service", "pgdt-mlflow.service"], active=["pgdt-mlflow.service"])
    rc, out = _run_autostart(tmp_path, d)
    assert rc == 2 and "Airflow status exit 3" in out                       # enabled but not active: the wait fails and says which


@needs_bash
def test_a_status_that_fails_with_other_words_is_not_taken_for_running(tmp_path):
    """The old wait matched 'not running' in the status text; a failing status saying anything else counted as fine."""
    d = _stub_dir(tmp_path, airflow=1, mlflow=1)
    (d / "status_airflow.sh").write_text('#!/usr/bin/env bash\necho "stop them by hand: kill -INT <pid>"\nexit 1\n', encoding="utf-8", newline="\n")
    rc, out = _run_autostart(tmp_path, d)
    assert rc == 2 and not out.splitlines()[-1].startswith("ok")


@needs_bash
@pytest.mark.parametrize("script, home_var", [("status_airflow.sh", "AIRFLOW_HOME"), ("status_mlflow.sh", "MLFLOW_HOME")])
def test_the_real_status_scripts_say_4_for_cleanly_not_running_only_with_the_flag(tmp_path, script, home_var):
    # The stray check is `pgrep -f`, which looks at every process of the host: status_mlflow.sh matches any "mlflow server", whatever its home. On a host where
    # the services really run (the WSL clone, at night) that is a stray, exit 1. A pgrep that finds nothing makes "cleanly not running" true wherever this runs.
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "pgrep").write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8", newline="\n")
    (stubs / "pgrep").chmod(0o755)
    env = dict(os.environ, **{home_var: _posix(tmp_path / "home"), "PATH": _posix(stubs) + os.pathsep + os.environ["PATH"]})
    plain = subprocess.run([BASH, _posix(WSL / script)], capture_output=True, text=True, env=env, timeout=60)
    flagged = subprocess.run([BASH, _posix(WSL / script), "--require-running"], capture_output=True, text=True, env=env, timeout=60)
    assert "not running" in plain.stdout and plain.returncode == 0           # unchanged for every existing caller
    assert "not running" in flagged.stdout and flagged.returncode == 4


def test_the_windows_script_only_calls_autostart_and_no_longer_decides_or_reads_status_text():
    text = (REPO / "governance" / "start_orchestration.ps1").read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "orchestration/wsl/autostart.sh" in code
    assert "-notmatch" not in code and "not running" not in code and "status_airflow" not in code and "||" not in code


def test_the_windows_script_is_the_one_pgdt_ops_pins():
    """pgdt-ops' orchestration/team_health.py runs the deployed copy only when its sha256 equals SCRIPT_SHA256["orchestration_down"]; this
    literal must equal that pin, over the LF bytes. A change to the script changes both, together (docs/runbook/airflow_wsl.md, Autostart)."""
    raw = (REPO / "governance" / "start_orchestration.ps1").read_bytes()
    digest = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()       # LF, as the pin is taken: a Windows checkout may hold CRLF
    assert digest == "7c8cce8cb250b04540e5541574096ebfb49ff90fe19d01c2d3a422822d0d0ab1"
