"""Draw assets/granite.ico: a faceted granite pebble, the same shape as ui/favicon.svg."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

FACETS = [("#c9c6c1", "18,5 47,8 60,29 51,55 22,60 5,41 7,17"), ("#8f8d8a", "18,5 30,24 7,17"), ("#d95f7a", "47,8 60,29 40,30 30,24"),
          ("#e6e3de", "30,24 40,30 34,44 14,38 7,17"), ("#46464a", "40,30 60,29 51,55"), ("#a9a6a2", "34,44 51,55 22,60"),
          ("#5f5e61", "14,38 34,44 22,60 5,41")]

if __name__ == "__main__":
    K = 16
    big = Image.new("RGBA", (64 * K, 64 * K))
    d = ImageDraw.Draw(big)
    for color, pts in FACETS:
        d.polygon([tuple(float(v) * K for v in p.split(",")) for p in pts.split()], fill=color)
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent.parent / "assets")
    big.resize((256, 256), Image.LANCZOS).save(out / "granite.png")
    big.resize((256, 256), Image.LANCZOS).save(out / "granite.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
