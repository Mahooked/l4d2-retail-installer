<#
.SYNOPSIS
  Unofficial installer: build a runnable Left 4 Dead 2 (2009 build) from the
  retail DVD. Thin wrapper around src\install.py (extract + merge + bin
  overlay + optional Steam app 550 registration + shortcuts).

.DESCRIPTION
  Requirements
    - A Left 4 Dead 2 retail DVD (the .sim/.sid files on it).
    - Python 3.8+ with the 'cryptography' package (auto-installed if missing).
    - Steam running (network/ownership features). The Steam account must
      genuinely own Left 4 Dead 2 (app 550) for `-RegisterWithSteam` /
      library-Play to work; without a license use the desktop shortcut or add
      the game as a non-Steam Steam library entry.
    - The game must be launched with -insecure (included in shortcuts; set it
      in Steam -> Properties -> Launch Options when launching via the library).

  Parameters
    -DiscPath        Path to the .sim/.sid files (default: auto-detect D:/E:).
    -InstallDir      Target game root override (default: Steam library).
    -BinPackage      Path to the overlay package (default: repo packages\bin\2009).
    -Python          Path/command for the Python interpreter (default: python).
    -RegisterWithSteam  Write appmanifest_550.acf so it appears in the library.
    -NoDesktopShortcut / -NoStartMenuShortcut  Skip shortcut creation.
    -Force           Overwrite an existing appmanifest_550.acf / install dir.

  Notes
    This does NOT download anything. All game content comes from the disc.
    The 2009-era binaries shipped in packages\bin\2009 are Valve's own
    binaries from the original release - the disc's engine cannot host the
    modern client.dll, so the matching 2009 set must be used.
.EXAMPLE
  .\install.ps1 -DiscPath D:\ -RegisterWithSteam
.EXAMPLE
  .\install.ps1 -DiscPath D:\ -InstallDir "C:\L4D2_2009" -Python "py -3"
#>

[CmdletBinding()]
param(
    [string]$DiscPath,
    [string]$InstallDir,
    [string]$BinPackage,
    [string]$Python = "python",
    [switch]$RegisterWithSteam,
    [switch]$NoDesktopShortcut,
    [switch]$NoStartMenuShortcut,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Extractor = Join-Path $RepoRoot "src\l4d2_retail.py"
if (-not $BinPackage) { $BinPackage = Join-Path $RepoRoot "packages\bin\2009" }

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
# 2. steam library detection
# ---------------------------------------------------------------------------
function Get-SteamInstallPath {
    $path = $null
    foreach ($key in @("HKLM:\SOFTWARE\WOW6432Node\Valve\Steam", "HKLM:\SOFTWARE\Valve\Steam")) {
        if (Test-Path $key) {
            $v = (Get-ItemProperty -Path $key -Name InstallPath -ErrorAction SilentlyContinue).InstallPath
            if ($v -and (Test-Path -LiteralPath $v)) { $path = $v; break }
        }
    }
    if (-not $path) {
        $fallback = "C:\Program Files (x86)\Steam"
        if (Test-Path -LiteralPath $fallback) { $path = $fallback }
    }
    return $path
}

function Get-SteamLibraries {
    param([string]$SteamPath)
    $folders = @()
    if (-not $SteamPath) { return $folders }
    $vdf = Join-Path $SteamPath "steamapps\libraryfolders.vdf"
    if (-not (Test-Path -LiteralPath $vdf)) {
        $apps = Join-Path $SteamPath "steamapps"
        if (Test-Path -LiteralPath $apps) { $folders += $apps }
        return $folders
    }
    $lines = Get-Content -LiteralPath $vdf
    foreach ($line in $lines) {
        $m = [regex]::Match($line.Trim(), '"path"\s+"(.*)"')
        if ($m.Success) {
            $lib = $m.Groups[1].Value -replace '\\\\', '\'
            $apps = Join-Path $lib "steamapps"
            if (Test-Path -LiteralPath $apps) { $folders += $apps }
        }
    }
    return @($folders | Select-Object -Unique)
}

# ---------------------------------------------------------------------------
# 3. python + cryptography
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

$SteamPath = Get-SteamInstallPath
if ($SteamPath) { Write-Host "    steam: $SteamPath" } else { Write-Warn "Steam not detected." }

# target dir
if (-not $InstallDir) {
    if ($RegisterWithSteam -and $SteamPath) {
        $libs = Get-SteamLibraries -SteamPath $SteamPath
        if ($libs.Count -gt 0) {
            $InstallDir = Join-Path $libs[0] "common\Left 4 Dead 2"
        }
    }
}
if (-not $InstallDir) {
    $InstallDir = Join-Path $env:USERPROFILE "Left 4 Dead 2 (2009)"
}
$InstallDir = [System.IO.Path]::GetFullPath($InstallDir)
Write-Host "    target: $InstallDir"

# python + cryptography
Write-Step "Python check"
if (-not (Test-PythonReady $Python)) {
    if (-not (Install-Cryptography $Python)) { exit 1 }
    if (-not (Test-PythonReady $Python)) { exit 1 }
}
Write-Host "    cryptography available."

# the whole install (extract + merge + bin package + steam + shortcuts)
Write-Step "Running install (extract + bin package + Steam + shortcuts)"
$pyArgs = @($Extractor, "install", "--disc", $disc, "--out", $InstallDir, "--bin-package", $BinPackage)
if ($RegisterWithSteam) { $pyArgs += "--steam" }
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
Write-Host "  1. Make sure Steam is running and your account owns Left 4 Dead 2."
Write-Host "  2. Launch via the desktop shortcut (adds -insecure automatically),"
Write-Host "     or via Steam -> library -> Left 4 Dead 2 with '-insecure' set in"
Write-Host "     Properties -> General -> Launch Options."
Write-Host ""
Write-Warn "If Steam offers to update 'Left 4 Dead 2', let it - then restore the"
Write-Warn "2009 build by re-running this installer (disc + package unchanged)."