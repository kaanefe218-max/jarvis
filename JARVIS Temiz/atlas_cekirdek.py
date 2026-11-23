"""Atlas arayuzu: halkali cekirdek cizimi (PIL + numpy; tkinter'dan bagimsiz, ekransiz test edilebilir).

Katmanlar (ic -> dis): kuresel nokta kure, ses cubuklari, parlak ic halka, 14 modul kutucugu (cizgi ikonlu), doner yaylar ve
cetvel, 4 yonde artı isaretleri. Sabit kisimlar (kutucuklar, ikonlar, cetvel) boyut basina bir kez cizilip saklanir; her karede
yalniz donen yaylar, kure ve ses cubuklari yeniden cizilir. Hicbir veri uydurulmaz: hareket yalniz durum ve ses seviyesinden gelir.
"""
from __future__ import annotations

import math

CYAN = (93, 221, 239)
CYAN_D = (42, 143, 160)
BASE_BG = (2, 6, 8)

# panel modul kimligi -> ikon adi (sira panel/registry.py ile ayni: tepeden saat yonunde)
ICON_OF = {"home": "home", "chat": "chat", "memory": "brain", "pc": "monitor", "screen": "eye", "research": "search",
           "tasks": "gear", "shorts": "clapper", "crypto": "btc", "reminders": "alarm", "system": "chart",
           "apis": "key", "settings": "tools", "modules": "puzzle"}

TILE_R = 0.71           # kutucuk halkasinin yaricap orani (dis halka yaricapina gore; fotograftan olculdu)
TILE_HH = 0.085         # kutucuk yariyuksekligi (radyal)


def tile_geometry(n: int) -> tuple[float, float]:
    """(yari genislik, yari yukseklik) kutucuk olculeri, dis halka yaricapi = 1 (fotograftaki kutucuklar ~0,30 x 0,13)."""
    return min(0.152, math.pi * TILE_R / max(1, n) * 0.94), 0.067


def tile_angle(k: int, n: int) -> float:
    return -math.pi / 2 + k * math.tau / max(1, n)


