# Docker will not start: the socket reparse-point defect

Open problem, first diagnosed 2026-09-08. This page exists so the recovery is a
lookup rather than a rediscovery.

## What it looks like

Docker Desktop's processes run, its window may not open, and the CLI answers with
`500 Internal Server Error` or nothing at all. Inside the VM there is no `dockerd`.
The backend log repeats:

```
cannot toggle VM OTel collector, backend is not running
```

and, when the error dialog appears, it offers only **Quit** and **Reset to factory
defaults**.

> **Never choose "Reset to factory defaults."** It deletes every Docker volume,
> including `pgdt-db-data` (the working database) and `runtime_freeze_pgdata`
> (the frozen Paper A baseline).

## The recovery

All four steps, in this order. Three of them are not optional — a partial
sequence was tried on 2026-09-08 and left the VM running with no `dockerd`
inside, which is a worse state than being stopped.

`governance/safe_start_docker.ps1` runs these four steps and the confirmation
below as one command (IWA-96). It does nothing when the engine and both databases
already answer. Before it stops anything it needs the host settings
`PGDT_DB_CONTAINER_NAME` and `PGDT_FROZEN_CONTAINER_NAME` (RUNBOOK, "Host settings"):
it refuses with exit 3, naming the setting, when one does not resolve or, with an
engine that answers, names a container docker does not know. The steps stay here so
they can be run by hand.

```powershell
# 1. every Docker process, not just the window
Get-Process | Where-Object { $_.Name -match '^(Docker Desktop|com\.docker)' } | Stop-Process -Force
Start-Sleep -Seconds 8

# 2. shut the VM down completely. Restarting the app while the distro is still
#    "Running" does not fix it; the half-started VM survives and stays broken.
wsl --shutdown
Start-Sleep -Seconds 15

# 3. move both socket directories aside. Docker recreates them on start.
#    Renaming works even though deleting does not.
$ts = Get-Date -Format 'HHmmss'
Rename-Item "$env:LOCALAPPDATA\Docker\run" "run.z-$ts" -ErrorAction SilentlyContinue
Rename-Item "$env:LOCALAPPDATA\docker-secrets-engine" "docker-secrets-engine.z-$ts" -ErrorAction SilentlyContinue

# 4. start, and give it a couple of minutes
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
```

Then confirm, rather than assuming:

```powershell
docker version --format '{{.Server.Version}}'
docker ps --format '{{.Names}}|{{.Status}}'
```

## Why it happens

Docker's Unix-domain sockets on Windows are zero-byte reparse points. On this
machine they cannot be opened or deleted:

```
GetFileAttributesW              0x420  REPARSE_POINT ARCHIVE   <- the entry reads fine
open (follow reparse)           FAIL  1920 ERROR_CANT_ACCESS_FILE
open (OPEN_REPARSE_POINT)       FAIL  1920 ERROR_CANT_ACCESS_FILE
DeleteFileW                     FAIL  1920 ERROR_CANT_ACCESS_FILE
```

An ordinary file in the same directory passes all three. The second line is the
telling one: `FILE_FLAG_OPEN_REPARSE_POINT` exists precisely to open a reparse
point *without* resolving it, and even that is refused — so the rejection happens
below the tag, in the driver or filesystem layer.

It is self-poisoning. Each start creates a socket the next start cannot remove,
so clearing one directory only moves the failure to the next service in line:
Inference manager, then Secrets Engine, then back again.

Renaming the parent directory works because a rename never opens the child.

## What is known, and what is not

| | |
|---|---|
| `afunix.sys` | present, service running, file dated **2026-08-12** |
| Windows | 11 Pro 25H2, build 26200.9168 |
| Updates | KB5123304, KB5120708 (08-11), KB5121003 (08-12) |
| Last boot before diagnosis | **2026-08-13 00:33** — twenty-six days of uptime |
| Docker broke | 2026-08-13, the day after the driver was replaced |
| Anti-virus | Windows Defender only, no third party |
| Sockets created *today* | same failure, so this is not old files damaged by a new driver |

### The reboot hypothesis: tested, and wrong

