"""Start, watch and stop the inference engine (engine/, a Basalt derivative) as a child process."""
from __future__ import annotations

import collections
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time

import psutil

from . import planner
from .models import Model
from .paths import ENGINE, data_dir, engine_binary, engine_home, python

if str(ENGINE) not in sys.path:
    sys.path.append(str(ENGINE))

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOG_LINES = 600
# Runs a server from the given folder. `-m` alone would not do: the bundled Windows Python ignores the working folder and
# always finds engine/ first.
SERVER = "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); runpy.run_module('serve.server', run_name='__main__', alter_sys=True)"


class EngineError(RuntimeError):
    pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Engine:
    """state: "off", "loading", "ready", "stopping" or "failed" (with `error` saying why)."""

    def __init__(self):
        self.lock = threading.RLock()
        self.state, self.error = "off", ""
        self.model: Model | None = None
        self.plan: planner.Plan | None = None
        self.child: subprocess.Popen | None = None
        self.port = 0
        self.log: collections.deque[str] = collections.deque(maxlen=LOG_LINES)
        self.started = self.ready_at = 0.0
        self.generation = 0

    # ---- control

    def start(self, model: Model, plan: planner.Plan) -> None:
        if not plan.ok:
            raise EngineError(plan.summary)
        binary = engine_binary(plan.cc)
        if not binary.is_file():
            raise EngineError(f"The engine for this GPU is missing ({binary.name}). Reinstall Granite.")
        with self.lock:
            if self.state in ("loading", "ready", "stopping"):
                raise EngineError("A model is already loaded. Unload it first.")
            home = data_dir()
            home.mkdir(parents=True, exist_ok=True)
            self.port = free_port()
            profile = home / "profiles" / f"{model.name}.prof"
            profile.parent.mkdir(exist_ok=True)
            config = home / "engine.json"
            config.write_text(json.dumps(planner.engine_config(model, plan, self.port, str(profile)), indent=2), encoding="utf-8")
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
            env["PATH"] = str(binary.parent) + os.pathsep + env.get("PATH", "")
            if os.name != "nt":
                env["LD_LIBRARY_PATH"] = str(binary.parent) + os.pathsep + env.get("LD_LIBRARY_PATH", "")
            root = engine_home(plan.cc)
            from serve.engine import lifeline      # ends the child when Granite ends, however it ends
            self.log.clear()
            self.child = lifeline.popen(
                [python(), "-c", SERVER, str(root), "--engine-bin", str(binary), "--config", str(config)],
                cwd=str(root), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=NO_WINDOW)
            self.model, self.plan = model, plan
            self.state, self.error, self.started, self.ready_at = "loading", "", time.time(), 0.0
            self.generation += 1
            child, generation = self.child, self.generation
        threading.Thread(target=self._read_log, args=(child,), daemon=True).start()
        threading.Thread(target=self._watch, args=(child, generation), daemon=True).start()

    def stop(self, why: str = "", failed: bool = False) -> None:
        """Ask the server to end (it closes the engine and saves the placement), then make sure."""
        with self.lock:
            child = self.child
            if child is None:
                if self.state == "failed" and not failed:
                    self.state, self.error = "off", ""
                return
            self.state = "stopping"
            self.generation += 1                    # the watcher of this child stands down
        tree = self._tree(child)
        if not failed:                              # an emergency stop skips the polite request
            try:
                self.request("POST", "/unload", {}, timeout=20)
            except (OSError, http.client.HTTPException, EngineError):
                pass
        for p in reversed(tree):
            try:
                p.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(tree, timeout=8)
        for p in alive:
            try:
                p.kill()
            except psutil.Error:
                pass
        with self.lock:
            self.child = None
            self.state, self.error = ("failed", why) if failed else ("off", "")
            self.model = self.model if failed else None
            self.plan = None

    @staticmethod
    def _tree(child) -> list[psutil.Process]:
        try:
            root = psutil.Process(child.pid)
            return [root, *root.children(recursive=True)]
        except psutil.Error:
            return []

    # ---- watching

    def _read_log(self, child) -> None:
        path = data_dir() / "engine.log"
        try:
            sink = open(path, "w", encoding="utf-8")
        except OSError:
            sink = None
        for raw in child.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                self.log.append(line)
                if sink:
                    sink.write(line + "\n")
                    sink.flush()
        if sink:
            sink.close()

    def _priority(self, child, low: bool) -> None:
        """While weights stream in, everything already open goes first."""
        for p in self._tree(child):
            try:
                if os.name == "nt":
                    p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if low else psutil.NORMAL_PRIORITY_CLASS)
                elif low:
                    p.nice(10)                      # raising it back needs root on Linux, so a small step only
            except psutil.Error:
                pass

    def _watch(self, child, generation: int) -> None:
        while child.poll() is None:
            if self.generation != generation:
                return
            if self.state == "loading":
                if os.name == "nt":
                    self._priority(child, True)
                try:
                    if self.request("GET", "/health", timeout=3).get("loaded"):
                        self._priority(child, False)
                        with self.lock:
                            if self.generation == generation:
                                self.state, self.ready_at = "ready", time.time()
                except (OSError, http.client.HTTPException, EngineError, ValueError):
                    pass
            time.sleep(0.5)
        time.sleep(0.3)                             # let the log reader finish
        with self.lock:
            if self.generation == generation:
                self.child, self.plan = None, None
                self.state, self.error = "failed", self.why()

    def why(self) -> str:
        """The line of the log that explains a failed start."""
        lines = list(self.log)
        for line in reversed(lines):
            if any(w in line.lower() for w in ("error", " err ", "fail", "refus", "cannot")):
                return line[-400:]
        return lines[-1][-400:] if lines else "The engine stopped without a message."

    # ---- requests

    def request(self, method: str, path: str, body: dict | None = None, timeout: float = 5) -> dict:
        if not self.port:
            raise EngineError("no engine")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            c.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
            r = c.getresponse()
            data = r.read()
            if r.status >= 400:
                raise EngineError(data.decode("utf-8", "replace")[:400])
            return json.loads(data or b"{}")
        finally:
            c.close()

    def rss_mib(self) -> int:
        total = 0
        for p in self._tree(self.child) if self.child else ():
            try:
                total += p.memory_info().rss
            except psutil.Error:
                pass
        return total >> 20

    def view(self) -> dict:
        now = time.time()
        return {"state": self.state, "error": self.error, "model": self.model.name if self.model else None,
                "plan": self.plan.view() if self.plan else None,
                "load_s": round((self.ready_at or now) - self.started, 1) if self.started and self.state in ("loading", "ready") else None}
