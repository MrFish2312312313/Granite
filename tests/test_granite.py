import hashlib
import http.client
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import tomllib
import unittest
from pathlib import Path
from unittest import mock

os.environ["GRANITE_HOME"] = tempfile.mkdtemp(prefix="granite-test-")

from granite import engine, guard, hardware, models, paths, planner, settings          # noqa: E402
from granite.app import create, shutdown                                # noqa: E402
from granite.hardware import Gpu, Memory                                # noqa: E402

GIB = 1024
TI = Gpu(0, "NVIDIA GeForce RTX 4060 Ti", 89, 16380, 2738, 13642)
RAM = Memory(65277, 40000, 81661, 60000)


def pack(path, sections, version=2, cut=0):
    """A tiny but well-formed .basalt file; `sections` maps names to (claimed size or bytes)."""
    body, table, off = b"", b"", 64 << 10
    for name, data in sections.items():
        table += models.ENTRY.pack(name.encode(), off, len(data), hashlib.sha256(data).digest(), b"")
        body += data
        off += len(data)
    head = models.HEADER.pack(models.MAGIC, version, len(sections), 0, b"") + table
    raw = head.ljust(64 << 10, b"\0") + body
    Path(path).write_bytes(raw[:len(raw) - cut])


def model(experts_gib=18.8, drafter=True):
    s = {"meta": 100, "experts": int(experts_gib * 2**30), "dense": 1 << 30}
    if drafter:
        s["mtp/dense"] = 1 << 30
    return models.Model("m.basalt", "m", 33 << 30, "qwen4exp", s)


