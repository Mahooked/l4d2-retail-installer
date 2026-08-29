#!/usr/bin/env python3
"""l4d2_retail - build a runnable Left 4 Dead 2 (2009) install from the retail DVD
depots (.sim/.sid legacy Steam backup format), combined with a 2009-era bin
overlay package.

No game content is bundled in this repository; the disc supplies every content
file.  Only the extracted result (identical to the retail build) is produced.

Requires: Python 3.8+, `cryptography` (pip install cryptography)
"""

from __future__ import annotations

import argparse
import binascii
import os
import shutil
import struct
import sys
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:  # pragma: no cover
    Cipher = None

SIM_MAGIC = 0x3FD04C1F
CHUNK_SIZE = 0x4000

F_ENCRYPTED = 1
F_COMPRESSED = 2

# 16-byte suffix appended to each depot's 16-byte DecryptionKey from
# Steam's config.vdf "depots" section to form the 32-byte AES-256 key.
KEY2_CONSTANT = bytes(
    [0xA8, 0x19, 0x4D, 0x02, 0x19, 0x3C, 0xD0, 0x37,
     0x92, 0x93, 0x7D, 0x27, 0x59, 0x0A, 0xEC, 0xBD]
)

# depot id -> 16-byte DecryptionKey (read from the official Steam client's
# config.vdf on a machine that has the game licensed).
LEGACY_KEYS = {
    551: "C7B70DDD9208E8CD357823A58BA82C0A",
    552: "C6E471F5768ACB080BA4F7919CAF8F45",
    555: "DDC5B12CC01BA5F947D6E82552F15B78",
    556: "DFBB708DCBEDE7FA7767D3F809A5C612",
    557: "DF466C1780C5BEE4E845A8C78BD7B93C",
    558: "82417E72D965BC1CC9519360375C4E14",
    559: "F71EAE9610A92AF81966F43E7253A448",
}

# Install order: on path collisions the lowest depot id wins (mirrors the
# normal Steam depot mount order for this game).
DEPOT_ORDER = [551, 552, 555, 556, 557, 558, 559]


class DiscNotFoundError(Exception):
    pass


class CipherUnavailableError(Exception):
    pass


# --------------------------------------------------------------------------
# low-level helpers
# --------------------------------------------------------------------------

def read_exact(fp, n: int) -> bytes:
    data = fp.read(n)
    if len(data) != n:
        raise EOFError("short read (%d of %d bytes)" % (len(data), n))
    return data


def aes_ecb_dec(key: bytes, data: bytes) -> bytes:
    c = Cipher(algorithms.AES(key), modes.ECB())
    d = c.decryptor()
    return d.update(data) + d.finalize()


class _CbcDecryptor:
    def __init__(self, key: bytes, iv: bytes):
        self._d = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()

    def update(self, data: bytes) -> bytes:
        return self._d.update(data)

    def finalize(self) -> bytes:
        try:
            return self._d.finalize()
        except Exception:
            return b""


def parse_sim_header(fp):
    b = read_exact(fp, 16)
    magic, unk2, unk3, size = struct.unpack("<IIII", b)
    if magic != SIM_MAGIC:
        raise ValueError("not a .sim file (bad magic 0x%08x)" % magic)
    return unk2, unk3, size


def parse_rows(fp, sim_size: int) -> Tuple[int, int, List[dict]]:
    # <off_file u32> <off_path u32> <depot u32> <data_offset u64>
    # <file_size u64> <disk_no u8> <disk_file_no u8> <unk8 u16>  = 32 bytes
    fp.seek(16 + sim_size)
    b = read_exact(fp, 8)
    tbl_size, row_count = struct.unpack("<II", b)
    rows = []
    for _ in range(row_count):
        rb = read_exact(fp, 32)
        (off_file, off_path, depot, data_offset,
         file_size, disk_no, disk_file_no, unk8) = struct.unpack("<IIIQQBBH", rb)
        rows.append({
            "off_file": off_file,
            "off_path": off_path,
            "depot": depot,
            "data_offset": data_offset,
            "file_size": file_size,
            "disk_no": disk_no,
            "disk_file_no": disk_file_no,
            "unk8": unk8,
        })
    return tbl_size, row_count, rows


