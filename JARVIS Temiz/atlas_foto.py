"""Atlas arayuzu: fotograf tabanli cekirdek (kullanicinin JARVIS-Ana-Ekran.pdf tasarimi).

Halka, kutucuklar, ikonlar, yaylar, parlama DEGISMEZ: tasarimin kendisidir (`gorseller/cekirdek_taban.png`, PDF'ten kesilip ortadaki
kure bosaltilmistir). Yalniz ortadaki kure burada canli cizilir: kure parcaciklari JARVIS konustukca sesin seviyesine gore
yuzeyde dalgalanir, parlar ve nefes alir; JARVIS susunca kure neredeyse durgun, cok yavas doner.

Taban olculeri (PDF'in 6000 px'lik cizimi): merkez (2992, 1598,5), dis halka yaricapi 1190 px, kesit +-1320 px, kure yaricapi 515 px.
`CoreRenderer` (atlas_cekirdek.py, kodla cizilen yedek cekirdek) ile ayni arayuzu sunar; gorsel dosyasi yoksa o kullanilir.
"""
from __future__ import annotations

import math
import os

BASE_BG = (2, 6, 8)
GAP = (0, 6, 7)                    # kure bolgesinin tabandaki rengi (tuval zemini HARIC; zemin tondan sonra eklenir)
TONES = {"red": (0.22, 0.25), "amber": (0.78, 0.08)}     # hata / uyari: (G, B) kanal karisimi


def tint_image(img, tone):
    """PIL RGB'ye ton uygular (8 bit PIL islemleri, hizli); tone = (tur, miktar) ya da None."""
    if not tone or tone[1] <= 0.001:
        return img
    from PIL import Image, ImageChops
    kind, amt = tone
    g, b = TONES[kind]
    r_, g_, b_ = img.split()
    v = ImageChops.lighter(ImageChops.lighter(r_, g_), b_)
    m = ImageChops.darker(ImageChops.darker(r_, g_), b_)
    d = ImageChops.subtract(v, m)
    out = Image.merge("RGB", (v, ImageChops.add(m, d.point([int(i * g) for i in range(256)])),
                              ImageChops.add(m, d.point([int(i * b) for i in range(256)]))))
    return Image.blend(img, out, min(1.0, amt))


