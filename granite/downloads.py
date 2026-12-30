"""Download a catalog model: resumable, checked against the published SHA-256, one at a time."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .models import CATALOG

HUB = "https://huggingface.co"
AGENT = {"User-Agent": "granite-app"}
CHUNK = 4 << 20
SPARE = 10 << 30                            # disk space left alone


class Download:
    def __init__(self):
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.status: dict = {"state": "idle"}

    def start(self, model_id: str, folder: str) -> None:
        item = next((c for c in CATALOG if c["id"] == model_id), None)
        if item is None:
            raise ValueError("unknown model")
        with self.lock:
            if self.status["state"] in ("running", "checking"):
                raise ValueError("a download is already running")
            target = Path(folder) / item["file"]
            if target.exists():
                raise ValueError("this model is already downloaded")
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(target.name + ".part")
            have = part.stat().st_size if part.exists() else 0
            free = shutil.disk_usage(folder).free
            if free < item["bytes"] - have + SPARE:
                raise ValueError(f"not enough disk space: {(item['bytes'] - have + SPARE) / 2**30:.0f} GiB needed, "
                                 f"{free / 2**30:.0f} GiB free")
            self.cancel.clear()
            self.status = {"state": "running", "id": model_id, "done": have, "total": item["bytes"], "rate": 0}
        threading.Thread(target=self._run, args=(item, target, part), daemon=True).start()

    def _run(self, item: dict, target: Path, part: Path) -> None:
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{HUB}/api/models/{item['repo']}/tree/main", headers=AGENT), timeout=30) as r:
                want = next(f["lfs"]["oid"] for f in json.load(r) if f["path"] == item["file"])
            for attempt in range(8):
                try:
                    self._fetch(item, part)
                    break
                except (OSError, urllib.error.URLError):
                    if attempt == 7:
                        raise
                    time.sleep(min(30, 2 ** attempt))
            if self.cancel.is_set():
                self.status = {"state": "idle"}     # the .part file stays, so the next start resumes
                return
            self.status["state"] = "checking"
            h = hashlib.sha256()
            with open(part, "rb") as f:
                while b := f.read(CHUNK):
                    h.update(b)
            if h.hexdigest() != want:
                part.unlink()
                raise OSError("the file does not match its published checksum; start the download again")
            os.replace(part, target)
            self.status = {"state": "done", "id": item["id"], "path": str(target)}
        except Exception as e:                      # noqa: BLE001 - shown to the user
            self.status = {"state": "failed", "id": item["id"], "error": str(e) or type(e).__name__}

    def _fetch(self, item: dict, part: Path) -> None:
        have = part.stat().st_size if part.exists() else 0
        if have >= item["bytes"]:
            return
        req = urllib.request.Request(f"{HUB}/{item['repo']}/resolve/main/{item['file']}", headers={**AGENT, "Range": f"bytes={have}-"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab" if r.status == 206 else "wb") as f:
            done, mark, at = have if r.status == 206 else 0, 0, time.monotonic()
            mark = done
            while not self.cancel.is_set() and (b := r.read(CHUNK)):
                f.write(b)
                done += len(b)
                self.status["done"] = done
                if (now := time.monotonic()) - at > 1:
                    self.status["rate"] = int((done - mark) / (now - at))
                    mark, at = done, now
        if not self.cancel.is_set() and done < item["bytes"]:
            raise OSError("the connection closed early")
