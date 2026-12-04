"""The development environment in WSL (RUNBOOK, "Development environment (WSL)"): install_linux_env.sh --dev and the project lead's
root script install_dev_prereqs_root.sh, with its --service-account part (RUNBOOK, "The service account pgdt"). Neither is run for real
here, since each changes a Linux account; these tests read their bytes, as the tests of the Windows startup script in test_autostart.py
do, and run the service account part's dry run against stand-ins for id and getent, and for the host's files under PGDT_HOST_ROOT, so that
the dry run answers alike in CI, on Windows and as the account pgdt on the host where it exists (its first scheduled run, 2026-12-02).
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import textwrap

import pytest
from bash_support import usable_bash

BASH = usable_bash()
REPO = pathlib.Path(__file__).resolve().parents[2]
WSL = REPO / "orchestration" / "wsl"
DEV = (WSL / "install_linux_env.sh").read_text(encoding="utf-8")
ROOT = (WSL / "install_dev_prereqs_root.sh").read_text(encoding="utf-8")


def _code(text):
    """The lines a shell runs: comments and here-document bodies (printed text) left out."""
    out, end = [], None
    for line in text.splitlines():
        if end is not None:
            end = None if line.strip() == end else end
            continue
        if line.lstrip().startswith("#"):
            continue
        out.append(line)
        m = re.search(r"<<-?\s*'?(\w+)'?", line)
        if m:
            end = m.group(1)
    return out


def test_dev_is_a_mode_of_the_one_installer_and_refuses_root_before_anything():
    code = "\n".join(_code(DEV))
    assert "--dev) mode=dev ;;" in code and "[--env | --dev]" in code
    assert code.index('if [ "$(id -u)" = 0 ]; then') < code.index('if [ "$mode" = dev ]; then')
    assert not any(re.search(r"(^|[;&|(]\s*)sudo\b", line.strip()) for line in _code(DEV))


def test_the_dev_checkout_is_lf_and_its_origin_is_github():
    code = "\n".join(_code(DEV))
    assert code.count("-c core.autocrlf=false -c core.eol=lf") == 2          # both clone routes
    assert 'git -C "$DEV" config core.autocrlf false' in code and 'git -C "$DEV" config core.eol lf' in code
    assert 'remote set-url origin "$GITHUB_URL"' in code
    assert "GITHUB_URL=https://github.com/Zetrach-Solution/power-grid-digital-twin.git" in code


def test_the_key_is_handed_to_as_app_by_path_and_never_shown():
    lines = _code(DEV)
    assert not any(re.search(r"\bset\s+(-\w*x|-o\s+xtrace)", line) for line in lines)
    shown = re.compile(r"\b(echo|printf|cat|head|tail|less|more|od|xxd|base64|cp|tee|grep)\b")
    value = re.compile(r"\$\{?(key|PGDT_APP_KEY)\b")
    assert not [line for line in lines if value.search(line) and shown.search(line)]
    clone = next(i for i, line in enumerate(lines) if "governance/as_app.py" in line)
    assert lines[clone].lstrip().startswith('PGDT_APP_KEY="$key" python3 -I ')
    assert 'git clone --branch main -c core.autocrlf=false -c core.eol=lf "$GITHUB_URL" "$DEV"' in lines[clone + 1]
    assert 'wslpath -u "$key"' in "\n".join(lines)                           # a Windows path in PGDT_APP_KEY is translated


def test_the_node_gate_agrees_with_web():
    engines = json.loads((REPO / "web" / "package.json").read_text(encoding="utf-8"))["engines"]["node"]
    assert engines == ">=24.16.0 <25"
    assert "NODE_MAJOR=24" in DEV and "NODE_MINOR=16" in DEV
    assert (REPO / "web" / ".nvmrc").read_text(encoding="utf-8").strip().startswith("24.")
    assert "node_24.x" in ROOT


def test_the_hook_finds_python():
    hooks = json.loads((REPO / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert all(h["command"].startswith("python ") for entry in hooks for h in entry["hooks"])
    assert 'ln -s "${py3:-$(command -v python3)}" "$HOME/.local/bin/python"' in DEV


def _dev_block():
    code = "\n".join(_code(DEV))
    start = code.index('if [ "$mode" = dev ]; then')
    return code[start:code.index("\nfi\n", start)]


def test_dev_links_the_pinned_uv_onto_path_once():
    """Gap of the first WSL session: uv lived in $PGDT_HOME/tools/bin alone, so CLAUDE.md's `uv venv` found nothing."""
    assert 'UV="$PGDT_HOME/tools/bin/uv"' in DEV
    dev = _dev_block()
    link = [line.strip() for line in dev.splitlines() if 'ln -s "$UV" "$HOME/.local/bin/uv"' in line]
    assert link == ['[ -e "$HOME/.local/bin/uv" ] || [ -L "$HOME/.local/bin/uv" ] || ln -s "$UV" "$HOME/.local/bin/uv"']
    assert 'echo "uv: $HOME/.local/bin/uv -> ' in dev
    assert "$HOME/.local/bin/uv" not in "\n".join(_code(DEV)).replace(dev, "")     # --dev only