def rows_to_path(rows: List[dict], strings: bytes) -> List[str]:
    """Relative game-root path per row. Each depot stores paths relative to
    the final game root, so the depot segment is dropped; collisions are
    resolved by depot order (see DiscExtractor.marshal)."""
    paths = []
    for r in rows:
        path = strings[r["off_path"]: strings.find(b"\0", r["off_path"])].decode("utf-8", "replace")
        name = strings[r["off_file"]: strings.find(b"\0", r["off_file"])].decode("utf-8", "replace")
        parts = [path, name]
        paths.append("/".join(p for p in parts if p != ""))
    return paths


def find_disc_files(disc_path: Path) -> Tuple[Path, List[Path]]:
    sims = sorted(disc_path.glob("*.sim"))
    if not sims:
        raise DiscNotFoundError(
            "no .sim files found in '%s' - is this the retail L4D2 DVD?" % disc_path
        )
    if len(sims) > 1:
        # pick the one that has matching .sid files
        for s in sims:
            sids = [p for p in disc_path.glob(s.stem + "_*.sid")]
            if sids:
                return s, sids
        raise DiscNotFoundError("no .sid data files found next to .sim on disc")
    sim = sims[0]
    sids = sorted(disc_path.glob(sim.stem + "_*.sid"))
    if not sids:
        raise DiscNotFoundError(
            "no .sid files next to %s" % sim.name
        )
    return sim, sids


def parse_block_header(fp) -> dict:
    b = read_exact(fp, 8)
    size = int.from_bytes(b[0:3], "little")
    pad = b[3]
    chunk_size = int.from_bytes(b[4:7], "little")
    flags = b[7]
    if flags > (F_ENCRYPTED | F_COMPRESSED):
        raise ValueError("bad block flags 0x%02x" % flags)
    if pad > size:
        raise ValueError("padSize > size")
    return {"size": size, "pad": pad, "chunk_size": chunk_size, "flags": flags}


def _dos_to_epoch(date: int, time: int):
    import datetime
    year = ((date >> 9) & 0x7F) + 1980
    month = (date >> 5) & 0x0F
    day = date & 0x1F
    hour = (time >> 11) & 0x1F
    minute = (time >> 5) & 0x3F
    second = (time & 0x1F) * 2
    try:
        return int(datetime.datetime(year, month, day, hour, minute, second).timestamp())
    except ValueError:
        return None


# --------------------------------------------------------------------------
# extraction
# --------------------------------------------------------------------------

