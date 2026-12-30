"""Read the machine: GPU through NVML, RAM through the OS. An unreadable value is None, never a guess."""
from __future__ import annotations

import ctypes
import os
import platform
import threading
from dataclasses import asdict, dataclass, replace

import psutil

MIB = 1 << 20
SUPPORTED_CC = {89: "Ada Lovelace (RTX 40)", 120: "Blackwell (RTX 50)"}


@dataclass(frozen=True)
class Gpu:
    index: int
    name: str
    cc: int | None                # compute capability times ten: 89, 120
    total_mib: int
    used_mib: int
    free_mib: int
    util_pct: int | None = None
    temp_c: int | None = None
    power_w: float | None = None
    driver: str | None = None

    @property
    def supported(self) -> bool:
        return self.cc in SUPPORTED_CC

    def view(self) -> dict:
        return {**asdict(self), "supported": self.supported, "arch": SUPPORTED_CC.get(self.cc or 0)}


@dataclass(frozen=True)
class Memory:
    """System memory. On Windows an allocation fails for every program once the commit charge (RAM plus page file) is
    spent, however much physical RAM is free, so `available_mib` is the scarcer of the two."""
    total_mib: int
    free_mib: int
    commit_total_mib: int | None = None
    commit_free_mib: int | None = None

    @property
    def available_mib(self) -> int:
        return self.free_mib if self.commit_free_mib is None else min(self.free_mib, self.commit_free_mib)

    @property
    def limited_by(self) -> str:
        return "commit" if self.commit_free_mib is not None and self.commit_free_mib < self.free_mib else "ram"

    def after_vram(self, mib: int) -> "Memory":
        """Windows backs every VRAM allocation with commit, so filling the card uses up the commit limit too."""
        return self if self.commit_free_mib is None else replace(self, commit_free_mib=self.commit_free_mib - mib)

    def view(self) -> dict:
        return {**asdict(self), "available_mib": self.available_mib, "limited_by": self.limited_by}


class _Memory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _Util(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


_lib = None
_lock = threading.Lock()


def _nvml():
    global _lib
    with _lock:
        if _lib is not None:
            return _lib or None
        names = ["libnvidia-ml.so.1", "/usr/lib/wsl/lib/libnvidia-ml.so.1"]
        if os.name == "nt":
            names = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "nvml.dll"), "nvml.dll"]
        _lib = False
        for n in names:
            try:
                lib = ctypes.CDLL(n)
                if lib.nvmlInit_v2() == 0:
                    _lib = lib
                    break
            except (OSError, AttributeError):
                continue
        return _lib or None


def gpus() -> list[Gpu]:
    lib = _nvml()
    if lib is None:
        return []
    n = ctypes.c_uint()
    if lib.nvmlDeviceGetCount_v2(ctypes.byref(n)) != 0:
        return []
    buf = ctypes.create_string_buffer(96)
    driver = buf.value.decode() if lib.nvmlSystemGetDriverVersion(buf, 96) == 0 else None
    out = []
    for i in range(n.value):
        dev = ctypes.c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(dev)) != 0:
            continue
        mem = _Memory()
        if lib.nvmlDeviceGetMemoryInfo(dev, ctypes.byref(mem)) != 0:
            continue
        name = buf.value.decode(errors="replace") if lib.nvmlDeviceGetName(dev, buf, 96) == 0 else f"GPU {i}"
        major, minor = ctypes.c_int(), ctypes.c_int()
        ok = lib.nvmlDeviceGetCudaComputeCapability(dev, ctypes.byref(major), ctypes.byref(minor)) == 0
        util, temp, power = _Util(), ctypes.c_uint(), ctypes.c_uint()
        out.append(Gpu(
            i, name, major.value * 10 + minor.value if ok else None,
            mem.total // MIB, mem.used // MIB, mem.free // MIB,
            util.gpu if lib.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(util)) == 0 else None,
            temp.value if lib.nvmlDeviceGetTemperature(dev, 0, ctypes.byref(temp)) == 0 else None,
            round(power.value / 1000, 1) if lib.nvmlDeviceGetPowerUsage(dev, ctypes.byref(power)) == 0 else None,
            driver))
    return out


def main_gpu(cards: list[Gpu] | None = None) -> Gpu | None:
    """The supported card with the most memory, else the first card (so the UI can say why it will not do)."""
    cards = gpus() if cards is None else cards
    good = [g for g in cards if g.supported]
    return max(good, key=lambda g: g.total_mib) if good else (cards[0] if cards else None)


class _Status(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (k, ctypes.c_ulonglong) for k in ("phys", "phys_free", "commit", "commit_free", "virt", "virt_free", "ext")]


def memory() -> Memory:
    if os.name == "nt":
        s = _Status()
        s.length = ctypes.sizeof(s)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return Memory(s.phys // MIB, s.phys_free // MIB, s.commit // MIB, s.commit_free // MIB)
    vm = psutil.virtual_memory()
    return Memory(vm.total // MIB, vm.available // MIB)


def cpu() -> dict:
    name = platform.processor()
    try:
        if os.name == "nt":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                name = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        else:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                name = next((x.split(":", 1)[1].strip() for x in f if x.startswith("model name")), name)
    except OSError:
        pass
    return {"name": name, "cores": psutil.cpu_count(logical=False), "threads": psutil.cpu_count()}
