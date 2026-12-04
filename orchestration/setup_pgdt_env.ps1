<#
The one recipe for the Python environment of a CI job on a Windows runner (2026-11-22): a venv from requirements_lock.txt with uv, and the repository installed into it
(`-e . --no-deps --no-build-isolation`, so `import dt` works from any folder; pyproject.toml). The lock is the only source of dependencies.

    powershell -File orchestration/setup_pgdt_env.ps1 [-Directory <checkout>] [-NoInstall]

-NoInstall builds the venv from the lock only and does not install the repository into it. The guard of the result uses it: `uv pip install -e .` executes pyproject.toml and any
build hook of the checkout, and that job judges code it must not have run first (it imports nothing from dt).

Used by the composite action .github/actions/setup-pgdt (every workflow job that runs Python) and by the post-merge verify when it builds the merge's first parent. uv is
found on PATH, or in the places a machine-wide or per-user install puts it, so a runner whose service account has no user PATH (NETWORK SERVICE) still finds it.
#>
param([string]$Directory = ".", [switch]$NoInstall)
$ErrorActionPreference = "Continue"      # uv prints progress to stderr; under Stop, Windows PowerShell 5.1 turns that into a terminating error. Exit codes are checked below.

function Find-Uv {
    $c = Get-Command uv -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $places = @(
        "$env:LOCALAPPDATA\Microsoft\WinGet\Links\uv.exe",
        "$env:USERPROFILE\.local\bin\uv.exe",
        "$env:ProgramFiles\uv\uv.exe"
    )
    $places += Get-ChildItem "C:\Users\*\AppData\Local\Microsoft\WinGet\Links\uv.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    $places += Get-ChildItem "C:\Users\*\.local\bin\uv.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    foreach ($p in $places) { if ($p -and (Test-Path $p)) { return $p } }
    throw "uv was not found on PATH or in the usual install places: install it for this runner's account (winget install astral-sh.uv)"
}

$uv = Find-Uv
Push-Location $Directory
try {
    & $uv venv .venv
    if ($LASTEXITCODE -ne 0) { throw "uv venv failed with exit code $LASTEXITCODE" }
    & $uv pip install -p .venv/Scripts/python.exe -r requirements_lock.txt
    if ($LASTEXITCODE -ne 0) { throw "installing the lock failed with exit code $LASTEXITCODE" }
    if (-not $NoInstall) {
        & $uv pip install -p .venv/Scripts/python.exe -e . --no-deps --no-build-isolation
        if ($LASTEXITCODE -ne 0) { throw "installing the repository failed with exit code $LASTEXITCODE" }
    }
    "environment ready: $((Get-Location).Path)\.venv (uv $((& $uv --version) -join ' '))"
} finally {
    Pop-Location
}
