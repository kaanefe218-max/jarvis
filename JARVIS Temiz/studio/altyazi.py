"""Videoya uyum saglayan altyazi / ekran yazisi (restorasyon / ASMR modu).

Renk ve konum her yazi icin O ANKI GORUNTUYE gore secilir:
  - Renk: yazinin ustune dusecek goruntu bolgesinin parlakligi (luma) ve baskin tonu olculur.
      acik zemin  -> koyu yazi + beyaz kontur;  koyu zemin -> beyaz yazi + siyah kontur;  orta ton -> beyaz yazi + yari saydam koyu zemin.
      Vurgu rengi (konusulan kelime) sahnenin baskin tonunun tamamlayicisindan turetilir (pas/turuncu sahnede camgobegi, mavi sahnede
      sicak ton...); okunurluk (WCAG kontrast >= 3) saglanmazsa guvenli altin/koyu turuncuya dusulur.
  - Boyut: SABIT (92 px); yalnizca 880 px satir genisligine sigmak icin kuculur (kullanici istegi: boyut degismesin).
  - Konum: eylem kutusuna binmeyen bantlar arasinda goruntusu en sade (az ayrintili) olan; hicbiri yoksa yazi ATLANIR.
Hareket yok: yalnizca hafif belirme; kelime vurgusu SADECE renk degisimidir (zoom/pop/titreme yok).
"""
from __future__ import annotations

import colorsys
import logging
import subprocess
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import captions, common, edit

log = logging.getLogger("jarvis.studio.altyazi")

OW, OH = edit.OW, edit.OH
WIDE_H = 1350
MAX_W = 880
BASE_SIZE, MIN_SIZE = 92, 64


# ---------------------------------------------------------------- olcum + stil

def region_stats(canvas_bgr: np.ndarray, y: int, h: int, x0: int = 100, x1: int = 980) -> dict:
    """Yazinin dusecegi bolgenin parlakligi (0-255), doygunlugu (0-1), baskin tonu (0-1; None = renksiz)."""
    import cv2

    y0, y1 = max(0, y), min(canvas_bgr.shape[0], y + max(8, h))
    reg = canvas_bgr[y0:y1, x0:x1]
    if reg.size == 0:
        return {"luma": 128.0, "sat": 0.0, "hue": None, "busy": 0.0}
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV).astype(np.float32)
    gray = cv2.cvtColor(reg, cv2.COLOR_BGR2GRAY)
    luma = float(gray.mean())
    busy = float(np.abs(cv2.Laplacian(gray, cv2.CV_32F)).mean())      # ayrinti yogunlugu: yazi sade bolgeye konur
    s = hsv[:, :, 1] / 255.0
    w = s * (hsv[:, :, 2] / 255.0)
    if float(w.sum()) < 1e-3 or float(s.mean()) < 0.12:
        return {"luma": luma, "sat": float(s.mean()), "hue": None, "busy": busy}
    ang = hsv[:, :, 0] * (2 * np.pi / 180.0)               # OpenCV H: 0-180
    hue = (float(np.arctan2((w * np.sin(ang)).sum(), (w * np.cos(ang)).sum())) / (2 * np.pi)) % 1.0
    return {"luma": luma, "sat": float(s.mean()), "hue": hue, "busy": busy}


def _rel_lum(rgb: tuple) -> float:
    def f(c: float) -> float:
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: tuple, bg_luma_255: float) -> float:
    """Renk ile zemin (gri tonu varsayimi) arasi WCAG kontrast orani."""
    la, lb = _rel_lum(a), _rel_lum((bg_luma_255,) * 3)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def pick_colors(st: dict) -> dict:
    L = st["luma"]
    if L >= 170:                                         # acik zemin: koyu yazi
        fill, stroke, pill = (24, 24, 24), (255, 255, 255), None
        gold = (150, 70, 0)
    elif L <= 105:                                       # koyu zemin: acik yazi
        fill, stroke, pill = (255, 255, 255), (0, 0, 0), None
        gold = (255, 214, 0)
    else:                                                # orta ton: en riskli; yari saydam koyu zemin
        fill, stroke, pill = (255, 255, 255), (0, 0, 0), (0, 0, 0, 120)
        gold = (255, 214, 0)
    accent = gold
    if st.get("hue") is not None and st.get("sat", 0) > 0.2:
        h2 = (st["hue"] + 0.5) % 1.0                    # tamamlayici ton
        v = 0.55 if L >= 170 else 1.0
        cand = tuple(int(255 * c) for c in colorsys.hsv_to_rgb(h2, 0.75, v))
        ref = 60.0 if pill else L                        # zeminli yazida zemin koyu sayilir
        if contrast(cand, ref) >= 3.0:
            accent = cand
    return {"fill": fill, "stroke": stroke, "pill": pill, "accent": accent}


# ---------------------------------------------------------------- cizim

