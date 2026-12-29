"""A made-up photo library, drawn in code: no real photos, people or places."""
from __future__ import annotations

import math
import os
import random
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

W, H = 1200, 1600
SKIES = [((255, 170, 110), (95, 70, 140)), ((190, 225, 250), (60, 130, 210)), ((250, 215, 170), (225, 110, 95)),
         ((40, 50, 95), (10, 12, 35)), ((225, 235, 235), (130, 165, 185))]


def _sky(size, low, high):
    column = Image.new("RGB", (1, 64))
    for y in range(64):
        column.putpixel((0, y), tuple(round(a + (b - a) * (1 - y / 63)) for a, b in zip(low, high)))
    return column.resize(size, Image.Resampling.BICUBIC)


def _hills(d, rng, w, h):
    for layer in range(3):
        base, a, b = h * (0.5 + layer * 0.15), rng.uniform(1, 3), rng.uniform(0, 6)
        ridge = [(x, base + math.sin(x / w * a * math.pi + b) * h * 0.07 + math.sin(x / 90 + b) * 9)
                 for x in range(0, w + 20, 20)]
        d.polygon([*ridge, (w, h), (0, h)], fill=(70 - layer * 18, 120 - layer * 26, 95 - layer * 18))


def _sea(d, rng, w, h):
    d.rectangle((0, h * 0.58, w, h), fill=(38, 105, 140))
    for _ in range(170):
        x, y = rng.uniform(0, w), rng.uniform(h * 0.59, h * 0.85)
        d.line((x, y, x + rng.uniform(30, 130), y), fill=(120, 180, 200), width=4)
    d.polygon([(0, h * 0.9), (w, h * 0.82), (w, h), (0, h)], fill=(228, 200, 150))
    x = rng.uniform(0.25, 0.7) * w
    d.polygon([(x, h * 0.56), (x + 170, h * 0.56), (x + 130, h * 0.6), (x + 35, h * 0.6)], fill=(150, 50, 45))
    d.polygon([(x + 85, h * 0.42), (x + 85, h * 0.55), (x + 180, h * 0.55)], fill=(250, 248, 240))


def _city(d, rng, w, h):
    x = -20
    while x < w:
        bw, top, shade = rng.randint(90, 190), h * rng.uniform(0.35, 0.7), rng.randint(30, 70)
        d.rectangle((x, top, x + bw, h), fill=(shade, shade + 6, shade + 28))
        for wy in range(int(top) + 25, h, 52):
            for wx in range(x + 16, x + bw - 24, 38):
                if rng.random() < 0.55:
                    d.rectangle((wx, wy, wx + 18, wy + 26), fill=(255, 214, 130))
        x += bw + rng.randint(4, 20)


def _flower(d, rng, w, h):
    d.rectangle((0, 0, w, h), fill=(58, 98, 66))
    cx, cy, color = w / 2, h * 0.42, rng.choice([(235, 90, 120), (250, 190, 60), (170, 120, 225)])
    d.line((cx, cy, cx + 40, h), fill=(35, 65, 40), width=34)
    for i in range(9):
        a = i / 9 * math.tau
        x, y = cx + math.cos(a) * w * 0.2, cy + math.sin(a) * w * 0.2
        d.ellipse((x - w * 0.12, y - w * 0.12, x + w * 0.12, y + w * 0.12), fill=color)
    d.ellipse((cx - w * 0.1, cy - w * 0.1, cx + w * 0.1, cy + w * 0.1), fill=(95, 60, 40))


def _receipt(d, rng, w, h):
    d.rectangle((0, 0, w, h), fill=(110, 82, 60))
    d.rectangle((w * 0.18, h * 0.08, w * 0.82, h * 0.93), fill=(248, 246, 238))
    d.text((w * 0.3, h * 0.12), "DEMO SHOP", fill="black", font_size=76)
    for i in range(9):
        y = h * (0.24 + i * 0.065)
        d.text((w * 0.24, y), f"Item {i + 1}", fill="black", font_size=48)
        d.text((w * 0.63, y), f"{rng.randint(1, 19)}.{rng.randint(10, 99)}", fill="black", font_size=48)


SCENES = {"hills": _hills, "sea": _sea, "city": _city, "flower": _flower, "receipt": _receipt}
# folder, scene, what is wrong with it (if anything)
SHOTS = [("2024/Mountains", "hills", ""), ("2024/Mountains", "hills", "blurry"), ("2024/Mountains", "hills", "sideways"),
         ("2024/Coast", "sea", ""), ("2024/Coast", "sea", "dark"), ("2024/Coast", "sea", "wide"),
         ("2025/City", "city", ""), ("2025/City", "city", "blurry"), ("2025/City", "city", "wide"),
         ("2025/Garden", "flower", ""), ("2025/Garden", "flower", "sideways"), ("2025/Garden", "flower", "blurry"),
         ("Screenshots", "receipt", "png"), ("Screenshots", "receipt", ""), ("2025/City", "city", ""),
         ("2024/Coast", "sea", ""), ("2024/Mountains", "hills", "wide"), ("2025/Garden", "flower", "")]


def make_library(folder: Path) -> int:
    """Draw the demo library into an empty or new folder. -> how many pictures."""
    folder.mkdir(parents=True, exist_ok=True)
    rng, day = random.Random(7), datetime(2024, 5, 3, 17, 20)
    for n, (sub, scene, flaw) in enumerate(SHOTS, 1):
        size = (H, W) if flaw == "wide" else (W, H)
        im = _sky(size, *rng.choice(SKIES))
        SCENES[scene](ImageDraw.Draw(im), rng, *size)
        if flaw == "blurry":
            im = im.filter(ImageFilter.GaussianBlur(26))
        elif flaw == "dark":
            im = im.point(lambda v: v // 5)
        day += timedelta(days=rng.randint(5, 45), minutes=rng.randint(0, 400))
        exif = Image.Exif()
        exif[0x0132] = f"{day:%Y:%m:%d %H:%M:%S}"
        if flaw == "sideways":              # stored on its side with a note to turn it, as phones do
            im = im.transpose(Image.Transpose.ROTATE_90)
            exif[0x0112] = 6
        path = folder / sub / f"DEMO_{n:04}.{'png' if flaw == 'png' else 'jpg'}"
        path.parent.mkdir(parents=True, exist_ok=True)
        im.save(path, quality=88, exif=exif)
        os.utime(path, (day.timestamp(), day.timestamp()))
    return len(SHOTS)