class DiscExtractor:
    def __init__(self, sim: Path, sids: List[Path], keys: Optional[dict] = None):
        self.sim = sim
        self.sids = sids
        self.keys = keys if keys is not None else LEGACY_KEYS
        self._sid_handles: Dict[int, object] = {}

    def _open_sid(self, idx: int):
        h = self._sid_handles.get(idx)
        if h is None:
            h = open(self.sids[idx], "rb")
            self._sid_handles[idx] = h
        return h

    def close(self):
        for h in self._sid_handles.values():
            try:
                h.close()
            except Exception:
                pass
        self._sid_handles.clear()

    def read_game(self) -> Tuple[List[dict], bytes]:
        with open(self.sim, "rb") as fp:
            _, _, size = parse_sim_header(fp)
            fp.seek(16)
            strings = fp.read(size)
            _, _, rows = parse_rows(fp, size)
        return rows, strings

    def marshal(self) -> dict:
        """Unique game-root relative path -> row, choosing the lowest depot id
        on collision (matches Steam's mount order for this game)."""
        rows, strings = self.read_game()
        paths = rows_to_path(rows, strings)
        chosen: Dict[str, int] = {}
        for i, (p, r) in enumerate(zip(paths, rows)):
            cur = chosen.get(p)
            if cur is None or r["depot"] < rows[cur]["depot"]:
                chosen[p] = i
        return {"rows": rows, "strings": strings, "paths": paths, "chosen": chosen}

    def extract_file(self, row: dict, dest: Path, strings: bytes) -> Tuple[int, Optional[int]]:
        """Write one file; returns (bytes written, mtime epoch or None)."""
        depot_key = None
        k = self.keys.get(row["depot"])
        if k is not None:
            depot_key = bytes.fromhex(k) + KEY2_CONSTANT
        else:
            # file may still be unencrypted
            pass

        sid_idx = row["disk_file_no"]
        if sid_idx >= len(self.sids):
            raise ValueError("row wants sid #%d but only %d on disc" % (sid_idx, len(self.sids)))

        fp = self._open_sid(sid_idx)
        cur_sid_size = os.path.getsize(self.sids[sid_idx])

        if row["data_offset"] >= cur_sid_size:
            raise ValueError("data offset beyond first .sid")

        total_out = 0
        next_block_offset = row["data_offset"]
        file_size = row["file_size"]
        mtime = None

        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as out:
            while total_out < file_size:
                if next_block_offset >= cur_sid_size:
                    fp = self._open_sid(sid_idx + 1)
                    sid_idx += 1
                    cur_sid_size = os.path.getsize(self.sids[sid_idx])
                    next_block_offset = 0
                else:
                    fp.seek(next_block_offset)

                hdr = parse_block_header(fp)
                next_block_offset = fp.tell() + hdr["size"]

                block_left = hdr["size"] - hdr["pad"]
                encrypted = bool(hdr["flags"] & F_ENCRYPTED)
                compressed = bool(hdr["flags"] & F_COMPRESSED)

                if encrypted and depot_key is None:
                    raise ValueError(
                        "no decryption key for depot %s" % row["depot"]
                    )

                cipher = None
                count = block_left
                if encrypted:
                    ivenc = read_exact(fp, 16)
                    iv = aes_ecb_dec(depot_key, ivenc)
                    cipher = _CbcDecryptor(depot_key, iv)
                    count = hdr["size"] - 16

                buf = bytearray()
                while count > 0:
                    nxt = min(CHUNK_SIZE, count)
                    raw = read_exact(fp, nxt)
                    if cipher is not None:
                        raw = cipher.update(raw)
                    buf += raw
                    count -= nxt
                if cipher is not None:
                    buf += cipher.finalize()
                data = bytes(buf[:block_left])

                if compressed:
                    if len(data) < 30 or data[0:4] != b"PK\x03\x04":
                        raise ValueError("bad PK signature block")
                    fns, efs = struct.unpack("<HH", data[26:30])
                    header_size = 30 + fns + efs
                    wanted_crc = struct.unpack("<I", data[14:18])[0]
                    mod_time = struct.unpack("<H", data[10:12])[0]
                    mod_date = struct.unpack("<H", data[12:14])[0]
                    if mtime is None:
                        mtime = _dos_to_epoch(mod_date, mod_time)
                    d = zlib.decompressobj(-15)
                    inflated = d.decompress(data[header_size:])
                    out.write(inflated)
                    crc = binascii.crc32(inflated) & 0xFFFFFFFF
                    total_out += len(inflated)
                    if wanted_crc and crc != wanted_crc:
                        raise ValueError("CRC mismatch in compressed block")
                else:
                    out.write(data)
                    total_out += len(data)

        if total_out != file_size:
            raise ValueError(
                "size mismatch for %s: got %d want %d" % (dest, total_out, file_size)
            )
        return total_out, mtime

    def extract_all(self, out_root: Path, quiet: bool = False, show_every: int = 1000,
                    progress=None):
        """Extract the merged tree. `progress(files, bytes, files_total, bytes_total)`
        is invoked after every file when provided."""
        m = self.marshal()
        rows, strings, chosen = m["rows"], m["strings"], m["chosen"]
        files_total = len(chosen)
        bytes_total = sum(rows[i]["file_size"] for i in chosen.values())
        total_bytes = 0
        n = 0
        for rel, idx in chosen.items():
            row = rows[idx]
            dest = (out_root / rel).resolve()
            if dest.exists():
                # collision already written by a lower depot
                continue
            bytes_written, mtime = self.extract_file(row, dest, strings)
            if mtime is not None:
                os.utime(dest, (mtime, mtime))
            total_bytes += bytes_written
            n += 1
            if progress is not None:
                progress(n, total_bytes, files_total, bytes_total)
            elif not quiet and n % show_every == 0:
                print("  extracted %d files, moved %d MiB" % (n, total_bytes >> 20), flush=True)
        return n, total_bytes