def _system_command():
    code = "\n".join(_code(DEV))
    start = code.index("  system_command() {")
    return textwrap.dedent(code[start:code.index("\n  }\n", start) + len("\n  }\n")])


def test_python_is_decided_from_the_system_not_from_command_v():
    """Gap of the first WSL session: with Airflow's venv on PATH, `command -v python` found the venv and no link was made."""
    dev = _dev_block()
    assert "command -v python " not in dev and "command -v python)" not in dev
    assert 'py="$(system_command python)"' in dev and 'py3="$(system_command python3)"' in dev
    body = _system_command()
    assert "/mnt/*) continue" in body and '[ -f "${dir%/*}/pyvenv.cfg" ] && continue' in body


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="needs a Linux bash")
def test_system_command_skips_a_venv_and_answers_empty_under_set_e(tmp_path):
    venv, system = tmp_path / "airflow" / "bin", tmp_path / "usr" / "bin"
    for d in (venv, system):
        d.mkdir(parents=True)
        for name in ("python", "python3"):
            (d / name).write_text("#!/bin/sh\n")
            (d / name).chmod(0o755)
    (venv.parent / "pyvenv.cfg").write_text("home = /usr/bin\n")
    script = "set -euo pipefail\n" + _system_command() + 'py="$(system_command "$1")"\necho "[$py]"\n'

    def run(path, name="python"):
        r = subprocess.run([shutil.which("bash"), "-c", script, "-", name], env={"PATH": path}, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    assert run(f"{venv}::{system}") == f"[{system / 'python'}]"           # the venv's python is skipped, and so is an empty entry
    assert run(f"{venv}:{system}", "python3") == f"[{system / 'python3'}]"
    assert run(str(venv)) == "[]"                                           # only a venv: none, so the link is made


def test_the_root_script_installs_and_edits_but_restarts_nothing():
    code = [line for line in _code(ROOT) if line.strip()]
    assert code[0] == "set -euo pipefail"
    root_check = next(i for i, line in enumerate(code) if line.startswith('if [ "$(id -u)" != 0 ] && [ "$dry" = no ]; then'))
    first_change = next(i for i, line in enumerate(code) if re.match(r"\s*(apt-get|run |as_svc |install |useradd|usermod)", line))
    assert root_check < first_change and "exit 1" in code[root_check]          # a non-root run that is not a dry run stops before any change
    for word in ("wsl", "systemctl", "shutdown", "reboot", "service"):
        assert not [line for line in code if re.search(rf"(^|[;&|]\s*){word}\b", line.strip())], word
    calls = [m.group(0) for line in code for m in [re.search(r"\bsystemctl (daemon-reload|\S+ \S+)", line)] if m]   # the only units it touches: the mounts
    assert calls and set(calls) <= {"systemctl daemon-reload", 'systemctl start "${start[@]}"', 'systemctl stop "${started[@]}"',
                                    'systemctl is-active --quiet'}, calls
    assert not [line for line in code if re.search(r"\|\s*(sudo\s+)?(ba)?sh\b", line)]       # no script piped into a shell
    assert ROOT.count("signed-by=/etc/apt/keyrings/") == 2
    assert "appendWindowsPath=false" in ROOT and '"$conf.before_$(date -u' in ROOT
    assert "wsl --terminate Ubuntu-24.04" in ROOT and "Never `wsl --shutdown`" in ROOT
    for pkg in ("python3.12-venv", "postgresql-client", "gh nodejs"):
        assert pkg in ROOT
    assert not re.search(r"^apt-get install .*\brclone\b", ROOT, re.M), "Ubuntu 24.04's rclone 1.60.1 lacks --onedrive-hard-delete"
    pinned = re.search(r"^RCLONE_VERSION=(\d+)\.(\d+)\.\d+$", ROOT, re.M)
    assert pinned and (int(pinned.group(1)), int(pinned.group(2))) >= (1, 67), "rclone's own release, at least the off-site copy's minimum"
    sums = re.findall(r"rclone_sum=([0-9a-f]+) ;;", ROOT)
    assert len(sums) == 2 and all(len(s) == 64 for s in sums), "each architecture's .deb is pinned by its SHA-256"
    check, install = ROOT.index("sha256sum --check"), ROOT.index('dpkg -i "$deb_dir/$rclone_deb"')
    assert check < install and "https://downloads.rclone.org/v$RCLONE_VERSION/" in ROOT, "the download is checked before it is installed"


# ---- --service-account: the runtime's own account pgdt (migration step A4)


def test_every_change_of_the_service_account_part_goes_through_run_so_a_dry_run_makes_none():
    body = ROOT.split("service_account() {", 1)[1].split("\n}\n", 1)[0]
    mounts = ROOT.split("backup_mounts() {", 1)[1].split("\n}\n", 1)[0]
    changing = re.compile(r"^\s*(useradd|usermod|groupadd|install|cp|chmod|chown|mkdir|rmdir|runuser|rm|mv|mount|umount|touch|tee|systemctl"
                          r"|systemd-run)\b")
    assert not [line for line in _code(body) + _code(mounts) if changing.match(line)]
    assert len(re.findall(r'>> "\$fstab"', mounts)) == 1 and '    if [ "$dry" = no ]; then\n      {' in mounts   # the one append, real runs only
    assert 'run() {' in ROOT and 'if [ "$dry" = no ]; then "$@"; fi' in ROOT
    assert "--shell /usr/sbin/nologin" in body and "--system" in body and "--home-dir \"$SVC_HOME\"" in body
    assert "SVC_HOME=/var/lib/pgdt" in ROOT and "SVC=pgdt" in ROOT
    assert 'folder 700 "$SVC_HOME/.config/pgdt/secrets"' in body                 # the group reads no secret


def test_the_service_account_part_agrees_with_the_system_units():
    import sys
    sys.path.insert(0, str(REPO / "governance"))
    import host_tasks as ht
    assert f"SVC={ht.SERVICE_ACCOUNT}\n" in ROOT and f"SVC_HOME={ht.SERVICE_HOME}\n" in ROOT
    assert "UMask=0027" in ht.SYSTEM_ADD["Service"]           # files the group pgdt reads: the personal account joins it, below
    assert 'run usermod -aG "$SVC" "$dev"' in ROOT and 'run usermod -aG docker "$SVC"' in ROOT
    probe = re.search(r"as_unit=\(systemd-run --wait --pipe --quiet --collect (.*) --\)", ROOT).group(1)      # the probe runs as the services run
    assert re.findall(r"-p (\S+)", probe) == [x.replace(f"={ht.SERVICE_ACCOUNT}", '="$SVC"') for x in ht.SYSTEM_ADD["Service"]]


def _stub(folder, name, text):
    (folder / name).write_text("#!/usr/bin/env bash\n" + text, encoding="utf-8", newline="\n")
    (folder / name).chmod(0o755)


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_a_dry_run_of_the_service_account_prints_each_change_and_makes_none(tmp_path):
    """The dry run needs no root: stand-ins for id and getent describe a host with the personal account `dev` and no account pgdt, and an
    empty PGDT_HOST_ROOT a host with none of its folders, and the run prints each change it would make, in order, and runs none (a real
    useradd or runuser would fail here, not print)."""
    stubs, root = tmp_path / "stubs", tmp_path / "host"
    stubs.mkdir()
    root.mkdir()
    _stub(stubs, "id", 'case "$1" in -u) echo 1000 ;; -nG) [ "$2" = dev ] && echo "dev docker" || exit 1 ;; *) exit 1 ;; esac\n')
    _stub(stubs, "getent", 'case "$1 $2" in "passwd dev") echo "dev:x:1000:1000::/home/dev:/bin/bash" ;; "group docker") echo "docker:x:999:dev" ;; '
                           '*) exit 2 ;; esac\n')
    env = dict(os.environ, PATH=stubs.as_posix() + os.pathsep + os.environ["PATH"], PGDT_DEV_USER="dev", PGDT_HOST_ROOT=root.as_posix())
    env.pop("SUDO_USER", None)
    r = subprocess.run([BASH, (WSL / "install_dev_prereqs_root.sh").as_posix(), "--service-account", "--dry-run"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    changes = [line for line in r.stdout.splitlines() if line.startswith("+ ")]
    assert changes[0] == "+ useradd --system --user-group --home-dir /var/lib/pgdt --create-home --shell /usr/sbin/nologin --comment PGDT runtime pgdt"
    assert changes[1:3] == ["+ usermod -aG docker pgdt", "+ usermod -aG pgdt dev"]
    assert "+ install -d -o pgdt -g pgdt -m 700 /var/lib/pgdt/.config/pgdt/secrets" in changes
    clone = next(line for line in changes if line.startswith("+ runuser -u pgdt -- env -i HOME=/var/lib/pgdt "))
    assert "PGDT_HOME=/var/lib/pgdt PGDT_SOURCE=" in clone and clone.endswith("orchestration/wsl/install_linux_env.sh")
    assert changes[-1].endswith("bash /var/lib/pgdt/repo/orchestration/wsl/install_airflow.sh")
    assert "group: docker exists" in r.stdout and "dry run: nothing was changed" in r.stdout
    assert not [line for line in changes if "systemctl" in line]
    assert "backups: no host env file to read" in r.stdout and not [line for line in changes if "/backups" in line]
    r = subprocess.run([BASH, (WSL / "install_dev_prereqs_root.sh").as_posix(), "--dry-run"], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 2 and "go with --service-account" in r.stderr
    r = subprocess.run([BASH, (WSL / "install_dev_prereqs_root.sh").as_posix(), "--service-account"], capture_output=True, text=True, env=env,
                       timeout=60)
    assert r.returncode == 2 and "PGDT_HOST_ROOT is for a dry run only" in r.stderr and not r.stdout   # the stand-in host never meets a real run


# ---- --service-account: the backup folders stay on the Windows drive (a drvfs mount of the drive, a bind mount of each folder)

SVC_ENV = textwrap.dedent("""\
    DT_BACKUP_DIR=/var/lib/pgdt/backups/lab_database_wsl
    DT_PUB_BACKUP_DIR=/var/lib/pgdt/backups/pgdt_pub_wsl     # the publication database
    DT_KEYCLOAK_BACKUP_DIR=/var/lib/pgdt/backups/keycloak_wsl
    DT_BACKUP_WINDOWS_DIR=E:\\backup
    """)
WANT = ["E: /var/lib/pgdt-drvfs/e drvfs metadata,uid=998,gid=997,umask=027,fmask=137 0 0",
        "/var/lib/pgdt-drvfs/e/backup/lab_database_wsl /var/lib/pgdt/backups/lab_database_wsl none bind,nofail 0 0",
        "/var/lib/pgdt-drvfs/e/backup/pgdt_pub_wsl /var/lib/pgdt/backups/pgdt_pub_wsl none bind,nofail 0 0",
        "/var/lib/pgdt-drvfs/e/backup/keycloak_wsl /var/lib/pgdt/backups/keycloak_wsl none bind,nofail 0 0"]


UNITS = ["var-lib-pgdt\\x2ddrvfs-e.mount", "var-lib-pgdt-backups-lab_database_wsl.mount", "var-lib-pgdt-backups-pgdt_pub_wsl.mount",
         "var-lib-pgdt-backups-keycloak_wsl.mount"]                      # systemd-escape --path --suffix=mount of each mount point of WANT
PROBE = "+ systemd-run --wait --pipe --quiet --collect -p User=pgdt -p Group=pgdt -p UMask=0027 -- "


def _dry_run(tmp_path, host_env=SVC_ENV, fstab="# <file system> <mount point> <type> <options> <dump> <pass>\n", active=False):
    """A dry run with --host-env, against stand-ins for id and getent of a host where pgdt exists (uid 998, gid 997), systemd-escape, a
    systemctl whose is-active says every mount unit is active (active) or none is, and wslpath; a systemd-run that is called fails the run.
    PGDT_HOST_ROOT holds the host's files: /etc/fstab, the Windows backup folders as wslpath names them, and nothing else (no folder of
    pgdt, no mount), whatever this host holds. The shell's own DT_BACKUP_DIR is set to show that the file alone is read. (result, the
    fstab's text after)."""
    stubs, root = tmp_path / "stubs", tmp_path / "host"
    stubs.mkdir(parents=True)
    (root / "etc").mkdir(parents=True)
    for line in WANT[1:]:                                                 # E:\backup\<name>, as wslpath -u names it
        (root / "mnt" / "e" / "backup" / line.split()[1].rsplit("/", 1)[1]).mkdir(parents=True)
    _stub(stubs, "id", 'case "$1" in -u) echo 1000 ;; -nG) [ "$2" = dev ] && echo "dev docker pgdt" || echo "pgdt docker" ;; *) exit 1 ;; esac\n')
    _stub(stubs, "getent", 'case "$1 $2" in "passwd dev") echo "dev:x:1000:1000::/home/dev:/bin/bash" ;; '
                           '"passwd pgdt") echo "pgdt:x:998:997:PGDT runtime:/var/lib/pgdt:/usr/sbin/nologin" ;; '
                           '"group docker") echo "docker:x:999:dev,pgdt" ;; *) exit 2 ;; esac\n')
    _stub(stubs, "systemd-escape", '[ "$1 $2" = "--path --suffix=mount" ] || exit 1\n'
                                   "p=\"${3#/}\"; b='\\x2d'; p=\"${p//-/\"$b\"}\"; echo \"${p//\\//-}.mount\"\n")
    _stub(stubs, "systemctl", f'[ "$1" = is-active ] && exit {0 if active else 3}; echo "systemctl $* was called" >&2; exit 99\n')
    _stub(stubs, "systemd-run", 'echo "systemd-run $* was called" >&2; exit 99\n')
    _stub(stubs, "wslpath", '[ "$1" = -u ] || exit 1; d="${2%%:*}"; p="${2#*:}"; p="${p//\\\\//}"; echo "/mnt/${d,,}$p"\n')
    (tmp_path / "host.env").write_text(host_env, encoding="utf-8", newline="\n")
    (root / "etc" / "fstab").write_text(fstab, encoding="utf-8", newline="\n")
    env = dict(os.environ, PATH=stubs.as_posix() + os.pathsep + os.environ["PATH"], PGDT_DEV_USER="dev", PGDT_HOST_ROOT=root.as_posix(),
               DT_BACKUP_DIR="/not/this/one")
    env.pop("SUDO_USER", None)
    r = subprocess.run([BASH, (WSL / "install_dev_prereqs_root.sh").as_posix(), "--service-account", "--host-env",
                        (tmp_path / "host.env").as_posix(), "--dry-run"], capture_output=True, text=True, env=env, timeout=60)
    return r, (root / "etc" / "fstab").read_text(encoding="utf-8")


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_the_dry_run_mounts_the_windows_backup_folders_for_pgdt_and_probes_each(tmp_path):
    r, after = _dry_run(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout.splitlines()
    changes = [line for line in out if line.startswith("+ ")]
    added = out[out.index("+ append to /etc/fstab:") + 1:][:4]
    assert [line.strip() for line in added] == WANT                       # the drive first: each bind mount's source is on it
    assert after.endswith("<pass>\n") and not list((tmp_path / "host" / "etc").glob("fstab.before_*"))   # a dry run changes no file
    assert [f"backups: E:\\backup\\{w.split()[1].rsplit('/', 1)[1]} is there" for w in WANT[1:]] == [x for x in out if x.endswith(" is there")]
    i = changes.index("+ install -d -o root -g root -m 700 /var/lib/pgdt-drvfs")         # only root enters the drive mount
    assert changes[i:i + 5] == ["+ install -d -o root -g root -m 700 /var/lib/pgdt-drvfs",
                                "+ install -d -o root -g root -m 700 /var/lib/pgdt-drvfs/e",
                                "+ install -d -o root -g pgdt -m 750 /var/lib/pgdt/backups",
                                "+ install -d -o root -g root -m 755 /var/lib/pgdt/backups/lab_database_wsl",   # unmounted, pgdt writes none
                                "+ install -d -o root -g root -m 755 /var/lib/pgdt/backups/pgdt_pub_wsl"]
    assert changes[i + 6].startswith("+ cp -p ") and ".before_" in changes[i + 6]
    # systemd mounts them, in its own namespace, from the units it generates out of the fstab lines; never a plain mount from this shell
    assert not [c for c in changes if c.startswith(("+ mount ", "+ umount ", "+ runuser -u pgdt -- touch", "+ runuser -u pgdt -- rm"))]
    reload, start = changes.index("+ systemctl daemon-reload"), changes.index("+ systemctl start " + " ".join(UNITS))
    assert i + 6 < reload < start and out.index("+ append to /etc/fstab:") < out.index(changes[reload])
    probes = [c for c in changes if c.startswith(PROBE)]                  # as pgdt, as the backup units run, where they look
    assert probes == [PROBE + p for w in WANT[1:] for p in (f"touch -- {w.split()[1]}/.pgdt_write_probe", f"rm -- {w.split()[1]}/.pgdt_write_probe")]
    assert start < changes.index(probes[0]) and changes.index(probes[-1]) < changes.index(next(c for c in changes if "install_linux_env.sh" in c))
    assert "was called" not in r.stderr                                    # a dry run asks systemd nothing but is-active
    assert "/not/this/one" not in r.stdout and not [c for c in changes if re.search(r"backups/(warehouse|pub|keycloak)\b", c)]


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_lines_already_in_fstab_are_kept_and_one_that_mounts_a_folder_otherwise_is_refused(tmp_path):
    r, after = _dry_run(tmp_path / "same", fstab="LABEL=root / ext4 defaults 0 1\n" + "\n".join(WANT).replace(" 0 0", "  0  0") + "\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "append to" not in r.stdout and not [line for line in r.stdout.splitlines() if line.startswith("+ cp -p ")]
    assert r.stdout.count("fstab: ") >= 4 and "holds: " + WANT[0] in r.stdout
    assert "+ systemctl daemon-reload" in r.stdout and "+ systemctl start " + " ".join(UNITS) in r.stdout   # in fstab, not yet mounted
    other = "/srv/elsewhere /var/lib/pgdt/backups/pgdt_pub_wsl none bind 0 0\n"
    r, after = _dry_run(tmp_path / "other", fstab=other)
    assert r.returncode == 1 and "refusing to change it" in r.stderr and after == other
    assert not [line for line in r.stdout.splitlines() if line.startswith(("+ mount", "+ append", "+ cp -p", "+ install -d -o root", "+ systemctl"))]


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_mount_units_already_active_are_left_alone_and_still_probed(tmp_path):
    r, _ = _dry_run(tmp_path, fstab="\n".join(WANT) + "\n", active=True)
    assert r.returncode == 0, r.stdout + r.stderr
    changes = [line for line in r.stdout.splitlines() if line.startswith("+ ")]
    assert not [c for c in changes if c.startswith(("+ systemctl", "+ append", "+ cp -p"))]          # no reload, no start: nothing changed
    for point, unit in zip([w.split()[1] for w in WANT], UNITS, strict=True):
        assert f"mount: {point} is mounted already ({unit} is active)" in r.stdout
    assert len([c for c in changes if c.startswith(PROBE)]) == 6           # the probe runs whatever was there: it is what the services see


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
@pytest.mark.parametrize("change, said", [
    (("DT_BACKUP_WINDOWS_DIR=E:\\backup", "DT_BACKUP_WINDOWS_DIR=\\\\server\\backup"),"not a folder on a Windows drive"),
    (("DT_BACKUP_WINDOWS_DIR=E:\\backup", "DT_BACKUP_WINDOWS_DIR="), "not a folder on a Windows drive"),
    (("/var/lib/pgdt/backups/pgdt_pub_wsl", "/srv/pub"), "DT_PUB_BACKUP_DIR"),
    (("/var/lib/pgdt/backups/keycloak_wsl", "/var/lib/pgdt/backups/lab_database_wsl"), "another backup setting names too"),
])
def test_a_backup_setting_that_is_not_a_subfolder_mount_is_refused_before_any_mount(tmp_path, change, said):
    r, after = _dry_run(tmp_path, host_env=SVC_ENV.replace(*change))
    assert r.returncode == 1 and said in r.stderr, r.stdout + r.stderr
    assert "append to" not in r.stdout and "+ mount" not in r.stdout and "+ systemctl" not in r.stdout


def test_the_host_env_template_names_the_windows_folder_the_mounts_come_from():
    template = (REPO / "conf" / "deploy" / "host.env.template").read_text(encoding="utf-8")
    assert "\nDT_BACKUP_WINDOWS_DIR= " in template and "install_dev_prereqs_root.sh --service-account" in template
    assert "DT_BACKUP_WINDOWS_DIR" in ROOT and "never this shell's variable" in ROOT


# ---- --env with the uv on PATH (the data platform account pgdt-svc of the ESI server: python3 3.10, no venv module, no sudo)

UV_PIN = re.search(r"^UV_VERSION=(\S+)$", DEV, re.M).group(1)


def _env_mode(tmp_path, uv_version, python3_version):
    """install_linux_env.sh --env, the script copied into a stand-in checkout (a lock file and dbt's), with stand-ins on PATH for python3
    (that version, no venv module) and uv (that version; it records each call and makes the folders a real one would), and the shell's own
    tools. Returns the run and uv's calls."""
    checkout, home, stubs = tmp_path / "checkout", tmp_path / "home", tmp_path / "stubs"
    (checkout / "orchestration" / "wsl").mkdir(parents=True)
    (checkout / "dbt").mkdir()
    home.mkdir()
    stubs.mkdir()
    shutil.copy(WSL / "install_linux_env.sh", checkout / "orchestration" / "wsl" / "install_linux_env.sh")
    (checkout / "requirements_lock.txt").write_text("pyyaml==6.0.2\n", encoding="utf-8", newline="\n")
    (checkout / "dbt" / "uv.lock").write_text("version = 1\n", encoding="utf-8", newline="\n")
    _stub(stubs, "python3", f'case "$2" in *version_info*) echo {python3_version} ;; *) exit 1 ;; esac\n')
    _stub(stubs, "uv", 'echo "$*" >> "$HOME/calls"\ncase "$1" in\n'
                       f'  --version) echo "uv {uv_version}" ;;\n'
                       "  venv) mkdir -p .venv/bin && printf '#!/usr/bin/env bash\\necho stand-in\\n' > .venv/bin/python && chmod 755 .venv/bin/python ;;\n"
                       "  sync) mkdir -p dbt/.venv ;;\nesac\n")
    tools = pathlib.Path(BASH).parent if os.name != "nt" else pathlib.Path(BASH).parents[1] / "usr" / "bin"
    env = dict(os.environ, HOME=home.as_posix(), PGDT_HOME=(home / "pgdt").as_posix(),
               PATH=os.pathsep.join([str(stubs), str(tools)] + ([] if os.name == "nt" else ["/usr/bin", "/bin"])))
    r = subprocess.run([BASH, (checkout / "orchestration" / "wsl" / "install_linux_env.sh").as_posix(), "--env"],
                       capture_output=True, text=True, env=env, timeout=120)
    calls = (home / "calls").read_text(encoding="utf-8").splitlines() if (home / "calls").exists() else []
    return r, calls, checkout, home


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_env_uses_the_pinned_uv_on_path_and_its_python_3_12_without_a_venv_module(tmp_path):
    r, calls, checkout, home = _env_mode(tmp_path, UV_PIN, "3.10")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "python3 is 3.10; uv (" in r.stdout
    assert "venv .venv --python 3.12" in calls and "sync --frozen --project dbt --python 3.12" in calls
    assert "pip sync -p .venv/bin/python requirements_lock.txt" in calls
    assert not (home / "pgdt" / "tools").exists()                                       # no pip-installed uv, so no python3 -m venv
    assert (checkout / ".venv" / ".lock_sha256").is_file() and (checkout / "dbt" / ".venv" / ".lock_sha256").is_file()


@pytest.mark.skipif(BASH is None, reason="no POSIX bash on this host")
def test_env_with_a_python3_of_3_12_keeps_it_and_a_uv_of_another_version_is_not_used(tmp_path):
    r, calls, _, _ = _env_mode(tmp_path / "a", UV_PIN, "3.12")
    assert r.returncode == 0, r.stdout + r.stderr
    venv = next(c for c in calls if c.startswith("venv .venv --python "))
    assert venv.endswith("/python3") and "uv (" not in r.stdout                           # python3 itself, so uv fetches nothing
    r, calls, _, _ = _env_mode(tmp_path / "b", "0.1.0", "3.10")
    assert r.returncode == 1 and "python3 is 3.10, the lock file is built for 3.12" in r.stderr
    assert calls == ["--version"]                                                       # asked its version, then left alone
