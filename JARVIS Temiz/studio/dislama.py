"""Kurgudan DISLANACAK araliklar: konusan sunucu (buyuk yuz) ve baslik/bitis karti.

Gercek restorasyon videolari (CC BY denemeleri) ASMR hikayesine uymayan iki sey getiriyor:
  - sunucu kameraya konusuyor (acilis/sonuc kesiti olarak secilebiliyordu),
  - reklam/abone-ol bitis karti ("FULL VIDEOS VISIT ...") kararli sahne gibi gorunup SONUC secilebiliyordu.
Bu modul videoyu seyrek orneklerle (en cok ~300 kare) tarar ve bu bolumleri `[s, e]` araliklari olarak dondurur;
`kurgu.plan` bu araliklari adaylardan cikarir. OCR/yapay zeka yok: yalniz yuz tespiti (YuNet/Haar) ve renk paleti olcusu.

  yuz : en buyuk yuzun alani kare alaninin %1,5'inden buyuk (orta boy sunucu ≈%2,8; islem goruntusunde yuz gorunmez).
  kart: videonun basinda ya da sonunda VE (renk paleti cok dar (<=4 kova) YA DA en az 2 satir IRI yazi: hizali, ayni boyda >=5 harf bileseni).
Olcum uydurma degildir: karar nedenleri `reasons` icinde saklanir; kurgu notu bunu kullaniciya yazar.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

import numpy as np

from . import common

log = logging.getLogger("jarvis.studio.dislama")

V = 1
MAX_SAMPLES = 300
FACE_FRAC = 0.015
CARD_BINS = 4
EDGE_HEAD = 0.10        # videonun ilk %10'u
EDGE_TAIL = 0.88        # son %12'si


def palette_bins(bgr: np.ndarray, min_frac: float = 0.03) -> int:
    """Kareyi HSV'de kabaca kovalara boler; %3'ten fazla piksel tasiyan kova sayisi (duz grafik kartlarinda az)."""
    import cv2
    small = cv2.resize(bgr, (96, 54), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    code = (hsv[:, 0] // 15) * 64 + (hsv[:, 1] // 64) * 8 + (hsv[:, 2] // 32)
    cnt = np.bincount(code, minlength=12 * 64)
    return int((cnt / len(code) >= min_frac).sum())


def big_text_rows(bgr: np.ndarray) -> int:
    """Kareyi Otsu ile ikiye bolup (yazi = azinlik sinifi) iri, ayni boyda, ayni satirda >=5 harf bileseni olan satir sayisi.
    Baslik/bitis kartlarinin iri yazisini yakalar; dogal goruntude nadiren >=2 satir cikar (gercek kliplerde olculdu)."""
    import cv2
    h0, w0 = bgr.shape[:2]
    im = cv2.resize(bgr, (640, max(2, int(h0 * 640 / w0))))
    H, W = im.shape[:2]
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if m.mean() > 127:
        m = 255 - m
    n, _lab, st, _cen = cv2.connectedComponentsWithStats(m, connectivity=8)
    comps = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if 0.04 * H <= h <= 0.18 * H and 0.008 * W <= w <= 0.2 * W and 0.2 <= w / h <= 2.6 and 0.25 <= a / (w * h) <= 0.9:
            comps.append((x, y + h / 2, w, h))
    comps.sort(key=lambda c: c[1])
    used = [False] * len(comps)
    rows = 0
    for i, c in enumerate(comps):
        if used[i]:
            continue
        row = [j for j, d in enumerate(comps) if not used[j] and abs(d[1] - c[1]) < 0.025 * H and abs(d[3] - c[3]) < 0.4 * c[3]]
        if len(row) >= 5:
            xs = [comps[j][0] for j in row]
            xe = [comps[j][0] + comps[j][2] for j in row]
            if max(xe) - min(xs) >= 0.3 * W:
                rows += 1
        for j in row:
            used[j] = True
    return rows


def judge(bgr: np.ndarray, t: float, duration: float, det) -> Optional[str]:
    """None | 'yuz' | 'kart' (tek kare)."""
    import cv2
    h, w = bgr.shape[:2]
    small = cv2.resize(bgr, (480, max(2, int(h * 480 / w)))) if w > 480 else bgr
    faces = det.detect(small)
    if faces:
        f = faces[0]
        if f["w"] * f["h"] / float(small.shape[0] * small.shape[1]) >= FACE_FRAC:
            return "yuz"
    at_edge = t <= duration * EDGE_HEAD or t >= duration * EDGE_TAIL
    if at_edge and (palette_bins(bgr) <= CARD_BINS or big_text_rows(bgr) >= 2):
        return "kart"
    return None


def scan(video: Path, info: dict, key: str, progress: Optional[common.Progress] = None) -> dict:
    """{'intervals': [[s, e, neden], ...], 'face_s': .., 'card_s': .., 'samples': n}. Sonuc onbellege yazilir."""
    cache = common.cache_path(key, "dislama.json")
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("v") == V:
            return c
    except Exception:  # noqa: BLE001
        pass
    import cv2
    from .vision import FaceDetector
    D = float(info.get("duration") or 0.0)
    out = {"v": V, "intervals": [], "face_s": 0.0, "card_s": 0.0, "samples": 0}
    if D <= 0:
        return out
    stride = max(1.5, D / MAX_SAMPLES)
    det = FaceDetector(0.75)
    cap = cv2.VideoCapture(str(video))
    flags: list[tuple[float, str]] = []
    try:
        n = int(D / stride)
        for k in range(n):
            if progress:
                progress.check()
                if k % 20 == 0:
                    progress.set("yüz / başlık kartı taranıyor", 60 + 8 * k / max(1, n))
            t = (k + 0.5) * stride
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, fr = cap.read()
            if not ok:
                continue
            out["samples"] += 1
            why = judge(fr, t, D, det)
            if why:
                flags.append((t, why))
    finally:
        cap.release()
    pad = stride / 2 + 0.3
    for t, why in flags:
        a, b = max(0.0, t - pad), min(D, t + pad)
        last = out["intervals"][-1] if out["intervals"] else None
        if last and a <= last[1] + 0.05:
            last[1] = round(b, 2)
            if why not in last[2].split("+"):
                last[2] += "+" + why
        else:
            out["intervals"].append([round(a, 2), round(b, 2), why])
    out["intervals"] = bridge(out["intervals"], D)
    for a, b, why in out["intervals"]:
        if "yuz" in why:
            out["face_s"] += b - a
        if "kart" in why:
            out["card_s"] += b - a
    out["face_s"], out["card_s"] = round(out["face_s"], 1), round(out["card_s"], 1)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log.info("dislama onbellegi yazilamadi: %s", exc)
    return out


GAP_JOIN = 3.2          # ayni nedenli iki aralik arasindaki bosluk bundan kisaysa birlestirilir (animasyonlu kartta olcum kacabilir)
TAIL_END = 8.0          # video bitimine bu kadar yakin biten kart, sona kadar uzar (bitis karti son kareye kadar kalir)


def bridge(intervals: list, duration: float) -> list:
    """Kisa bosluklari kapatir (ayni neden), sondaki karti video sonuna uzatir. Girdi/cikti: [[s, e, neden], ...]."""
    out: list[list] = []
    for a, b, why in sorted(([float(x[0]), float(x[1]), str(x[2])] for x in intervals), key=lambda x: x[0]):
        if out and a - out[-1][1] <= GAP_JOIN and set(why.split("+")) & set(out[-1][2].split("+")):
            out[-1][1] = max(out[-1][1], b)
            out[-1][2] = "+".join(dict.fromkeys(out[-1][2].split("+") + why.split("+")))
        else:
            out.append([a, b, why])
    for iv in out:
        if "kart" in iv[2].split("+") and duration - iv[1] <= TAIL_END:
            iv[1] = duration
        iv[0], iv[1] = round(iv[0], 2), round(iv[1], 2)
    return out


def cut_candidates(cands: list[dict], exclude: list, min_piece: float = 0.8) -> list[dict]:
    """Adaylardan dislanan araliklari cikarir; kalan parcalar (>= min_piece) ayri aday olur."""
    if not exclude:
        return cands
    out: list[dict] = []
    for c in cands:
        pieces = [(c["s"], c["e"])]
        for ex in exclude:
            xs, xe = float(ex[0]), float(ex[1])
            nxt: list[tuple[float, float]] = []
            for a, b in pieces:
                if xe <= a or xs >= b:
                    nxt.append((a, b))
                    continue
                if xs - a >= min_piece:
                    nxt.append((a, xs))
                if b - xe >= min_piece:
                    nxt.append((xe, b))
            pieces = nxt
        for a, b in pieces:
            out.append(c if (a, b) == (c["s"], c["e"]) else dict(c, s=round(a, 2), e=round(b, 2), dur=round(b - a, 2)))
    return out


def describe(res: dict) -> str:
    """Kullaniciya tek cumle (bos ise '')."""
    parts = []
    if res.get("face_s", 0) >= 1.0:
        parts.append(f"konuşan yüz ≈{res['face_s']:.0f} sn")
    if res.get("card_s", 0) >= 1.0:
        parts.append(f"başlık/bitiş kartı ≈{res['card_s']:.0f} sn")
    if not parts:
        return ""
    return "Kurgudan çıkarıldı: " + ", ".join(parts) + " (işlem görüntüsü değil). İstersen \"Yüz/kartları atla\" kutusunu kapat."
