<#
.SYNOPSIS
  Unofficial installer: build a runnable Left 4 Dead 2 (2009 build) from the
  retail DVD. Thin wrapper around src\l4d2_retail.py (extract + merge + bin
  overlay + shortcuts).

.DESCRIPTION
  Requirements
    - A Left 4 Dead 2 retail DVD (the .sim/.sid files on it).
    - Python 3.8+ with the 'cryptography' package (auto-installed if missing).

  The game installs to a standalone folder OUTSIDE the Steam library
  (default: C:\Games\Left 4 Dead 2 (2009)) and is never registered as Steam
  app 550. This keeps Steam from mistaking the 2009 build for the modern L4D2
  install and wanting to "update" it. Launch via the generated shortcut
  (adds -insecure automatically).

  Parameters
    -DiscPath        Path to the .sim/.sid files (default: auto-detect D:/E:).
    -InstallDir      Target game root override (default: C:\Games\Left 4 Dead 2 (2009)).
    -BinPackage      Path to the overlay package (default: repo packages\bin\2009).
    -Python          Path/command for the Python interpreter (default: python).
    -NoDesktopShortcut / -NoStartMenuShortcut  Skip shortcut creation.
    -Force           Overwrite an existing install dir.

  Notes
    This does NOT download anything. All game content comes from the disc.
    The 2009-era binaries shipped in packages\bin\2009 are Valve's own
    binaries from the original release - the disc's engine cannot host the
    modern client.dll, so the matching 2009 set must be used.
.EXAMPLE
  .\install.ps1 -DiscPath D:\
.EXAMPLE
  .\install.ps1 -DiscPath D:\ -InstallDir "C:\L4D2_2009" -Python "py -3"
#>

[CmdletBinding()]
param(
    [string]$DiscPath,
    [string]$InstallDir,
    [string]$BinPackage,
    [string]$Python = "python",
    [switch]$NoDesktopShortcut,
    [switch]$NoStartMenuShortcut,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Extractor = Join-Path $RepoRoot "src\l4d2_retail.py"
if (-not $BinPackage) { $BinPackage = Join-Path $RepoRoot "packages\bin\2009" }
if (-not $InstallDir) { $InstallDir = "C:\Games\Left 4 Dead 2 (2009)" }

function Write-Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Warn([string]$msg) { Write-Host "WARN: $msg" -ForegroundColor Yellow }
function Write-Error2([string]$msg) { Write-Host "ERROR: $msg" -ForegroundColor Red }

# ---------------------------------------------------------------------------
# 1. locate disc
# ---------------------------------------------------------------------------
function Find-DiscPath {
    param([string]$Candidate)
    if ($Candidate) {
        $p = [System.IO.Path]::GetFullPath($Candidate)
        if ((Test-Path -LiteralPath $p) -and (Get-ChildItem -LiteralPath $p -Filter *.sim -ErrorAction SilentlyContinue)) {
            return $p
        }
        Write-Error2 "No .sim files found in '$p'."
        return $null
    }
    foreach ($d in @("D:", "E:", "F:")) {
        if (Test-Path -LiteralPath "$d\") {
            $sim = Get-ChildItem -LiteralPath "$d\" -Filter *.sim -ErrorAction SilentlyContinue
            if ($sim) { return $d }
        }
    }
    return $null
}

# ---------------------------------------------------------------------------
# 2. python + cryptography
# ---------------------------------------------------------------------------
function Test-PythonReady([string]$PyCmd) {
    try {
        $out = & $PyCmd -c "import cryptography; print('ok')" 2>$null
        return ($out -match "ok")
    } catch { return $false }
}

function Install-Cryptography([string]$PyCmd) {
    Write-Step "Installing the 'cryptography' package..."
    & $PyCmd -m pip install --user --quiet cryptography
    if ($LASTEXITCODE -ne 0) {
        Write-Error2 "Could not install cryptography. Run: $PyCmd -m pip install cryptography"
        return $false
    }
    return $true
}

# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
Write-Step "Disc install"
$disc = Find-DiscPath -Candidate $DiscPath
if (-not $disc) {
    if ($DiscPath) { exit 1 }
    Write-Error2 "Could not find the disc automatically. Retry with -DiscPath <drive>."
    exit 1
}
Write-Host "    disc: $disc"

# target dir (never under the Steam library - standalone install on purpose)
$InstallDir = [System.IO.Path]::GetFullPath($InstallDir)
Write-Host "    target: $InstallDir"

# python + cryptography
Write-Step "Python check"
if (-not (Test-PythonReady $Python)) {
    if (-not (Install-Cryptography $Python)) { exit 1 }
    if (-not (Test-PythonReady $Python)) { exit 1 }
}
Write-Host "    cryptography available."

# the whole install (extract + merge + bin package + shortcuts)
Write-Step "Running install (extract + bin package + shortcuts)"
$pyArgs = @($Extractor, "install", "--disc", $disc, "--out", $InstallDir, "--bin-package", $BinPackage)
if ($NoDesktopShortcut) { $pyArgs += "--no-desktop" }
if ($NoStartMenuShortcut) { $pyArgs += "--no-start-menu" }
if ($Force) { $pyArgs += "--force" }
& $Python @pyArgs
if ($LASTEXITCODE -ne 0) {
    Write-Error2 "Install failed (exit $LASTEXITCODE)."
    exit 1
}

Write-Host ""
Write-Step "Install complete"
Write-Host "    install: $InstallDir"
Write-Host ""
Write-Host "To play:"
Write-Host "  1. Launch via the desktop shortcut 'Left 4 Dead 2 (2009)'"
Write-Host "     (adds -insecure automatically; the 2009 build needs it)."
Write-Host ""
Write-Warn "This install never touches the Steam library - Steam's own Left 4"
Write-Warn "Dead 2 install (and its updates) are completely independent of this one."