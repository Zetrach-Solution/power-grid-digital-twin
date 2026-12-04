# PGDT_SealBackups (SYSTEM, 02:30), run by pw_seal_backups.ps1: copies each finished warehouse archive of the WSL backup folder into
# the sealed folder, which the agents' account may read and not change, and lists it in MANIFEST.sha256; then applies the warehouse
# backup's own retention to the sealed folder (the project lead, 2026-12-01: deletion is rule-driven and automatic). Installed under
# Program Files from governance/guardrails/ by an elevated shell (RUNBOOK, "The sealed copy"). No folder and no account is written
# here: they are host settings (conf/deploy/host.env.template) of the host env file -HostEnv names, read as dt/paths.py reads that
# file, and the account is resolved to its SID at run time. A setting that is missing, or an account that does not resolve, stops
# the run. -DryRun only reads: it prints what a run would seal and delete, and copies, deletes and rewrites nothing.
param([Parameter(Mandatory = $true)][string]$HostEnv, [switch]$DryRun)
$ErrorActionPreference = 'Stop'
function Read-HostSettings([string]$path) {
  # NAME=value per line; a value ends where whitespace and # begin a comment; nothing else is interpreted; an empty value is unset
  $out = @{}
  foreach ($line in [IO.File]::ReadAllLines($path)) {
    if ($line.Trim().TrimStart([char]0xFEFF) -cmatch '^([A-Z][A-Z0-9_]*)=(.*)$') {
      $value = ($Matches[2] -split '\s#', 2)[0].Trim()
      if ($value) { $out[$Matches[1]] = $value }
    }
  }
  return $out
}
$settings = Read-HostSettings $HostEnv
function Get-Setting([string]$name) {
  $value = $settings[$name]
  if (-not $value) { throw "refusing: $name is not set in $HostEnv (conf/deploy/host.env.template)" }
  return $value
}
$src = Get-Setting 'DT_SEAL_SOURCE_DIR'
$dst = Get-Setting 'DT_SEALED_DIR'
$agentName = Get-Setting 'PGDT_AGENTS_ACCOUNT'
try { $agentSid = ([Security.Principal.NTAccount]$agentName).Translate([Security.Principal.SecurityIdentifier]).Value }
catch { throw "refusing: PGDT_AGENTS_ACCOUNT ($agentName) is not an account of this host" }
$pattern = '^lab_database_[0-9]{8}_[0-9]{6}\.7z$'
$manifest = Join-Path $dst 'MANIFEST.sha256'
# The retention is the warehouse backup's own: db/archive_warehouse.py KEEP_DAILY and KEEP_MONTHS (a test holds them equal), applied as
# its to_drop applies them, by the time each archive was written (Copy-Item keeps the source's write time).
$KeepDaily = 7
$KeepMonths = 12
# The breaker: one night drops at most one archive per archive it seals, plus the month that falls past the newest $KeepMonths. More is
# refused unless the folder held more than $BacklogFloor archives before the run, twice what the rule ever leaves, which only a folder
# this rule has never pruned holds (the backlog sealed from 2026-09-30 on). A refused night deletes nothing and fails its ping.
$BacklogFloor = 2 * ($KeepDaily + $KeepMonths)
$inv = [Globalization.CultureInfo]::InvariantCulture
$latin1 = [Text.Encoding]::GetEncoding(28591)   # one byte, one character: the manifest's lines are kept byte for byte
function Sid-Of($identity) { try { return $identity.Translate([Security.Principal.SecurityIdentifier]).Value } catch { return ('UNRESOLVED:' + $identity) } }
function Get-Dropped($items, [string]$clock) {
  # db/archive_warehouse.py to_drop by the items' $clock: all but the newest $KeepDaily and the newest of each of the newest $KeepMonths months
  $newest = @($items | Sort-Object -Property @{Expression = $clock; Descending = $true}, @{Expression = 'Name'; Descending = $true})
  $keep = @{}
  foreach ($i in @($newest | Select-Object -First $KeepDaily)) { $keep[$i.Name] = $true }
  $monthNewest = @{}
  foreach ($i in $newest) {
    $t = $i.$clock
    $m = $t.ToString('yyyy-MM', $inv)
    if (-not $monthNewest.ContainsKey($m)) { $monthNewest[$m] = $i.Name }
  }
  foreach ($m in @($monthNewest.Keys | Sort-Object -Descending | Select-Object -First $KeepMonths)) { $keep[$monthNewest[$m]] = $true }
  $newest | Where-Object { -not $keep.ContainsKey($_.Name) }
}
function Read-ManifestLines([string]$path) {
  # the manifest's lines, each with its own line end, read as one character per byte
  if (Test-Path -LiteralPath $path -PathType Leaf) { [regex]::Split($latin1.GetString([IO.File]::ReadAllBytes($path)), '(?<=\n)') | Where-Object { $_ -ne '' } }
}
function Get-ManifestName([string]$line) { if ($line -cmatch '^[0-9a-fA-F]{64} [ *](.+?)\r?\n?\z') { return $Matches[1] } }
function Get-LinesOf([string]$name) { @($lines | Where-Object { (Get-ManifestName $_) -ceq $name } | ForEach-Object { $_.TrimEnd("`r", "`n") }) -join ' | ' }
# 1. no junction or link on either path or any ancestor of it
foreach ($start in @($src, $dst)) {
  $p = $start
  while ($p) {
    if ((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "refusing: $p is a reparse point" }
    $parent = Split-Path -Parent $p
    if ($parent -eq $p -or [string]::IsNullOrEmpty($parent)) { break }
    $p = $parent
  }
}
# 2. the destination is exactly the sealed set: owner SYSTEM or Administrators, and only SYSTEM, Administrators and the agent (read + execute)
$acl = Get-Acl -LiteralPath $dst
$owner = Sid-Of $acl.GetOwner([Security.Principal.NTAccount])
if (@('S-1-5-18', 'S-1-5-32-544') -notcontains $owner) { throw "refusing: $dst is owned by $($acl.Owner)" }
$writeBits = [Security.AccessControl.FileSystemRights]'WriteData, AppendData, WriteAttributes, WriteExtendedAttributes, Delete, DeleteSubdirectoriesAndFiles, ChangePermissions, TakeOwnership'
foreach ($r in $acl.Access) {
  $s = Sid-Of $r.IdentityReference
  if (@('S-1-5-18', 'S-1-5-32-544', $agentSid) -notcontains $s) { throw "refusing: $dst has an entry for $($r.IdentityReference)" }
  if ($s -eq $agentSid -and (($r.FileSystemRights -band $writeBits) -ne 0)) { throw "refusing: $dst lets the agent account write ($($r.FileSystemRights))" }
}
$dstFull = (Get-Item -LiteralPath $dst -Force).FullName.TrimEnd('\')
# 3. the plan, which only reads. To seal: each archive of the source that is finished, by name pattern, not a link, not already sealed.
#    To delete: what the retention drops from the sealed folder's own archives (files of the folder itself, by name pattern, no link)
#    and those to seal. A rail or the breaker that objects is recorded, and the run then seals, deletes nothing and fails.
$minAge = (Get-Date).AddMinutes(-10)
$toSeal = @(Get-ChildItem -LiteralPath $src -File | Where-Object { $_.Name -cmatch $pattern -and $_.LastWriteTime -lt $minAge -and -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -and -not (Test-Path -LiteralPath (Join-Path $dst $_.Name)) })
$present = @(Get-ChildItem -LiteralPath $dst -File -Force | Where-Object { $_.Name -cmatch $pattern -and -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) })
$refusals = @()
$items = @(foreach ($f in @($present) + @($toSeal)) {
  $stamped = [datetime]::MinValue
  if (-not [datetime]::TryParseExact($f.Name.Substring(13, 15), 'yyyyMMdd_HHmmss', $inv, [Globalization.DateTimeStyles]::None, [ref]$stamped)) {
    $refusals += "the stamp in the name of $($f.Name) is not a time"
  }
  [pscustomobject]@{ Name = $f.Name; Written = $f.LastWriteTime; Stamped = $stamped; Bytes = $f.Length }
})
$sealNames = @($toSeal | ForEach-Object { $_.Name })
$drop = @(Get-Dropped $items 'Written')
$dropByStamp = @(Get-Dropped $items 'Stamped' | ForEach-Object { $_.Name })
$newestDaily = @($items | Sort-Object -Property @{Expression = 'Written'; Descending = $true}, @{Expression = 'Name'; Descending = $true} | Select-Object -First $KeepDaily | ForEach-Object { $_.Name })
# the rails: never an archive sealed this run nor one of the newest $KeepDaily, never fewer than $KeepDaily left, and never an archive the
# stamp in its name keeps (a write time changed by a restore, or by a copy that did not keep it, would move an archive to another month)
foreach ($d in $drop) {
  if ($sealNames -contains $d.Name -or $newestDaily -contains $d.Name) { $refusals += "the plan drops $($d.Name), which is sealed this run or among the newest $KeepDaily" }
}
if (($items.Count - $drop.Count) -lt [Math]::Min($KeepDaily, $items.Count)) { $refusals += "the plan would leave fewer than $KeepDaily archives" }
$moved = @($drop | Where-Object { $dropByStamp -notcontains $_.Name } | ForEach-Object { $_.Name })
if ($moved.Count) { $refusals += "by write time the retention drops $($moved -join ', '), which the stamps in their names keep" }
$before = $items.Count - $toSeal.Count
if ($drop.Count -gt ($toSeal.Count + 1) -and $before -le $BacklogFloor) {
  $refusals += "the plan deletes $($drop.Count) archives for $($toSeal.Count) sealed, from a folder of $before, which is not over the backlog floor of $BacklogFloor"
}
$lines = @(Read-ManifestLines $manifest)
$dropBytes = [long](($drop | Measure-Object -Property Bytes -Sum).Sum)
$kept = $items.Count - $drop.Count
Write-Output "plan: seal $($sealNames.Count); the retention (db/archive_warehouse.py to_drop by write time: the newest $KeepDaily and the newest of each of the newest $KeepMonths months) over $($items.Count) archive(s) keeps $kept and deletes $($drop.Count) ($('{0:N0}' -f $dropBytes) bytes)"
foreach ($n in $sealNames) { Write-Output "  to seal   $n" }
foreach ($d in $drop) {
  $was = Get-LinesOf $d.Name
  if (-not $was) { $was = 'none' }
  Write-Output "  to delete $($d.Name) ($('{0:N0}' -f $d.Bytes) bytes); its manifest line: $was"
}
$refusal = $null
if ($refusals.Count) { $refusal = 'refusing to prune: ' + ($refusals -join '; ') + '; nothing is deleted' }
if ($refusal) { Write-Output "  $refusal" }
if ($DryRun) {
  Write-Output 'dry run: nothing is copied, deleted or rewritten'
  if ($refusal) { throw $refusal }
  return
}
# 4. seal: copy, check the hash, then list in the manifest
foreach ($f in $toSeal) {
  $target = Join-Path $dst $f.Name
  $part = $target + '.part'
  Copy-Item -LiteralPath $f.FullName -Destination $part -Force
  $a = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower()
  $b = (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash.ToLower()
  if ($a -ne $b) { Remove-Item -LiteralPath $part -Force; throw "copy of $($f.Name) differs from the source" }
  Move-Item -LiteralPath $part -Destination $target
  Add-Content -LiteralPath $manifest -Value ("{0}  {1}" -f $b, $f.Name) -Encoding ASCII
  Write-Output "sealed $($f.Name)"
}
# 5. prune, only once every archive of the night is sealed. Each file is checked again just before it goes; then the manifest is rewritten
#    without the deleted archives' lines, every other line byte for byte, through a temporary file that replaces it in one step.
if ($refusal) { throw $refusal }
$lines = @(Read-ManifestLines $manifest)
$deleted = @()
try {
  foreach ($d in $drop) {
    $path = Join-Path $dst $d.Name
    $f = Get-Item -LiteralPath $path -Force
    if ($f.PSIsContainer -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $f.Name -cnotmatch $pattern -or $f.DirectoryName.TrimEnd('\') -ne $dstFull -or $sealNames -contains $f.Name) {
      throw "refusing to delete $($path): not a sealed archive file of the folder itself"
    }
    $size = $f.Length
    Remove-Item -LiteralPath $path -Force
    $deleted += $d.Name
    $was = Get-LinesOf $d.Name
    if (-not $was) { $was = 'none' }
    Write-Output "deleted $($d.Name) ($('{0:N0}' -f $size) bytes); manifest line removed: $was"
  }
} finally {
  if ($deleted.Count -and $lines.Count) {
    $rest = @($lines | Where-Object { $deleted -cnotcontains (Get-ManifestName $_) })
    $tmp = $manifest + '.tmp'
    [IO.File]::WriteAllBytes($tmp, $latin1.GetBytes(($rest -join '')))
    [IO.File]::Replace($tmp, $manifest, [NullString]::Value)
  }
}
