<#
.SYNOPSIS
  Unofficial installer: build a runnable Left 4 Dead 2 (2009 build) from the
  retail DVD. Extracts the disc's .sim/.sid depots, merges them, applies the
  2009-era bin overlay package, and optionally registers the result as Steam
  app 550 and creates desktop/Start Menu shortcuts.

.DESCRIPTION
  Requirements
    - A Left 4 Dead 2 retail DVD (the .sim/.sid files on it).
    - Python 3.8+ with the 'cryptography' package (auto-installed if missing).
    - Steam running, logged into an account that owns Left 4 Dead 2 (app 550).
      Needed only when launching - not required for the install itself.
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
        # classic single-library layout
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
    return $folders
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
# 4. shortcuts
# ---------------------------------------------------------------------------
function New-GameShortcut {
    param([string]$Link, [string]$Target, [string]$Arguments, [string]$WorkDir, [string]$Icon)
    if (-not (Test-Path -LiteralPath $Target)) {
        Write-Warn "Skip shortcut: $Target not found"
        return
    }
    $ws = New-Object -ComObject WScript.Shell
    $sc = $ws.CreateShortcut($Link)
    $sc.TargetPath = $Target
    if ($Arguments) { $sc.Arguments = $Arguments }
    $sc.WorkingDirectory = $WorkDir
    $sc.IconLocation = "$Icon,0"
    $sc.Description = "Left 4 Dead 2 (2009 retail build)"
    $sc.Save()
    Write-Host "    created: $Link"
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

if ((Test-Path -LiteralPath $InstallDir) -and (Get-ChildItem -LiteralPath $InstallDir -Force | Select-Object -First 1)) {
    if (-not $Force) {
        Write-Error2 "Install target is not empty: $InstallDir. Use -Force to overwrite."
        exit 1
    }
    Write-Warn "-Force: clearing existing target..."
    Remove-Item -LiteralPath $InstallDir -Recurse -Force
}

# python + cryptography
Write-Step "Python check"
if (-not (Test-PythonReady $Python)) {
    if (-not (Install-Cryptography $Python)) { exit 1 }
    if (-not (Test-PythonReady $Python)) { exit 1 }
}
Write-Host "    cryptography available."

# extraction
Write-Step "Extracting disc depots + merging + applying bin package"
& $Python $Extractor extract --disc $disc --out $InstallDir --bin-package $BinPackage
if ($LASTEXITCODE -ne 0) {
    Write-Error2 "Extraction failed (exit $LASTEXITCODE)."
    exit 1
}

# steam registration
if ($RegisterWithSteam -and $SteamPath) {
    $libs = Get-SteamLibraries -SteamPath $SteamPath
    if ($libs.Count -gt 0) {
        $appsDir = $libs[0]
        $acf = Join-Path $appsDir "appmanifest_550.acf"
        Write-Step "Registering as Steam app 550"
        if (Test-Path -LiteralPath $acf) {
            if (-not $Force) {
                Write-Warn "appmanifest_550.acf already exists. Skipping (use -Force to overwrite)."
            } else {
                Write-Warn "-Force: overwriting existing appmanifest_550.acf"
                $bytes = (Get-ChildItem -LiteralPath $InstallDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
                Set-Content -LiteralPath $acf -Value @"
"AppState"
{
	"appid"		"550"
	"name"		"Left 4 Dead 2"
	"StateFlags"		"4"
	"installdir"		"Left 4 Dead 2"
	"LastUpdated"		"1258500000"
	"UpdateResult"		"0"
	"SizeOnDisk"		"$bytes"
	"buildid"		"1718"
	"LastOwner"		"0"
	"UpdateQueue"
	{
	}
	"MountedDepots"
	{
	}
	"UserConfig"
	{
	}
	"InstallConfig"
	{
		"UploadLogs"		"0"
	}
}
"@ -Encoding UTF8
                Write-Host "    wrote: $acf"
            }
        } else {
            $bytes = (Get-ChildItem -LiteralPath $InstallDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
            Set-Content -LiteralPath $acf -Value @"
"AppState"
{
	"appid"		"550"
	"name"		"Left 4 Dead 2"
	"StateFlags"		"4"
	"installdir"		"Left 4 Dead 2"
	"LastUpdated"		"1258500000"
	"UpdateResult"		"0"
	"SizeOnDisk"		"$bytes"
	"buildid"		"1718"
	"LastOwner"		"0"
	"UpdateQueue"
	{
	}
	"MountedDepots"
	{
	}
	"UserConfig"
	{
	}
	"InstallConfig"
	{
		"UploadLogs"		"0"
	}
}
"@ -Encoding UTF8
            Write-Host "    wrote: $acf"
            Write-Warn "Steam may detect the content as out of date and offer to 'update' it to the modern build. If it does, decline, or launch via the desktop shortcut instead."
        }
    } else {
        Write-Warn "No Steam library found; skipping Steam registration."
    }
}

# shortcuts
$Exe = Join-Path $InstallDir "left4dead2.exe"
$Ico = Join-Path $InstallDir "left4dead2.ico"
if (-not $NoDesktopShortcut) {
    Write-Step "Desktop shortcut"
    $desktop = [Environment]::GetFolderPath("Desktop")
    New-GameShortcut -Link (Join-Path $desktop "Left 4 Dead 2 (2009).lnk") -Target $Exe -Arguments "-insecure" -WorkDir $InstallDir -Icon $Ico
}
if (-not $NoStartMenuShortcut) {
    Write-Step "Start Menu shortcut"
    $menu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    New-GameShortcut -Link (Join-Path $menu "Left 4 Dead 2 (2009).lnk") -Target $Exe -Arguments "-insecure" -WorkDir $InstallDir -Icon $Ico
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