# ---------------------------------------------------------------- ikonlar (birim kutu [-1,1], s = yari boyut piksel)
def _icon(d, name: str, cx: float, cy: float, s: float, col, w: int) -> None:
    def p(x, y):
        return (cx + x * s, cy + y * s)

    def line(pts, ww=w):
        d.line([p(*q) for q in pts], fill=col, width=ww, joint="curve")

    def circ(x, y, r, ww=w, fill=None):
        d.ellipse((cx + (x - r) * s, cy + (y - r) * s, cx + (x + r) * s, cy + (y + r) * s), outline=col, width=ww, fill=fill)

    if name == "home":
        line([(-0.85, -0.05), (0, -0.85), (0.85, -0.05)])
        line([(-0.58, -0.25), (-0.58, 0.78), (0.58, 0.78), (0.58, -0.25)])
        line([(-0.18, 0.78), (-0.18, 0.25), (0.18, 0.25), (0.18, 0.78)])
    elif name == "chat":
        d.rounded_rectangle((cx - 0.85 * s, cy - 0.7 * s, cx + 0.85 * s, cy + 0.3 * s), radius=0.28 * s, outline=col, width=w)
        line([(-0.35, 0.3), (-0.5, 0.82), (0.12, 0.3)])
        for x in (-0.4, 0.0, 0.4):
            circ(x, -0.2, 0.07, 1, fill=col)
    elif name == "brain":
        d.ellipse((cx - 0.88 * s, cy - 0.72 * s, cx + 0.06 * s, cy + 0.4 * s), outline=col, width=w)
        d.ellipse((cx - 0.06 * s, cy - 0.72 * s, cx + 0.88 * s, cy + 0.4 * s), outline=col, width=w)
        line([(0, -0.5), (0, 0.85)])
        line([(-0.62, -0.1), (-0.38, -0.34), (-0.22, -0.05)], max(1, w - 1))
        line([(0.62, -0.1), (0.38, -0.34), (0.22, -0.05)], max(1, w - 1))
    elif name == "monitor":
        d.rounded_rectangle((cx - 0.85 * s, cy - 0.65 * s, cx + 0.85 * s, cy + 0.35 * s), radius=0.1 * s, outline=col, width=w)
        line([(0, 0.35), (0, 0.72)])
        line([(-0.42, 0.74), (0.42, 0.74)])
    elif name == "eye":
        up, dn = [], []
        for i in range(25):
            x = -0.92 + 1.84 * i / 24
            y = 0.62 * (1 - (x / 0.92) ** 2) ** 0.85
            up.append((x, -y))
            dn.append((x, y))
        line(up)
        line(dn)
        circ(0, 0, 0.27)
        circ(0, 0, 0.07, 1, fill=col)
    elif name == "search":
        circ(-0.22, -0.22, 0.58)
        line([(0.2, 0.2), (0.88, 0.88)], w + 1)
    elif name == "gear":
        pts = []
        for k in range(24):
            a = k * math.tau / 24
            r = 0.88 if k % 3 in (0, 1) else 0.66
            pts.append(p(r * math.cos(a), r * math.sin(a)))
        d.line(pts + [pts[0]], fill=col, width=w, joint="curve")
        circ(0, 0, 0.3)
    elif name == "clapper":
        d.rectangle((cx - 0.85 * s, cy - 0.28 * s, cx + 0.85 * s, cy + 0.78 * s), outline=col, width=w)
        d.rectangle((cx - 0.85 * s, cy - 0.78 * s, cx + 0.85 * s, cy - 0.38 * s), outline=col, width=w)
        line([(-0.5, -0.38), (-0.25, -0.78)], max(1, w - 1))
        line([(0.0, -0.38), (0.25, -0.78)], max(1, w - 1))
        line([(0.5, -0.38), (0.75, -0.78)], max(1, w - 1))
    elif name == "btc":
        circ(0, 0, 0.88)
        line([(-0.22, -0.52), (-0.22, 0.52)])
        line([(-0.22, -0.52), (0.18, -0.52), (0.38, -0.34), (0.38, -0.12), (0.18, 0.02), (-0.22, 0.02)])
        line([(0.18, 0.02), (0.44, 0.2), (0.44, 0.36), (0.22, 0.52), (-0.22, 0.52)])
        line([(-0.05, -0.74), (-0.05, -0.52)], max(1, w - 1))
        line([(0.12, -0.74), (0.12, -0.52)], max(1, w - 1))
        line([(-0.05, 0.52), (-0.05, 0.74)], max(1, w - 1))
        line([(0.12, 0.52), (0.12, 0.74)], max(1, w - 1))
    elif name == "alarm":
        circ(0, 0.12, 0.62)
        line([(0, 0.12), (0, -0.25)])
        line([(0, 0.12), (0.26, 0.28)])
        d.arc((cx - 0.98 * s, cy - 0.9 * s, cx - 0.3 * s, cy - 0.22 * s), 170, 290, fill=col, width=w)
        d.arc((cx + 0.3 * s, cy - 0.9 * s, cx + 0.98 * s, cy - 0.22 * s), 250, 370, fill=col, width=w)
        line([(-0.42, 0.68), (-0.65, 0.92)], max(1, w - 1))
        line([(0.42, 0.68), (0.65, 0.92)], max(1, w - 1))
    elif name == "chart":
        line([(-0.85, -0.8), (-0.85, 0.8), (0.88, 0.8)])
        line([(-0.52, 0.42), (-0.14, 0.02), (0.16, 0.26), (0.68, -0.42)])
        line([(0.4, -0.42), (0.68, -0.42), (0.68, -0.14)])
    elif name == "key":
        circ(-0.5, -0.1, 0.38)
        line([(-0.12, -0.1), (0.9, -0.1)])
        line([(0.5, -0.1), (0.5, 0.26)])
        line([(0.78, -0.1), (0.78, 0.2)])
    elif name == "tools":
        line([(-0.72, 0.72), (0.4, -0.4)], w + 1)
        circ(0.55, -0.55, 0.27)
        line([(0.72, 0.72), (-0.4, -0.4)], w + 1)
        line([(-0.4, -0.4), (-0.7, -0.7)], max(1, w - 1))
    elif name == "puzzle":
        d.rectangle((cx - 0.66 * s, cy - 0.45 * s, cx + 0.66 * s, cy + 0.82 * s), outline=col, width=w)
        circ(0, -0.62, 0.2, w, fill=(5, 17, 23))
        circ(0.84, 0.18, 0.18, w, fill=(5, 17, 23))
    else:
        circ(0, 0, 0.5)