class PhotoCore:
    """render(size, n, mode, t, lvl, mic) -> PIL RGB (size x size). Goruntu kenari = 2 * R * k (R = dis halka yaricapi)."""
    k = 1320.0 / 1190.0
    native = True                    # buyutulmeden tam boyutta cizilir
    SPHERE = 515.0 / 1190.0          # kure yaricapi (R'ye gore)

    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "gorseller", "cekirdek_taban.png")
        self._src = None
        self._scaled: dict = {}
        self._lattice = None
        self._tiles: dict = {}            # buyutulmus kutucuk onbellegi (boyut, kutucuk, miktar)
        self._masks: dict = {}            # kure daire maskesi (P)

    def available(self) -> bool:
        return os.path.isfile(self.path)

    def set_icons(self, names) -> None:           # ikonlar taban gorselinin parcasi
        return None

    def _base(self, size: int):
        if size in self._scaled:
            return self._scaled[size]
        from PIL import Image
        if self._src is None:
            self._src = Image.open(self.path).convert("RGB")
        img = self._src.resize((size, size), Image.Resampling.LANCZOS)          # zemin rengi YOK (ton uygulandiktan sonra eklenir)
        self._scaled.clear()
        self._tiles.clear()
        self._scaled[size] = img
        return img

    def _points(self):
        if self._lattice is None:
            import numpy as np
            step = 0.052
            xs, ys, zs, lats, lons = [], [], [], [], []
            for lat in np.arange(-math.pi / 2 + step / 2, math.pi / 2, step):
                cnt = max(6, int(math.tau * math.cos(lat) / step))
                lon = np.arange(cnt) * math.tau / cnt
                xs.append(np.cos(lat) * np.cos(lon))
                ys.append(np.full(cnt, math.sin(lat)))
                zs.append(np.cos(lat) * np.sin(lon))
                lats.append(np.full(cnt, lat))
                lons.append(lon)
            self._lattice = tuple(np.concatenate(a).astype(np.float32) for a in (xs, ys, zs, lats, lons))
        return self._lattice

    def sphere_patch(self, R: float, mode: str, t: float, lvl: float):
        """Canli kure: (yari kenar P, RGB patch 2P x 2P). lvl 0-1: JARVIS'in ses seviyesi."""
        import numpy as np
        from PIL import Image, ImageChops
        P = int(0.52 * R) + 1
        side = 2 * P
        rsp = self.SPHERE * R * (1 + 0.035 * lvl)
        spin = {"idle": 0.10, "listening": 0.13, "thinking": 0.55, "speaking": 0.28}.get(mode, 0.1)
        yaw = t * spin
        tilt = 0.32
        cy_, sy_ = math.cos(yaw), math.sin(yaw)
        ct, st = math.cos(tilt), math.sin(tilt)

        # --- yumusak katman (yari cozunurluk): govde, kenar parlamasi, parlak serit
        h = max(8, side // 2)
        g = (np.arange(h, dtype=np.float32) + 0.5 - h / 2) / (rsp * 0.5)
        gx, gy = np.meshgrid(g, g)
        dd = np.sqrt(gx * gx + gy * gy)
        inside = dd < 1.0
        nz = np.sqrt(np.clip(1.0 - dd * dd, 0, 1))
        ny = gy * ct + nz * st
        nzz = -gy * st + nz * ct
        nx = gx * cy_ - nzz * sy_
        nzw = gx * sy_ + nzz * cy_
        ph = t * (0.35 + 0.9 * lvl) + (t * 0.6 if mode == "thinking" else 0.0)
        ax = np.array([0.55 * math.sin(ph), 0.80 + 0.06 * math.sin(ph * 0.7), 0.55 * math.cos(ph)], np.float32)
        ax /= np.linalg.norm(ax)
        dn = nx * ax[0] + ny * ax[1] + nzw * ax[2]
        dn = dn + 0.11 * np.sin(3.6 * nx + 1.7 * ny + ph * 0.8)         # kivrimli kurdele
        front = inside.astype(np.float32)
        boost = 1.0 + 0.55 * lvl
        fres = np.power(1.0 - nz, 2.4) * front * (0.75 + 0.5 * np.clip(0.5 - 0.5 * (gx * 0.4 - gy * 0.5), 0, 1))
        rim_out = np.exp(-(np.clip(dd - 1.0, 0, None) / 0.03) ** 2) * (~inside)
        broad = np.clip(1.0 - np.abs((dn - 0.03) / (0.15 + 0.04 * lvl)), 0, 1) ** 1.6 * front * (0.25 + 0.75 * (1.0 - nz) ** 0.6)
        line1 = np.exp(-((dn - 0.17) / 0.016) ** 2) * front
        line2 = np.exp(-((dn + 0.11) / 0.013) ** 2) * front
        spec = np.clip(gx * 0.55 + gy * 0.45 + 0.2, 0, 1) ** 2.4 * front
        rimline = np.exp(-((dd - 1.0) / 0.012) ** 2)
        r_ = (2 * front + 14 * fres + 5 * spec + 8 * broad + 95 * line1 + 60 * line2 + 90 * rimline + 40 * rim_out) * boost
        g_ = (5 * front + 100 * fres + 34 * spec + 52 * broad + 170 * line1 + 105 * line2 + 190 * rimline + 120 * rim_out) * boost
        b_ = (12 * front + 235 * fres + 80 * spec + 120 * broad + 255 * line1 + 215 * line2 + 255 * rimline + 220 * rim_out) * boost
        soft = np.stack([r_, g_, b_], -1)
        soft_img = Image.fromarray(np.clip(soft, 0, 255).astype(np.uint8), "RGB").resize((side, side), Image.Resampling.BICUBIC)

        # --- noktalar (tam cozunurluk): enlem/boylam izgarasi; sese gore yuzeyde dalgalanir
        x, y, z, lat, lon = self._points()
        ripple = np.zeros_like(x)
        if lvl > 0.01:
            ripple = lvl * (0.55 * np.sin(5 * lon + 2.2 * lat - t * 9.0) + 0.45 * np.sin(7 * lat - 2 * lon + t * 6.5))
        s = 1.0 + 0.085 * ripple
        x1 = x * cy_ + z * sy_
        z1 = -x * sy_ + z * cy_
        y2 = y * ct - z1 * st
        z2 = y * st + z1 * ct
        vis = z2 > 0.02
        sx = np.rint(P + x1[vis] * s[vis] * rsp).astype(np.int32)
        sy = np.rint(P + y2[vis] * s[vis] * rsp).astype(np.int32)
        zz = z2[vis]
        base_b = 0.42 + 0.50 * np.power(zz, 0.7)
        lift = 1.0 + (1.6 * np.clip(ripple[vis], 0, None) + 0.55 * lvl) * (0.4 + 0.6 * zz)
        val = np.clip(base_b * lift, 0, 2.2)
        edge = 1.0 - zz                                       # kenara yakin noktalar daha mavi
        cr = 20 + 25 * edge
        cg = 205 - 95 * edge
        cb = 205 + 20 * edge
        ok = (sx >= 0) & (sx < side - 1) & (sy >= 0) & (sy < side - 1)
        sx, sy, val, cr, cg, cb = sx[ok], sy[ok], val[ok], cr[ok], cg[ok], cb[ok]
        dots = np.zeros((side, side, 3), np.float32)
        cols = np.stack([cr, cg, cb], 1) * val[:, None]
        for ox, oy, kk in ((0, 0, 0.9), (1, 0, 0.45), (0, 1, 0.45)):
            cur = dots[sy + oy, sx + ox]
            dots[sy + oy, sx + ox] = np.maximum(cur, cols * kk)        # ayni piksele dusenlerde sonuncusu kalir (gorsel fark yok)
        dots_img = Image.fromarray(np.clip(dots, 0, 255).astype(np.uint8), "RGB")
        return P, ImageChops.add(soft_img, dots_img)

    def _tile_patch(self, src, size: int, n: int, k: int, amt: float):
        """k. kutucuk (ikonuyla birlikte) fotograftan kesilip `amt` (0-1) kadar yumusakca buyutulur; ikon ve cizgiler hafifce parlar (bloom).
        Maske yumusak kenarli: buyuyen bolge cevresiyle dikissiz birlesir (kutucugun egri sekline bagimli degil)."""
        from PIL import Image, ImageChops, ImageDraw, ImageFilter
        import atlas_cekirdek as ac
        R = size / 2 / self.k
        c = size / 2
        a = ac.tile_angle(k, n)
        ca, sa = math.cos(a), math.sin(a)
        tx, ty = -sa, ca
        ccx, ccy = c + R * ac.TILE_R * ca, c + R * ac.TILE_R * sa
        hw, hh = ac.tile_geometry(n)
        hw, hh = hw + 0.035, hh + 0.04          # maske kutucuktan biraz genis: orijinal kenar buyuyen kopyanin altinda kalsin
        pts = [(ccx + R * (u * tx + v * ca), ccy + R * (u * ty + v * sa)) for u, v in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        blur = max(3.0, 0.03 * R)
        m = int(blur * 3) + 2
        box = (int(min(xs)) - m, int(min(ys)) - m, int(max(xs)) + m + 1, int(max(ys)) + m + 1)
        box = (max(0, box[0]), max(0, box[1]), min(size, box[2]), min(size, box[3]))
        w_, h_ = box[2] - box[0], box[3] - box[1]
        mask = Image.new("L", (w_, h_), 0)
        ImageDraw.Draw(mask).polygon([(x - box[0], y - box[1]) for x, y in pts], fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(blur))
        crop = src.crop(box)
        sc = 1.0 + 0.2 * amt
        nw, nh = max(2, int(w_ * sc)), max(2, int(h_ * sc))
        crop_s = crop.resize((nw, nh), Image.Resampling.BICUBIC)
        mask_s = mask.resize((nw, nh), Image.Resampling.BICUBIC)
        # bloom: yalniz parlak kisimlar (ikon, kenar cizgisi) bulaniklasip eklenir
        bright = crop_s.convert("L").point([0] * 90 + [int((v - 90) * 1.6) for v in range(90, 256)])
        halo = bright.filter(ImageFilter.GaussianBlur(max(2.0, 0.012 * R * 2)))
        tint = Image.merge("RGB", (halo.point([int(v * 0.35 * amt) for v in range(256)]),
                                   halo.point([int(v * 0.95 * amt) for v in range(256)]),
                                   halo.point([int(v * 1.0 * amt) for v in range(256)])))
        crop_s = ImageChops.add(crop_s, tint)
        px = int(round(ccx - box[0] - (ccx - box[0]) * sc)) + box[0]
        py = int(round(ccy - box[1] - (ccy - box[1]) * sc)) + box[1]
        return crop_s, mask_s, (px, py)

    def _grow_tile(self, img, src, size: int, n: int, k: int, amt: float) -> None:
        key = (size, n, k, int(round(amt * 12)))
        patch = self._tiles.get(key)
        if patch is None:
            if len(self._tiles) > 120:
                self._tiles.clear()
            patch = self._tiles[key] = self._tile_patch(src, size, n, k, key[3] / 12.0)
        crop_s, mask_s, pos = patch
        img.paste(crop_s, pos, mask_s)

    # ---- akici cizim icin iki katman: sabit taban (nadiren yenilenir) + kure (her karede, kucuk RGBA)
    @staticmethod
    def _with_bg(img):
        """Tuval zemin rengini ekler (tondan SONRA: kirmizi/kehribarda zemin rengi bozulmaz, cekirdek etrafinda kare gorunmez)."""
        from PIL import Image, ImageChops
        return ImageChops.add(img, Image.new("RGB", img.size, BASE_BG))

    def base_image(self, size: int, n: int, hover=None, tone=None):
        """Halka + kutucuklar (kure bos). Yalniz hover/ton degisince yeniden uretilir."""
        src = self._base(size)
        base = src.copy()
        if hover:
            for k, amt in hover.items():
                if amt > 0.01:
                    self._grow_tile(base, src, size, n, k, min(1.0, amt))
        return self._with_bg(tint_image(base, tone))

    def sphere_rgba(self, size: int, mode: str, t: float, lvl: float, tone=None):
        """Canli kure, daire seklinde yumusak kenarli RGBA (tabanin ustune normal birlesir). (RGBA, yari kenar P)."""
        import numpy as np
        from PIL import Image, ImageChops
        R = size / 2 / self.k
        P, patch = self.sphere_patch(R, mode, t, lvl)
        rgb = ImageChops.add(Image.new("RGB", patch.size, GAP), patch)
        rgb = self._with_bg(tint_image(rgb, tone))
        mask = self._masks.get(P)
        if mask is None:
            yy, xx = np.mgrid[0:2 * P, 0:2 * P]
            r = np.hypot(xx + 0.5 - P, yy + 0.5 - P)
            inner, outer = 0.485 * R, min(0.52 * R, P - 1.0)
            a = np.clip((outer - r) / max(1.0, outer - inner), 0, 1) * 255
            mask = self._masks[P] = Image.fromarray(a.astype(np.uint8), "L")
        rgba = rgb.convert("RGBA")
        rgba.putalpha(mask)
        return rgba, P

    def render(self, size: int, n: int, mode: str, t: float, lvl: float, mic: float, hover=None, tone=None):
        """Tek karede (test/yedek yol): taban + kure. Kure tabanin ustune toplamsal eklenir."""
        from PIL import ImageChops
        base = self.base_image(size, n, hover, tone)
        R = size / 2 / self.k
        P, patch = self.sphere_patch(R, mode, t, lvl)
        patch = tint_image(patch, tone)
        c = size // 2
        box = (c - P, c - P, c + P, c + P)
        base.paste(ImageChops.add(base.crop(box), patch), box)
        return base
