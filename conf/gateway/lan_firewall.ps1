# The one inbound firewall rule for the IIS-network demo origin (the project lead's decision of 2026-11-02; decision 0030 is the precedent).
# Run by the project lead from a clean elevated shell (PGDT_state/platform/clean_elevated_shell.md), after checking the file's sha256 against the card.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File lan_firewall.ps1            adds the rule (idempotent: refuses if a rule of this name exists)
#   powershell -NoProfile -ExecutionPolicy Bypass -File lan_firewall.ps1 -Remove    ROLLBACK: removes that rule and nothing else
#
# The rule is found by its display name, -Name, 'PGDT demo (LAN only)' by default. A rule added before that name carries its earlier
# name on the host, which is not written here: pass it with -Name to remove it (RUNBOOK, "Host settings"). -Remove that matches no rule
# exits 3: a rollback that removed nothing must never read as done.
#
# The rule: TCP 8443 only, to the host's one IIS-network address only, from the IIS network range only (as the existing "LAN only" rules). The remote scope is
# never Any. Closing the demo takes two steps in this order: remove the rule (-Remove), then stop the gateway (disabling a rule does not drop connections
# already open).
#
# The address and the range are facts of the host, never written in the repository: the host settings PGDT_MEMBERS_SITE_ADDRESS and PGDT_MEMBERS_SITE_RANGE
# give them (conf/deploy/host.env.template), asked of dt/paths.py in this checkout: the environment first, then the host env file of the account running
# this shell. There is no default: unset, or not one IPv4 address inside one IPv4 network of prefix 8 to 32, nothing is added (exit 4). -Remove needs neither.
#
# ASCII only: Windows PowerShell 5.1 reads a BOM-less .ps1 as the ANSI codepage.
param([switch]$Remove, [string]$Name = 'PGDT demo (LAN only)')

$Port   = 8443
$Repo   = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
function Get-HostSetting([string]$Name) {
  $py = Join-Path $Repo '.venv\Scripts\python.exe'
  if (-not (Test-Path -LiteralPath $py)) { return $null }
  $value = & $py -I (Join-Path $Repo 'dt\paths.py') $Name
  if ($LASTEXITCODE -ne 0) { return $null }
  return ($value | Select-Object -First 1)
}
function ConvertTo-IPv4Number([string]$Text) {
  if ($Text -notmatch '^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$') { return $null }
  $n = [uint64]0
  foreach ($i in 1..4) { $octet = [int]$Matches[$i]; if ($octet -gt 255) { return $null }; $n = $n * 256 + $octet }
  return $n
}

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  Write-Host 'NOT ELEVATED. Use the clean elevated shell recipe.' -ForegroundColor Red
  exit 1
}

$existing = @(Get-NetFirewallRule -DisplayName $Name -ErrorAction SilentlyContinue)

if ($Remove) {
  if ($existing.Count -eq 0) {
    Write-Host "No rule named '$Name': NOTHING WAS REMOVED, so the demo port may still be open." -ForegroundColor Red
    Write-Host "Find the rule's display name (Get-NetFirewallRule -DisplayName '*PGDT*' or '*LAN only*') and run again with -Remove -Name '<that display name>'."
    exit 3
  }
  $existing | Remove-NetFirewallRule
  Write-Host "Removed '$Name'. Now stop the gateway: docker compose -p pgdt_gateway_lan down  (never with -v)." -ForegroundColor Green
  exit 0
}

if ($existing.Count -gt 0) { Write-Host "A rule named '$Name' already exists: not adding another. Inspect it, or run with -Remove first." -ForegroundColor Yellow; exit 1 }

# The scope, from the host settings: refused unless the range is one IPv4 network of prefix 8 to 32 and the address lies inside it.
$Local  = Get-HostSetting 'PGDT_MEMBERS_SITE_ADDRESS'
$Remote = Get-HostSetting 'PGDT_MEMBERS_SITE_RANGE'
$localNumber = ConvertTo-IPv4Number "$Local"
$rangeOk = $false
if ("$Remote" -match '^([0-9.]+)/(\d{1,2})$') {
  $prefix = [int]$Matches[2]
  $netNumber = ConvertTo-IPv4Number $Matches[1]
  if ($null -ne $netNumber -and $null -ne $localNumber -and $prefix -ge 8 -and $prefix -le 32) {
    $size = [uint64][math]::Pow(2, 32 - $prefix)
    $rangeOk = ($netNumber % $size -eq 0) -and ([math]::Floor($localNumber / $size) -eq [math]::Floor($netNumber / $size))
  }
}
if ($null -eq $localNumber -or -not $rangeOk) {
  Write-Host 'NOTHING ADDED: the host settings PGDT_MEMBERS_SITE_ADDRESS (one IPv4 address) and PGDT_MEMBERS_SITE_RANGE (the IPv4 network, in CIDR notation, that holds it) must both be set (conf/deploy/host.env.template; RUNBOOK, "Host settings").' -ForegroundColor Red
  exit 4
}

New-NetFirewallRule -DisplayName $Name -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -LocalAddress $Local -RemoteAddress $Remote -Profile Any | Out-Null

# Read it back: the scope must be exactly what this file says, and not Any.
$r  = Get-NetFirewallRule -DisplayName $Name
$a  = $r | Get-NetFirewallAddressFilter
$p  = $r | Get-NetFirewallPortFilter
$remoteBack = (@($a.RemoteAddress) -join ',')
Write-Host ("rule: {0} | {1} | {2} | local {3}:{4} | remote {5}" -f $r.DisplayName, $r.Direction, $r.Action, $a.LocalAddress, $p.LocalPort, $remoteBack)
if ($remoteBack -eq 'Any' -or $p.LocalPort -ne "$Port" -or $a.LocalAddress -ne $Local) {
  Write-Host 'The rule read back is not the scoped rule this file means to add: removing it.' -ForegroundColor Red
  $r | Remove-NetFirewallRule
  exit 2
}
Write-Host 'Rule added. Rollback: lan_firewall.ps1 -Remove' -ForegroundColor Green
