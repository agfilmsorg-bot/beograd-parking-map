#!/usr/bin/env python3
"""App icons: a white P on the red of zone 1, with a blue-white stripe (resident permit)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent.parent
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def icon(size, maskable=False):
    s = size * 4
    im = Image.new("RGB", (s, s), "#d93a3a")
    d = ImageDraw.Draw(im)
    pad = int(s * (0.16 if maskable else 0.06))
    f = ImageFont.truetype(FONT, int(s * (0.52 if maskable else 0.66)))
    d.text((s / 2, s * 0.47), "P", font=f, fill="white", anchor="mm")
    y = s - pad - int(s * 0.12)
    d.rounded_rectangle([pad + s * 0.12, y, s - pad - s * 0.12, y + s * 0.07], radius=s * 0.035, fill="#2a8fd6")
    return im.resize((size, size), Image.LANCZOS)


site = ROOT / "site"
icon(512).save(site / "icon-512.png")
icon(192).save(site / "icon-192.png")
icon(180).save(site / "apple-touch-icon.png")
icon(512, True).save(site / "icon-maskable-512.png")
