"""`granite`: open the app. `granite doctor`: check this machine. `granite plan FILE`: explain how a model would fit."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser

from . import __version__, hardware, models, planner
from .paths import WINDOWS, engine_binary

PORT = 7717


def open_window(url: str) -> None:
    """A window of its own from a Chromium browser's app mode, else a tab."""
    tries = []
    if WINDOWS:
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        tries = [os.path.join(r, *p) for p in (("Microsoft", "Edge", "Application", "msedge.exe"),
                                              ("Google", "Chrome", "Application", "chrome.exe")) for r in roots if r]
    else:
        tries = [p for n in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge", "brave-browser") if (p := shutil.which(n))]
    exe = next((t for t in tries if os.path.isfile(t)), None)
    if exe:
        subprocess.Popen([exe, f"--app={url}", "--window-size=1280,860"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def running(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/state", timeout=3) as r:
            return r.headers.get("Server", "").startswith("Granite")
    except (OSError, urllib.error.URLError):
        return False


def doctor() -> int:
    mem, cards = hardware.memory(), hardware.gpus()
    good = True
    for g in cards:
        engine = g.supported and engine_binary(g.cc).is_file()
        good &= engine
        print(f"GPU {g.index}  {g.name}, {g.total_mib / 1024:.0f} GiB, {g.free_mib / 1024:.1f} GiB free, driver {g.driver}")
        print(f"       {hardware.SUPPORTED_CC.get(g.cc or 0, 'not supported: Granite needs an RTX 40 or RTX 50 card')}"
              + ("" if not g.supported else ", engine found" if engine else ", ENGINE MISSING"))
    if not cards:
        good = False
        print("GPU    none found: check the NVIDIA driver")
    print(f"RAM    {mem.total_mib / 1024:.0f} GiB, {mem.available_mib / 1024:.1f} GiB available (limited by {mem.limited_by})")
    print(f"Keep   {planner.auto_ram_reserve(mem) / 1024:.0f} GiB of RAM and {planner.VRAM_HEADROOM / 1024:.0f} GiB of VRAM for other programs")
    print("Ready." if good else "Not ready.")
    return 0 if good else 1


def main() -> int:
    ap = argparse.ArgumentParser(prog="granite", description=__doc__)
    ap.add_argument("command", nargs="?", default="app", choices=("app", "doctor", "plan"))
    ap.add_argument("model", nargs="?")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-window", action="store_true", help="serve without opening the app window")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args()
    if a.command == "doctor":
        return doctor()
    if a.command == "plan":
        if not a.model:
            ap.error("plan needs a model file")
        p = planner.plan(models.read(a.model), hardware.main_gpu(), hardware.memory())
        print(p.level.upper(), p.summary, *p.notes, sep="\n  ")
        return 0 if p.ok else 1

    from .app import create, shutdown
    url = f"http://127.0.0.1:{a.port}"
    try:
        app = create(a.port)
    except OSError:
        if running(url):                            # a second start only brings the window back
            open_window(url)
            return 0
        print(f"Port {a.port} is in use by another program. Try --port.", file=sys.stderr)
        return 1
    if not a.no_window:
        threading.Timer(0.2, open_window, (url,)).start()
    if sys.stdout:
        print(f"Granite {__version__} on {url}", flush=True)
    try:
        app.server.serve_forever(0.2)
    except KeyboardInterrupt:
        shutdown(app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
