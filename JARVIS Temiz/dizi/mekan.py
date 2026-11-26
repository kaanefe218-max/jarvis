"""Kodla üretilen parallax mekânlar: her mekân Bible'daki (tür, zaman, hava, vurgu rengi, tohum) değerlerinden HER SEFERİNDE aynı çizilir.

Katmanlar uzaktan yakına (derinlik çarpanı): gökyüzü 0.08, uzak 0.25, orta 0.55, zemin/duvar 1.0, ön plan 1.35.
Kamera kaydıkça yakın katman daha çok kayar (parallax). İç mekânlarda duvardaki pencere SAYDAMDIR: arkadaki şehir/gök katmanı görünür.
Katmanlar kare boyutunun `PAD` katı genişlikte üretilir (kayma/yakınlaşma payı) ve diskte önbelleğe alınır.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

PAD = 1.45
DEPTHS = {"sky": 0.08, "far": 0.25, "mid": 0.55, "floor": 1.0, "fore": 1.35}
INTERIOR = {"apartment", "diner", "lab", "office", "school_hallway", "basement", "subway"}


def _rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


SKY = {"day": ((92, 150, 210), (190, 220, 240)), "dusk": ((52, 40, 92), (236, 128, 84)), "night": ((6, 10, 24), (26, 40, 66))}


def horizon(fmt_w: int, fmt_h: int) -> float:
    return 0.6 if fmt_h > fmt_w else 0.62


def floor_y(fmt_w: int, fmt_h: int) -> float:
    """Karakterlerin ayak çizgisi (kare yüksekliğine oran)."""
    return 0.9 if fmt_h > fmt_w else 0.92


def build(loc: dict, fmt: tuple[int, int], cache_dir: Path | None = None) -> dict[str, Image.Image]:
    fw, fh = fmt
    W, H = int(fw * PAD), int(fh * PAD)
    key = f"{loc['type']}_{loc['time']}_{loc['weather']}_{loc['seed']}_{loc.get('accent', '')[1:]}_{W}x{H}"
    ref = (1080, 1920) if fh >= fw else (1920, 1080)      # çizim sabitleri bu boyuta göre; başka boyut ölçeklenir
    if (fw, fh) != ref:
        if cache_dir is not None:
            files = {k: cache_dir / f"{key}_{k}.png" for k in DEPTHS}
            if all(p.exists() for p in files.values()):
                try:
                    return {k: Image.open(p).convert("RGBA") for k, p in files.items()}
                except Exception:  # noqa: BLE001
                    pass
        big = build(loc, ref, None)
        out = {k: im.resize((W, H), Image.LANCZOS) for k, im in big.items()}
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            for k, im in out.items():
                im.save(cache_dir / f"{key}_{k}.png", compress_level=1)
        return out
    if cache_dir is not None:
        files = {k: cache_dir / f"{key}_{k}.png" for k in DEPTHS}
        if all(p.exists() for p in files.values()):
            try:
                return {k: Image.open(p).convert("RGBA") for k, p in files.items()}
            except Exception:  # noqa: BLE001
                pass
    rnd = random.Random(loc["seed"])
    accent = _rgb(loc.get("accent") or "#e3a43a")
    hz = int(H * 0.6)        # ufuk (üretilen geniş tuvalde)
    layers = {k: Image.new("RGBA", (W, H), (0, 0, 0, 0)) for k in DEPTHS}
    _sky(layers["sky"], loc, rnd, hz)
    t = loc["type"]
    if t in INTERIOR:
        _far_city(layers["far"], loc, rnd, hz, accent, dense=0.6)
        _interior(layers, loc, rnd, hz, accent)
    elif t in ("city_night", "rooftop"):
        _far_city(layers["far"], loc, rnd, hz, accent, dense=1.0)
        if t == "city_night":
            _street(layers, loc, rnd, hz, accent)
        else:
            _rooftop(layers, loc, rnd, hz, accent)
    elif t == "forest_night":
        _forest(layers, loc, rnd, hz)
    elif t == "desert_road":
        _desert(layers, loc, rnd, hz, accent)
    elif t == "cliff_lighthouse":
        _cliff(layers, loc, rnd, hz, accent)
    else:
        _far_city(layers["far"], loc, rnd, hz, accent)
        _street(layers, loc, rnd, hz, accent)
    layers["far"] = layers["far"].filter(ImageFilter.GaussianBlur(2.2))
    layers["sky"] = layers["sky"].filter(ImageFilter.GaussianBlur(1.0))
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        for k, im in layers.items():
            try:
                im.save(cache_dir / f"{key}_{k}.png", optimize=False, compress_level=1)
            except Exception:  # noqa: BLE001
                pass
    return layers


def _grad(d, box, top, bot):
    x0, y0, x1, y1 = box
    h = max(1, y1 - y0)
    for y in range(y0, y1):
        d.line([(x0, y), (x1, y)], fill=_mix(top, bot, (y - y0) / h))


def _sky(im, loc, rnd, hz):
    d = ImageDraw.Draw(im)
    W, H = im.size
    top, bot = SKY[loc["time"]]
    if loc["weather"] in ("rain", "fog"):
        top, bot = _mix(top, (60, 66, 78), 0.35), _mix(bot, (70, 76, 88), 0.4)
    _grad(d, (0, 0, W, hz + 40), top, bot)
    d.rectangle([0, hz + 40, W, H], fill=bot)
    if loc["time"] == "night" and loc["weather"] == "clear":
        for _ in range(int(W * H / 9000)):
            x, y = rnd.randrange(W), rnd.randrange(int(hz * 0.9))
            r = rnd.choice((1, 1, 1, 2))
            v = rnd.randrange(150, 255)
            d.ellipse([x - r, y - r, x + r, y + r], fill=(v, v, v + min(0, 255 - v)))
    if loc["weather"] != "fog":
        mx, my = int(W * rnd.uniform(0.2, 0.8)), int(hz * rnd.uniform(0.15, 0.35))
        if loc["time"] == "night":
            for r, a in ((140, 18), (90, 30), (52, 255)):
                d.ellipse([mx - r, my - r, mx + r, my + r], fill=(220, 228, 240, a))
        elif loc["time"] == "dusk":
            for r, a in ((260, 30), (160, 60), (90, 255)):
                d.ellipse([mx - r, hz - 120 - r, mx + r, hz - 120 + r], fill=(255, 170, 90, a))
    if loc["weather"] in ("rain", "fog", "snow") or loc["time"] != "night":
        for _ in range(7):
            cx, cy, w = rnd.randrange(W), rnd.randrange(int(hz * 0.7)), rnd.randrange(300, 700)
            c = _mix(top, (200, 205, 215), 0.18 if loc["time"] == "night" else 0.6)
            for k in range(5):
                ox = rnd.randrange(-w // 2, w // 2)
                rr = rnd.randrange(60, 140)
                d.ellipse([cx + ox - rr, cy - rr * 0.6, cx + ox + rr, cy + rr * 0.6], fill=(*c, 90))


def _far_city(im, loc, rnd, hz, accent, dense=1.0):
    d = ImageDraw.Draw(im)
    W, H = im.size
    base = _mix(SKY[loc["time"]][0], (0, 0, 0), 0.35)
    x = -40
    lit = (255, 210, 130) if loc["time"] != "day" else (180, 200, 220)
    while x < W:
        bw = rnd.randrange(70, 190)
        bh = int(rnd.randrange(140, 560) * dense)
        col = _mix(base, (40, 50, 70), rnd.random() * 0.3)
        d.rectangle([x, hz - bh, x + bw, hz + 30], fill=col)
        if rnd.random() < 0.25:
            d.polygon([(x, hz - bh), (x + bw / 2, hz - bh - rnd.randrange(30, 90)), (x + bw, hz - bh)], fill=col)
        if loc["time"] != "day":
            for wy in range(hz - bh + 14, hz + 10, 24):
                for wx in range(x + 10, x + bw - 10, 20):
                    if rnd.random() < 0.28:
                        d.rectangle([wx, wy, wx + 8, wy + 11], fill=(*_mix(lit, accent, rnd.random() * 0.4), rnd.randrange(150, 255)))
        x += bw + rnd.randrange(-10, 18)


def _street(layers, loc, rnd, hz, accent):
    W, H = layers["mid"].size
    d = ImageDraw.Draw(layers["mid"])
    dark = (18, 22, 32) if loc["time"] != "day" else (90, 96, 110)
    x = -20
    while x < W:
        bw = rnd.randrange(260, 420)
        bh = rnd.randrange(int(H * 0.28), int(H * 0.5))
        c = _mix(dark, (40, 44, 58), rnd.random() * 0.5)
        d.rectangle([x, hz - bh + 120, x + bw, hz + 140], fill=c)
        for wy in range(hz - bh + 160, hz + 40, 90):
            for wx in range(x + 30, x + bw - 40, 80):
                on = rnd.random() < 0.4 and loc["time"] != "day"
                d.rectangle([wx, wy, wx + 46, wy + 58], fill=(255, 196, 120, 230) if on else _mix(c, (0, 0, 0), 0.4))
        if rnd.random() < 0.6:   # neon tabela
            sx, sy = x + rnd.randrange(20, max(21, bw - 200)), hz - rnd.randrange(40, 200)
            ncol = rnd.choice([accent, (255, 60, 120), (60, 220, 255), (120, 255, 140)])
            for g, a in ((18, 50), (9, 110), (0, 255)):
                d.rounded_rectangle([sx - g, sy - g, sx + 170 + g, sy + 50 + g], radius=14 + g, outline=(*ncol, a), width=6)
        x += bw + rnd.randrange(0, 30)
    f = ImageDraw.Draw(layers["floor"])
    wet = loc["weather"] == "rain"
    _grad(f, (0, hz + 120, W, H), (28, 32, 44) if loc["time"] != "day" else (110, 112, 120), (12, 14, 20) if loc["time"] != "day" else (70, 72, 80))
    f.rectangle([0, hz + 110, W, hz + 140], fill=(60, 62, 72))
    for k in range(-8, 9):
        f.line([(W / 2 + k * 40, hz + 150), (W / 2 + k * 420, H)], fill=(255, 255, 255, 10), width=2)
    if wet:
        for _ in range(26):
            px, py = rnd.randrange(W), rnd.randrange(hz + 220, H)
            w = rnd.randrange(120, 380)
            c = rnd.choice([accent, (255, 80, 130), (80, 200, 255)])
            f.ellipse([px - w, py - 8, px + w, py + 8], fill=(*c, 55))
    fo = ImageDraw.Draw(layers["fore"])
    lx = int(W * rnd.choice((0.08, 0.9)))
    fo.rectangle([lx - 14, int(H * 0.25), lx + 14, H], fill=(14, 16, 22))
    fo.polygon([(lx - 70, int(H * 0.25)), (lx + 70, int(H * 0.25)), (lx + 30, int(H * 0.22)), (lx - 30, int(H * 0.22))], fill=(14, 16, 22))
    for g, a in ((130, 35), (70, 70), (24, 255)):
        fo.ellipse([lx - g, int(H * 0.26) - g // 3, lx + g, int(H * 0.26) + g // 2], fill=(255, 214, 150, a))


def _rooftop(layers, loc, rnd, hz, accent):
    W, H = layers["mid"].size
    f = ImageDraw.Draw(layers["floor"])
    top = int(hz + 160)
    f.rectangle([0, top, W, H], fill=(34, 36, 44))
    f.rectangle([0, top - 30, W, top + 10], fill=(52, 54, 64))
    for x in range(0, W, 70):
        f.line([(x, top - 90), (x, top - 30)], fill=(70, 72, 84), width=8)
    f.line([(0, top - 90), (W, top - 90)], fill=(70, 72, 84), width=10)
    m = ImageDraw.Draw(layers["mid"])
    wx = int(W * rnd.uniform(0.6, 0.8))
    m.rectangle([wx, top - 420, wx + 220, top - 120], fill=(44, 40, 38))
    m.ellipse([wx - 20, top - 470, wx + 240, top - 380], fill=(54, 50, 46))
    for k in range(4):
        m.line([(wx + 20 + k * 60, top - 120), (wx + 20 + k * 60, top)], fill=(30, 30, 34), width=10)
    bx = int(W * 0.15)
    for g, a in ((60, 40), (20, 255)):
        m.ellipse([bx - g, top - 300 - g, bx + g, top - 300 + g], fill=(255, 60, 60, a))


def _interior(layers, loc, rnd, hz, accent):
    W, H = layers["floor"].size
    t = loc["type"]
    wall = {"apartment": (66, 58, 66), "diner": (110, 40, 44), "lab": (30, 44, 54), "office": (40, 46, 58),
            "school_hallway": (70, 92, 96), "basement": (54, 48, 42), "subway": (60, 70, 60)}[t]
    if loc["time"] == "night":
        wall = _mix(wall, (0, 0, 0), 0.35)
    floor_top = int(hz + 150)
    m = ImageDraw.Draw(layers["mid"])
    m.rectangle([0, 0, W, floor_top], fill=wall)
    for x in range(0, W, 140):   # duvar dokusu
        m.line([(x, 0), (x, floor_top)], fill=(*_mix(wall, (0, 0, 0), 0.15), 255), width=2)
    win = t not in ("basement", "subway")
    if win:
        wx0, wy0 = int(W * rnd.uniform(0.28, 0.42)), int(H * 0.16)
        ww, wh = int(W * 0.3), int(H * 0.3)
        m.rectangle([wx0 - 18, wy0 - 18, wx0 + ww + 18, wy0 + wh + 18], fill=_mix(wall, (0, 0, 0), 0.5))
        m.rectangle([wx0, wy0, wx0 + ww, wy0 + wh], fill=(0, 0, 0, 0))       # saydam pencere → arka katmanlar görünür
        m.line([(wx0 + ww // 2, wy0), (wx0 + ww // 2, wy0 + wh)], fill=_mix(wall, (0, 0, 0), 0.5), width=14)
        m.line([(wx0, wy0 + wh // 2), (wx0 + ww, wy0 + wh // 2)], fill=_mix(wall, (0, 0, 0), 0.5), width=14)
    f = ImageDraw.Draw(layers["floor"])
    fl = {"diner": (150, 150, 150), "lab": (40, 50, 56), "school_hallway": (120, 112, 96), "subway": (80, 80, 74)}.get(t, (70, 52, 40))
    if loc["time"] == "night":
        fl = _mix(fl, (0, 0, 0), 0.4)
    _grad(f, (0, floor_top, W, H), _mix(fl, (0, 0, 0), 0.2), fl)
    if t == "diner":
        for x in range(0, W, 90):
            for y in range(floor_top, H, 90):
                if ((x // 90) + (y // 90)) % 2:
                    f.rectangle([x, y, x + 90, y + 90], fill=_mix(fl, (20, 20, 20), 0.6))
    for k in range(-6, 7):
        f.line([(W / 2 + k * 70, floor_top), (W / 2 + k * 380, H)], fill=(0, 0, 0, 40), width=3)
    # mobilya / ayrıntı (orta katman, duvarın önü)
    if t in ("office", "lab"):
        for k, x in enumerate((int(W * 0.1), int(W * 0.66))):
            m.rectangle([x, floor_top - 260, x + 300, floor_top - 60], fill=(18, 22, 30))
            scr = (60, 200, 255) if t == "lab" else accent
            m.rectangle([x + 20, floor_top - 240, x + 280, floor_top - 90], fill=(*_mix(scr, (0, 0, 0), 0.3), 255))
            for ln in range(5):
                m.line([(x + 40, floor_top - 220 + ln * 26), (x + 40 + rnd.randrange(80, 220), floor_top - 220 + ln * 26)],
                       fill=(*_mix(scr, (255, 255, 255), 0.4), 255), width=5)
        fo = ImageDraw.Draw(layers["fore"])
        fo.rectangle([int(W * 0.0), int(H * 0.8), int(W * 0.28), H], fill=(24, 22, 26))
        if t == "office":   # telsiz/radyo masası
            x0 = int(W * 0.02)
            fo.rectangle([x0, int(H * 0.72), x0 + 260, int(H * 0.8)], fill=(50, 42, 36))
            for i in range(3):
                cx = x0 + 50 + i * 80
                fo.ellipse([cx - 22, int(H * 0.745) - 22, cx + 22, int(H * 0.745) + 22], fill=(*accent, 255))
    elif t == "diner":
        for x in range(int(W * 0.05), W, 520):
            m.rounded_rectangle([x, floor_top - 300, x + 360, floor_top], radius=40, fill=(160, 30, 40))
        m.rectangle([0, floor_top - 140, W, floor_top - 110], fill=(200, 200, 205))
    elif t == "school_hallway":
        for x in range(0, W, 120):
            m.rectangle([x + 6, floor_top - 520, x + 112, floor_top], fill=(56, 98, 128), outline=(30, 50, 70), width=4)
            m.rectangle([x + 76, floor_top - 300, x + 92, floor_top - 270], fill=(180, 180, 190))
    elif t == "basement":
        cx = W // 2
        m.line([(cx, 0), (cx, int(H * 0.2))], fill=(20, 20, 20), width=6)
        for g, a in ((260, 30), (140, 60), (36, 255)):
            m.ellipse([cx - g, int(H * 0.2) - g, cx + g, int(H * 0.2) + g], fill=(255, 220, 150, a))
        for k in range(6):
            m.rectangle([k * 260 + 40, floor_top - 340, k * 260 + 220, floor_top - 170], fill=(80, 66, 48), outline=(40, 30, 20), width=5)
    elif t == "subway":
        m.rectangle([0, int(H * 0.08), W, int(H * 0.14)], fill=(30, 30, 30))
        for x in range(0, W, 420):
            m.rectangle([x + 40, int(H * 0.2), x + 360, int(H * 0.32)], fill=(240, 220, 140))
        f.rectangle([0, floor_top + 40, W, floor_top + 70], fill=(230, 200, 40))
    elif t == "apartment":
        m.rectangle([int(W * 0.66), floor_top - 420, int(W * 0.86), floor_top], fill=(50, 34, 28))
        sx = int(W * 0.12)
        m.rectangle([sx, floor_top - 200, sx + 420, floor_top], fill=(90, 70, 80))
        m.rounded_rectangle([sx - 20, floor_top - 260, sx + 440, floor_top - 180], radius=30, fill=(110, 86, 96))
        for g, a in ((160, 40), (40, 255)):
            m.ellipse([int(W * 0.58) - g, floor_top - 380 - g, int(W * 0.58) + g, floor_top - 380 + g], fill=(255, 200, 120, a))


def _forest(layers, loc, rnd, hz):
    W, H = layers["far"].size
    for name, n, col, sc in (("far", 26, (14, 26, 30), 0.55), ("mid", 12, (10, 18, 20), 0.85), ("fore", 3, (4, 8, 8), 1.4)):
        d = ImageDraw.Draw(layers[name])
        for _ in range(n):
            x = rnd.randrange(-100, W + 100) if name != "fore" else rnd.choice((rnd.randrange(0, int(W * 0.18)),
                                                                                  rnd.randrange(int(W * 0.82), W)))
            w = int(rnd.randrange(40, 90) * sc)
            top = int(hz - rnd.randrange(200, 700) * sc)
            d.rectangle([x - w // 4, top + 100, x + w // 4, H], fill=col)
            for k in range(5):
                yy = top + k * 90 * sc
                ww = w * (1.2 + k * 0.45)
                d.polygon([(x, yy - 60 * sc), (x - ww, yy + 140 * sc), (x + ww, yy + 140 * sc)], fill=col)
    f = ImageDraw.Draw(layers["floor"])
    _grad(f, (0, hz + 140, W, H), (16, 22, 18), (8, 12, 10))
    for _ in range(80):
        x, y = rnd.randrange(W), rnd.randrange(hz + 160, H)
        f.line([(x, y), (x + rnd.randrange(-14, 14), y - rnd.randrange(10, 34))], fill=(30, 44, 32), width=3)


def _desert(layers, loc, rnd, hz, accent):
    W, H = layers["far"].size
    d = ImageDraw.Draw(layers["far"])
    pts = [(0, hz)]
    for x in range(0, W + 120, 120):
        pts.append((x, hz - rnd.randrange(80, 320)))
    pts += [(W, hz + 40), (0, hz + 40)]
    c = (60, 40, 70) if loc["time"] != "day" else (150, 110, 100)
    d.polygon(pts, fill=c)
    f = ImageDraw.Draw(layers["floor"])
    ground = (40, 30, 30) if loc["time"] == "night" else (190, 150, 100)
    _grad(f, (0, hz + 20, W, H), _mix(ground, (0, 0, 0), 0.2), ground)
    f.polygon([(W / 2 - 30, hz + 20), (W / 2 + 30, hz + 20), (W / 2 + W * 0.45, H), (W / 2 - W * 0.45, H)], fill=(38, 38, 42))
    for k in range(10):
        y0 = hz + 30 + (k ** 2) * 18
        f.rectangle([W / 2 - 4 - k, y0, W / 2 + 4 + k, y0 + 12 + k * 3], fill=(230, 200, 80))


def _cliff(layers, loc, rnd, hz, accent):
    W, H = layers["far"].size
    d = ImageDraw.Draw(layers["far"])
    sea = (12, 30, 44) if loc["time"] != "day" else (40, 90, 130)
    _grad(d, (0, hz, W, H), sea, _mix(sea, (0, 0, 0), 0.5))
    for k in range(30):
        y = hz + 10 + k * 22
        d.line([(rnd.randrange(W), y), (rnd.randrange(W), y)], fill=(*_mix(sea, (255, 255, 255), 0.15), 120), width=2)
    m = ImageDraw.Draw(layers["mid"])
    lx = int(W * 0.68)
    top = hz - 620
    m.polygon([(lx - 70, hz + 60), (lx + 70, hz + 60), (lx + 44, top), (lx - 44, top)], fill=(220, 220, 214))
    for k in range(4):
        y = top + 80 + k * 150
        m.rectangle([lx - 60 + k * 6, y, lx + 60 - k * 6, y + 50], fill=(180, 40, 44))
    m.rectangle([lx - 56, top - 90, lx + 56, top], fill=(40, 44, 50))
    for g, a in ((110, 50), (60, 120), (26, 255)):
        m.ellipse([lx - g, top - 45 - g, lx + g, top - 45 + g], fill=(255, 236, 170, a))
    m.polygon([(lx - 90, top), (lx + 90, top), (lx, top - 150)], fill=(30, 32, 38))
    f = ImageDraw.Draw(layers["floor"])
    f.polygon([(0, hz + 120), (W * 0.55, hz + 60), (W * 0.95, hz + 160), (W, hz + 240), (W, H), (0, H)], fill=(30, 36, 30))
    for _ in range(60):
        x, y = rnd.randrange(W), rnd.randrange(hz + 200, H)
        f.line([(x, y), (x + rnd.randrange(-20, 20), y - rnd.randrange(16, 40))], fill=(52, 64, 46), width=3)