def _layout(texts: list[str], size: int, probe, font_fn) -> tuple[list[list[int]], list[float], float, object]:
    font = font_fn(size)
    widths = [probe.textlength(t, font=font) for t in texts]
    sp = probe.textlength(" ", font=font)
    total = sum(widths) + sp * (len(texts) - 1)
    lines = [list(range(len(texts)))]
    if total > MAX_W and len(texts) > 1:
        best, bi = None, 1                              # iki satir: en dengeli bolme
        for k in range(1, len(texts)):
            a = sum(widths[:k]) + sp * (k - 1)
            b = sum(widths[k:]) + sp * (len(texts) - k - 1)
            m = max(a, b)
            if best is None or m < best:
                best, bi = m, k
        lines = [list(range(bi)), list(range(bi, len(texts)))]
    line_w = [sum(widths[i] for i in ln) + sp * (len(ln) - 1) for ln in lines]
    return lines, widths, max(line_w), font


def render_text(words: list[str], colors: dict, avail_h: int, active: int = -1):
    """(rgb float32, alpha float32, boyut) -> metin goruntusu (boyut sabit 92 px, yalniz genislige sigmak icin kuculur)."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    size = BASE_SIZE                                  # boyut SABIT; yalnizca ekran genisligine (880 px, en cok 2 satir) sigmak icin kuculur
    while True:
        lines, widths, wmax, font = _layout(words, size, probe, captions._font)
        asc, desc = font.getmetrics()
        lh = asc + desc + 6
        sw = max(5, round(size * 0.085)) + (2 if colors["pill"] else 0)
        if wmax <= MAX_W or size <= MIN_SIZE:
            break
        size -= 4
    sp = probe.textlength(" ", font=font)
    W = int(wmax) + 2 * (sw + 26)
    H = lh * len(lines) + 2 * (sw + 14)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if colors["pill"]:
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=26, fill=colors["pill"])
    for r, ln in enumerate(lines):
        lw = sum(widths[i] for i in ln) + sp * (len(ln) - 1)
        x = (W - lw) / 2
        y = sw + 14 + r * lh
        for i in ln:
            col = colors["accent"] if i == active else colors["fill"]
            d.text((x, y), words[i], font=font, fill=col, stroke_width=sw, stroke_fill=colors["stroke"])
            x += widths[i] + sp
    a = np.asarray(img)
    return a[:, :, :3].astype(np.float32), a[:, :, 3:4].astype(np.float32) / 255.0, size


# ---------------------------------------------------------------- konum

def bands(clip: dict, H0: int, W0: int) -> list[tuple[int, int]]:
    """Aday (y, kullanilabilir_yukseklik) bantlari; eylem kutusuna binmeyenler. Bos liste = yazi atlanir."""
    if clip.get("photo"):
        return [(220, 400)]
    by0, by1 = clip["box"][1], clip["box"][3]
    lay = clip["layout"]
    if lay == "wide":
        top = (OH - WIDE_H) // 2
        if top >= 200:
            return [(60, top - 120)]                       # bulanik serit: eylemi kapatmaz
        y0, y1 = top + by0 * WIDE_H, top + by1 * WIDE_H
    elif lay == "fit":
        fh = OW * H0 / W0
        top = int((OH - fh) // 2 - 40)
        if top >= 220:
            return [(60, top - 120)]
        y0, y1 = top + by0 * fh, top + by1 * fh
    else:
        y0, y1 = by0 * OH, by1 * OH
    out = []
    for y, avail in ((200, 260), (1380, 260)):
        if y + avail < y0 - 40 or y > y1 + 40:
            out.append((y, avail))
    return out


def clip_at(plan: dict, t: float) -> Optional[dict]:
    for c in plan.get("clips", []):
        if c.get("enabled", True) and c.get("out_t0", 0) - 1e-6 <= t < c.get("out_t1", 0) + 1e-6:
            return c
    return None


def layer_for(text_words: list[str], clip: dict, canvas_bgr: Optional[np.ndarray], W0: int, H0: int,
              active: int = -1, stats: Optional[dict] = None):
    """(rgb, alpha, y, bilgi) ya da None (uygun bant yok). Eylem kutusuna binmeyen bantlar arasinda goruntusu en sade olan secilir;
    renk o bolgenin parlakligina/tonuna gore belirlenir."""
    neutral = pick_colors({"luma": 20.0, "sat": 0, "hue": None})
    best = None
    for y, avail in bands(clip, H0, W0):
        th = render_text(text_words, neutral, avail)[1].shape[0]
        if th > avail + 40 and clip.get("layout") in ("wide", "fit"):        # serite sigmiyor (iki satir): bu banda koyma
            continue
        st = region_stats(canvas_bgr, y, th) if canvas_bgr is not None else {"luma": 20.0, "sat": 0.0, "hue": None, "busy": 0.0}
        if best is None or st["busy"] < best[2]["busy"] - 1e-6:
            best = (y, avail, st)
    if best is None:
        return None
    y, avail, st = best
    colors = pick_colors(stats or st)
    rgb, al, size = render_text(text_words, colors, avail, active)
    yy = y
    if clip.get("layout") in ("wide", "fit") and not clip.get("photo") and avail > al.shape[0]:
        yy = y + (avail - al.shape[0]) // 2                    # serit icinde dikey ortala
    return rgb, al, yy, {"size": size, "luma": round((stats or st)["luma"]), "y": yy, "fill": colors["fill"],
                         "accent": colors["accent"], "pill": bool(colors["pill"])}


def blend(canvas: np.ndarray, rgb: np.ndarray, alpha: np.ndarray, y: int, k: float = 1.0) -> None:
    edit._blend(canvas, rgb, alpha, (OW - alpha.shape[1]) // 2, y, k)


# ---------------------------------------------------------------- anlatim altyazisi

def words_from_text(text: str, start: float, dur: float) -> list[dict]:
    """Anlatim cumlesini kelimelere bolup sesin suresine karakter sayisiyla orantili dagitir (kelime zamani tahmindir)."""
    ws = text.split()
    if not ws or dur <= 0:
        return []
    wts = np.array([len(w) + 1.5 for w in ws], float)
    edges = np.concatenate([[0.0], np.cumsum(wts / wts.sum())]) * dur + start
    return [{"w": w, "s": round(float(edges[i]), 3), "e": round(float(edges[i + 1]), 3)} for i, w in enumerate(ws)]


def caption_pass(video_in: Path, video_out: Path, words: list[dict], plan: dict, W0: int, H0: int, ff: str,
                 check: Callable[[], None] = lambda: None) -> dict:
    """Birlestirilmis videonun (sesiz) ustune uyumlu altyazi basip yeniden kodlar. Sure/kare sayisi degismez."""
    import cv2

    chunks = captions.make_chunks(words, 3, 22, 0.6)
    cap = cv2.VideoCapture(str(video_in))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    prepared: list[dict] = []
    skipped = 0
    for ci, ch in enumerate(chunks):
        mid = (ch[0]["s"] + ch[-1]["e"]) / 2
        clip = clip_at(plan, mid)
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, mid) * 1000)
        ok, fr = cap.read()
        if clip is None or not ok:
            skipped += 1
            prepared.append({"layers": None})
            continue
        texts = [w["w"] for w in ch]
        first = layer_for(texts, clip, fr, W0, H0)
        if first is None:
            skipped += 1
            prepared.append({"layers": None})
            continue
        _, _, y, info = first
        st = region_stats(fr, y, first[1].shape[0])
        layers = [layer_for(texts, clip, fr, W0, H0, a, st) for a in range(-1, len(ch))]      # a=-1: vurgu yok
        t_end = chunks[ci + 1][0]["s"] if ci + 1 < len(chunks) else ch[-1]["e"] + 0.4
        prepared.append({"layers": layers, "s": ch[0]["s"], "e": min(t_end, ch[-1]["e"] + 0.5), "words": ch, "info": info})
    cap.release()
    vcodec, enc_name = _enc(ff)
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OW}x{OH}", "-r", f"{fps:.3f}",
           "-i", "-"] + vcodec + ["-pix_fmt", "yuv420p", "-an", str(video_out)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=common.NO_WINDOW)
    cap = cv2.VideoCapture(str(video_in))
    i = 0
    try:
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            t = i / fps
            for p in prepared:
                if p["layers"] is None or not (p["s"] <= t < p["e"]):
                    continue
                act = -1
                for k, w in enumerate(p["words"]):
                    if w["s"] <= t <= w["e"] + 0.05:
                        act = k
                lay = p["layers"][act + 1] or p["layers"][0]
                if lay is None:
                    continue
                rgb, al, y, _ = lay
                blend(fr, rgb, al, y, min(1.0, (t - p["s"]) / 0.18))
                break
            enc.stdin.write(fr.tobytes())  # type: ignore[union-attr]
            i += 1
            if i % 60 == 0:
                check()
        cap.release()
        enc.stdin.close()  # type: ignore[union-attr]
        err = enc.stderr.read().decode("utf-8", "replace")  # type: ignore[union-attr]
        if enc.wait(timeout=300) != 0 or not video_out.is_file():
            raise RuntimeError("Altyazı kodlanamadı: " + err[-200:])
    except BaseException:
        try:
            enc.kill()
            enc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            pass
        video_out.unlink(missing_ok=True)
        raise
    infos = [p["info"] for p in prepared if p["layers"] is not None]
    return {"frames": i, "expected": n, "chunks": len(chunks), "skipped": skipped, "styles": infos, "encoder": enc_name}


def _enc(ff: str) -> tuple[list[str], str]:
    if edit.nvenc_ok(ff):
        return (["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0",
                 "-maxrate", "14M", "-bufsize", "28M", "-profile:v", "high", "-g", "30"], "nvenc")
    return (["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-profile:v", "high", "-g", "30"], "x264")
