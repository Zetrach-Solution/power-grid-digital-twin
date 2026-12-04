#!/usr/bin/env python3
"""Fail when a service port on this host accepts any address from the public network.

On 2026-09-11 the host's wired interface (a public address, on the Public firewall
profile) accepted connections from anywhere to the development and frozen
databases, pgAdmin, Grafana, Metabase, SSH and RDP (IWA-89). The narrowly scoped
rules for those ports meant nothing: Docker Desktop's own rule allowed every port
from every address, and Windows allow rules add up. Docker Desktop re-creates that
rule whenever someone answers "Allow" after an update, so narrowing it once is not
enough. This check notices when it comes back (IWA-90).

It fails when:
  - a "Docker Desktop Backend" rule is enabled; or
  - an enabled inbound Allow rule that applies on the Public profile accepts any
    remote address on a service port (SERVICE_PORTS). A rule counts for a port when
    its local ports include it (or are Any) and it can reach what listens there:
    its program is Any or that process, its service is Any or one that process
    hosts, and it is not limited to one app's container (the Owner or Package of
    a Store app's rule). A rule for Teams that allows any port reaches only Teams.

Read-only, and it needs no elevation. On Windows, where the firewall cannot be
read it fails and says why; it never silently skips. On a non-Windows host it
says so explicitly and exits 2, not applicable — a check that reads only the
Windows firewall cannot see what listens inside a Linux VM either way (decision
0009), and "not applicable" is a different, non-failing outcome verify.py's
summary counts apart from a real FAIL.

Exit codes: 0 passed, 1 failed, 2 not applicable (non-Windows host).

    python governance/check_exposure.py
"""
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SERVICE_PORTS = {
    5432: "development database", 55432: "frozen database (Paper A baseline)",
    5050: "pgAdmin", 3000: "Metabase", 4000: "Grafana", 22: "SSH", 3389: "RDP",
}
DOCKER_RULE = "Docker Desktop Backend"
LOOPBACK = ("127.", "::1")

# Containers that publish a port on every address today: one name per line, a line is deleted when its container is fixed (the list only shrinks).
LEDGER = Path(__file__).resolve().parent / "published_all_addresses_debt.txt"
ALL_ADDRESSES = ("0.0.0.0:", "[::]:")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # the watchdog task runs pythonw; a console program must open no window (0 off Windows)

