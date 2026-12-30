"""Keep the programs that were already open alive.

The planner leaves a reserve before a load. The guard holds it afterwards, because other programs grow too:

* during a load, it stops the load when available memory falls to the danger line;
* while a model is up and another program wants VRAM, it shrinks the engine's expert cache and grows it back later;
* when available memory runs out anyway, it unloads the model instead of letting Windows or Linux fail other programs.
"""
from __future__ import annotations

import collections
import threading
import time

from . import hardware
from .planner import GIB, VRAM_HEADROOM

DANGER_MIB = 2 * GIB                    # below this much available memory other programs start to fail
REPLY_MIB = 256                         # what a running reply takes on top of a loaded, idle engine
SLACK_MIB = 512                         # smaller moves are noise
GROW_AFTER_S = 45
POLL_LOADING_S, POLL_S = 0.2, 1.0


def danger_line(reserve_mib: int) -> int:
    return max(DANGER_MIB, reserve_mib // 4)


class VramKeeper:
    """Works out the reserve to ask the engine for. NVML cannot say how much one process holds on Windows, so the
    engine's share is followed from the totals: what a resize frees or takes is the engine's."""

    def __init__(self, budget_mib: int, free_before_mib: int, free_after_mib: int):
        self.budget = budget_mib
        self.held = max(0, free_before_mib - free_after_mib)
        self.roomy_since: float | None = None

    def wants(self, free_mib: int, now: float) -> int | None:
        """The new reserve in MiB, or None to leave things alone."""
        # Windows never reports a full card: it moves somebody's memory out to RAM first, which stalls that program. So
        # give before the last of the headroom goes, and again at the next look, until the headroom is really there.
        if free_mib < VRAM_HEADROOM - SLACK_MIB // 4:
            self.roomy_since = None
            return VRAM_HEADROOM + SLACK_MIB
        spare = min(free_mib - VRAM_HEADROOM - SLACK_MIB, self.budget - self.held)
        if spare < SLACK_MIB:
            self.roomy_since = None
            return None
        if self.roomy_since is None:
            self.roomy_since = now
        if now - self.roomy_since < GROW_AFTER_S:
            return None
        self.roomy_since = None
        return free_mib - spare

    def resized(self, free_before: int, free_after: int) -> None:
        self.held = max(0, self.held + free_before - free_after)


class Guard:
    def __init__(self, engine, enabled=lambda: True):
        self.engine, self.enabled = engine, enabled
        self.events: collections.deque[dict] = collections.deque(maxlen=50)
        self.keeper: VramKeeper | None = None
        self.free_before = 0
        self.gave = 0
        self.low = 0
        self.stopping = threading.Event()

    def note(self, kind: str, text: str) -> None:
        self.events.appendleft({"t": time.time(), "kind": kind, "text": text})

    def start(self) -> None:
        threading.Thread(target=self._run, name="guard", daemon=True).start()

    def before_load(self, free_vram_mib: int) -> None:
        self.keeper, self.free_before, self.low, self.gave = None, free_vram_mib, 0, 0

    def _run(self) -> None:
        while not self.stopping.wait(POLL_LOADING_S if self.engine.state == "loading" else POLL_S):
            try:
                self.step(time.time())
            except Exception as e:                  # noqa: BLE001 - the guard must outlive any one bad reading
                self.note("error", f"Guard check failed: {e}")
                time.sleep(2)

    def step(self, now: float) -> None:
        state, plan = self.engine.state, self.engine.plan
        if state not in ("loading", "ready") or plan is None or not self.enabled():
            return
        mem = hardware.memory()
        line = danger_line(plan.ram_reserve_mib)
        self.low = self.low + 1 if mem.available_mib < line else 0
        if self.low >= 3:
            self.low = 0
            what = "commit memory" if mem.limited_by == "commit" else "RAM"
            text = (f"Only {mem.available_mib / GIB:.1f} GiB of {what} was left, so Granite "
                    f"{'stopped the load' if state == 'loading' else 'unloaded the model'} to protect your other programs.")
            self.note("critical", text)
            self.engine.stop(text, failed=True)
            return
        if state == "ready":
            self._vram(plan, now)

    def engine_vram(self, free_now_mib: int) -> int:
        """The engine's share of the card, without what other programs took or freed since it loaded."""
        return self.keeper.held if self.keeper else max(0, self.free_before - free_now_mib)

    def _vram(self, plan, now: float) -> None:
        card = next((g for g in hardware.gpus() if g.index == plan.gpu), None)
        if card is None:
            return
        if self.keeper is None:
            self.keeper = VramKeeper(plan.vram_budget_mib - REPLY_MIB, self.free_before, card.free_mib)
            return
        reserve = self.keeper.wants(card.free_mib, now)
        if reserve is None:
            return
        out = self.engine.request("POST", "/v1/vram", {"reserve_mib": int(reserve)}, timeout=60)
        if out.get("status") == "pending":
            return                                  # a reply is running; the engine applies it at the next gap
        after = next((g.free_mib for g in hardware.gpus() if g.index == plan.gpu), card.free_mib)
        self.keeper.resized(card.free_mib, after)
        moved = after - card.free_mib
        if moved > 0:                               # several small steps make one entry
            if self.gave and self.events and self.events[0]["kind"] == "gave":
                self.events.popleft()
            else:
                self.gave = 0
            self.gave += moved
            self.note("gave", f"Gave {self.gave / GIB:.1f} GiB of VRAM back to other programs.")
        elif moved < -SLACK_MIB:
            self.note("took", f"Took {-moved / GIB:.1f} GiB of free VRAM back for speed.")
