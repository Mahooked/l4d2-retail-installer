# l4d2-retail-installer

Unofficial installer that builds a **runnable Left 4 Dead 2 (2009-era build)**
install from the retail DVD, and can register it with Steam and put an icon on
your desktop.

```
retail DVD (.sim/.sid depots)  +  2009-era bin package  ->  working L4D2 install
```

Nothing is downloaded. Game **content comes 100% from the disc**. The only thing
the installer adds is the matching set of original 2009 game binaries
(see [Why the bin package?](#why-the-bin-package)).

---

## Why this exists

The original *Left 4 Dead 2* release build (2.0.0.0, November 2009) cannot be
booted from the retail disc alone:

- The disc is missing the game's binaries `left4dead2/bin/client.dll` and
  `server.dll` (they shipped via Steam, not on the DVD).
- Modern/mid-era DLLs can't be substituted: the 2009 engine refuses 2013-era
  DLLs (`AppFramework : Unable to create system Physics2 Interface v0.5!`) and
  refuses the Jan-2010 `client.dll` against its own Nov-2009 `engine.dll`
  (`Could not get client.dll interface from library client`).
- The 2009 depot manifests are no longer servable by Steam, so the original
  files can't be fetched officially.

**The only coherent, bootable combination** is the full 2009-era `bin\` +
`left4dead2\bin\` set together with the disc content. That set lives in
`packages/bin/2009/`. The installer applies it and verifies the disc extract,
producing a build identical to the one tested to reach the main menu.

This project simply automates: *extract disc -> merge depots -> overlay the
matching 2009 binaries -> register shortcut(s).*

---

## Requirements

| What | Notes |
|---|---|
| Left 4 Dead 2 **retail DVD** (or a folder with the `.sim`/`.sid` files) | All game data comes from here |
| Windows + PowerShell 5.1+ | Built in on Win10/11 |
| Python 3.8+ with `cryptography` | Auto-installed by the script if missing |
| Steam (only to play, not to install) | Logged into an account that owns *Left 4 Dead 2* (app 550) |
| ~11 GB free disk space | The extracted build is ~9.4 GB |

---

## Quick start

### Setup GUI (recommended)

Just run the installer: **`L4D2RetailSetup.exe`** (from the [releases](https://github.com/Mahooked/l4d2-retail-installer/releases)
page). It is a single self-contained file — no Python, no PowerShell setup
needed.

1. Put the DVD in your drive.
2. Start `L4D2RetailSetup.exe`.
3. The disc is auto-detected; hit **Install**. The wizard shows progress while
   it extracts the disc, applies the 2009 binaries, and creates the shortcuts.

### PowerShell / CLI

Alternatively the scripted installer (requires Python):

```powershell
.\install.ps1 -DiscPath D:\ -RegisterWithSteam
```

or double-click `tools\run_install.bat` (it asks for no parameters; insert the
disc first).

The installer:
   - extracts + merges the disc's 7 depots (`49,908` files),
   - replaces `bin\` and `left4dead2\bin\` with the 2009-era package,
   - writes `steam_appid.txt` (550),
   - writes `appmanifest_550.acf` (only with `-RegisterWithSteam`),
   - creates a desktop shortcut and a Start Menu shortcut (unless disabled).

### Playing

1. **Start Steam** and sign in (the 2009 build talks to the running Steam
   client).
2. Launch via the **desktop shortcut** ("Left 4 Dead 2 (2009)") — it includes
   `-insecure`.

To also get a Steam library entry without owning app 550, add the game as a
**non-Steam game** (this is just a launcher; it works for any account):
Steam → *Add a Game* (bottom-left) → *Add a Non-Steam Game* → pick
`left4dead2.exe` from
`steamapps\common\Left 4 Dead 2\`. Launch options set on that entry to
`-insecure` will be applied.

`-insecure` is required by the old build. Shortcuts add it for you.

---

## Parameters

```
-DiscPath <path>          Where the .sim/.sid files are (default: scan D:/E:/F:)
-InstallDir <path>        Target game root (default: <SteamLibrary>\steamapps\common\Left 4 Dead 2)
-BinPackage <path>        Bin overlay package (default: .\packages\bin\2009)
-Python <cmd>             Python interpreter (default: python), e.g. "py -3"
-RegisterWithSteam        Write appmanifest_550.acf into the first Steam library
-NoDesktopShortcut        Skip the desktop .lnk
-NoStartMenuShortcut      Skip the Start Menu .lnk
-Force                    Overwrite an existing install dir / appmanifest
```

---

## Steam notes & risks

`-RegisterWithSteam` places the build at
`steamapps\common\Left 4 Dead 2\` and writes `appmanifest_550.acf` so it shows
in your library as "Left 4 Dead 2".

**Known caveats**

- `-RegisterWithSteam` (app 550) only works if the **Steam account is actually
  licensed for Left 4 Dead 2**. Steam serves the launch metadata strictly to
  licensed accounts; without a license the library Play button fails
  immediately (Steam error `AppError_18`, "app info unavailable") because the
  client gets no appinfo from its servers. Use the desktop shortcut or a
  non-Steam library entry instead when the account isn't the owner.
- Steam knows the current L4D2 depot manifest. When you install an old build
  under the real app ID, Steam can decide the content is out of date and offer
  to "update" it back to the modern build. If that happens:
  - decline the update, or
  - just launch via the desktop shortcut, or
  - re-run the installer afterwards (the disc + package are untouched, so
    restoring takes minutes).
- Do **not** run `-RegisterWithSteam` over an existing modern L4D2 install
  unless you mean to replace it — the installer refuses unless `-Force`.
- The overlay is per-account, not a new app ID. Achievements/library time etc.
  attach to your normal Left 4 Dead 2 (550) record.

---

## Repo layout

```
L4D2RetailSetup.exe         (release asset) single-file GUI installer built with PyInstaller
install.ps1                 PowerShell installer (thin wrapper over src\install core)
src/l4d2_retail.py          Python core: .sim/.sid parser, AES-CBC decrypt, deflate, merge,
                            Steam app-550 registration (appmanifest_550.acf), shortcuts
src/setup_gui.py            tkinter setup wizard ("L4D2 Retail Setup")
tools/run_install.bat       Double-click launcher for install.ps1
packages/bin/2009/          Valve's 2009-era bin overlay (bin\ + left4dead2\bin\)
packages/steam_appid.txt    App ID marker (550)
requirements.txt            python dependency (cryptography)
```

## Building the setup exe

```powershell
pip install pyinstaller cryptography
python -m PyInstaller --noconfirm --onefile --windowed --name L4D2RetailSetup `
  --paths src --add-data "packages;packages" src\setup_gui.py
```

`cryptography` (with its bundled OpenSSL) and the `packages\bin\2009` overlay
are embedded into the single `.exe`, so the GUI needs neither Python nor the
repo at run time. Verify a build headlessly:

```powershell
dist\L4D2RetailSetup.exe --cli-install --disc D:\ --out C:\l4d2_test `
  --no-desktop --no-start-menu --log build.log
```

## How the disc extraction works

The DVD stores the game in Steam's legacy backup format:
- `Left 4 Dead 2_disk1.sim` — index: header, filename strings, and a row table
  (per file: depot id, path, data offset into the `.sid` files, size).
- `Left 4 Dead 2_disk1_N.sid` — raw data blocks (AES-256-CBC encrypted with
  each depot's key, some blocks additionally raw-deflate compressed).

`l4d2_retail.py` walks the index, decrypts/expands every block, and writes a
merged `Left 4 Dead 2\` tree (depot id gives the install path; the single
cross-depot collision — `l4d2_intro.bik` — is won by depot 552, matching the
normal Steam mount order). Per-depot decryption keys used here are the same
`DecryptionKey` values the Steam client itself keeps in `config.vdf` for
licensed accounts.

---

## Legal

- This repository **does not redistribute game content**. All `.vpk`/`.pak`
  content and data come from your own disc at install time.
- `packages/bin/2009/` contains **Valve's original binaries** (Copyright Valve
  Corporation), needed for interoperability with the retail disc as described
  above. You are expected to own the game.
- The scripts themselves are MIT licensed (see `LICENSE`).
- Unsupported by Valve; use at your own risk.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No .sim files found` | Wrong drive/path; verify the DVD is inserted and pass `-DiscPath` |
| `encrypted block, no key` / bad magic | The `.sim`/`.sid` files aren't an L4D2 disc set |
| `Could not get client.dll interface...` | You re-launched with a swapped/mismatched DLL set — re-run the installer |
| Steam starts downloading L4D2 | It wants to modernize; decline, or launch via desktop shortcut |
| Steam library Play does nothing / `AppError_18` | The account doesn't own app 550 — Steam won't serve launch info. Launch via the desktop shortcut, or add `left4dead2.exe` as a **non-Steam game** in the Steam library |
| Game won't start / needs Steam | Steam isn't running, or the account doesn't own app 550 |
| Black screen at menu | Known 2009-era issue on modern GPUs; add `-dxlevel 80` to launch options |