# One PowerShell process reads everything. Only rules that apply on Public and
# accept any remote address are sent back; their port, program and service filters
# are read only for those, which keeps the read to about twenty seconds.
_PS = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ports = @(__PORTS__)
$rules = foreach ($r in Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow) {
  $prof = "$($r.Profile)"
  if ($prof -notmatch 'Public|Any') { continue }
  $a = $r | Get-NetFirewallAddressFilter
  if ((@($a.RemoteAddress) -join ',') -ne 'Any') { continue }
  $p = $r | Get-NetFirewallPortFilter
  $g = $r | Get-NetFirewallApplicationFilter
  $s = $r | Get-NetFirewallServiceFilter
  [pscustomobject]@{ name = $r.Name; display = $r.DisplayName; profile = $prof
                     protocol = "$($p.Protocol)"; ports = @($p.LocalPort | ForEach-Object { "$_" })
                     program = "$($g.Program)"; package = "$($g.Package)"; service = "$($s.Service)"
                     owner = "$($r.Owner)" }
}
$listeners = foreach ($pt in $ports) {
  foreach ($c in @(Get-NetTCPConnection -State Listen -LocalPort $pt -ErrorAction SilentlyContinue)) {
    $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
    $svc = @(Get-CimInstance Win32_Service -Filter "ProcessId=$($c.OwningProcess)" -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
    [pscustomobject]@{ port = $pt; address = "$($c.LocalAddress)"; process = "$($proc.ProcessName)"; services = $svc }
  }
}
$docker = @(Get-NetFirewallRule | Where-Object { $_.DisplayName -eq '__DOCKER__' -and "$($_.Enabled)" -eq 'True' } | ForEach-Object { $_.Name })
[pscustomobject]@{ rules = @($rules); listeners = @($listeners); docker = $docker } | ConvertTo-Json -Depth 5 -Compress
"""


def _list(x):
    """PowerShell's JSON gives a bare value for a one-element list and null for none."""
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def _covers(ports, port):
    for p in _list(ports):
        p = str(p).strip()
        if p.lower() == "any" or p == str(port):
            return True
        m = re.fullmatch(r"(\d+)-(\d+)", p)
        if m and int(m[1]) <= port <= int(m[2]):
            return True
    return False


def _exe(path):
    """'%SystemRoot%\\system32\\svchost.exe' -> 'svchost', the name Get-Process reports."""
    b = re.split(r"[\\/]", path.strip())[-1].lower()
    return b[:-4] if b.endswith(".exe") else b


def exposed(state):
    """Each exposure as a sentence; empty when nothing is exposed.

    `state` is what the PowerShell read returns: `rules` (enabled inbound Allow
    rules on Public with remote address Any), `listeners` (who listens on each
    service port, on which address) and `docker` (enabled Docker Desktop rules).
    """
    listening = {}
    for l in _list(state.get("listeners")):
        if str(l.get("address", "")).startswith(LOOPBACK):
            continue                        # loopback only: not reachable from outside
        listening.setdefault(int(l["port"]), []).append(
            ((l.get("process") or "").lower(), {str(s).lower() for s in _list(l.get("services"))}))
    problems = [f"'{DOCKER_RULE}' is enabled ({n}). Docker Desktop re-creates it; disable it again "
                "(IWA-89, step 1)" for n in _list(state.get("docker"))]
    for r in _list(state.get("rules")):
        if r.get("display") == DOCKER_RULE:
            continue                        # already failed above, whatever its ports
        if str(r.get("protocol", "")).upper() not in ("TCP", "UDP", "ANY"):
            continue
        if (r.get("package") or "").strip() or (r.get("owner") or "").strip():
            continue                        # limited to one app's container (Store apps, Game Bar)
        prog = (r.get("program") or "Any").strip()
        svc = (r.get("service") or "Any").strip().lower()
        hit = []
        for port, what in SERVICE_PORTS.items():
            if not _covers(r.get("ports"), port):
                continue
            procs = listening.get(port, [])
            if prog.lower() != "any" and not any(_exe(prog) == p for p, _ in procs):
                continue
            if svc != "any" and not any(svc in s for _, s in procs):
                continue
            hit.append(f"{port} ({what})")
        if hit:
            problems.append(f"'{r.get('display')}' [{r.get('name')}] accepts any address on "
                            f"{r.get('profile')}: " + ", ".join(hit))
    c = state.get("containers")
    if c is not None:
        if c.get("error"):
            problems.append("the running containers could not be read: " + c["error"])
        else:
            problems += container_problems(c.get("text") or "", read_ledger())
    return problems


def read_ledger(path=None):
    """The container names on the ledger: lines that are not blank and not comments."""
    path = path or LEDGER
    if not Path(path).is_file():
        return set()
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return {ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")}


def published_on_all_addresses(ps_text):
    """Names of the containers that publish a port on every address, from `docker ps --format '{{.Names}}\t{{.Ports}}'`.

    A published port reads `0.0.0.0:5432->5432/tcp` or `[::]:5432->5432/tcp`; one bound to an address reads `127.0.0.1:5432->...`, and a port that is
    not published at all has no `->`. Only the first two are an exposure.
    """
    names = set()
    for line in ps_text.splitlines():
        name, _, ports = line.partition(chr(9))
        if name.strip() and any(seg.strip().startswith(ALL_ADDRESSES) for seg in ports.split(',')):
            names.add(name.strip())
    return names


def container_problems(ps_text, ledger):
    """Sentences: a container on every address that is not on the ledger, and a ledger line whose container no longer is."""
    live = published_on_all_addresses(ps_text)
    present = {ln.partition(chr(9))[0].strip() for ln in ps_text.splitlines() if ln.strip()}
    out = [f"container '{n}' publishes a port on every address (0.0.0.0 or [::]); bind it to 127.0.0.1 or one named address, then recreate it" for n in sorted(live - ledger)]
    out += [f"'{n}' is on governance/published_all_addresses_debt.txt but no longer publishes on every address: delete its line" for n in sorted((ledger & present) - live)]
    return out


def read_containers(run=subprocess.run):
    """`docker ps` as name and ports, one container per line. Raises when the engine does not answer: a check that saw nothing must not pass."""
    p = run(["docker", "ps", "--format", "{{.Names}}\t{{.Ports}}"], capture_output=True, timeout=60, creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError("docker ps failed: " + (p.stderr.decode("utf-8", "replace").strip()[-200:] or f"exit {p.returncode}"))
    return p.stdout.decode("utf-8", "replace")


def read_state(run=subprocess.run):
    if os.name != "nt":
        raise RuntimeError("this check reads the Windows firewall, and this host is not Windows")
    script = (_PS.replace("__PORTS__", ",".join(str(p) for p in SERVICE_PORTS))
                 .replace("__DOCKER__", DOCKER_RULE))
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    p = run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
            capture_output=True, timeout=300, creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[-300:] or f"exit {p.returncode}")
    state = json.loads(p.stdout.decode("utf-8-sig"))
    try:
        state["containers"] = {"text": read_containers(run)}
    except Exception as e:                  # noqa: BLE001 - an engine that does not answer is a finding, not a pass
        state["containers"] = {"error": str(e)}
    return state


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if os.name != "nt":
        print("  N/A   this check reads the Windows firewall; not applicable on this host")
        return 2
    try:
        state = read_state()
    except Exception as e:                  # noqa: BLE001 - any failure to read is a failure
        print(f"  FAIL  the firewall could be read  - {e}")
        print("\n1 FAILED")
        return 1
    rules = _list(state.get("rules"))
    print(f"=== {len(rules)} enabled inbound rule(s) accept any address on the Public profile; "
          "service ports " + ", ".join(str(p) for p in SERVICE_PORTS))
    # A Windows host always has some such rules (95 on 2026-09-11). Reading none means
    # the read failed, and a check that saw nothing must not report that nothing is wrong.
    problems = exposed(state) if rules else ["read no rules at all; a Windows host always has "
                                             "some, so the read failed"]
    if not problems:
        print(f"  PASS  no service port accepts any address, and no '{DOCKER_RULE}' rule is enabled")
    for p in problems:
        print(f"  FAIL  {p}")
    print(f"\n{'all passed' if not problems else f'{len(problems)} FAILED'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
