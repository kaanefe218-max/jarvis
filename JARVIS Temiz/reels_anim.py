"""Reels animasyon katmani: her sahneye hareketli bir gorsel (renkli emoji "kahraman") + arka plan efektleri.

Yalniz Pillow + numpy kullanir (yeni bagimlilik yok, internet/anahtar gerekmez). reels.Renderer bunu cagirir; bu modul
yuklenemezse ya da hata verirse Renderer eski (sadece yazili) goruntuye duser.
Katmanlar (alttan uste): yavas suzulen isik lekeleri -> yukselen parcaciklar -> sahne efekti (donen isinlar /
genisleyen halkalar / yorungedeki mini ikonlar) -> kahraman (giris animasyonu + suzulme + her kelime grubunda nabiz)
-> [yazilar Renderer'da] -> sahne gecisinde kisa beyaz parlama.
"""
from __future__ import annotations

import bisect
import logging
import math
import os
import random
import re

log = logging.getLogger("jarvis.reels")

W, H = 1080, 1920
HERO_PX = 500                 # kahraman ikonun en buyuk kenari
CX, CY = W // 2, 800          # kahramanin merkezi
EFFECTS = ("sunburst", "rings", "orbit")
ENTRANCES = ("pop", "drop", "spin")

_EMOJI_FONTS = [
    (r"C:\Windows\Fonts\seguiemj.ttf", (300, 160, 109)),
    ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", (109,)),
    ("/usr/share/fonts/truetype/noto-color-emoji/NotoColorEmoji.ttf", (109,)),
    ("/System/Library/Fonts/Apple Color Emoji.ttc", (160,)),
]
_font_cache: dict = {}

# ---- emoji secimi -----------------------------------------------------------------------------------------------

_EMOJI_RANGES = ((0x1F000, 0x1FAFF), (0x2600, 0x27BF), (0x2B50, 0x2B50), (0x2B55, 0x2B55), (0x231A, 0x231B),
                 (0x23E9, 0x23FF), (0x2B1B, 0x2B1C), (0x2934, 0x2935))
_SKIP = set(range(0x1F3FB, 0x1F400)) | {0x200D, 0xFE0F, 0xFE0E, 0x20E3}

# ASCII'ye cevrilmis anahtar kelime (on ek eslesmesi) -> emoji. Ilk eslesen kazanir.
KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("para", "zengin", "maas", "yatirim", "kazanc", "butce", "tasarruf", "fiyat", "ucret", "harcama", "masraf",
      "fatura", "borc", "kredi"), "💰"),
    (("borsa", "hisse", "grafik", "yukselis", "buyume", "istatistik"), "📈"),
    (("zaman", "saat", "dakika", "sure", "erken", "gec ", "acele"), "⏰"),
    (("beyin", "dusun", "zihin", "akil", "hafiza", "ogren", "zeka"), "🧠"),
    (("kalp", "ask", "sevgi", "iliski", "evlilik", "arkadas"), "❤️"),
    (("ates", "enerji", "motivasyon", "tutku", "heyecan"), "🔥"),
    (("roket", "basari", "hedef", "baslangic", "girisim", "uzay"), "🚀"),
    (("uyku", "yorgun", "dinlen", "ruya", "gece"), "😴"),
    (("saglik", "doktor", "hastalik", "vucut", "diyet", "beslenme", "yemek"), "🍎"),
    (("spor", "kosu", "antrenman", "kas ", "fitness", "futbol", "disiplin"), "💪"),
    (("telefon", "sosyal medya", "instagram", "uygulama", "internet", "bagimli"), "📱"),
    (("bilgisayar", "yazilim", "kod", "program", "teknoloji", "yapay zeka", "robot"), "💻"),
    (("fikir", "icat", "yaratici", "cozum", "buldu", "merak"), "💡"),
    (("korku", "tehlike", "dikkat", "uyari", "hata", "tuzak", "yanlis"), "⚠️"),
    (("sir", "gizli", "gercek", "ortaya", "bilinmeyen", "gizem"), "🔍"),
    (("kitap", "okul", "egitim", "ders", "bilgi", "tarih", "okumak"), "📚"),
    (("dunya", "ulke", "gezi", "seyahat", "tatil", "harita"), "🌍"),
    (("guc", "kuvvet", "guclu", "savas", "rekabet"), "⚡"),
    (("gulmek", "komik", "espri", "eglen", "sakin", "kahkaha"), "😂"),
    (("sevin", "mutlu", "mutluluk", "keyif", "kutla"), "🎉"),
    (("uzgun", "yalniz", "pismanlik", "kayip"), "😔"),
    (("kedi",), "🐱"), (("kopek",), "🐶"), (("araba", "yol", "surucu", "trafik"), "🚗"),
    (("ev ", "yuva", "kira", "konut", "emlak"), "🏠"),
    (("is ", "kariyer", "patron", "toplanti", "calisma", "mesai"), "💼"),
    (("hava", "yagmur", "gunes", "sicak", "soguk", "iklim"), "☀️"),
    (("kahve", "cay", "icecek"), "☕"),
    (("muzik", "sarki", "ses", "dinle"), "🎵"),
    (("film", "dizi", "sinema", "izle", "video"), "🎬"),
    (("sans", "kumar", "risk", "zar"), "🎲"),
    (("takip", "abone", "yorum", "begen", "paylas"), "👍"),
]
TONE_DEFAULT = {"makara": "😂", "ciddi": "💡", "motivasyon": "💪", "hikaye": "📖", "bilgi": "🤔"}
_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosucgiosuaiu")


