"""Which `bash` a test may use.

On Windows, `shutil.which("bash")` can resolve to the WSL launcher (bash.exe in System32, Sysnative or the WindowsApps
stub). It starts a Linux shell that cannot open `C:/...` paths, so a test that hands it a Windows path fails with exit
127 instead of skipping. This happened on the self-hosted runner on 2026-10-09 (28 tests of test_rehearsal_lib.py).

`usable_bash()` returns Git Bash when it is there (the Program Files locations, then PATH), skips a WSL launcher, and on
every other OS is simply `shutil.which("bash")`. None means "no usable bash": the caller skips.
"""
import os
import pathlib
import shutil

GIT_BASH_RELATIVE = (("Git", "bin", "bash.exe"), ("Git", "usr", "bin", "bash.exe"))
WSL_LAUNCHER_PARTS = ("system32", "sysnative", "windowsapps")


def is_wsl_launcher(path):
    """True if `path` is the WSL launcher (or its Store stub) rather than a bash that can see C:/ paths."""
    parts = {p.lower() for p in pathlib.PureWindowsPath(str(path)).parts}
    return bool(parts & set(WSL_LAUNCHER_PARTS))


def usable_bash(which=shutil.which, environ=None, is_windows=None, exists=os.path.isfile):
    environ = os.environ if environ is None else environ
    windows = (os.name == "nt") if is_windows is None else is_windows
    if not windows:
        return which("bash")
    roots = [environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")]
    for root in dict.fromkeys(r for r in roots if r):
        for rel in GIT_BASH_RELATIVE:
            candidate = str(pathlib.PureWindowsPath(root, *rel))
            if exists(candidate):
                return candidate
    found = which("bash")
    return None if found is None or is_wsl_launcher(found) else found
