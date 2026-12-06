"""Klip kurgusu: secilen ani 1080x1920 Shorts'a cevirir.

Adimlar
  1. Sessizlik kirpma: kelime araliklarindaki bos sure atilir (cumleler yarida kesilmez, kesimler konusma bosluklarindadir).
  2. Konusan kisi takibi: YuNet yuzleri + agiz bolgesi hareketi (kim konusuyor) -> "sanal kamera" yolu.
  3. Kadraj: yatay kaynak icin yuz takipli 4:5 pencere + bulanik arka plan ("face"), yuz yoksa tam kare ("fit"),
     dikey kaynak icin 9:16 dolgu ("fill"). Akilli zoom: cumle baslarinda yumusak yakinlasma.
  4. Altyazi: kelime senkron (captions.py); konumu yuzu kapatmayacak sekilde secilir.
  5. Ses: kes-yapistir yumusatma, hafif sikistirma, loudnorm (-14 LUFS).
  6. Kodlama: NVENC (varsa) ya da x264, MP4 (H.264 + AAC), 30 fps.
"""
from __future__ import annotations

import logging
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional

import numpy as np

from . import captions, common, vision

log = logging.getLogger("jarvis.studio.edit")

OW, OH, FPS = 1080, 1920, 30
FG_H = 1350            # 4:5 pencere yuksekligi (1080 genislikte)
FACE_TOP = 210         # "face" kadrajinda pencerenin ustten konumu
ANCHOR = 0.38          # yuz merkezi, pencerenin ustten %38'inde


@dataclass
class EditOptions:
    layout: str = "auto"        # auto | face | fit | fill | kare (1:1 oyun penceresi) | cam (ustte yayinci kamerasi, altta oyun)
    zoom: bool = True
    captions: bool = True
    caption_style: str = "vurgu"
    remove_silence: bool = True
    silence_gap: float = 0.6
    loudnorm: bool = True
    show_title: bool = True
    title: str = ""
    upper: bool = True
    lang: str = "tr"            # altyazi buyuk harf kurali icin (konusma dili)


# ---------------------------------------------------------------- yardimcilar

_nvenc: Optional[bool] = None


def nvenc_ok(ffmpeg: str) -> bool:
    global _nvenc
    if _nvenc is None:
        r = subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True,
                           creationflags=common.NO_WINDOW)
        _nvenc = r.returncode == 0
        log.info("NVENC: %s", "var" if _nvenc else "yok (x264)")
    return _nvenc


