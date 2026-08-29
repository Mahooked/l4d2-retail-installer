#!/usr/bin/env python3
"""L4D2 Retail Setup - unofficial installer GUI.

Builds a runnable Left 4 Dead 2 (2009 build) from the retail DVD using the
same core as src/l4d2_retail.py, then optionally registers it as Steam app 550
and creates desktop/Start Menu shortcuts.

Also supports a headless mode for testing the frozen bundle:
    L4D2RetailSetup.exe --cli-install --disc <path> --out <path>
        [--bin-package <path>] [--steam] [--force]
        [--no-desktop] [--no-start-menu] [--log <file>]
"""

from __future__ import annotations

import argparse
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from l4d2_retail import (
    run_install,
    find_steam_path,
    steam_library_apps,
)


def default_bin_package():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "packages" / "bin" / "2009"
    return Path(__file__).resolve().parent.parent / "packages" / "bin" / "2009"


def default_install_dir():
    steam = find_steam_path()
    if steam:
        libs = steam_library_apps(steam)
        if libs:
            return libs[0] / "common" / "Left 4 Dead 2"
    return Path.home() / "Left 4 Dead 2 (2009)"


def detect_disc():
    import winreg
    seen = []
    for i in range(26):
        drive = chr(ord("A") + i) + ":\\"
        if not Path(drive).exists():
            continue
        if any(Path(drive).glob("*.sim")):
            seen.append(drive[:-1])
    return seen


class SetupApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: "queue.Queue[tuple]" = queue.Queue()
        self.progress = tk.DoubleVar(value=0)
        self.running = False

        root.title("L4D2 Retail Setup")
        root.geometry("640x560")
        root.minsize(580, 520)

        pad = {"padx": 12, "pady": 6}

        frm = ttk.Frame(root, padding=16)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Left 4 Dead 2 - unofficial retail installer (2009 build)",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", **pad)
        ttk.Label(frm, text="All game content comes from your retail DVD. Nothing is downloaded.",
                  foreground="#555").pack(anchor="w", padx=12)

        # -- source
        src = ttk.LabelFrame(frm, text="1. Game disc", padding=10)
        src.pack(fill="x", **pad)
        self.disc = tk.StringVar()
        drives = detect_disc()
        if drives:
            self.disc.set(drives[0] + ":\\")
        else:
            self.disc.set("D:\\")
        row = ttk.Frame(src)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.disc).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", command=self._browse_disc).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Detect", command=self._detect).pack(side="left", padx=(6, 0))
        ttk.Label(src, text="Drive or folder containing the .sim / .sid files.",
                  foreground="#555").pack(anchor="w", pady=(6, 0))

        # -- destination
        dst = ttk.LabelFrame(frm, text="2. Install to", padding=10)
        dst.pack(fill="x", **pad)
        self.dirv = tk.StringVar(value=str(default_install_dir()))
        row = ttk.Frame(dst)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.dirv).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", command=self._browse_dir).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Steam default", command=lambda: self.dirv.set(str(default_install_dir())))\
            .pack(side="left", padx=(6, 0))

        # -- options
        opt = ttk.LabelFrame(frm, text="3. Options", padding=10)
        opt.pack(fill="x", **pad)
        self.steam = tk.BooleanVar(value=False)
        self.desktop = tk.BooleanVar(value=True)
        self.start_menu = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Add to Steam as app 550 (REQUIRES owning Left 4 Dead 2 on this account)",
                        variable=self.steam).pack(anchor="w")
        ttk.Checkbutton(opt, text="Desktop shortcut (launches with -insecure)",
                        variable=self.desktop).pack(anchor="w")
        ttk.Checkbutton(opt, text="Start Menu shortcut", variable=self.start_menu).pack(anchor="w")
        ttk.Label(opt,
                  text="Steam has to actually own app 550 to serve the launch info - without a\nown license the library 'Play' button errors out. That's why the shortcuts\nbelow are the reliable way in; a non-Steam library entry also works.",
                  foreground="#555", justify="left").pack(anchor="w", pady=(6, 0))

        # -- install
        self.info = ttk.Label(frm, text="")
        self.info.pack(anchor="w", **pad)
        self.bar = ttk.Progressbar(frm, maximum=1000, variable=self.progress)
        self.bar.pack(fill="x", **pad)

        btn = ttk.Frame(frm)
        btn.pack(fill="x", **pad)
        self.install_btn = ttk.Button(btn, text="Install", command=self._install)
        self.install_btn.pack(side="left")
        self.play_btn = ttk.Button(btn, text="Play", command=self._play, state="disabled")
        self.play_btn.pack(side="left", padx=(6, 0))
        ttk.Button(btn, text="Close", command=root.destroy).pack(side="right")

        self.log = tk.Text(frm, height=10, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, **pad)

        self.root.after(120, self._poll)

    # -- helpers
    def _browse_disc(self):
        p = filedialog.askdirectory(title="Select the disc / folder with the .sim files")
        if p:
            self.disc.set(p)

    def _browse_dir(self):
        p = filedialog.askdirectory(title="Select install location")
        if p:
            self.dirv.set(str(Path(p) / "Left 4 Dead 2"))

    def _detect(self):
        drives = detect_disc()
        if drives:
            self.disc.set(drives[0] + ":\\")
            self._log("Detected disc at %s." % drives[0])
        else:
            self._log("No drive with .sim files found. Select it manually.")

    def _log(self, msg: str):
        self.log.config(state="normal")
        self.log.insert("end", str(msg) + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _poll(self):
        try:
            while True:
                what, *payload = self.q.get_nowait()
                if what == "progress":
                    n, b, ntot, btot = payload
                    pct = (float(n) / ntot * 1000.0) if ntot else 0
                    self.progress.set(pct)
                    self.info.config(
                        text="Extracting: %d / %d files  -  %d / %d MiB"
                             % (n, ntot, b >> 20, btot >> 20))
                elif what == "log":
                    self._log(payload[0])
                elif what == "done":
                    ok, msg = payload
                    self.running = False
                    self.install_btn.config(state="normal")
                    if ok:
                        self.play_btn.config(state="normal")
                        self.progress.set(1000)
                        self.info.config(text="Install complete.")
                        self._log(msg)
                        messagebox.showinfo("L4D2 Retail Setup", msg, parent=self.root)
                    else:
                        self.info.config(text="Install failed.")
                        self._log("\nERROR: " + msg)
                        messagebox.showerror("L4D2 Retail Setup", msg, parent=self.root)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    # -- actions
    def _install(self):
        if self.running:
            return
        disc, out = self.disc.get().strip(), self.dirv.get().strip()
        if not disc or not out:
            messagebox.showwarning("L4D2 Retail Setup", "Choose a disc path and install folder.",
                                   parent=self.root)
            return
        self.running = True
        self.install_btn.config(state="disabled")
        self.play_btn.config(state="disabled")
        self.progress.set(0)
        self.info.config(text="Starting...")
        self._log("Disc: %s" % disc)
        self._log("Target: %s" % out)

        def worker():
            try:
                result = run_install(
                    disc, out, default_bin_package(),
                    register_steam=self.steam.get(),
                    desktop=self.desktop.get(),
                    start_menu=self.start_menu.get(),
                    log=lambda s: self.q.put(("log", s)),
                    progress=lambda n, b, ntot, btot: self.q.put(("progress", n, b, ntot, btot)),
                )
                lines = ["Install complete.",
                         "Files: %d  (%d MiB)" % (result["files"], result["bytes"] >> 20)]
                if result.get("acf"):
                    lines.append("Steam manifest: %s" % result["acf"])
                if result["shortcuts"]:
                    lines.append("Shortcuts: " + ", ".join(str(s) for s in result["shortcuts"]))
                self.q.put(("done", True, "\n".join(lines)))
            except Exception as e:  # noqa: BLE001 - report to UI
                self.q.put(("done", False, "%s: %s" % (type(e).__name__, e)))

        threading.Thread(target=worker, daemon=True).start()

    def _play(self):
        exe = Path(self.dirv.get().strip()) / "left4dead2.exe"
        if exe.exists():
            subprocess.Popen([str(exe), "-insecure"], cwd=str(exe.parent))


def cli_install(argv) -> int:
    """Headless install used to verify the frozen bundle."""
    ap = argparse.ArgumentParser(prog="L4D2RetailSetup")
    ap.add_argument("--cli-install", action="store_true")
    ap.add_argument("--disc", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bin-package", default=None)
    ap.add_argument("--steam", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-desktop", action="store_true")
    ap.add_argument("--no-start-menu", action="store_true")
    ap.add_argument("--log", default=None)
    args = ap.parse_args(argv)

    def log(msg):
        line = str(msg)
        print(line, flush=True)
        if args.log:
            with open(args.log, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    run_install(
        args.disc, args.out, args.bin_package or default_bin_package(),
        register_steam=args.steam, desktop=not args.no_desktop,
        start_menu=not args.no_start_menu, force=args.force, log=log,
    )
    log("done.")
    return 0


def main(argv) -> int:
    if "--cli-install" in argv:
        return cli_install(argv)
    root = tk.Tk()
    if hasattr(root.tk, "call"):
        try:
            root.tk.call("tk", "scaling", 1.25)
        except tk.TclError:
            pass
    SetupApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))