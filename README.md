# l4d2-retail-installer

Unofficial installer that builds a **runnable Left 4 Dead 2 (2009-era build)**
install from the retail DVD, then puts a desktop shortcut on your machine.

The 2009 build installs to a **standalone folder outside the Steam library**
(default `C:\Games\Left 4 Dead 2 (2009)`) and is **never registered with
Steam** — so Steam can't mistake it for the modern L4D2 install, offer to
"update" it, or re-download the 14 GB current build into it.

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
| Steam (only to play, not to install) | Just needs to be running when you play - no L4D2 ownership required |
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
   It installs to `C:\Games\Left 4 Dead 2 (2009)` by default — deliberately
   outside Steam's own `steamapps\common\Left 4 Dead 2` folder.

### PowerShell / CLI

Alternatively the scripted installer (requires Python):

```powershell
.\install.ps1 -DiscPath D:\
```

or double-click `tools\run_install.bat` (it asks for no parameters; insert the
disc first).

The installer:
   - extracts + merges the disc's 7 depots (`49,908` files),
   - replaces `bin\` and `left4dead2\bin\` with the 2009-era package,
   - writes `steam_appid.txt` (550),
   - creates a desktop shortcut and a Start Menu shortcut (unless disabled),
   - writes **nothing** into any Steam library folder (install lives outside
     Steam's depot layout by design).

### Playing

1. **Start Steam** and sign in (the 2009 build talks to the running Steam
   client — you don't need to own L4D2).
2. Launch via the **desktop shortcut** ("Left 4 Dead 2 (2009)") — it includes
   `-insecure`.

`-insecure` is required by the old build. Steam's own Left 4 Dead 2 install
(if you have one) is completely independent of this one — they use different
folders and never touch each other.

Optionally, you can put a launcher tile in your Steam library by adding the
game as a **non-Steam game** (Steam → *Add a Game* → *Add a Non-Steam Game* →
pick `C:\Games\Left 4 Dead 2 (2009)\left4dead2.exe`). That is just a shortcut,
it causes no downloads and doesn't touch the real L4D2 install.

---

## Parameters

```
-DiscPath <path>          Where the .sim/.sid files are (default: scan D:/E:/F:)
-InstallDir <path>        Target game root (default: C:\Games\Left 4 Dead 2 (2009))
-BinPackage <path>        Bin overlay package (default: .\packages\bin\2009)
-Python <cmd>             Python interpreter (default: python), e.g. "py -3"
-NoDesktopShortcut        Skip the desktop .lnk
-NoStartMenuShortcut      Skip the Start Menu .lnk
-Force                    Overwrite an existing install dir
```

---

## Why no Steam library entry

Earlier versions (and most community guides) install the 2009 build into
`steamapps\common\Left 4 Dead 2\` and write `appmanifest_550.acf` so it shows
up in Steam as "installed". On today's client that does not hold up:

- Steam verifies a 550 install against the **current** depot manifests. This
  build's files are the 2009 manifests, so Steam treats it as out of date and
  either refuses to launch it (`AppError_18`) or wants to re-download the
  modern 14 GB content into your folder.
- The account must own *Left 4 Dead 2* for any of that to even be possible;
  and launching real app 550 would only point at the current build anyway.

So this installer keeps the 2009 build in its own folder outside the Steam
library and never registers it. The game runs standalone with `-insecure` via
the generated desktop shortcut; the only requirement at play time is that a
Steam client is running. If you also want a library tile, add the game as a
**non-Steam game** — that's a plain launcher, no downloads, no interaction
with the real L4D2 install.

**Known caveat:** because `steam_appid.txt` (550) is present in the install,
Steam will happily report you as "playing Left 4 Dead 2" and record playtime
on your account while you use it. That's expected and harmless — it does not
make Steam treat the folder as its own install.

---

## Repo layout

```
L4D2RetailSetup.exe         (release asset) single-file GUI installer built with PyInstaller
install.ps1                 PowerShell installer (thin wrapper over src\install core)
src/l4d2_retail.py          Python core: .sim/.sid parser, AES-CBC decrypt, deflate, merge,
                            bin overlay, standalone-install + shortcuts (no Steam registration)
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
| Steam's own Left 4 Dead 2 starts downloading | That's Steam's modern install (or an addressable entitlement), not this one — this build lives at `C:\Games\Left 4 Dead 2 (2009)` and is never registered with Steam |
| Game won't start / needs Steam | Steam isn't running while you play — start it (no L4D2 ownership needed) |
| Black screen at menu | Known 2009-era issue on modern GPUs; add `-dxlevel 80` to launch options |