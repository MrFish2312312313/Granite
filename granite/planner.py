"""Decide how a model shares this machine before anything is allocated.

Two rules come before speed. Granite stays inside a VRAM budget (under 12 GB by default), and it leaves a reserve of RAM
and of VRAM for the programs that are already open. What is left decides how much of the model sits where.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace

from .hardware import SUPPORTED_CC, Gpu, Memory
from .models import Model

GIB = 1024                              # everything here is in MiB
VRAM_LIMIT = 11444                      # 12 GB (decimal) in MiB: no plan goes above this unless the user raises it
VRAM_BUDGET = 11 * GIB
ENGINE_SLOP = 512                       # what the engine takes past the reserve it is given: 326 MiB at most on an RTX 4060 Ti
VRAM_HEADROOM = 1 * GIB                 # stays free for the desktop, browsers and games
VRAM_FLOOR = 4 * GIB                    # less than this and the dense layers plus the context do not fit
COMPACT_BELOW = 5 * GIB                 # under this the drafter's half a gigabyte is worth more as room for experts
COMPACT_CONTEXT = 16384
COMPACT_SLOP = 768                      # at this size the first reply grows the engine more: 661 MiB at most, so 4 GiB holds
RAM_RESERVE_MIN = 6 * GIB
ENGINE_RAM = 4 * GIB                    # host buffers, CUDA's own bookkeeping, the Python server
AUTO_DRAFTS = -1                        # the engine picks by drafter and adapts while it runs
KV_MIB_PER_1K = {"int8": 13, "fp16": 25}    # only used to describe a plan; the engine does the exact sizing


@dataclass
class Options:
    context: int = 32768
    kv: str = "int8"
    vram_budget_mib: int = VRAM_BUDGET
    ram_reserve_mib: int = 0            # 0 = automatic
    drafts: int = AUTO_DRAFTS           # speculative tokens per step, when the model carries a drafter


@dataclass
class Plan:
    ok: bool
    level: str                          # "good", "tight" or "blocked"
    summary: str
    notes: list[str] = field(default_factory=list)
    gpu: int = 0
    cc: int = 0
    vram_budget_mib: int = 0            # the most Granite may use, everything included
    vram_reserve_mib: int = 0           # what it is told to leave free
    vram_others_mib: int = 0
    ram_reserve_mib: int = 0
    ram_model_mib: int = 0
    ram_others_mib: int = 0
    ram_total_mib: int = 0
    vram_total_mib: int = 0
    evictable: bool = False             # experts stay in the OS file cache, which gives way to other programs
    options: dict = field(default_factory=dict)

    def view(self) -> dict:
        return asdict(self)


def auto_ram_reserve(mem: Memory) -> int:
    """An eighth of the machine, at least 6 GiB: 8 GiB on a 64 GB PC."""
    return max(RAM_RESERVE_MIN, mem.total_mib // 8)


def plan(model: Model, gpu: Gpu | None, mem: Memory, opt: Options | None = None) -> Plan:
    opt = opt or Options()

    def blocked(why: str, *notes: str) -> Plan:
        return Plan(False, "blocked", why, list(notes), options=asdict(opt))

    if model.error:
        return blocked(f"This model file cannot be used: {model.error}.")
    if gpu is None:
        return blocked("No NVIDIA GPU was found.", "Check that the NVIDIA driver is installed.")
    if gpu.cc not in SUPPORTED_CC:
        return blocked(f"{gpu.name} is not supported.", "Granite runs on GeForce RTX 40 and RTX 50 cards.")

    # VRAM: the budget, or less when other programs already hold the card
    room = gpu.free_mib - VRAM_HEADROOM
    budget = min(opt.vram_budget_mib, room)
    notes = []
    if budget < VRAM_FLOOR:
        return blocked(f"Only {gpu.free_mib / GIB:.1f} GiB of VRAM is free.",
                       f"Granite needs about {(VRAM_FLOOR + VRAM_HEADROOM) / GIB:.0f} GiB free. Close a game or another GPU program.")
    if budget < opt.vram_budget_mib:
        notes.append(f"Other programs are using the GPU, so Granite takes {budget / GIB:.1f} GiB of VRAM instead of "
                     f"{opt.vram_budget_mib / GIB:.1f} GiB.")

    compact = budget < COMPACT_BELOW and model.tiered
    slop = COMPACT_SLOP if compact else ENGINE_SLOP
    if compact:
        short = min(opt.context, COMPACT_CONTEXT)
        notes.append("Small VRAM mode: no speculative drafts" + (f", and conversations up to {short // 1024}K tokens." if short < opt.context else "."))
        opt = replace(opt, context=short, drafts=0)

    # RAM: what the experts need beyond the share the card holds
    reserve = opt.ram_reserve_mib or auto_ram_reserve(mem)
    after = mem.after_vram(budget)
    experts = model.expert_bytes >> 20
    in_vram = max(0, budget - slop - 3 * GIB - opt.context * KV_MIB_PER_1K.get(opt.kv, 25) // 1024)
    wanted = max(0, experts - in_vram) + ENGINE_RAM
    room_ram = after.available_mib - reserve
    if room_ram < ENGINE_RAM:
        why = "Windows is close to its memory commit limit" if after.limited_by == "commit" else "RAM is nearly full"
        return blocked(f"{why}: loading now could crash other programs.",
                       f"{max(0, after.available_mib) / GIB:.1f} GiB would be available and {reserve / GIB:.1f} GiB is kept for other programs. "
                       "Close something and try again.")
    evictable = wanted > room_ram
    level = "good"
    if evictable:
        level = "tight"
        notes.append("Not enough spare RAM to pin the whole model. The rest is read through the file cache, which is slower "
                     "but gives memory back to other programs at once.")
    elif budget < opt.vram_budget_mib:
        level = "tight"
    if after.limited_by == "commit":
        notes.append("Your page file, not your RAM, is the limit right now. A larger page file gives more headroom.")
    used = min(wanted, room_ram)
    return Plan(True, level,
                f"Up to {budget / GIB:.1f} GiB of VRAM and about {used / GIB:.0f} GiB of RAM, with "
                f"{max(0, after.available_mib - used) / GIB:.0f} GiB of RAM left for everything else.",
                notes, gpu.index, gpu.cc or 0, budget, gpu.free_mib - budget + slop, gpu.used_mib, reserve, used,
                mem.total_mib - mem.available_mib, mem.total_mib, gpu.total_mib, evictable, asdict(opt))


def engine_config(model: Model, p: Plan, port: int, profile: str | None = None) -> dict:
    """The engine's own JSON configuration for a plan."""
    opt = p.options
    engine = {
        "vram-reserve-mib": p.vram_reserve_mib,
        "ram-reserve-mib": p.ram_reserve_mib,
    }
    if not model.drafter:
        engine["spec"] = 0
    elif opt["drafts"] != AUTO_DRAFTS:
        engine["spec"] = opt["drafts"]
    if model.tiered:
        engine["expert-cache"] = "auto"
        engine["vram-elastic"] = True       # lets the guard hand VRAM back while the model stays loaded
        engine["mmap-experts" if p.evictable else "resident-experts"] = True
        if profile:
            engine["expert-profile-save"] = profile
    return {
        "version": 2,
        "models": [{"model": model.path, "alias": model.name, "gpu": str(p.gpu), "max-context": opt["context"], "kv": opt["kv"]}],
        "engine": engine,
        "server": {"host": "127.0.0.1", "port": port},
    }
