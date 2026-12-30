"""Find .basalt model files and read their table of contents, without touching the weights."""
from __future__ import annotations

import json
import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

MAGIC, HEADER, ENTRY = b"BASALTMF", struct.Struct("<8sIIQ40s"), struct.Struct("<64sQQ32s16s")
HEADER_BYTES, VERSION = 64 << 10, 2
SUFFIX = ".basalt"


class BadModel(ValueError):
    pass


@dataclass(frozen=True)
class Model:
    path: str
    name: str
    size: int
    arch: str | None = None
    sections: dict = field(default_factory=dict)
    error: str | None = None

    def bytes_of(self, *words: str) -> int:
        return sum(n for k, n in self.sections.items() if any(w in k for w in words))

    @property
    def expert_bytes(self) -> int:
        return self.bytes_of("expert")

    @property
    def tiered(self) -> bool:
        """Qwen's mixture-of-experts packs: the engine can page their experts and resize its cache while it runs."""
        return (self.arch or "").startswith("qwen4")

    @property
    def drafter(self) -> bool:
        return any(w in k for k in self.sections for w in ("mtp", "draft", "dflash"))

    def view(self) -> dict:
        return {"path": self.path, "name": self.name, "size": self.size, "arch": self.arch, "error": self.error,
                "expert_bytes": self.expert_bytes, "drafter": self.drafter, "sections": self.sections}


def read(path: str | Path) -> Model:
    path = Path(path)
    size = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(HEADER_BYTES)
        if len(head) < HEADER_BYTES or head[:8] != MAGIC:
            raise BadModel("not a .basalt model file")
        _, version, count, total, _ = HEADER.unpack_from(head)
        if version != VERSION:
            raise BadModel(f"model file version {version}; this engine reads version {VERSION}")
        if count > (HEADER_BYTES - HEADER.size) // ENTRY.size:
            raise BadModel("damaged header")
        table = {}
        for i in range(count):
            raw, off, n, _, _ = ENTRY.unpack_from(head, HEADER.size + i * ENTRY.size)
            if off + n > size:
                raise BadModel("the file is cut short; download it again")
            table[raw.rstrip(b"\0").decode("utf-8", "replace")] = (off, n)
        meta = {}
        if "meta" in table and table["meta"][1] < 64 << 20:
            f.seek(table["meta"][0])
            try:
                meta = json.loads(f.read(table["meta"][1]))
            except ValueError:
                meta = {}
    arch = (meta.get("gguf_kv") or {}).get("general.architecture") or meta.get("arch")
    return Model(str(path), path.name[:-len(SUFFIX)], size, arch if isinstance(arch, str) else None,
                 {k: n for k, (_, n) in table.items()})


def scan(folders: list[str]) -> list[Model]:
    found: dict[str, Model] = {}
    for folder in folders:
        try:
            files = sorted(p for p in Path(folder).iterdir() if p.name.endswith(SUFFIX) and p.is_file())
        except OSError:
            continue
        for p in files:
            key = os.path.normcase(str(p.resolve()))
            try:
                found[key] = read(p)
            except (OSError, BadModel) as e:
                found[key] = Model(str(p), p.name[:-len(SUFFIX)], 0, error=str(e))
    return list(found.values())


# Files the in-app downloader offers. Only packs that were actually run on Granite belong here.
CATALOG = [{
    "id": "qwen4-35b-a3b-nvfp4",
    "title": "Qwen4-35B-A3B",
    "detail": "35B mixture of experts, NVFP4, with the DFlash 2 and MTP drafters",
    "repo": "FahadAlAlawi/Qwen4-35B-A3B-Basalt-RTX40",
    "file": "Qwen4-35B-A3B-NVFP4.basalt",
    "license": "Apache-2.0 (weights)",
    "bytes": 34384266513,
}]
