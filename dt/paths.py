"""Host settings: every folder or file outside the repository that code reads or writes, asked for by name (Zetrach-Solution/power-grid-dt-history#1841).

A path on a host is never written into code or into tracked configuration, so the same checkout runs on Windows, in WSL and on a
Linux host. Code asks for the path by the name of its setting:

    from dt import paths
    folder = paths.setting("DT_BACKUP_DIR")

and gets, in this order:

  1. the environment variable of that name, when it is set and not empty;
  2. the line `NAME=value` in the host env file: the file $PGDT_HOST_ENV names, or `~/.config/pgdt/host.env` when that is unset.
     There is one such file per host and account, outside the repository, made by the Operator from conf/deploy/host.env.template;
  3. for a setting the naming registry renamed, steps 1 and 2 again under its retired name, until the cut-over (the map is
     SETTINGS in dt/db/retired_names.py, loaded by its file; to-do row B6 removes it);
  4. nothing: setting() raises Unset, naming the setting and the file, or returns None when it is asked with required=False.

There is no default in code. A missing setting is a refusal that says what to set, never a guess at a drive.

Every name must be listed in conf/deploy/host.env.template with its meaning, and setting() refuses a name that is not there, so the
template stays the one list of these settings. The module uses the standard library only: Airflow's own Python loads it by its file
(orchestration/pgdt_pins.py), and a PowerShell script asks it from the command line:

    python -I dt/paths.py NAME      prints the value and exits 0, or says why there is none and exits 1

The file's format, read the same way by conf/deploy/host_env.sh for the shell scripts: one `NAME=value` per line; blank lines and
lines that start with # are skipped; a value ends where whitespace and # begin a comment; spaces around it are dropped; nothing else
is interpreted (no quotes, no expansion, backslashes kept). An empty value counts as unset. A UTF-8 byte order mark is ignored.
"""

import importlib.util
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "conf" / "deploy" / "host.env.template"
HOST_ENV = "PGDT_HOST_ENV"
_LINE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
_COMMENT = re.compile(r"\s#")


class Unset(LookupError):
    """A host setting has a value neither in the environment nor in the host env file."""


def host_env_file(environ=None):
    """The host env file: $PGDT_HOST_ENV, or ~/.config/pgdt/host.env (the home folder of whoever runs the code)."""
    environ = os.environ if environ is None else environ
    named = (environ.get(HOST_ENV) or "").strip()
    return pathlib.Path(named) if named else pathlib.Path.home() / ".config" / "pgdt" / "host.env"


def parse(text):
    """{name: value} from the text of a host env file, in the format the module docstring gives. Empty values are left out."""
    out = {}
    for line in text.splitlines():
        m = _LINE.match(line.strip())
        if m:
            value = _COMMENT.split(m.group(2), maxsplit=1)[0].strip()
            if value:
                out[m.group(1)] = value
    return out


def names(template=TEMPLATE):
    """The setting names the template lists, in its order."""
    return [
        m.group(1) for m in map(_LINE.match, template.read_text(encoding="utf-8").splitlines()) if m
    ]


_retired = []


def _setting_names(name):
    """`name`, then the retired name it replaces until the cut-over (dt/db/retired_names.py, loaded once by its file: it imports nothing)."""
    if not _retired:
        spec = importlib.util.spec_from_file_location(
            "pgdt_retired_names",
            pathlib.Path(__file__).resolve().parent / "db" / "retired_names.py",
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _retired.append(module)
    return _retired[0].setting_names(name)


def setting(name, required=True, environ=None):
    """The value of host setting `name`: the environment's, else the host env file's, then the same two under its retired name. Unset
    raises Unset, or gives None with required=False."""
    if name not in names():
        raise ValueError(
            f"{name} is not a host setting: list it in conf/deploy/host.env.template, with its meaning, first"
        )
    environ = os.environ if environ is None else environ
    file = host_env_file(environ)
    values = None  # the file is read only when the environment does not answer
    for each in _setting_names(name):
        value = (environ.get(each) or "").strip()
        if not value:
            if values is None:
                try:
                    values = parse(file.read_text(encoding="utf-8-sig"))
                except FileNotFoundError:
                    values = {}
            value = values.get(each)
        if value:
            return value
    if required:
        raise Unset(
            f"{name} is not set: set it in the environment or in the host env file {file} "
            "(conf/deploy/host.env.template lists every setting and what it means)"
        )
    return None


def main(argv):
    if len(argv) != 1 or not _LINE.match(argv[0] + "="):
        print("usage: python -I dt/paths.py NAME", file=sys.stderr)
        return 2
    try:
        print(setting(argv[0]))
    except (Unset, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
