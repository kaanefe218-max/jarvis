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

    def available(self) -> bool:
        return os.path.isfile(self.path)

    def set_icons(self, names) -> None:           # ikonlar taban gorselinin parcasi
        return None

    def _base(self, size: int):
        if size in self._scaled:
            return self._scaled[size]
        from PIL import Image, ImageChops
        if self._src is None:
            self._src = Image.open(self.path).convert("RGB")
        img = self._src.resize((size, size), Image.Resampling.LANCZOS)
        img = ImageChops.add(img, Image.new("RGB", (size, size), BASE_BG))      # tuval zemini ile dikissiz
        self._scaled.clear()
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
        flat = dots.reshape(-1, 3)
        for ox, oy, kk in ((0, 0, 0.9), (1, 0, 0.45), (0, 1, 0.45)):
            idx = (sy + oy) * side + (sx + ox)
            for ch, col in enumerate((cr, cg, cb)):
                np.maximum.at(flat[:, ch], idx, col * val * kk)
        dots_img = Image.fromarray(np.clip(dots, 0, 255).astype(np.uint8), "RGB")
        return P, ImageChops.add(soft_img, dots_img)

    def render(self, size: int, n: int, mode: str, t: float, lvl: float, mic: float):
        from PIL import ImageChops
        base = self._base(size).copy()
        R = size / 2 / self.k
        P, patch = self.sphere_patch(R, mode, t, lvl)
        c = size // 2
        box = (c - P, c - P, c + P, c + P)
        base.paste(ImageChops.add(base.crop(box), patch), box)
        return base
