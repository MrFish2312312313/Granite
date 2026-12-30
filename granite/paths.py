"""Where things live. Every location can be overridden, so tests and portable copies never touch the real ones."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # the install (or checkout) folder
UI = APP / "ui"
ENGINE = APP / "engine"
ENGINE_RTX50 = APP / "engine-rtx50"
WINDOWS = os.name == "nt"


def data_dir() -> Path:
    """Settings, logs and the learned expert placement."""
    if os.environ.get("GRANITE_HOME"):
        return Path(os.environ["GRANITE_HOME"])
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Granite"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "granite"


def default_models_dir() -> Path:
    """Model files are tens of GB, so never a folder a cloud client syncs (Desktop and Documents often are)."""
    if WINDOWS:
        return Path(os.environ.get("SystemDrive", "C:") + "\\") / "GraniteModels"
    return data_dir() / "models"


def engine_binary(cc: int) -> Path:
    """The engine built for GPU compute capability `cc` (89 = RTX 40, 120 = RTX 50). Both sit beside the one cuBLAS copy."""
    return ENGINE / "bin" / (f"granite-engine-sm{cc}" + (".exe" if WINDOWS else ""))


def engine_home(cc: int) -> Path:
    """The server files that belong to that engine: the two come from different branches of Basalt."""
    return ENGINE_RTX50 if cc >= 90 else ENGINE


def python() -> str:
    """The console interpreter: under pythonw the engine's server would have no usable standard streams."""
    exe = Path(sys.executable)
    if WINDOWS and exe.name.lower() != "python.exe" and (exe.parent / "python.exe").is_file():
        return str(exe.parent / "python.exe")
    return str(exe)