class Planner(unittest.TestCase):
    def test_default_plan_stays_under_12_gb_and_keeps_reserves(self):
        p = planner.plan(model(), TI, RAM)
        self.assertTrue(p.ok)
        self.assertLessEqual(p.vram_budget_mib * 1024 * 1024, 12e9)
        self.assertGreaterEqual(p.vram_reserve_mib, planner.VRAM_HEADROOM + planner.ENGINE_SLOP)
        self.assertEqual(p.vram_budget_mib + p.vram_reserve_mib, TI.free_mib + planner.ENGINE_SLOP)
        self.assertEqual(p.ram_reserve_mib, RAM.total_mib // 8)

    def test_a_busy_card_shrinks_the_budget(self):
        p = planner.plan(model(), Gpu(0, "x", 89, 16380, 8000, 8380), RAM)
        self.assertEqual(p.vram_budget_mib, 8380 - planner.VRAM_HEADROOM)
        self.assertEqual(p.level, "tight")

    def test_refusals(self):
        for gpu, mem in ((None, RAM), (Gpu(0, "RTX 3060", 86, 12288, 0, 12288), RAM), (Gpu(0, "x", 89, 16380, 12000, 4380), RAM),
                         (TI, Memory(65277, 9000)), (TI, Memory(65277, 40000, 81661, 9000))):
            self.assertFalse(planner.plan(model(), gpu, mem).ok)

    def test_commit_limit_counts_not_only_free_ram(self):
        low = Memory(65277, 40000, 81661, 9000)
        self.assertEqual((low.available_mib, low.limited_by), (9000, "commit"))
        self.assertIn("commit", planner.plan(model(), TI, low).summary)

    def test_vram_uses_up_commit_as_well(self):
        tight = Memory(65277, 40000, 81661, 30000)      # plenty before the card is filled, short afterwards
        self.assertEqual(tight.after_vram(11264).available_mib, 30000 - 11264)
        self.assertTrue(planner.plan(model(), TI, tight).evictable)
        self.assertEqual(Memory(65277, 40000).after_vram(11264).available_mib, 40000)       # Linux

    def test_short_ram_uses_evictable_pages(self):
        p = planner.plan(model(60), TI, RAM)
        self.assertTrue(p.ok and p.evictable)
        cfg = planner.engine_config(model(60), p, 1)
        self.assertIn("mmap-experts", cfg["engine"])
        self.assertNotIn("resident-experts", cfg["engine"])

    def test_both_generations(self):
        for cc in (89, 120):
            self.assertEqual(planner.plan(model(), Gpu(0, "x", cc, 16380, 0, 16380), RAM).cc, cc)

    def test_four_gib_on_an_8_gb_card(self):
        card = Gpu(0, "NVIDIA GeForce RTX 4060", 89, 8188, 700, 7488)
        p = planner.plan(model(), card, RAM, planner.Options(vram_budget_mib=4096))
        self.assertTrue(p.ok)
        self.assertEqual(p.vram_reserve_mib, 7488 - 4096 + planner.COMPACT_SLOP)
        cfg = planner.engine_config(model(), p, 1)
        self.assertEqual((cfg["engine"]["spec"], cfg["models"][0]["max-context"]), (0, planner.COMPACT_CONTEXT))
        self.assertEqual(settings.check("vram_budget_mib", 4096), 4096)
        roomy = planner.engine_config(model(), planner.plan(model(), card, RAM, planner.Options(vram_budget_mib=5120)), 1)
        self.assertNotIn("spec", roomy["engine"])
        self.assertEqual(roomy["models"][0]["max-context"], 32768)

    def test_drafts_need_a_drafter(self):
        p = planner.plan(model(), TI, RAM)
        self.assertNotIn("spec", planner.engine_config(model(), p, 1)["engine"])       # automatic: the engine picks
        p4 = planner.plan(model(), TI, RAM, planner.Options(drafts=4))
        self.assertEqual(planner.engine_config(model(), p4, 1)["engine"]["spec"], 4)
        self.assertEqual(planner.engine_config(model(drafter=False), p, 1)["engine"]["spec"], 0)

    def test_only_models_with_a_tier_get_its_flags(self):
        other = models.Model("g.basalt", "g", 12 << 30, "museglimmer", {"meta": 1, "dense": 9 << 30})
        cfg = planner.engine_config(other, planner.plan(other, TI, RAM), 1, "p")["engine"]
        self.assertFalse({"vram-elastic", "resident-experts", "mmap-experts", "expert-profile-save", "expert-cache"} & set(cfg))
        self.assertIn("vram-elastic", planner.engine_config(model(), planner.plan(model(), TI, RAM), 1)["engine"])


class EngineTrees(unittest.TestCase):
    def test_each_generation_starts_its_own_server_files_which_know_every_setting(self):
        self.assertNotEqual(paths.engine_home(89), paths.engine_home(120))
        opt = planner.Options(drafts=4)
        sent = set()
        for m in (model(), model(60), model(drafter=False)):
            sent |= set(planner.engine_config(m, planner.plan(m, TI, RAM, opt), 1, "p")["engine"])
        self.assertIn("mmap-experts", sent)
        for cc in (89, 120):
            home = paths.engine_home(cc)
            self.assertTrue((home / "serve" / "server.py").is_file())
            flags = tomllib.loads((home / "data" / "flags.toml").read_text(encoding="utf-8"))
            known = {key: row for section in flags.values() if isinstance(section, dict) for key, row in section.items()}
            for key in sent:
                self.assertIn(key, known, cc)
                only = known[key].get("flag", {}).get("models")
                self.assertTrue(only is None or "qwen4exp" in only, (cc, key))
            where = subprocess.run([sys.executable, "-c", engine.SERVER.replace("runpy.run_module('serve.server', run_name='__main__', alter_sys=True)",
                                                                                "import serve; print(serve.__path__[0])"), str(home)],
                                   capture_output=True, text=True, cwd=home).stdout.strip()
            self.assertEqual(Path(where), home / "serve")


class FakeEngine:
    def __init__(self, state="ready"):
        self.state, self.plan, self.stopped, self.sent = state, planner.plan(model(), TI, RAM), None, []

    def stop(self, why="", failed=False):
        self.stopped, self.state = why, "failed"

    def request(self, method, path, body=None, timeout=0):
        self.sent.append(body)
        return {"status": "ok"}


class GuardTest(unittest.TestCase):
    def run_with(self, engine, mems, frees=(5000,)):
        g = guard.Guard(engine)
        g.before_load(13642)
        frees = list(frees)
        with mock.patch.object(hardware, "memory", side_effect=mems), \
                mock.patch.object(hardware, "gpus", side_effect=lambda: [Gpu(0, "x", 89, 16380, 0, frees.pop(0) if len(frees) > 1 else frees[0])]):
            for i in range(len(mems)):
                g.step(float(i * 60))
        return g

    def test_stops_a_load_that_would_exhaust_memory(self):
        for state, words in (("loading", "stopped the load"), ("ready", "unloaded")):
            e = FakeEngine(state)
            g = self.run_with(e, [Memory(65277, 1500)] * 3)
            self.assertIn(words, e.stopped)
            self.assertEqual(g.events[0]["kind"], "critical")

    def test_one_bad_sample_is_not_enough(self):
        e = FakeEngine()
        self.run_with(e, [Memory(65277, 1500), Memory(65277, 1500), RAM, Memory(65277, 1500)])
        self.assertIsNone(e.stopped)

    def test_gives_vram_back_when_another_program_wants_it(self):
        e = FakeEngine()
        g = self.run_with(e, [RAM] * 2, [2400, 200, 1024])
        self.assertEqual(e.sent, [{"reserve_mib": planner.VRAM_HEADROOM + guard.SLACK_MIB}])
        self.assertEqual(g.events[0]["kind"], "gave")

    def test_keeps_giving_until_the_headroom_is_back_and_logs_once(self):
        e = FakeEngine()
        g = self.run_with(e, [RAM] * 4, [2400, 518, 851, 880, 1300, 1600])       # Windows holds free VRAM near 500 MiB
        self.assertEqual(len(e.sent), 2)
        self.assertEqual([v["kind"] for v in g.events], ["gave"])
        self.assertEqual(g.engine_vram(0), 13642 - 2400 - (851 - 518) - (1300 - 880))

    def test_grows_back_slowly_and_never_past_the_budget(self):
        k = guard.VramKeeper(11264, 13642, 5000)        # the engine holds 8642
        self.assertIsNone(k.wants(9000, 0))
        self.assertIsNone(k.wants(9000, 10))
        self.assertEqual(9000 - k.wants(9000, 60), 11264 - 8642)

    def test_off_means_off(self):
        e = FakeEngine()
        g = guard.Guard(e, lambda: False)
        g.step(0)
        self.assertIsNone(e.stopped)


class ModelFiles(unittest.TestCase):
    def test_scan(self):
        with tempfile.TemporaryDirectory() as d:
            pack(Path(d, "good.basalt"), {"meta": b'{"gguf_kv":{"general.architecture":"qwen4exp"}}', "experts": b"x" * 500, "mtp": b"y"})
            pack(Path(d, "cut.basalt"), {"meta": b"{}", "experts": b"x" * 500}, cut=100)
            pack(Path(d, "old.basalt"), {"meta": b"{}"}, version=1)
            Path(d, "junk.basalt").write_bytes(b"hello")
            Path(d, "part.basalt.part").write_bytes(b"")
            found = {m.name: m for m in models.scan([d, d + "/missing"])}
        self.assertEqual(set(found), {"good", "cut", "old", "junk"})
        self.assertEqual((found["good"].arch, found["good"].expert_bytes, found["good"].drafter), ("qwen4exp", 500, True))
        for bad in ("cut", "old", "junk"):
            self.assertTrue(found[bad].error)
            self.assertFalse(planner.plan(found[bad], TI, RAM).ok)

    def test_header_layout_matches_the_engine(self):
        self.assertEqual((models.HEADER.size, models.ENTRY.size, struct.calcsize("<8s")), (64, 128, 8))


class SettingsTest(unittest.TestCase):
    def test_validation_and_recovery(self):
        path = Path(tempfile.mkdtemp()) / "settings.json"
        s = settings.Settings(path)
        for bad in ({"nope": 1}, {"context": "8"}, {"context": 1}, {"kv": "q1"}, {"guard": 1}, {"drafts": True}):
            with self.assertRaises(ValueError):
                s.update(bad)
        s.update({"context": 8192})
        self.assertEqual(settings.Settings(path)["context"], 8192)
        self.assertEqual(path.read_text().split(), ["{", '"context":', "8192", "}"])       # defaults are not frozen into it
        path.write_text('{"context": -5, "drafts": 1}')
        self.assertEqual((settings.Settings(path)["context"], settings.Settings(path)["drafts"]), (32768, 1))
        path.write_text("{broken")
        self.assertEqual(settings.Settings(path)["context"], 32768)


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create(0)
        cls.port = cls.app.server.server_address[1]
        threading.Thread(target=cls.app.server.serve_forever, args=(0.05,), daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        shutdown(cls.app)

    def call(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body, {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_pages_and_state(self):
        for p in ("/", "/app.js", "/app.css", "/favicon.svg", "/fonts/geist-latin-wght.woff2"):
            self.assertEqual(self.call("GET", p)[0], 200, p)
        code, data = self.call("GET", "/api/state")
        self.assertEqual((code, json.loads(data)["engine"]["state"]), (200, "off"))

    def test_other_sites_are_refused(self):
        self.assertEqual(self.call("POST", "/api/quit", "{}", Origin="https://evil.example")[0], 403)
        self.assertEqual(self.call("GET", "/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/settings", "{}", Content_Type="text/plain")[0], 415)

    def test_files_outside_the_ui_are_not_served(self):
        for p in ("/../granite/app.py", "/..%2fgranite/app.py", "//etc/passwd", "/C:/Windows/win.ini"):
            self.assertEqual(self.call("GET", p)[0], 404, p)

    def test_errors_are_clear(self):
        self.assertEqual(self.call("POST", "/v1/chat/completions", "{}")[0], 503)
        for path, body in (("/api/load", '{"path":"C:/x"}'), ("/api/load", "{}"), ("/api/load", "[]"), ("/api/load", "{"), ("/api/x", "{}")):
            code, data = self.call("POST", path, body)
            self.assertEqual(code, 400)
            self.assertTrue(json.loads(data)["error"]["message"])


if __name__ == "__main__":
    unittest.main()