def weather_icon(kind: str, px: int = 40, bg=(2, 6, 8)):
    """Ince cizgili hava simgesi (PIL RGB, px x px, 4x ust ornekleme). kind: hava.kind_of() ciktisi."""
    from PIL import Image, ImageDraw
    S = px * 4
    img = Image.new("RGB", (S, S), bg)
    d = ImageDraw.Draw(img)
    col = CYAN
    w = max(3, int(S * 0.035))

    def P(x, y):
        return (S / 2 + x * S / 2, S / 2 + y * S / 2)

    def circle(cx, cy, r):
        d.ellipse((P(cx - r, cy - r), P(cx + r, cy + r)), outline=col, width=w)

    def sun(cx, cy, r, rays=8, ray_in=1.35, ray_out=1.85):
        circle(cx, cy, r)
        for k in range(rays):
            a = k * math.tau / rays
            d.line((P(cx + r * ray_in * math.cos(a), cy + r * ray_in * math.sin(a)),
                    P(cx + r * ray_out * math.cos(a), cy + r * ray_out * math.sin(a))), fill=col, width=w)

    def cloud(dx=0.0, dy=0.0, k=1.0):
        def Q(x, y):
            return P(dx + x * k, dy + y * k)
        d.arc((Q(-0.92, -0.10), Q(-0.32, 0.50)), 90, 270, fill=col, width=w)
        d.arc((Q(-0.55, -0.62), Q(0.35, 0.28)), 195, 345, fill=col, width=w)
        d.arc((Q(0.05, -0.28), Q(0.72, 0.50)), 270, 90, fill=col, width=w)
        d.line((Q(-0.62, 0.50), Q(0.40, 0.50)), fill=col, width=w)

    if kind == "clear":
        sun(0, 0, 0.36)
    elif kind == "partly":
        sun(-0.28, -0.28, 0.26, ray_in=1.4, ray_out=1.8)
        cloud(0.22, 0.2, 0.78)
    elif kind == "fog":
        cloud(0, -0.2, 0.8)
        for y in (0.42, 0.62, 0.82):
            d.line((P(-0.7, y), P(0.7, y)), fill=col, width=w)
    elif kind == "rain":
        cloud(0, -0.22, 0.85)
        for x in (-0.4, 0.0, 0.4):
            d.line((P(x, 0.45), P(x - 0.12, 0.78)), fill=col, width=w)
    elif kind == "snow":
        cloud(0, -0.22, 0.85)
        for x in (-0.4, 0.0, 0.4):
            r = 0.05
            d.ellipse((P(x - r, 0.62 - r), P(x + r, 0.62 + r)), fill=col)
    elif kind == "storm":
        cloud(0, -0.22, 0.85)
        d.line((P(0.05, 0.38), P(-0.15, 0.62), P(0.12, 0.62), P(-0.08, 0.9)), fill=col, width=w, joint="curve")
    else:
        cloud(0, 0, 1.0)
    return img.resize((px, px), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------- yardimcilar
def _arc_pts(m: float, r: float, a0: float, span: float, steps: int | None = None):
    steps = steps or max(4, int(math.degrees(abs(span)) / 3))
    return [(m + r * math.cos(a0 + span * j / steps), m + r * math.sin(a0 + span * j / steps)) for j in range(steps + 1)]


def _mul(col, k: float):
    return tuple(max(0, min(255, int(v * k))) for v in col)


class CoreRenderer:
    """Boyut + kutucuk sayisi basina onbellekli cekirdek cizici. render() -> PIL RGB (size x size)."""
    k = 1.0 / 0.97          # goruntu kenari = 2 * R * k
    native = False

    def __init__(self) -> None:
        self._static: dict = {}
        self._disk: dict = {}
        self._glow: dict = {}
        self._pts = None

    # -- sabit katman (2x ust ornekleme, sonra kuculur)
    def static_layer(self, size: int, n: int):
        key = (size, n)
        if key in self._static:
            return self._static[key]
        from PIL import Image, ImageDraw
        S = size * 2
        m = S / 2
        R = m * 0.97
        img = Image.new("RGB", (S, S), (0, 0, 0))
        d = ImageDraw.Draw(img)

        def ring(r, col, wd):
            d.ellipse((m - R * r, m - R * r, m + R * r, m + R * r), outline=col, width=wd)

        ring(0.985, (46, 88, 104), 2)
        ring(0.81, (34, 76, 92), 2)
        ring(0.643, (40, 86, 102), 2)
        ring(0.915, (22, 54, 66), 2)
        # cetvel
        for i in range(120):
            a = i / 120 * math.tau
            long_ = i % 10 == 0
            r1, r2 = (0.935, 0.975) if long_ else (0.945, 0.965)
            col = (70, 150, 170) if long_ else (34, 78, 92)
            d.line((m + R * r1 * math.cos(a), m + R * r1 * math.sin(a), m + R * r2 * math.cos(a), m + R * r2 * math.sin(a)),
                   fill=col, width=2)
        # dort yonde arti isareti
        for k in range(4):
            a = k * math.pi / 2
            ca, sa = math.cos(a), math.sin(a)
            d.line((m + R * 0.845 * ca, m + R * 0.845 * sa, m + R * 1.0 * ca, m + R * 1.0 * sa), fill=(190, 240, 250), width=4)
            for rr in (0.80, 0.77, 0.74):
                dx, dy = m + R * rr * ca, m + R * rr * sa
                d.ellipse((dx - 3, dy - 3, dx + 3, dy + 3), fill=(150, 225, 238))
            px, py = -sa, ca
            for rr, ln in ((0.88, 0.022), (0.93, 0.014)):
                bx, by = m + R * rr * ca, m + R * rr * sa
                d.line((bx - px * R * ln, by - py * R * ln, bx + px * R * ln, by + py * R * ln), fill=(120, 205, 222), width=2)
        # kutucuklar
        hw, hh = tile_geometry(n)
        for k in range(n):
            a = tile_angle(k, n)
            ca, sa = math.cos(a), math.sin(a)
            tx, ty = -sa, ca
            ccx, ccy = m + R * TILE_R * ca, m + R * TILE_R * sa
            ch = 0.022
            loc = [(-hw + ch, -hh), (hw - ch, -hh), (hw, -hh + ch), (hw, hh - ch), (hw - ch, hh), (-hw + ch, hh), (-hw, hh - ch), (-hw, -hh + ch)]
            poly = [(ccx + R * (u * tx + v * ca), ccy + R * (u * ty + v * sa)) for u, v in loc]
            d.polygon(poly, fill=(4, 13, 18), outline=(78, 118, 132))
            d.line(poly + [poly[0]], fill=(78, 118, 132), width=2)
            name = self._icon_names[k] if k < len(self._icon_names) else ""
            _icon(d, name, ccx, ccy, R * 0.056, (70, 205, 222), max(2, int(R * 0.0095)))
        out = img.reduce(2)
        self._static[key] = out
        return out

    _icon_names: list = []

    def set_icons(self, names: list[str]) -> None:
        if names != self._icon_names:
            self._icon_names = list(names)
            self._static.clear()

    # -- kure tabani + parlama (sabit)
    def _disk_img(self, size: int):
        if size in self._disk:
            return self._disk[size]
        import numpy as np
        from PIL import Image
        R = size / 2 * 0.97
        rs = R * 0.42
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        dx, dy = xx - size / 2, yy - size / 2
        dist = np.sqrt(dx * dx + dy * dy) / rs
        inside = np.clip(1 - dist, 0, 1)
        lit = np.clip(1 - np.sqrt((dx + rs * 0.35) ** 2 + (dy + rs * 0.4) ** 2) / (rs * 1.5), 0, 1)
        body = (dist < 1.0).astype(np.float32)
        rim = np.exp(-(((dist - 1.0) / 0.05) ** 2)) * 0.9
        halo = np.exp(-(np.clip(dist - 1.0, 0, None) / 0.22) ** 2) * (dist >= 1.0) * 0.34
        r = body * (2 + 6 * lit) + rim * 40 + halo * 6
        g = body * (10 + 52 * lit + 14 * inside) + rim * 150 + halo * 70
        b = body * (28 + 110 * lit + 30 * inside) + rim * 255 + halo * 150
        arr = np.stack([r, g, b], -1)
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        self._disk[size] = img
        return img

    def _ring_glow(self, size: int):
        if size in self._glow:
            return self._glow[size]
        from PIL import Image, ImageDraw, ImageFilter
        R = size / 2 * 0.97
        img = Image.new("RGB", (size, size), (0, 0, 0))
        d = ImageDraw.Draw(img)
        r = R * 0.585
        m = size / 2
        d.ellipse((m - r, m - r, m + r, m + r), outline=(40, 150, 175), width=max(3, int(R * 0.03)))
        soft = img.filter(ImageFilter.GaussianBlur(R * 0.035))
        from PIL import ImageChops
        out = ImageChops.add(soft, soft)
        self._glow[size] = out
        return out

    def _sphere_points(self):
        if self._pts is None:
            import numpy as np
            N = 4600
            i = np.arange(N) + 0.5
            phi = np.arccos(1 - 2 * i / N)
            th = math.pi * (1 + 5 ** 0.5) * i
            self._pts = (np.sin(phi) * np.cos(th), np.cos(phi), np.sin(phi) * np.sin(th))
        return self._pts

    def _sphere_layer(self, size: int, mode: str, t: float, lvl: float):
        import numpy as np
        from PIL import Image
        R = size / 2 * 0.97
        rs = R * 0.42 * (1 + 0.03 * lvl)
        x, y, z = self._sphere_points()
        spin = {"idle": 0.22, "listening": 0.34, "thinking": 1.1, "speaking": 0.55}.get(mode, 0.22)
        yaw = t * spin
        cy_, sy_ = math.cos(yaw), math.sin(yaw)
        x1 = x * cy_ + z * sy_
        z1 = -x * sy_ + z * cy_
        tilt = 0.42
        ct, st = math.cos(tilt), math.sin(tilt)
        y2 = y * ct - z1 * st
        z2 = y * st + z1 * ct
        # donen aydinlik serit (buyuk daire): kurede suzulen parlak "girdap"
        ph = t * (0.5 if mode != "thinking" else 1.4)
        ax = np.array([math.sin(ph) * 0.55, 0.82, math.cos(ph) * 0.55])
        ax /= np.linalg.norm(ax)
        dd = x * ax[0] + y * ax[1] + z * ax[2]
        band = np.exp(-(dd / 0.12) ** 2)
        front = np.clip(z2 * 0.5 + 0.5, 0, 1)
        base = 0.28 + 0.72 * front ** 1.3
        val = base * (1.0 + 1.6 * band)
        px = np.rint(size / 2 + x1 * rs * 0.985).astype(np.int32)
        py = np.rint(size / 2 + y2 * rs * 0.985).astype(np.int32)
        ok = (px >= 0) & (px < size - 1) & (py >= 0) & (py < size - 1)
        px, py, val, band = px[ok], py[ok], val[ok], band[ok]
        lay = np.zeros((size, size, 3), np.float32)
        cr = 40 + 150 * band
        cg = 140 + 90 * band
        cb = 255 * np.ones_like(band)
        for ox, oy, k in ((0, 0, 1.0), (1, 0, 0.8), (0, 1, 0.8), (1, 1, 0.6)):
            idx = (py + oy) * size + (px + ox)
            flat = lay.reshape(-1, 3)
            for ch, col in enumerate((cr, cg, cb)):
                np.maximum.at(flat[:, ch], idx, col * val * k)
        return Image.fromarray(np.clip(lay, 0, 255).astype(np.uint8), "RGB")

    # -- tek kare
    def render(self, size: int, n: int, mode: str, t: float, lvl: float, mic: float, hover=None):
        """mode: idle | listening | speaking | thinking. lvl: konusma seviyesi 0-1, mic: mikrofon seviyesi 0-1."""
        from PIL import Image, ImageChops, ImageDraw
        base = Image.new("RGB", (size, size), BASE_BG)
        base = ImageChops.add(base, self._disk_img(size))
        base = ImageChops.add(base, self.static_layer(size, n))
        # parlak ic halka (parlama + cizgi)
        pulse = {"idle": 0.78 + 0.12 * math.sin(t * 1.7), "listening": 0.85 + 0.9 * mic,
                 "speaking": 0.9 + 0.8 * lvl, "thinking": 0.85 + 0.2 * math.sin(t * 7)}.get(mode, 0.8)
        glow = self._ring_glow(size)
        lut = [min(255, int(i * pulse * 0.9)) for i in range(256)]
        base = ImageChops.add(base, glow.point(lut * 3))
        S = size * 2
        m = S / 2
        R = m * 0.97
        lay = Image.new("RGB", (S, S), (0, 0, 0))
        d = ImageDraw.Draw(lay)
        # ic halka cizgisi
        rr = R * 0.585
        d.ellipse((m - rr, m - rr, m + rr, m + rr), outline=_mul(CYAN, min(1.0, 0.82 + 0.18 * pulse)), width=max(3, int(R * 0.022)))
        d.ellipse((m - rr * 0.965, m - rr * 0.965, m + rr * 0.965, m + rr * 0.965), outline=(20, 80, 100), width=2)
        # doner yaylar
        speed = {"idle": 1.0, "listening": 1.4, "speaking": 2.0, "thinking": 4.2}.get(mode, 1.0)
        rot = t * speed
        for j in range(4):                                             # dis mavi yaylar
            a0 = rot * 0.07 + j * math.tau / 4
            d.line(_arc_pts(m, R * 0.895, a0, math.radians(40)), fill=(40, 150, 255), width=max(3, int(R * 0.016)), joint="curve")
        for j, a in enumerate((-math.pi / 2, math.pi / 2)):            # beyaz segmentler (ust/alt)
            a0 = a - math.radians(10) - rot * 0.015 * (1 if j == 0 else -1)
            d.line(_arc_pts(m, R * 0.895, a0, math.radians(20)), fill=(210, 236, 246), width=max(4, int(R * 0.022)), joint="curve")
        for j in range(3):                                             # gumus dis yaylar
            a0 = rot * 0.05 + j * math.tau / 3 + 0.5
            d.line(_arc_pts(m, R * 0.875, a0, math.radians(70)), fill=(150, 178, 192), width=max(3, int(R * 0.012)), joint="curve")
        for j in range(3):                                             # cyan ic yaylar (ters yon)
            a0 = -rot * 0.12 + j * math.tau / 3
            d.line(_arc_pts(m, R * 0.855, a0, math.radians(52)), fill=(60, 200, 225), width=max(2, int(R * 0.010)), joint="curve")
        for j in range(2):                                             # kutucuk halkasi ic kenarinda ince tarama yayi
            a0 = rot * 0.5 + j * math.pi
            d.line(_arc_pts(m, R * 0.632, a0, math.radians(26)), fill=(120, 230, 245), width=max(2, int(R * 0.008)), joint="curve")
        # ses cubuklari (kure ile halka arasinda)
        bars = 72
        r0 = R * 0.455
        for i in range(bars):
            a = i / bars * math.tau
            if mode == "speaking":
                h = 0.012 + lvl * 0.05 * (0.55 + 0.45 * math.sin(i * 1.7 + t * 9) + 0.25 * math.sin(i * 0.6 - t * 5))
                col = (120, 230, 245)
            elif mode == "listening":
                h = 0.010 + mic * 0.034 * (0.5 + 0.5 * math.sin(i * 1.3 - t * 6))
                col = (90, 200, 225)
            elif mode == "thinking":
                h = 0.010 + 0.012 * (0.5 + 0.5 * math.sin(i * 0.5 + t * 4))
                col = (90, 190, 215)
            else:
                h = 0.010
                col = (46, 110, 128)
            h = max(0.008, h) * R
            ca, sa = math.cos(a), math.sin(a)
            d.line((m + r0 * ca, m + r0 * sa, m + (r0 + h) * ca, m + (r0 + h) * sa), fill=col, width=2)
        # yorungede dolanan veri noktalari
        for j in range(3):
            a = t * (0.35 + 0.12 * j) * (1 if j % 2 == 0 else -1) + j * 2.1
            rr2 = R * (0.62 + 0.0 * j)
            if j == 2:
                rr2 = R * 0.50
            x0, y0 = m + rr2 * math.cos(a), m + rr2 * math.sin(a)
            d.ellipse((x0 - 4, y0 - 4, x0 + 4, y0 + 4), fill=(200, 245, 252))
        base = ImageChops.add(base, lay.reduce(2))
        base = ImageChops.add(base, self._sphere_layer(size, mode, t, lvl))
        return base
