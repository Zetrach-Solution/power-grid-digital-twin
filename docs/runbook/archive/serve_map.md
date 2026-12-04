# Serving the map over Tailscale

`dt/publish/serve_map.py` lets the project lead open the current map from their
own devices until the web product exists (IWA-73). It serves
the grid pages (`lead_view.html` first, then `grid_platform.html`, `station_card.html` and `register.html`), read-only, on this
host's Tailscale address only. The root goes to the lead view. The three older national pages are no longer served (grid-0.2.1): they carry per-station
validation tiers and a measured-mean export that the grid release's scope rules out. The files stay in `output/`, and putting one back is a one-line change to `PAGES`.

## Why it is shaped this way

On 2026-09-11 a map preview started with `python -m http.server 8787 --directory
output` listened on every interface of this host for about an hour. That included
its public UTokyo address, and it listed a directory holding measured truth
(`validation/val_daily_fy2024.json`). The Windows rule named "Python" lets
`C:\Program Files\Python312\python.exe` accept any TCP port from any address, so
nothing on the host stopped it. The details are on IWA-73. **A local preview is a
network service. Bind it explicitly, every time.**

The server therefore enforces three things:

| control | what it does |
|---|---|
| bind | only an IPv4 address inside `100.64.0.0/10`; `0.0.0.0`, `::`, LAN and public addresses make it refuse to start |
| allowlist | `lead_view.html`, `grid_platform.html`, `station_card.html`, `register.html` (the three older national pages are not on it); everything else is 404, with no directory listing, and only GET and HEAD are answered |
| scan | each page is scanned before its first serve and again whenever it changes on disk, and the scanned bytes are what gets served; a page naming a `proprietary` smart-meter table is answered 503 |

## Start, stop, restart

From the **main checkout** (`<profile>\Workspace\DSDE\202607_PowerGridDT`),
so the map it serves is the one the pipeline rebuilds. The server, and the
scheduled task below, serve whatever the main checkout holds, so bring it up to
date first. On 2026-09-11 it was 38 commits behind, with no `serve_map.py` at
all, and the task had nothing to start.

```powershell
# bring the main checkout up to date (fast-forward only; stops if it has local commits)
git -C <profile>\Workspace\DSDE\202607_PowerGridDT pull --ff-only

# start (the address comes from `tailscale ip -4`)
& "C:\Program Files\Python312\python.exe" dt\publish\serve_map.py --port 8765

# stop: Ctrl+C in that window, or
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*serve_map.py*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId }

# restart: stop, then start
```

The log goes to the console: one `[scan]` line per page when it is (re)scanned,
and one line per request with the client's address.

**Change the port:** pass `--port N`. If the firewall rule below is installed,
change its `-LocalPort` to match, otherwise the Tailscale devices are refused.

## Checking it is Tailscale-only

After a start or any change, from this host:

```powershell
foreach ($ip in '<tailnet-address>','127.0.0.1','<lan-address>','<wsl-gateway-address>') {
  try { $c = (Invoke-WebRequest "http://${ip}:8765/lead_view.html" -Method Head -TimeoutSec 4 -UseBasicParsing).StatusCode }
  catch { $c = 'refused' }
  "{0,-16} {1}" -f $ip, $c
}
```

Expected: `<tailnet-address>` answers 200 (or 503 with a reason), and every other
address is `refused`. A 200 anywhere else means the bind is wrong: stop it at once.
Then, from another tailnet device, open `http://<tailnet-address>:8765/`.

## Proposed, for the project lead to apply

Both of these are persistent host configuration, which is the project lead's to
change. They are proposed on IWA-73 and not installed.

**Firewall.** The Tailscale adapter is on the Private profile. The existing
"Python" rules already let the server be reached on it, and on every other
interface too. Replace that breadth: a rule scoped to this port, this address and the
tailnet, and the broad rules disabled:

```powershell
New-NetFirewallRule -DisplayName "PGDT map (Tailscale)" -Direction Inbound `
  -Protocol TCP -LocalPort 8765 -LocalAddress <tailnet-address> `
  -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Private
# The two "Python" rules are Windows' auto-created "Query User" rules
# (EdgeTraversalPolicy DeferToUser). Set-NetFirewallRule rejects -RemoteAddress on
# them (HRESULT 0x80070057), so narrowing fails; disable them instead. The map keeps
# working through its own scoped rule above. Done by the project lead on 2026-09-11.
Get-NetFirewallRule -DisplayName "Python" | Where-Object Direction -eq Inbound |
  Disable-NetFirewallRule
# to undo:
Get-NetFirewallRule -DisplayName "Python" | Where-Object Direction -eq Inbound |
  Enable-NetFirewallRule
```

**Start at logon.** A scheduled task, the same mechanism as
`GitHubActionsRunner_PGDT`. The server stops if Tailscale has no address yet,
so the task retries:

```powershell
$a = New-ScheduledTaskAction -Execute "C:\Program Files\Python312\python.exe" `
  -Argument "dt\publish\serve_map.py --port 8765" `
  -WorkingDirectory "<profile>\Workspace\DSDE\202607_PowerGridDT"
$t = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$s = New-ScheduledTaskSettingsSet -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName "PGDT_MapServer_Tailscale" -Action $a -Trigger $t -Settings $s
```

To remove it: `Unregister-ScheduledTask -TaskName PGDT_MapServer_Tailscale`.

## After every redeploy: read what is served

Merged is not served. After a page is rebuilt or the dbt docs are regenerated, run `python governance/served_rungs.py` (read-only, GET only). It fetches the four map pages and the demo gateway's pages including `/dbt/manifest.json` and `/dbt/catalog.json`, fails on an internal station count in any form (6,270, 6,105, 6,095, 6,039), and fails when the dbt manifest was generated before the newest change under `dbt/models/`. The catalogue shows the database's own comments, and two of them on `grid.crosswalk_substation` type a count until migration 038 is applied: exactly those two sites, in the catalogue and its static page, are reported as `KNOWN (038)` and do not fail. Any other rung fails, and the entry itself fails once the sites are no longer served (038 landed): remove `KNOWN_ISSUE_*` from the script then.