def decode(ffmpeg: str, video: Path, a: float, dur: float, w: int, h: int, fps: int,
           scale: Optional[tuple[int, int]] = None) -> Iterator[np.ndarray]:
    """[a, a+dur] araligini BGR kareler olarak verir (GPU kod cozme denenir)."""
    ow, oh = scale or (w, h)
    fb = ow * oh * 3
    vf = f"fps={fps}" + (f",scale={ow}:{oh}" if scale else "")
    proc, first = None, b""
    for hw in (["-hwaccel", "cuda"], []):
        cmd = [ffmpeg, "-v", "error"] + hw + ["-ss", f"{a:.3f}", "-t", f"{dur:.3f}", "-i", str(video), "-an",
                                              "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=common.NO_WINDOW)
        first = proc.stdout.read(fb)  # type: ignore[union-attr]
        if len(first) == fb:
            break
        proc.kill()
    try:
        raw = first
        while len(raw) == fb:
            yield np.frombuffer(raw, np.uint8).reshape(oh, ow, 3)
            raw = proc.stdout.read(fb)  # type: ignore[union-attr]
    finally:
        try:
            proc.kill()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- 1. sessizlik kirpma

TAIL = 0.65     # son kelimeden sonra dogal kapanis payi (sn); sonraki konusmaya tasmaz


def plan_keeps(words: list[dict], s: float, e: float, opts: EditOptions, next_s: Optional[float] = None,
               duration: float = 1e9) -> list[tuple[float, float]]:
    if not words:
        return [(s, e)]
    first = max(s, words[0]["s"] - 0.2)
    cap = min(duration, (next_s - 0.08) if next_s else duration)       # sonraki cumlenin ilk hecesine tasma
    last = max(min(words[-1]["e"] + TAIL, cap), min(e, cap))
    last = max(last, words[-1]["e"] + 0.15)
    if not opts.remove_silence:
        return [(first, last)]
    keeps: list[tuple[float, float]] = []
    a, b = first, words[0]["e"]
    for w in words[1:]:
        if w["s"] - b > opts.silence_gap:
            mid = (b + w["s"]) / 2
            keeps.append((a, min(b + 0.22, mid)))
            a, b = max(w["s"] - 0.18, mid), w["e"]
        else:
            b = max(b, w["e"])
    keeps.append((a, last if last > b else b + 0.2))
    return [(x, y) for x, y in keeps if y - x >= 0.35]


# ---------------------------------------------------------------- 2. yuz / konusan takibi

def track_faces(ffmpeg: str, video: Path, keeps: list[tuple[float, float]], W0: int, H0: int,
                check: Callable[[], None]) -> list[tuple]:
    import cv2

    tw = 480
    th = int(round(tw * H0 / W0 / 2)) * 2
    det = vision.FaceDetector(0.6)
    tracks: list[dict] = []
    cur: Optional[dict] = None
    samples: list[tuple] = []
    off, nid = 0.0, 0

    def val(q: dict) -> float:
        return q["score"] * (1 + 6 * q["w"] * q["h"]) + 0.05 * q["w"]

    for a, b in keeps:
        prev = None
        for k, fr in enumerate(decode(ffmpeg, video, a, b - a, W0, H0, 5, (tw, th))):
            t = off + k / 5.0
            if k % 25 == 0:
                check()
            gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
            cands: list[dict] = []
            for f in det.detect(fr):
                cx, cy = (f["x"] + f["w"] / 2) / tw, (f["y"] + f["h"] / 2) / th
                fw, fh = f["w"] / tw, f["h"] / th
                tr, bd = None, 0.2
                for q in tracks:
                    if t - q["last"] < 2.5:
                        d = math.hypot(q["cx"] - cx, (q["cy"] - cy) * th / tw)
                        if d < bd:
                            tr, bd = q, d
                if tr is None:
                    tr = {"id": nid, "score": 0.0, "cx": cx, "cy": cy, "w": fw, "h": fh, "last": t}
                    nid += 1
                    tracks.append(tr)
                mouth = 0.0
                if prev is not None:
                    x0, x1 = int(max(0, f["x"])), int(min(tw, f["x"] + f["w"]))
                    y0, y1 = int(max(0, f["y"] + 0.55 * f["h"])), int(min(th, f["y"] + f["h"] * 1.05))
                    if x1 > x0 and y1 > y0:
                        mouth = float(np.abs(gray[y0:y1, x0:x1].astype(np.int16)
                                             - prev[y0:y1, x0:x1].astype(np.int16)).mean())
                tr["score"] = 0.6 * tr["score"] + 0.4 * mouth
                tr.update(cx=cx, cy=cy, w=fw, h=fh, last=t)
                cands.append(tr)
            if cands:
                best = max(cands, key=val)
                if cur is not None and any(q is cur for q in cands) and val(best) <= 1.5 * val(cur) + 0.2:
                    best = cur           # histerezis: konusan kisi kolay degismez
                cur = best
                samples.append((t, cur["cx"], cur["cy"], cur["w"], cur["h"], len(cands)))
            else:
                samples.append((t, None, None, None, None, 0))
            prev = gray
        off += b - a
    return samples


def build_path(samples: list[tuple], total: float) -> Optional[dict]:
    got = [s for s in samples if s[1] is not None]
    if not got:
        return None
    n = int(round(total * FPS))
    tt = np.arange(n) / FPS
    ts = np.array([s[0] for s in got])

    def smooth(arr: np.ndarray, dz: float) -> np.ndarray:
        out = np.empty(len(arr))
        c = arr[0]
        for i, v in enumerate(arr):
            d = v - c
            c += (0.16 if abs(d) > dz else 0.02) * d     # olu bolge: kucuk titremeler kamerayi oynatmaz
            out[i] = c
        return out

    cx = smooth(np.interp(tt, ts, [s[1] for s in got]), 0.03)
    cy = smooth(np.interp(tt, ts, [s[2] for s in got]), 0.04)
    fw = np.interp(tt, ts, [s[3] for s in got])
    fh = np.interp(tt, ts, [s[4] for s in got])
    return {"cx": cx, "cy": cy, "fw": fw, "fh": fh, "presence": len(got) / max(1, len(samples)),
            "fw_med": float(np.median([s[3] for s in got]))}


# ---------------------------------------------------------------- ses

def render_audio(ffmpeg: str, video: Path, keeps: list[tuple[float, float]], out: Path, loud: bool) -> None:
    parts, labels = [], []
    for i, (a, b) in enumerate(keeps):
        d = b - a
        f = min(0.02, d / 4)
        fo = min(0.45, d / 3) if i == len(keeps) - 1 else f      # klibin sonu: yumusak ses solmasi
        parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={f:.3f},afade=t=out:st={d - fo:.3f}:d={fo:.3f}[a{i}]")
        labels.append(f"[a{i}]")
    chain = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(keeps)}:v=0:a=1[c]"
    post = ("[c]highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=100,"
            + ("loudnorm=I=-14:TP=-1.5:LRA=11," if loud else "") + "aresample=48000[a]")
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(video), "-filter_complex", chain + ";" + post, "-map", "[a]",
           "-c:a", "aac", "-b:a", "160k", str(out)]
    r = subprocess.run(cmd, capture_output=True, creationflags=common.NO_WINDOW)
    if r.returncode != 0 or not out.is_file():
        raise RuntimeError(f"Ses işlenemedi (ffmpeg kodu {r.returncode}, çıktı {'var' if out.is_file() else 'yok'}): "
                           + r.stderr.decode("utf-8", "replace")[-250:])