# --------------------------------------------------------------------------
# bin overlay package
# --------------------------------------------------------------------------

def apply_bin_package(game_root: Path, pkg: Path) -> None:
    """Replace bin/ and left4dead2/bin/ with the 2009-era package, write appid."""
    pkg_bin = pkg / "bin"
    pkg_l4d2_bin = pkg / "left4dead2" / "bin"
    for p in pkg_bin, pkg_l4d2_bin:
        if not p.is_dir():
            raise FileNotFoundError("bin package missing %s" % p)

    for rel in ["bin", "left4dead2/bin"]:
        target = game_root / rel
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        (game_root / rel).mkdir(parents=True, exist_ok=True)

    for src in pkg_bin.iterdir():
        if src.is_file():
            shutil.copy2(src, game_root / "bin" / src.name)
    for src in pkg_l4d2_bin.iterdir():
        if src.is_file():
            shutil.copy2(src, game_root / "left4dead2" / "bin" / src.name)

    appid = pkg / "steam_appid.txt"
    if not appid.exists():
        appid = Path(__file__).resolve().parent.parent / "packages" / "steam_appid.txt"
    if appid.exists():
        shutil.copy2(appid, game_root / "steam_appid.txt")


# --------------------------------------------------------------------------
# steam registration + shortcuts
# --------------------------------------------------------------------------

APPID = "550"


def find_steam_path():
    import winreg
    for hive, subkey in (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
    ):
        try:
            with winreg.OpenKey(hive, subkey) as k:
                val, _ = winreg.QueryValueEx(k, "InstallPath")
            if val and Path(val).exists():
                return Path(val)
        except OSError:
            continue
    for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
        if Path(p).exists():
            return Path(p)
    return None


def steam_library_apps(steam_path):
    """steamapps dirs: the primary one first, then libraryfolders.vdf entries."""
    import re
    apps = []
    primary = Path(steam_path) / "steamapps"
    if not primary.exists():
        return apps
    apps.append(primary)
    vdf = primary / "libraryfolders.vdf"
    if vdf.exists():
        try:
            txt = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            txt = ""
        for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
            p = Path(m.group(1).replace("\\\\", "\\")) / "steamapps"
            if p.exists():
                apps.append(p)
    seen, deduped = set(), []
    for a in apps:
        key = str(a.resolve())
        if key not in seen:
            seen.add(key)
            deduped.append(a)
    return deduped