def _is_emoji_char(c: str) -> bool:
    o = ord(c)
    if o in _SKIP:
        return False
    return any(a <= o <= b for a, b in _EMOJI_RANGES)


def clean_emoji(value) -> str:
    """Modelin yazdigi metinden TEK temel emoji karakterini al (ZWJ/ten rengi dizileri tek karede dagilir)."""
    for c in str(value or ""):
        if _is_emoji_char(c):
            return c
    return ""


def pick_emoji(raw, text: str, screen: str, tone: str) -> str:
    """Modelin emojisi gecerliyse o; degilse sahne metnindeki anahtar kelimeden; o da yoksa tona gore varsayilan."""
    e = clean_emoji(raw)
    if e:
        return e
    hay = " " + (f"{screen} {text}").translate(_FOLD).replace("İ", "i").lower() + " "
    for words, emoji in KEYWORDS:
        for w in words:
            w = w.strip()
            # uzun kelimeler kelime basindan eslesir ("para" -> "paraya"); kisa olanlar en fazla 3 harf ek alir
            # ("ses" -> "sesi", ama "sessizce" degil)
            if (re.search(r"\b" + re.escape(w) + r"\w{0,3}\b", hay) if len(w) <= 4 else (" " + w) in hay):
                return emoji
    return TONE_DEFAULT.get(tone, "✨")


# ---- kucuk yardimcilar ------------------------------------------------------------------------------------------

def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


def ease_out_cubic(p: float) -> float:
    return 1 - (1 - clamp(p)) ** 3


def ease_out_back(p: float, s: float = 1.8) -> float:
    p = clamp(p) - 1
    return 1 + p * p * ((s + 1) * p + s)


def ease_out_bounce(p: float) -> float:
    p = clamp(p)
    if p < 1 / 2.75:
        return 7.5625 * p * p
    if p < 2 / 2.75:
        p -= 1.5 / 2.75
        return 7.5625 * p * p + 0.75
    if p < 2.5 / 2.75:
        p -= 2.25 / 2.75
        return 7.5625 * p * p + 0.9375
    p -= 2.625 / 2.75
    return 7.5625 * p * p + 0.984375


_lut_cache: dict[float, list[int]] = {}


def lut(opacity: float) -> list[int]:
    k = round(clamp(opacity), 2)
    if k not in _lut_cache:
        _lut_cache[k] = [int(v * k) for v in range(256)]
    return _lut_cache[k]


def radial_mask(size: int, power: float = 1.6):
    import numpy as np
    from PIL import Image

    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    r = np.hypot(x - (size - 1) / 2, y - (size - 1) / 2) / (size / 2)
    return Image.fromarray((np.clip(1 - r, 0, 1) ** power * 255).astype(np.uint8), "L")


# ---- emoji / ikon cizimi ----------------------------------------------------------------------------------------

def _emoji_font():
    if "font" in _font_cache:
        return _font_cache["font"]
    from PIL import ImageFont

    found = None
    for path, sizes in _EMOJI_FONTS:
        if not os.path.exists(path):
            continue
        for sz in sizes:
            try:
                found = ImageFont.truetype(path, sz)
                break
            except OSError:
                continue
        if found:
            break
    _font_cache["font"] = found
    return found


def emoji_sprite(ch: str, px: int = HERO_PX):
    """Renkli emoji -> kirpilmis RGBA, en buyuk kenari px. Font/glif yoksa None."""
    font = _emoji_font()
    if font is None or not ch:
        return None
    from PIL import Image, ImageDraw

    try:
        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        bb = probe.textbbox((0, 0), ch, font=font, embedded_color=True)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w <= 0 or h <= 0:
            return None
        pad = 8
        im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((pad - bb[0], pad - bb[1]), ch, font=font, embedded_color=True)
        box = im.getbbox()
        if not box:
            return None
        im = im.crop(box)
        s = px / max(im.size)
        return im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    except Exception as exc:  # noqa: BLE001 - glif cizilemedi: vektor ikona dus
        log.info("emoji cizilemedi (%r): %s", ch, exc)
        return None


