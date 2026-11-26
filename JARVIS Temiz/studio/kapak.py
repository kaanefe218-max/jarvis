"""Kapak karesi + yukleme metni. Kare puani fikri: JeremySNR/cutawan `src/main/pipeline/thumbnailScore.ts` (MIT, (c) 2026 Cutawan Contributors):
keskinlik (Laplace varyansi, log), kontrast, ayrinti (entropi), pozlama, kirpilma, komsu kareden farkla gecis cezasi. numpy/cv2 ile yeniden yazildi.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import cv2
import numpy as np


def quality(gray: np.ndarray) -> float:
    lap = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    hist = np.bincount(gray.ravel(), minlength=256) / gray.size
    p = hist[hist > 0]
    ent, mean, std = float(-(p * np.log2(p)).sum()), float(gray.mean()), float(gray.std())
    clipped = float(((gray <= 8) | (gray >= 247)).mean())
    c = lambda v: float(np.clip(v, 0, 1))                                      # noqa: E731
    expo = c((mean - 15) / 45) if mean < 60 else c((240 - mean) / 45) if mean > 195 else 1.0
    return (0.35 * c(np.log10(1 + lap) / 3.3) + 0.2 * c(std / 60) + 0.15 * c(ent / 7.5) + 0.3 * expo) * (1 - c((clipped - 0.2) / 0.5))


def make(video: Path, out: Path, n: int = 14) -> Optional[float]:
    """Videodan en iyi kareyi secip JPEG yazar; secilen an (sn)."""
    cap = cv2.VideoCapture(str(video))
    try:
        fps, total = cap.get(cv2.CAP_PROP_FPS) or 30, int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        best = None
        for k in range(n):
            f = int(total * (0.04 + 0.9 * k / max(1, n - 1)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, f)
            ok, a = cap.read()
            ok2, b = cap.read()
            if not ok:
                continue
            g = cv2.cvtColor(cv2.resize(a, (180, 320)), cv2.COLOR_BGR2GRAY)
            diff = float(cv2.absdiff(g, cv2.cvtColor(cv2.resize(b, (180, 320)), cv2.COLOR_BGR2GRAY)).mean()) / 255 if ok2 else 0.0
            s = quality(g) * (1 - float(np.clip((diff - 0.08) / 0.08, 0, 1)))
            if best is None or s > best[0]:
                best = (s, f / fps, a)
    finally:
        cap.release()
    if best is None:
        return None
    ok, buf = cv2.imencode(".jpg", best[2], [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        return None
    out.write_bytes(buf.tobytes())                # cv2.imwrite Turkce yolda sessizce basarisiz olur
    return round(best[1], 2)


def candidates(video: Path, folder: Path, until: float = 0.0, n: int = 3, since: float = 0.3) -> list[str]:
    """Kapak adaylari: `since`ten (acilis yazilari bitince) zirveden onceye (until>0), birbirinden ayri en iyi n kare. JPEG yollari (iyiden kotuye)."""
    cap = cv2.VideoCapture(str(video))
    got = []
    try:
        fps, total = cap.get(cv2.CAP_PROP_FPS) or 30, int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        dur = total / fps
        end = min(dur - 0.3, until - 0.5 if until > 1.5 else dur - 0.3)
        since = since if 0.3 <= since < end - 0.6 else 0.3              # yazisiz aralik yoksa eski davranis
        for k in range(16):
            t = since + (end - since) * k / 15
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
            ok, a = cap.read()
            if ok:
                got.append((quality(cv2.cvtColor(cv2.resize(a, (180, 320)), cv2.COLOR_BGR2GRAY)), t, a))
    finally:
        cap.release()
    out, used = [], []
    for q, t, a in sorted(got, key=lambda x: -x[0]):
        if all(abs(t - u) >= max(0.4, (end - since) / 6) for u in used):
            ok, buf = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 92])
            if ok:
                f = folder / f"{video.stem}_kapak{len(out) + 1}.jpg"
                f.write_bytes(buf.tobytes())
                out.append(str(f))
                used.append(t)
        if len(out) >= n:
            break
    return out


def design(frame: Path, text: str, out: Path, clean: bool = True) -> str:
    """Videonun kendi karesinden 1080x1920 kapak: hafif canlilik + (varsa) ust ucte buyuk, konturlu kisa yazi. Videoda olmayan bir sey eklenmez."""
    from PIL import Image, ImageDraw, ImageEnhance
    from . import captions
    with Image.open(frame) as im:
        im = im.convert("RGB")
    W, H = 1080, 1920
    sc = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * sc + 0.5), int(im.height * sc + 0.5)))
    im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.12)).enhance(1.06)
    if clean:                                                  # videodaki altyazi/acilis yazisi kapakta tekrar gorunmesin: o bantlar bulaniklastirilir
        from PIL import ImageFilter
        for y0, y1 in ((int(H * 0.06), int(H * 0.19)), (int(H * 0.76), H)):
            band = im.crop((0, y0, W, y1)).filter(ImageFilter.GaussianBlur(28))
            im.paste(band, (0, y0))
    text = " ".join((text or "").split()[:4]).strip()
    if text:
        d = ImageDraw.Draw(im, "RGBA")
        up = captions.tr_upper(text)
        size = 150
        while size > 70:
            font = captions._font(size)
            if d.textlength(up, font=font) <= W - 120:
                break
            size -= 8
        words, lines, cur = up.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if d.textlength(t, font=font) <= W - 120 or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        lines = lines[:2]
        asc, desc = font.getmetrics()
        lh = asc + desc + 10
        y0 = int(H * 0.16)
        d.rectangle((0, y0 - 40, W, y0 + lh * len(lines) + 30), fill=(0, 0, 0, 110))
        for i, l in enumerate(lines):
            d.text(((W - d.textlength(l, font=font)) / 2, y0 + i * lh), l, font=font, fill=(255, 226, 64), stroke_width=12, stroke_fill=(0, 0, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("kapak kodlanamadi")
    out.write_bytes(buf.tobytes())
    return str(out)


def description(title: str, source: dict, tags: list[str]) -> str:
    """Ingilizce aciklama + zorunlu atif. Icerik hakkinda dogrulanmamis iddia eklenmez."""
    att = source.get("attribution") or ""
    parts = [title + "."]
    if att:
        parts.append("Source footage (edited): " + att.replace("[ATIF GEREKLİ: açıklamaya yaz]", "").strip())
    parts.append(" ".join("#" + t for t in tags))
    return "\n\n".join(parts)


def enrich(s: dict, tags: list[str]) -> None:
    """Shorts kaydina kapak, aciklama ve etiket ekler (hata render'i bozmaz)."""
    f = Path(s["file"])
    cov = f.with_name(f.stem + "_kapak.jpg")
    try:
        s["cover_t"] = make(f, cov)
        s["cover"] = str(cov) if s["cover_t"] is not None else ""
    except Exception:  # noqa: BLE001
        s["cover"], s["cover_t"] = "", None
    s["tags"] = tags
    s["description"] = description(s["title"], (s.get("sources") or [{}])[0], ["Shorts"] + tags)
