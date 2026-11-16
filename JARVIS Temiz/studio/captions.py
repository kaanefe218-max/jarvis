"""Kelime kelime senkron animasyonlu altyazi (Pillow ile cizilir, numpy ile karelere karistirilir).

Stiller:
  vurgu  : beyaz yazi, konusulan kelime sari "pop" yapar, onemli kelimeler acik mavi kalir.
  klasik : beyaz kalin yazi, sadece onemli kelimeler sari.
  kutu   : koyu seffaf kutu, konusulan kelimenin arkasi renkli kutu olur.
Altyazi metni kelime listesinden uretildigi icin duzenlenebilir (kelime metnini degistirmek yeterli).
"""
from __future__ import annotations

import os
import re
from typing import Optional

import numpy as np

from .scoring import HOT, _norm_word

_FONTS = [r"C:\Windows\Fonts\seguibl.ttf", r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
          "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

STYLES = {
    "vurgu": dict(fill=(255, 255, 255), active=(255, 214, 0), emph=(0, 229, 255), stroke=(0, 0, 0), stroke_w=10,
                  size=92, box=None, active_box=None),
    "klasik": dict(fill=(255, 255, 255), active=None, emph=(255, 214, 0), stroke=(0, 0, 0), stroke_w=9,
                   size=84, box=None, active_box=None),
    "kutu": dict(fill=(255, 255, 255), active=(255, 255, 255), emph=(255, 214, 0), stroke=(0, 0, 0), stroke_w=0,
                 size=80, box=(16, 16, 16, 205), active_box=(255, 50, 90, 255)),
}
MAX_W = 860     # pop animasyonu (x1.10) ve kenar bosluklariyla 1080'i asmasin
PAD = 22


def _font(size: int):
    from PIL import ImageFont

    for p in _FONTS:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def to_upper(s: str, lang: str) -> str:
    """Turkce'de i->İ, diger dillerde normal buyuk harf."""
    return tr_upper(s) if lang == "tr" else s.upper()


def is_emphasis(word: str) -> bool:
    raw = re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", word)
    if not raw:
        return False
    if re.search(r"\d", raw):
        return True
    if len(raw) >= 9:
        return True
    return _norm_word(raw) in HOT


# ---------------------------------------------------------------- duzenleme

def apply_text_edit(words: list[dict], new_text: str) -> list[dict]:
    """Kullanicinin duzenledigi metni kelime zamanlarina geri esler.

    Esit sayida degisen kelimeler birebir yer degistirir; fazla/eksik kelimelerde zaman araligi paylastirilir.
    Zamanlar korunur, bu yuzden altyazi konusmayla senkron kalir."""
    import difflib

    old = [w["w"] for w in words]
    new = new_text.split()
    if not new:
        return words
    sm = difflib.SequenceMatcher(a=[o.lower() for o in old], b=[n.lower() for n in new], autojunk=False)
    out: list[dict] = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):          # buyuk/kucuk harf ya da noktalama degisikligi de gecsin
                out.append({**words[i1 + k], "w": new[j1 + k]})
        elif op == "replace" and (i2 - i1) == (j2 - j1):   # birebir duzeltme: zamanlar aynen korunur
            for k in range(i2 - i1):
                out.append({**words[i1 + k], "w": new[j1 + k], "p": 1.0})
        elif op in ("replace", "insert"):
            toks = new[j1:j2]
            if op == "replace":
                s, e = words[i1]["s"], words[i2 - 1]["e"]
                p = min(w.get("p", 1.0) for w in words[i1:i2])
            else:
                s = words[i1 - 1]["e"] if i1 > 0 else (words[i1]["s"] if i1 < len(words) else 0.0)
                e = words[i1]["s"] if i1 < len(words) else s + 0.3 * len(toks)
                e = max(e, s + 0.12 * len(toks))
                p = 1.0
            step = (e - s) / len(toks)
            for k, t in enumerate(toks):
                out.append({"w": t, "s": round(s + k * step, 3), "e": round(s + (k + 1) * step, 3), "p": p})
        # delete: kelimeler atilir
    return out


# ---------------------------------------------------------------- parcalama