def orb_sprite(accent: tuple, px: int = HERO_PX):
    """Emoji yazi tipi yoksa yedek: parlayan iç içe halkalı küre."""
    import numpy as np
    from PIL import Image

    y, x = np.mgrid[0:px, 0:px].astype(np.float32)
    r = np.hypot(x - (px - 1) / 2, y - (px - 1) / 2) / (px / 2)
    core = np.clip(1 - r, 0, 1) ** 0.8
    ring = np.exp(-((r - 0.82) ** 2) / 0.004) * 0.9 + np.exp(-((r - 0.55) ** 2) / 0.003) * 0.6
    a = np.clip(core * 0.9 + ring, 0, 1)
    rgb = np.empty((px, px, 4), dtype=np.uint8)
    for k, c in enumerate(accent):
        rgb[..., k] = np.clip(c * (0.55 + 0.45 * core) + 60 * ring, 0, 255)
    rgb[..., 3] = (a * (r <= 1.0) * 255).astype(np.uint8)
    return Image.fromarray(rgb, "RGBA")


# ---- ana sinif --------------------------------------------------------------------------------------------------

class Motion:
    """Zamana (t, saniye) bagli, deterministik animasyon katmanlari."""

    def __init__(self, accent: tuple, spans: list[dict], emojis: list[str], beats: list[float],
                 height: int = H):
        from PIL import Image

        self.Image = Image
        self.accent = tuple(int(c) for c in accent)
        self.spans = spans
        self.span_starts = [s["start"] for s in spans]
        self.emojis = emojis
        self.beats = sorted(beats)
        self.height = height
        self._hero: dict[int, object] = {}
        self._mini: dict[int, object] = {}
        self._glow = radial_mask(760, 1.9).point(lut(0.6))
        self._fade = radial_mask(1000, 0.9)
        rng = random.Random(7)
        # buyuk isik lekeleri: yavas Lissajous yolu
        self._blobs = []
        blob = radial_mask(820, 2.0).point(lut(0.2))
        for k in range(3):
            self._blobs.append({"mask": blob, "x": rng.uniform(200, W - 200), "y": rng.uniform(300, height - 300),
                                "ax": rng.uniform(120, 260), "ay": rng.uniform(160, 340),
                                "fx": rng.uniform(0.05, 0.11), "fy": rng.uniform(0.04, 0.09), "ph": k * 2.1})
        # yukselen parcaciklar
        self._parts = []
        for _ in range(26):
            size = rng.choice((14, 18, 24, 30, 40, 56))
            m = radial_mask(size * 2 if size < 30 else size, rng.choice((0.5, 0.9, 1.4))).point(
                lut(rng.uniform(0.25, 0.65)))
            self._parts.append({"mask": m, "x0": rng.uniform(0, W), "y0": rng.uniform(0, height),
                                "v": rng.uniform(35, 150), "sway": rng.uniform(10, 55),
                                "ph": rng.uniform(0, 6.28), "white": rng.random() < 0.4})

    # -- kahraman ikon -------------------------------------------------------------------------------------------
    def hero_sprite(self, j: int):
        if j not in self._hero:
            e = self.emojis[j] if 0 <= j < len(self.emojis) else ""
            self._hero[j] = emoji_sprite(e, HERO_PX) or orb_sprite(self.accent, HERO_PX)
        return self._hero[j]

    def _mini_sprite(self, j: int):
        if j not in self._mini:
            sp = self.hero_sprite(j)
            s = 118 / max(sp.size)
            self._mini[j] = sp.resize((max(1, round(sp.width * s)), max(1, round(sp.height * s))), self.Image.LANCZOS)
        return self._mini[j]

    def scene_at(self, t: float) -> int:
        return max(0, bisect.bisect_right(self.span_starts, t) - 1)

    # -- katmanlar -----------------------------------------------------------------------------------------------
    def under(self, img, t: float, j: int) -> None:
        """Yazilarin ALTINDA kalan her sey (lekeler, parcaciklar, efekt, kahraman)."""
        ts = t - self.spans[j]["start"]
        self._blobs_draw(img, t)
        self._particles_draw(img, t)
        eff = EFFECTS[j % len(EFFECTS)]
        fade_in = ease_out_cubic(ts / 0.5)
        if eff == "sunburst":
            self._sunburst(img, t, CX, CY, fade_in)
        elif eff == "rings":
            self._rings(img, t, CX, CY, fade_in)
        self._hero_draw(img, t, ts, j)
        if eff == "orbit":
            self._orbit(img, t, ts, j)

    def over(self, img, t: float, j: int):
        """Yazilarin ustu: sahne gecisinde kisa beyaz parlama. Yeni goruntu dondurebilir."""
        ts = t - self.spans[j]["start"]
        if j > 0 and 0 <= ts < 0.16:
            white = self.Image.new("RGB", img.size, (255, 255, 255))
            return self.Image.blend(img, white, 0.42 * (1 - ts / 0.16))
        return img

    # -- parcalar ------------------------------------------------------------------------------------------------
    def _blobs_draw(self, img, t: float) -> None:
        for b in self._blobs:
            x = b["x"] + math.sin(t * b["fx"] * 6.28 + b["ph"]) * b["ax"]
            y = b["y"] + math.cos(t * b["fy"] * 6.28 + b["ph"]) * b["ay"]
            m = b["mask"]
            img.paste(self.accent, (int(x - m.width / 2), int(y - m.height / 2)), m)

    def _particles_draw(self, img, t: float) -> None:
        span = self.height + 200
        for p in self._parts:
            y = (p["y0"] - p["v"] * t) % span - 100
            x = p["x0"] + math.sin(t * 0.8 + p["ph"]) * p["sway"]
            m = p["mask"]
            img.paste((255, 255, 255) if p["white"] else self.accent, (int(x - m.width / 2), int(y - m.height / 2)), m)

    def _sunburst(self, img, t: float, cx: int, cy: int, k: float) -> None:
        from PIL import ImageChops, ImageDraw

        S = 1000
        m = self.Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(m)
        n, r0, R = 14, t * 0.38, S * 0.78
        c = S / 2
        for i in range(n):
            a1 = r0 + 2 * math.pi * i / n
            a2 = a1 + math.pi / n
            d.polygon([(c, c), (c + R * math.cos(a1), c + R * math.sin(a1)),
                       (c + R * math.cos(a2), c + R * math.sin(a2))], fill=255)
        m = ImageChops.multiply(m, self._fade).point(lut(0.3 * k))
        img.paste(self.accent, (cx - S // 2, cy - S // 2), m)

    def _rings(self, img, t: float, cx: int, cy: int, k: float) -> None:
        from PIL import ImageDraw

        S = 1000
        m = self.Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(m)
        c = S // 2
        for i in range(3):
            ph = (t * 0.7 + i / 3) % 1.0
            rad = 190 + ph * 300
            val = int(255 * (1 - ph) ** 1.2 * 0.75 * k)
            d.ellipse((c - rad, c - rad, c + rad, c + rad), outline=val, width=max(3, int(11 * (1 - ph * 0.6))))
        img.paste(self.accent, (cx - S // 2, cy - S // 2), m)

    def _orbit(self, img, t: float, ts: float, j: int) -> None:
        mini = self._mini_sprite(j)
        k = ease_out_cubic(ts / 0.6)
        n = 6
        for i in range(n):
            a = t * 0.9 + 2 * math.pi * i / n
            depth = 0.8 + 0.2 * math.sin(a)
            x = CX + math.cos(a) * 345 * k
            y = CY + 20 + math.sin(a) * 120 * k
            w, h = max(2, int(mini.width * depth)), max(2, int(mini.height * depth))
            im = mini.resize((w, h), self.Image.BILINEAR)
            img.paste(im, (int(x - w / 2), int(y - h / 2)), im)

    def _hero_draw(self, img, t: float, ts: float, j: int) -> None:
        sp = self.hero_sprite(j)
        p = ts / 0.55
        kind = ENTRANCES[(j + j // 3) % len(ENTRANCES)]
        scale, ang, dy = 1.0, 0.0, 0.0
        if kind == "pop":
            scale = ease_out_back(p)
        elif kind == "drop":
            dy = -(1 - ease_out_bounce(p)) * 640
        else:
            scale = ease_out_back(p)
            ang = -(1 - ease_out_cubic(p)) * 210
        # bosta suzulme + hafif sallanma
        dy += math.sin(t * 2 * math.pi / 2.6) * 16
        ang += math.sin(t * 2 * math.pi / 3.3) * 5
        # her kelime grubunun basinda nabiz
        i = bisect.bisect_right(self.beats, t) - 1
        if i >= 0 and ts > 0.5:
            since = t - self.beats[i]
            if 0 <= since < 0.6:
                scale *= 1 + 0.07 * math.exp(-7 * since)
        scale = max(0.02, scale)
        # parlama (arkada)
        gs = max(0.1, scale)
        g = self._glow.resize((int(760 * gs), int(760 * gs)), self.Image.BILINEAR) if abs(gs - 1) > 0.02 else self._glow
        img.paste(self.accent, (int(CX - g.width / 2), int(CY + dy - g.height / 2)), g)
        im = sp.resize((max(2, int(sp.width * scale)), max(2, int(sp.height * scale))), self.Image.BILINEAR)
        if abs(ang) > 0.3:
            im = im.rotate(ang, resample=self.Image.BICUBIC, expand=True)
        img.paste(im, (int(CX - im.width / 2), int(CY + dy - im.height / 2)), im)
