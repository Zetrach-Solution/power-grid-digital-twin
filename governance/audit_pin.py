"""Move the main audit's checkout to its pinned commit, or say why it stays where it is.

The workflow pins the audit's code to a commit (`.github/workflows/main_audit.yml`). A pin that no ref holds any more (the head of a deleted pull request branch)
cannot be fetched, and the run used to die at checkout. The audit then runs from the checked-out main and logs a note; a pin that is reachable from origin/main
is checked out as before.

    python governance/audit_pin.py <sha>
"""
import subprocess
import sys


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def apply(pin, git=_git, log=print):
    """Check out `pin` when origin/main holds it; otherwise keep the current checkout and log a note. Returns True when the pin was checked out."""
    if git("cat-file", "-e", f"{pin}^{{commit}}").returncode:
        log(f"NOTE audit pin {pin} is not in this clone (no ref holds it any more): auditing with the checked-out main")
        return False
    if git("merge-base", "--is-ancestor", pin, "origin/main").returncode:
        log(f"NOTE audit pin {pin} is not reachable from origin/main: auditing with the checked-out main")
        return False
    p = git("checkout", "-q", pin)
    if p.returncode:
        raise SystemExit(f"[audit_pin] cannot check out {pin}: {p.stderr.strip()[:200]}")
    log(f"audit code pinned at {pin}")
    return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    apply(sys.argv[1])