def make_chunks(words: list[dict], max_words: int = 3, max_chars: int = 24, gap: float = 0.5) -> list[list[dict]]:
    """Kelimeleri ekranda ayni anda gorunecek gruplara boler."""
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt_gap = (words[i + 1]["s"] - w["e"]) if i + 1 < len(words) else 99.0
        chars = sum(len(x["w"]) + 1 for x in cur)
        if (len(cur) >= max_words or chars >= max_chars or re.search(r"[.!?,;:…]$", w["w"]) or nxt_gap > gap):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------- cizim

def render_chunk(words: list[dict], style: str, active: int, upper: bool = True, scale: float = 1.0,
                 lang: str = "tr"):
    """RGBA PIL goruntusu. active: konusulan kelimenin indeksi (-1: hicbiri)."""
    from PIL import Image, ImageDraw

    st = STYLES.get(style, STYLES["vurgu"])
    texts = [(to_upper(w["w"], lang) if upper else w["w"]).strip("\"'“”") for w in words]
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    size = st["size"]
    font = _font(size)
    sp = lambda f: probe.textlength(" ", font=f)  # noqa: E731
    while True:
        font = _font(size)
        widths = [probe.textlength(t, font=font) for t in texts]
        total = sum(widths) + sp(font) * (len(texts) - 1)
        if total <= MAX_W or size <= 52:
            break
        size -= 4
    lines: list[list[int]] = [list(range(len(texts)))]
    if total > MAX_W and len(texts) > 1:      # iki satira bol
        half = max(1, len(texts) // 2)
        lines = [list(range(half)), list(range(half, len(texts)))]
    asc, desc = font.getmetrics()
    lh = asc + desc + 6
    sw = st["stroke_w"]
    line_w = [sum(widths[i] for i in ln) + sp(font) * (len(ln) - 1) for ln in lines]
    W = int(max(line_w)) + 2 * (PAD + sw)
    H = lh * len(lines) + 2 * (PAD + sw)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for r, ln in enumerate(lines):
        x = (W - line_w[r]) / 2
        y = PAD + sw + r * lh
        for i in ln:
            col = st["fill"]
            if i == active and st["active"]:
                col = st["active"]
            elif is_emphasis(words[i]["w"]) and st["emph"]:
                col = st["emph"]
            if st["box"] is not None:
                bx = (x - 10, y + 6, x + widths[i] + 10, y + lh - 2)
                d.rounded_rectangle(bx, radius=14, fill=st["active_box"] if i == active else st["box"])
            d.text((x, y), texts[i], font=font, fill=col, stroke_width=sw, stroke_fill=st["stroke"])
            x += widths[i] + sp(font)
    if abs(scale - 1.0) > 0.01:
        img = img.resize((max(1, int(W * scale)), max(1, int(H * scale))), Image.LANCZOS)
    return img


class CaptionTrack:
    """Zamana gore dogru altyazi goruntusunu verir. Goruntuler onbellekte tutulur."""

    def __init__(self, words: list[dict], style: str = "vurgu", upper: bool = True, lang: str = "tr") -> None:
        self.style, self.upper, self.lang = style, upper, lang
        self.chunks = make_chunks(words)
        self.starts = [c[0]["s"] for c in self.chunks]
        self.cache: dict = {}

    def _arr(self, ci: int, active: int, sbin: int):
        key = (ci, active, sbin)
        if key not in self.cache:
            if len(self.cache) > 600:
                self.cache.clear()
            scale = (1.0, 1.10, 1.06, 1.03)[sbin]
            im = render_chunk(self.chunks[ci], self.style, active, self.upper, scale, self.lang)
            a = np.asarray(im)
            self.cache[key] = (a[:, :, :3].astype(np.float32), a[:, :, 3:4].astype(np.float32) / 255.0)
        return self.cache[key]

    def at(self, t: float):
        """(rgb float32 HxWx3 RGB, alpha HxWx1) ya da None."""
        import bisect

        ci = bisect.bisect_right(self.starts, t) - 1
        if ci < 0:
            return None
        ch = self.chunks[ci]
        if t > ch[-1]["e"] + 0.30:
            return None
        active = -1
        for i, w in enumerate(ch):
            if w["s"] <= t:
                active = i
        dt = t - ch[max(active, 0)]["s"] if active >= 0 else 9
        sbin = 1 if dt < 0.05 else 2 if dt < 0.10 else 3 if dt < 0.16 else 0
        return self._arr(ci, active, sbin)
