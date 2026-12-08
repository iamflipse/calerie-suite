#!/usr/bin/env python3
"""Draw the Forkcast logo (a plate ring with a fork) and write PWA + Android icons."""
import math, os
from PIL import Image, ImageDraw
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def logo(size, pad=0.0, round_corners=True):
    S = 4 * size
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # warm gradient tile
    g = Image.new("RGBA", (S, S))
    px = g.load()
    for y in range(S):
        t = y / (S - 1)
        c = (255, int(150 - 62 * t), int(70 - 42 * t), 255)
        for x in range(S):
            px[x, y] = c
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.23) if round_corners else 0, fill=255)
    im.paste(g, (0, 0), mask)
    d = ImageDraw.Draw(im)
    cx = cy = S / 2
    k = (1 - pad) * S          # drawing scale
    R, w = 0.33 * k, 0.062 * k
    # plate ring: a faint full circle, then a bright arc (the "progress")
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(255, 255, 255, 90), width=int(w))
    d.arc([cx - R, cy - R, cx + R, cy + R], start=-90, end=170, fill=(255, 255, 255, 255), width=int(w))
    for a in (-90, 170):  # round the arc ends
        ex, ey = cx + (R - w / 2) * math.cos(math.radians(a)), cy + (R - w / 2) * math.sin(math.radians(a))
        d.ellipse([ex - w / 2, ey - w / 2, ex + w / 2, ey + w / 2], fill=(255, 255, 255, 255))
    # fork
    white = (255, 255, 255, 255)
    tw, gap, th = 0.034 * k, 0.03 * k, 0.15 * k      # tine width, gap, tine height
    top = cy - 0.19 * k
    total = 3 * tw + 2 * gap
    x0 = cx - total / 2
    for i in range(3):
        x = x0 + i * (tw + gap)
        d.rounded_rectangle([x, top, x + tw, top + th], radius=tw / 2, fill=white)
    d.rounded_rectangle([x0, top + th - tw * 1.2, x0 + total, top + th + 0.045 * k], radius=0.03 * k, fill=white)
    hw = 0.044 * k
    d.rounded_rectangle([cx - hw / 2, top + th, cx + hw / 2, cy + 0.2 * k], radius=hw / 2, fill=white)
    return im.resize((size, size), Image.LANCZOS)

out = os.path.join(ROOT, "static", "icons")
logo(192).save(os.path.join(out, "icon-192.png"))
logo(512).save(os.path.join(out, "icon-512.png"))
logo(512, pad=0.2, round_corners=False).save(os.path.join(out, "maskable-512.png"))
# iPhone home screen: iOS rounds the corners itself, so the tile must be full-bleed with no transparency
logo(180, pad=0.06, round_corners=False).convert("RGB").save(os.path.join(out, "apple-touch-icon.png"))
logo(144).save(os.path.join(ROOT, "android", "res", "mipmap-xxhdpi", "ic_launcher.png"))
logo(192).save(os.path.join(ROOT, "android", "res", "mipmap-xxxhdpi", "ic_launcher.png"))
print("icons written")