# ---------------------------------------------------------------- yazi katmanlari

def _title_img(text: str):
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    size = 60
    while True:
        font = captions._font(size)
        words, lines, cur = text.split(), [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if probe.textlength(trial, font=font) <= 900 or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= 2 or size <= 40:
            break
        size -= 4
    asc, desc = font.getmetrics()
    lh = asc + desc + 6
    W = int(max(probe.textlength(l, font=font) for l in lines)) + 40
    img = Image.new("RGBA", (W, lh * len(lines) + 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text(((W - d.textlength(l, font=font)) / 2, 15 + i * lh), l, font=font, fill=(255, 255, 255),
               stroke_width=7, stroke_fill=(0, 0, 0))
    a = np.asarray(img)
    return a[:, :, :3].astype(np.float32), a[:, :, 3:4].astype(np.float32) / 255.0


def _blend(canvas: np.ndarray, rgb: np.ndarray, alpha: np.ndarray, x: int, y: int, k: float = 1.0) -> None:
    h, w = alpha.shape[:2]
    if w > OW:                                         # tasma korumasi: ortadan kirp
        cut = (w - OW) // 2
        rgb, alpha = rgb[:, cut:cut + OW], alpha[:, cut:cut + OW]
        h, w = alpha.shape[:2]
    x = max(0, min(x, OW - w))
    y = max(0, min(y, OH - h))
    reg = canvas[y:y + h, x:x + w].astype(np.float32)
    al = alpha * k
    canvas[y:y + h, x:x + w] = (reg * (1 - al) + rgb[:, :, ::-1] * al).astype(np.uint8)


# ---------------------------------------------------------------- ana islev

def render_moment(video: Path, info: dict, moment: dict, out: Path, opts: EditOptions,
                  on_progress: Optional[Callable[[float], None]] = None,
                  check: Callable[[], None] = lambda: None) -> dict:
    import cv2

    ff = common.find_ffmpeg()
    W0, H0 = info["width"], info["height"]
    words = moment["words"]
    keeps = moment.get("keeps") or plan_keeps(words, moment["s"], moment["e"], opts, moment.get("next_s"), info.get("duration", 1e9))
    lens = [b - a for a, b in keeps]
    offs = np.concatenate([[0.0], np.cumsum(lens)])
    total = float(offs[-1])
    n_out = int(round(total * FPS))
    removed = (moment["e"] - moment["s"]) - total

    # kelimeleri cikis zamanina tasi
    out_words = []
    for w in words:
        for i, (a, b) in enumerate(keeps):
            if a - 0.01 <= w["s"] <= b + 0.01:
                s = offs[i] + max(0.0, w["s"] - a)
                e = min(offs[i + 1], offs[i] + max(0.0, w["e"] - a))
                out_words.append({"w": w["w"], "s": float(s), "e": float(max(e, s + 0.05)), "p": w.get("p", 1)})
                break

    # kare -> kesim indeksi ve zoom vurus noktalari
    seg_of = np.zeros(n_out, int)
    for i in range(len(keeps)):
        a, b = int(round(offs[i] * FPS)), int(round(offs[i + 1] * FPS))
        seg_of[a:b] = i
    beats = {int(round(o * FPS)) for o in offs[:-1]}
    for w in out_words:                                # cumle basi: yumusak zoom vurusu
        if re_sentence_start(out_words, w):
            beats.add(int(round(w["s"] * FPS)))
    beats_sorted = sorted(beats)
    hard = {int(round(o * FPS)) for o in offs[:-1]}
    zf = np.ones(n_out)
    cur, tgt, parity = 1.0, 1.0, 0
    bi = 0
    for i in range(n_out):
        while bi < len(beats_sorted) and beats_sorted[bi] <= i:
            parity ^= 1
            tgt = 1.0 if parity == 0 else 1.10
            if beats_sorted[bi] in hard:
                cur = tgt
            bi += 1
        cur += 0.18 * (tgt - cur)
        zf[i] = cur if opts.zoom else 1.0

    # yuz takibi ve kadraj
    layout = opts.layout
    path = None if layout in ("kare", "cam") else build_path(track_faces(ff, video, keeps, W0, H0, check), total)   # dikey kaynakta da yuz takibi
    view = moment.get("view") or {}
    portrait = W0 < H0 * 0.8
    if layout == "auto":
        layout = "fill" if portrait else ("face" if path and path["presence"] >= 0.5 else "fit")
    if layout == "face" and not path:
        layout = "fit"
    z_base = 1.0
    if layout == "face":
        crop_w = min(W0, 0.8 * H0)
        z_base = float(np.clip(0.26 / (path["fw_med"] * W0 / crop_w), 1.0, 1.35))
    elif layout == "fill":
        crop_w = min(W0, H0 * 9 / 16)
        if path:
            z_base = float(np.clip(0.30 / max(0.02, path["fw_med"] * W0 / crop_w), 1.0, 1.3))

    # ses
    audio = out.with_suffix(".tmp.m4a")
    has_audio = info.get("has_audio", True)
    if has_audio:
        render_audio(ff, video, keeps, audio, opts.loudnorm)

    # kodlayici
    use_nv = nvenc_ok(ff)
    vcodec = (["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "24", "-b:v", "0",
               "-maxrate", "9M", "-bufsize", "18M", "-profile:v", "high"] if use_nv else
              ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19"])
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OW}x{OH}", "-r",
           str(FPS), "-i", "-"]
    if has_audio:
        cmd += ["-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:a", "copy"]
    cmd += vcodec + ["-pix_fmt", "yuv420p", "-movflags", "+faststart", "-t", f"{total:.3f}", str(out)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=common.NO_WINDOW)

    track = (captions.CaptionTrack(out_words, opts.caption_style, opts.upper, opts.lang)
             if opts.captions else None)
    title = _title_img(opts.title) if (opts.show_title and opts.title) else None
    texts = [(a, b, _title_img(t)) for a, b, t in moment.get("texts") or []]
    text_y = CAM_H + 24 if layout == "cam" else 150 if layout == "kare" else 70
    cap_y = {"face": 1470, "fit": 1410, "fill": 1430, "kare": 1560, "cam": 1500}[layout]
    fi = 0
    last = None
    try:
        for si, (a, b) in enumerate(keeps):
            want = int(round(offs[si + 1] * FPS)) - int(round(offs[si] * FPS))
            got = 0
            for fr in decode(ff, video, a, b - a, W0, H0, FPS):
                if got >= want:
                    break
                canvas, face_box = _compose(cv2, fr, fi, layout, path, zf, z_base, W0, H0, view)
                _overlays(canvas, fi / FPS, face_box, track, title, cap_y, texts, text_y)
                canvas = _fade(canvas, fi, n_out)
                enc.stdin.write(canvas.tobytes())  # type: ignore[union-attr]
                last = fr
                got += 1
                fi += 1
                if fi % 20 == 0:
                    check()
                    if on_progress:
                        on_progress(fi / max(1, n_out))
            while got < want and last is not None:      # eksik kare: sonuncuyu tekrarla
                canvas, face_box = _compose(cv2, last, fi, layout, path, zf, z_base, W0, H0, view)
                _overlays(canvas, fi / FPS, face_box, track, title, cap_y, texts, text_y)
                canvas = _fade(canvas, fi, n_out)
                enc.stdin.write(canvas.tobytes())  # type: ignore[union-attr]
                got += 1
                fi += 1
        enc.stdin.close()  # type: ignore[union-attr]
        err = enc.stderr.read().decode("utf-8", "replace")  # type: ignore[union-attr]
        if enc.wait(timeout=600) != 0 or not out.is_file():
            raise RuntimeError("Kodlama başarısız: " + err[-300:])
    except BaseException:
        try:
            enc.kill()
            enc.wait(timeout=10)       # dosyayi birakmasini bekle
        except Exception:  # noqa: BLE001
            pass
        try:
            out.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    finally:
        try:
            audio.unlink(missing_ok=True)
        except OSError:
            pass
    return {"layout": layout, "duration": round(total, 1), "cuts": len(keeps) - 1,
            "removed_silence": round(max(0.0, removed), 1), "face_presence": round(path["presence"], 2) if path else 0.0,
            "zoom_base": round(z_base, 2), "encoder": "nvenc" if use_nv else "x264", "frames": fi,
            "out_words": out_words}


def re_sentence_start(out_words: list[dict], w: dict) -> bool:
    i = out_words.index(w)
    return i > 0 and out_words[i - 1]["w"].rstrip("\"')").endswith((".", "?", "!", "…"))


def _compose(cv2, fr: np.ndarray, i: int, layout: str, path: Optional[dict], zf: np.ndarray, z_base: float,
             W0: int, H0: int, view: Optional[dict] = None):
    """Tek kare -> 1080x1920 tuval; yuzun cikis koordinatlarini (x,y,w,h) da dondurur."""
    face_box = None
    i = min(i, len(zf) - 1)
    if layout == "fit":
        fh = int(round(OW * H0 / W0))
        fg = cv2.resize(fr, (OW, fh), interpolation=cv2.INTER_AREA)
        bg = _bg(cv2, fr)
        y0 = (OH - fh) // 2 - 40
        bg[y0:y0 + fh] = fg
        return bg, None
    if layout == "kare":                                  # oyun goruntusu: 1:1 pencere (yatay odak view['cx']), ust/alt bulanik
        side = min(W0, H0)
        x0 = int(np.clip((view or {}).get("cx", 0.5) * W0 - side / 2, 0, W0 - side))
        canvas = _bg(cv2, fr)
        canvas[SQ_TOP:SQ_TOP + OW] = cv2.resize(fr[(H0 - side) // 2:(H0 - side) // 2 + side, x0:x0 + side], (OW, OW), interpolation=cv2.INTER_AREA)
        return canvas, None
    if layout == "cam":                                   # ustte yayincinin kamerasi (tepki), altta oyun
        bx, by, bw, bh = view["cam"]
        canvas = np.empty((OH, OW, 3), np.uint8)
        canvas[:CAM_H] = cv2.resize(fr[by:by + bh, bx:bx + bw], (OW, CAM_H), interpolation=cv2.INTER_CUBIC)
        gw = int(min(W0, H0 * OW / (OH - CAM_H)))
        x0 = int(np.clip(view.get("cx", 0.5) * W0 - gw / 2, 0, W0 - gw))
        canvas[CAM_H:] = cv2.resize(fr[:, x0:x0 + gw], (OW, OH - CAM_H), interpolation=cv2.INTER_AREA)
        return canvas, None
    ar = 0.8 if layout == "face" else 9 / 16
    crop_w = min(W0, (H0 * ar))
    z = z_base * zf[i]
    cw = crop_w / z
    ch = cw / ar
    cxn = path["cx"][min(i, len(path["cx"]) - 1)] if path else 0.5
    cyn = path["cy"][min(i, len(path["cy"]) - 1)] if path else 0.4
    x0 = float(np.clip(cxn * W0 - cw / 2, 0, W0 - cw))
    y0 = float(np.clip(cyn * H0 - ANCHOR * ch, 0, max(0.0, H0 - ch)))
    sc = OW / cw
    out_h = FG_H if layout == "face" else OH
    M = np.float32([[sc, 0, -x0 * sc], [0, sc, -y0 * sc]])
    fg = cv2.warpAffine(fr, M, (OW, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    top = FACE_TOP if layout == "face" else 0
    if path:
        fw = path["fw"][min(i, len(path["fw"]) - 1)] * W0 * sc
        fh_ = path["fh"][min(i, len(path["fh"]) - 1)] * H0 * sc
        fx = (cxn * W0 - x0) * sc
        fy = (cyn * H0 - y0) * sc + top
        face_box = (fx - fw / 2, fy - fh_ / 2, fw, fh_)
    if layout == "face":
        canvas = _bg(cv2, fr)
        canvas[top:top + FG_H] = fg
        return canvas, face_box
    return fg, face_box


SQ_TOP, CAM_H = 380, 608      # 'kare' penceresinin ust kenari; 'cam' kamera seridinin yuksekligi
FADE_N = 9      # son 0,3 sn: goruntu karariyor (sert kesilme hissini yumusatir)


def _fade(canvas: np.ndarray, fi: int, n_out: int) -> np.ndarray:
    left = n_out - fi
    if left > FADE_N:
        return canvas
    import cv2

    return cv2.convertScaleAbs(canvas, alpha=max(0.0, left / FADE_N))


def _bg(cv2, fr: np.ndarray) -> np.ndarray:
    H0, W0 = fr.shape[:2]
    cw = min(W0, int(H0 * 9 / 16))
    x0 = (W0 - cw) // 2
    sm = cv2.resize(fr[:, x0:x0 + cw], (27, 48), interpolation=cv2.INTER_AREA)
    bg = cv2.resize(sm, (OW, OH), interpolation=cv2.INTER_CUBIC)
    return cv2.convertScaleAbs(bg, alpha=0.5)


def _overlays(canvas: np.ndarray, t: float, face_box, track, title, cap_y: int, texts=(), text_y: int = 70) -> None:
    for a, b, (rgb, al) in texts:                         # acilis merak cumlesi + baglam (zamani verilen yazilar)
        if a <= t < b:
            _blend(canvas, rgb, al, (OW - al.shape[1]) // 2, text_y, min(1.0, (t - a) / 0.2 + 0.25, (b - t) / 0.25))
    if title is not None and t < 3.2:
        k = 1.0 if t < 2.7 else max(0.0, (3.2 - t) / 0.5)
        k *= min(1.0, t / 0.25 + 0.2)
        rgb, al = title
        _blend(canvas, rgb, al, (OW - al.shape[1]) // 2, 70, k)
    if track is not None:
        cap = track.at(t)
        if cap is not None:
            rgb, al = cap
            h = al.shape[0]
            y = cap_y - h // 2
            if face_box is not None:                    # yuzu kapatma: altyaziyi yuzun altina it
                fx, fy, fw, fh = face_box
                bottom = fy + fh * 0.75 + 40
                if y < bottom < OH - h - 120:
                    y = int(bottom)
            _blend(canvas, rgb, al, (OW - al.shape[1]) // 2, y)
