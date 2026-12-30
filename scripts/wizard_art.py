"""Draw the setup wizard's pictures into installer/windows/art from the logo's facets and assets/screens."""
import random
from pathlib import Path

from PIL import Image, ImageDraw

from make_icon import FACETS

ROOT = Path(__file__).parent.parent
ART, SCREENS = ROOT / "installer/windows/art", ROOT / "assets/screens"
BG = (23, 24, 27)


def logo(size: int) -> Image.Image:
    k = size * 2 / 64
    im = Image.new("RGBA", (size * 2, size * 2))
    d = ImageDraw.Draw(im)
    for color, pts in FACETS:
        d.polygon([tuple(float(v) * k for v in p.split(",")) for p in pts.split()], fill=color)
    return im.resize((size, size), Image.LANCZOS)


def side(w=656, h=1256) -> Image.Image:
    """A slab of granite, lit from the top, with the logo resting on it."""
    s, r = 2, random.Random(11)
    cols, rows = 9, 17
    im = Image.new("RGB", (w * s, h * s), BG)
    d = ImageDraw.Draw(im)
    pts = [[((x + (r.random() - .5) * .8 * (0 < x < cols)) * w * s / cols, (y + (r.random() - .5) * .8 * (0 < y < rows)) * h * s / rows)
            for x in range(cols + 1)] for y in range(rows + 1)]
    for y in range(rows):
        for x in range(cols):
            light = (1 - y / rows) ** 1.5 * (.55 + .45 * r.random())
            base = (217, 95, 122) if r.random() < .09 else (150, 147, 143)
            fill = tuple(int(b + (c - b) * light * .75) for b, c in zip(BG, base))
            d.polygon([pts[y][x], pts[y][x + 1], pts[y + 1][x + 1], pts[y + 1][x]], fill=fill, outline=BG, width=3)
    im = im.resize((w, h), Image.LANCZOS)
    big = logo(400)
    im.paste(big, ((w - 400) // 2, int(h * .56)), big)
    return im


def shot(name: str) -> Image.Image:
    """The top of an app screenshot with round corners on the wizard's background."""
    im = Image.open(SCREENS / f"{name}.png").convert("RGB")
    im = im.crop((0, 0, im.width, round(im.width * .44))).resize((1180, 519), Image.LANCZOS)
    mask = Image.new("L", (2360, 1038))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 2359, 1037), 36, fill=255)
    out = Image.new("RGB", im.size, BG)
    out.paste(im, mask=mask.resize(im.size, Image.LANCZOS))
    return out


ART.mkdir(parents=True, exist_ok=True)
side().quantize(200).save(ART / "side.png", optimize=True)
logo(232).save(ART / "logo.png", optimize=True)
for n in ("chat", "memory", "settings"):
    shot(n).quantize(200).save(ART / f"{n}.png", optimize=True)
