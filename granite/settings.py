"""User settings: one small JSON file, validated on the way in and written atomically."""
from __future__ import annotations

import json
import os
import threading

from . import planner
from .paths import data_dir, default_models_dir

DEFAULTS = {
    "models_dir": "",                       # "" = the platform default
    "last_model": "",
    "context": 32768,
    "kv": "int8",
    "vram_budget_mib": planner.VRAM_BUDGET,
    "ram_reserve_mib": 0,
    "drafts": planner.AUTO_DRAFTS,
    "guard": True,
}
RANGES = {"context": (2048, 262144), "vram_budget_mib": (planner.VRAM_FLOOR, 32 * 1024), "ram_reserve_mib": (0, 256 * 1024),
          "drafts": (planner.AUTO_DRAFTS, 8)}
CHOICES = {"kv": ("int8", "fp16")}


def check(key: str, value):
    if key not in DEFAULTS:
        raise ValueError(f"unknown setting: {key}")
    want = type(DEFAULTS[key])
    if type(value) is not want:
        raise ValueError(f"{key} must be a {want.__name__}")
    if key in RANGES and not RANGES[key][0] <= value <= RANGES[key][1]:
        raise ValueError(f"{key} must be between {RANGES[key][0]} and {RANGES[key][1]}")
    if key in CHOICES and value not in CHOICES[key]:
        raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")
    return value


class Settings:
    def __init__(self, path=None):
        self.path = path or data_dir() / "settings.json"
        self.lock = threading.Lock()
        self.values = dict(DEFAULTS)
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
        for k, v in stored.items() if isinstance(stored, dict) else ():
            try:
                self.values[k] = check(k, v)
            except ValueError:
                pass                        # a setting from another version or a hand edit: keep the default

    def __getitem__(self, key):
        return self.values[key]

    @property
    def models_dir(self) -> str:
        return self.values["models_dir"] or str(default_models_dir())

    def update(self, changes: dict) -> dict:
        checked = {k: check(k, v) for k, v in changes.items()}
        with self.lock:
            self.values.update(checked)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            chosen = {k: v for k, v in self.values.items() if v != DEFAULTS[k]}     # so a better default later still applies
            tmp.write_text(json.dumps(chosen, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        return self.view()

    def options(self) -> planner.Options:
        v = self.values
        return planner.Options(v["context"], v["kv"], v["vram_budget_mib"], v["ram_reserve_mib"], v["drafts"])

    def view(self) -> dict:
        return {**self.values, "models_dir": self.models_dir}
