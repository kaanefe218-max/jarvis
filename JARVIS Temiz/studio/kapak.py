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


def candidates(video: Path, folder: Path, until: float = 0.0, n: int = 3) -> list[str]:
    """Kapak adaylari: zirveden once (until>0), birbirinden ayri en iyi n kare; ilk ve son 0,3 sn haric. JPEG yollari (iyiden kotuye)."""
    cap = cv2.VideoCapture(str(video))
    got = []
    try:
        fps, total = cap.get(cv2.CAP_PROP_FPS) or 30, int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        dur = total / fps
        end = min(dur - 0.3, until - 0.5 if until > 1.5 else dur - 0.3)
        for k in range(16):
            t = 0.3 + (end - 0.3) * k / 15
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
            ok, a = cap.read()
            if ok:
                got.append((quality(cv2.cvtColor(cv2.resize(a, (180, 320)), cv2.COLOR_BGR2GRAY)), t, a))
    finally:
        cap.release()
    out, used = [], []
    for q, t, a in sorted(got, key=lambda x: -x[0]):
        if all(abs(t - u) >= max(0.6, (end - 0.3) / 6) for u in used):
            ok, buf = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 92])
            if ok:
                f = folder / f"{video.stem}_kapak{len(out) + 1}.jpg"
                f.write_bytes(buf.tobytes())
                out.append(str(f))
                used.append(t)
        if len(out) >= n:
            break
    return out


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