def install_size_bytes(game_root: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(str(game_root)):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def write_appmanifest(steamapps_dir: Path, game_root: Path, force: bool = False):
    """Write appmanifest_%s.acf next to the install. Returns (acf_path, wrote),
    where wrote is False when an existing manifest was left untouched."""
    acf = steamapps_dir / ("appmanifest_%s.acf" % APPID)
    if acf.exists() and not force:
        return acf, False
    size = install_size_bytes(game_root)
    content = (
        '"AppState"\n'
        '{\n'
        '\t"appid"\t\t"550"\n'
        '\t"name"\t\t"Left 4 Dead 2"\n'
        '\t"StateFlags"\t\t"4"\n'
        '\t"installdir"\t\t"Left 4 Dead 2"\n'
        '\t"LastUpdated"\t\t"1258500000"\n'
        '\t"UpdateResult"\t\t"0"\n'
        '\t"SizeOnDisk"\t\t"%d"\n'
        '\t"buildid"\t\t"1718"\n'
        '\t"LastOwner"\t\t"0"\n'
        '\t"UpdateQueue"\n'
        '\t{\n'
        '\t}\n'
        '\t"MountedDepots"\n'
        '\t{\n'
        '\t}\n'
        '\t"UserConfig"\n'
        '\t{\n'
        '\t}\n'
        '\t"InstallConfig"\n'
        '\t{\n'
        '\t\t"UploadLogs"\t\t"0"\n'
        '\t}\n'
        '}\n'
    ) % size
    steamapps_dir.mkdir(parents=True, exist_ok=True)
    acf.write_text(content, encoding="utf-8")
    return acf, True


def _psq(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


_PS_SHORTCUT = (
    "$ws = New-Object -ComObject WScript.Shell;"
    "$sc = $ws.CreateShortcut({link});"
    "$sc.TargetPath = {target};"
    "$sc.Arguments = {args};"
    "$sc.WorkingDirectory = {wd};"
    "$sc.IconLocation = {icon} + ',0';"
    "$sc.Description = 'Left 4 Dead 2 (2009 retail build)';"
    "$sc.Save();"
    "Write-Output ({link})"
)


def new_shortcut(link, target, arguments="-insecure", work_dir=None, icon=None):
    import subprocess
    work_dir = work_dir or str(Path(target).parent)
    icon = icon or str(target)
    script = _PS_SHORTCUT.format(
        link=_psq(link), target=_psq(target), args=_psq(arguments),
        wd=_psq(work_dir), icon=_psq(icon),
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", script],
        capture_output=True, text=True, timeout=60,
    )
    if r.returncode == 0 and Path(link).exists():
        return Path(link)
    return None


def create_shortcuts(game_root: Path, desktop: bool = True, start_menu: bool = True):
    exe = game_root / "left4dead2.exe"
    ico = game_root / "left4dead2.ico"
    icon = ico if ico.exists() else exe
    made = []

    def desktop_dir():
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            ctypes.windll.shell32.SHGetFolderPathW(None, 16, None, 0, buf)  # DESKTOPDIRECTORY
            if buf.value:
                return Path(buf.value)
        except Exception:
            pass
        return Path.home() / "Desktop"

    if desktop:
        l = new_shortcut(desktop_dir() / "Left 4 Dead 2 (2009).lnk", exe, work_dir=game_root, icon=icon)
        if l:
            made.append(l)
    if start_menu:
        menu = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs"
        l = new_shortcut(menu / "Left 4 Dead 2 (2009).lnk", exe, work_dir=game_root, icon=icon)
        if l:
            made.append(l)
    return made


def run_install(disc, out, bin_package, register_steam: bool = False,
                desktop: bool = True, start_menu: bool = True,
                force: bool = False, keys=None, log=print, progress=None) -> dict:
    """Full install: extract disc -> apply bin package -> optional Steam app 550
    registration -> desktop/Start Menu shortcuts. `progress` mirrors the
    signature of DiscExtractor.extract_all."""
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        if not force:
            raise FileExistsError(
                "install target is not empty: %s (re-run with force)" % out
            )
        log("WARN: -force: clearing existing target: %s" % out)
        shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)

    result = {"files": 0, "bytes": 0, "steam_path": None, "acf": None,
              "acf_wrote": False, "shortcuts": []}

    sim, sids = find_disc_files(Path(disc))
    log("disc: %s (%d data files)" % (sim.name, len(sids)))
    ex = DiscExtractor(sim, sids, keys)
    try:
        n, total = ex.extract_all(out, quiet=True, progress=progress)
    finally:
        ex.close()
    result["files"], result["bytes"] = n, total
    log("extracted %d files, %d MiB" % (n, total >> 20))

    if bin_package:
        log("applying bin package: %s" % Path(bin_package))
        apply_bin_package(out, Path(bin_package))
        log("bin package applied")

    if register_steam:
        steam = find_steam_path()
        result["steam_path"] = steam
        if steam:
            log("steam: %s" % steam)
            log("NOTE: app-550 registration only launches if the Steam account owns Left 4 Dead 2")
            libs = steam_library_apps(steam)
            for apps in libs:
                acf, wrote = write_appmanifest(apps, out, force=force)
                result["acf"], result["acf_wrote"] = acf, wrote
                if acf.exists():
                    log("steam manifest: %s" % acf)
                    if not wrote:
                        log("appmanifest_550.acf already exists - left untouched (use --force to overwrite)")
                    break
            else:
                log("WARN: no Steam library found; skipping Steam registration")
        else:
            log("WARN: Steam not detected; skipping Steam registration")

    result["shortcuts"] = create_shortcuts(out, desktop=desktop, start_menu=start_menu)
    log("shortcuts created: %d" % len(result["shortcuts"]))
    return result


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="l4d2_retail",
        description="Build a runnable L4D2 (2009) install from the retail disc.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("extract", help="extract + merge + apply bin package")
    p.add_argument("--disc", required=True, help="path to the DVD/depot files (.sim/.sid)")
    p.add_argument("--out", required=True, help="target game root (e.g. steamapps\\common\\Left 4 Dead 2)")
    p.add_argument("--bin-package", default=None, help="path to packaged bin/ + left4dead2/bin/ overlay")
    p.add_argument("--keys", default=None, help="path to JSON mapping depot id -> hex key (optional)")
    p.add_argument("-q", "--quiet", action="store_true")

    p = sub.add_parser("install", help="full install: extract + bin package + Steam registration + shortcuts")
    p.add_argument("--disc", required=True, help="path to the DVD/depot files (.sim/.sid)")
    p.add_argument("--out", required=True, help="target game root")
    p.add_argument("--bin-package", default=None, help="path to the 2009-era bin overlay package")
    p.add_argument("--keys", default=None, help="path to JSON mapping depot id -> hex key (optional)")
    p.add_argument("--steam", action="store_true", help="register as Steam app 550 (writes appmanifest_550.acf)")
    p.add_argument("--no-desktop", dest="desktop", action="store_false", help="skip the desktop shortcut")
    p.add_argument("--no-start-menu", dest="start_menu", action="store_false", help="skip the Start Menu shortcut")
    p.add_argument("--force", action="store_true", help="overwrite an existing target / manifest")

    args = ap.parse_args(argv)

    if Cipher is None:
        raise CipherUnavailableError(
            "the 'cryptography' package is required (pip install cryptography)"
        )

    def _load_keys():
        if not args.keys:
            return None
        import json
        return {int(k): v for k, v in json.loads(Path(args.keys).read_text()).items()}

    if args.cmd == "extract":
        keys = _load_keys()
        disc = Path(args.disc)
        out = Path(args.out)
        print("disc: %s" % disc)
        print("target: %s" % out)
        sim, sids = find_disc_files(disc)
        print("sim:  %s" % sim.name)
        print("sid:  %d data files" % len(sids))
        ex = DiscExtractor(sim, sids, keys)
        try:
            n, total = ex.extract_all(out, quiet=args.quiet)
        finally:
            ex.close()
        print("extracted %d files, %d MiB" % (n, total >> 20))

        if args.bin_package:
            print("applying bin package: %s" % args.bin_package)
            apply_bin_package(out, Path(args.bin_package))
            print("bin package applied (66 files + steam_appid.txt)")

        print("done.")
        return 0

    if args.cmd == "install":
        run_install(
            args.disc, args.out, args.bin_package,
            register_steam=args.steam, desktop=args.desktop,
            start_menu=args.start_menu, force=args.force,
            keys=_load_keys(),
        )
        print("done.")
        return 0

    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except DiscNotFoundError as e:
        print("ERROR: %s" % e)
        sys.exit(2)
    except CipherUnavailableError as e:
        print("ERROR: %s" % e)
        sys.exit(3)
    except (ValueError, EOFError) as e:
        print("ERROR: extraction failed: %s" % e)
        sys.exit(4)