The correlation with the update was strong and the machine had not started clean
since, so a reboot was the leading explanation. It was tried on 2026-09-08 at
14:01 and **it did not help**:

- the quarantined sockets still fail all three operations with 1920
- Docker Desktop, started with no workaround at all, failed again at exactly the
  same place — `initializing Inference manager: remove ...\run\dockerInference`
- `PendingFileRenameOperations` is now empty, so nothing was left half-applied

That rules out stale in-memory driver state, which was the whole reason to
suspect the update. The correlation with 2026-08-12 may still be real — a
behaviour change in the new `afunix.sys` rather than a loading problem — but it
is no longer explained by "the driver was replaced under a running system".

The recovery procedure above worked first time after the reboot, all four steps.

### Tested from an elevated shell, 2026-09-08 — three eliminated

An elevated session went through the remaining candidates. None of them was the
cause, and each is written down so nobody spends another outage on it.

**Filter drivers: not the cause.** `fltmc filters` lists only stock Windows
components — bindflt, UCPD, WdFilter, storqosflt, CldFlt, bfs, luafv, Wof,
FileInfo. No third-party anti-virus, nothing unexpected attached to `C:`.

**Filesystem damage: not the cause.** `fsutil dirty query C:` reports the volume
clean, so `chkdsk` has nothing to find.

**The privileged helper service: not the cause, and this one was convincing.**
`com.docker.service` runs as LocalSystem and exists precisely to perform the
operations Docker Desktop cannot do unelevated. It was found **Stopped, with
startup type Manual** — Docker Desktop normally sets it to Automatic — and the
Service Control Manager had no record of it starting in the last four hundred
events. Every symptom fitted: an unelevated Docker unable to delete its own
sockets, an elevated shell able to, a reboot changing nothing because a Manual
service does not start on its own.

It was set to Automatic and started. **Docker was then restarted with the socket
directories deliberately left in place, and failed at exactly the same line:**

```
initializing Inference manager: ... remove ...\run\dockerInference:
The file cannot be accessed by the system.
```

The service is still Running and worth leaving that way — a Docker Desktop
installation is supposed to have it — but it does not explain this.

**One result that does still need explaining.** From the elevated shell, a
quarantined socket file *deleted successfully*, where every unelevated attempt had
failed with 1920. So the refusal does respond to privilege, even though granting
Docker's own privileged helper did not help. Two readings remain, and they have
not been separated:

- an ACL on those specific files that only an administrator's `SeRestorePrivilege`
  can bypass — though the ACL cannot be read either, which fits poorly
- ERROR_CANT_ACCESS_FILE being the ordinary answer for an AF_UNIX socket opened by
  a file API, with the elevated delete taking a different path through the kernel

Nothing here has been tested against a *non-Docker* AF_UNIX socket, which is the
experiment that would separate "Docker's files are special" from "this machine
cannot manage AF_UNIX socket files at all". Python on this machine has no AF_UNIX
support and Windows PowerShell 5.1 has no `UnixDomainSocketEndPoint`, so it needs
a small program in something that does.

### Still to try

- **Create a plain AF_UNIX socket outside Docker and try to delete it.** The one
  experiment that separates a Docker problem from a machine problem. Needs .NET 6+
  or a C program; neither is installed.
- **Docker Desktop 4.78.0 release notes and issue tracker.** If this is a
  regression in how it manages `dockerInference` and `engine.sock`, someone else
  has it.
- **Reinstalling or downgrading Docker Desktop.** The heaviest option, and not to
  be attempted without a current verified backup — which now exists.

Until then the four-step recovery above is the answer, and it works reliably: it
has been used five times on 2026-09-08 and succeeded every time the full sequence
was followed.

## What this cost

Docker was dead from 2026-08-13 to 2026-09-08. In those twenty-six days every
nightly backup called `docker exec` and waited — sixteen hours per night, until
the scheduler gave up. **A hung task raises no alarm.** The scheduled task read
`Ready` the whole time and no backup was produced.

`backup/backup.ps1` now refuses to start when the daemon is unreachable and puts
a hard timeout on every Docker call. Measured against a deliberately broken
engine: it fails in 61 seconds with a non-zero exit, where the old script hung
for sixteen hours.
