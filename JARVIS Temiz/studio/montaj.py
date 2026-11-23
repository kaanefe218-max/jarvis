"""Kurgu planindan 1080x1920 H.264 + AAC Shorts uretir (restorasyon / ASMR).

- Her kesit AYRI parca olarak kodlanir (`parcalar/`), parca anahtari kesit ayarlarinin ozetidir: bir kesit duzeltilince
  yalniz o parca yeniden uretilir; digerleri onbellekten gelir ("sorunlu sahne tek basina duzeltilebilir").
- Kadraj: fill (9:16 kirpma) | wide (4:5 pencere + bulanik zemin) | fit (tam kare). Kamera yolu yavas, tek yonlu, yumusak
  (smoothstep); ZOOM YOK, titreme/nabiz YOK. Gecis yok: dogrudan kesim (ses yumusak birlesir).
- Ekran yazisi yalniz kesitte `text` doluysa; buyuk (mobilde okunur), eylem kutusunun disindaki bantta, hafif belirir.
- Kaynak bitince sonuc kesidi son karesini kisa sure tutar (`tail_hold`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import captions, common, edit, sesmix

log = logging.getLogger("jarvis.studio.montaj")

OW, OH, FPS = edit.OW, edit.OH, edit.FPS
WIDE_H = 1350
RENDER_V = 3          # parca onbellegi surumu


# ---------------------------------------------------------------- kadraj

def _smooth(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def compose(cv2, fr: np.ndarray, layout: str, cx: float) -> np.ndarray:
    """Kaynak kare -> 1080x1920 tuval. cx: pencere merkezi (kaynak genisliginin orani)."""
    H0, W0 = fr.shape[:2]
    if layout == "fit":
        fh = int(round(OW * H0 / W0))
        bg = edit._bg(cv2, fr)
        y0 = (OH - fh) // 2 - 40
        bg[y0:y0 + fh] = cv2.resize(fr, (OW, fh), interpolation=cv2.INTER_AREA)
        return bg
    ar = 9 / 16 if layout == "fill" else 0.8
    cw = min(float(W0), H0 * ar)
    ch = cw / ar
    x0 = float(np.clip(cx * W0 - cw / 2, 0, W0 - cw))
    y0 = float(max(0.0, (H0 - ch) / 2))
    sc = OW / cw
    out_h = OH if layout == "fill" else WIDE_H
    M = np.float32([[sc, 0, -x0 * sc], [0, sc, -y0 * sc]])
    fg = cv2.warpAffine(fr, M, (OW, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if layout == "fill":
        return fg
    canvas = edit._bg(cv2, fr)
    top = (OH - WIDE_H) // 2
    canvas[top:top + WIDE_H] = fg
    return canvas


def _text_img(text: str, size: int = 92):
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    while True:
        font = captions._font(size)
        lines, cur = [], ""
        for w in text.split():
            trial = f"{cur} {w}".strip()
            if probe.textlength(trial, font=font) <= 900 or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= 2 or size <= 64:
            break
        size -= 6
    asc, desc = font.getmetrics()
    lh = asc + desc + 8
    W = int(max(probe.textlength(l, font=font) for l in lines)) + 50
    img = Image.new("RGBA", (W, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text(((W - d.textlength(l, font=font)) / 2, 20 + i * lh), l, font=font, fill=(255, 255, 255),
               stroke_width=8, stroke_fill=(0, 0, 0))
    a = np.asarray(img)
    return a[:, :, :3].astype(np.float32), a[:, :, 3:4].astype(np.float32) / 255.0


def text_y(clip: dict, th: int, H0: int, W0: int) -> Optional[int]:
    """Yazi icin eylem kutusuna binmeyen bant; yoksa None (yazi atlanir ve plana not dusulur)."""
    if clip.get("photo"):
        return 220
    by0, by1 = clip["box"][1], clip["box"][3]
    lay = clip["layout"]
    if lay == "wide":
        top = (OH - WIDE_H) // 2
        if top >= th + 60:
            return max(100, (top - th) // 2)
        y0, y1 = top + by0 * WIDE_H, top + by1 * WIDE_H
    elif lay == "fit":
        fh = OW * H0 / W0
        top = (OH - fh) // 2 - 40
        if top >= th + 80:
            return int(max(100, (top - th) // 2))
        y0, y1 = top + by0 * fh, top + by1 * fh
    else:
        y0, y1 = by0 * OH, by1 * OH
    for y in (200, 1380):
        if y + th < y0 - 40 or y > y1 + 40:
            return y
    return None


def _overlay(canvas: np.ndarray, layer, y: int, t: float, dur: float) -> None:
    rgb, al = layer
    k = min(1.0, t / 0.25, max(0.0, (dur - t) / 0.25))
    if k > 0:
        edit._blend(canvas, rgb, al, (OW - al.shape[1]) // 2, y, k)


# ---------------------------------------------------------------- parca

def seg_key(clip: dict, src_key: str, enc: str) -> str:
    keep = {k: clip.get(k) for k in ("s", "e", "layout", "cx0", "cx1", "tail_hold", "text", "photo", "box")}
    raw = json.dumps({"c": keep, "k": src_key, "e": enc, "v": RENDER_V}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:14]


def _encoder_args(ff: str) -> tuple[list[str], str]:
    if edit.nvenc_ok(ff):
        return (["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "21", "-b:v", "0",
                 "-maxrate", "12M", "-bufsize", "24M", "-profile:v", "high", "-g", "30"], "nvenc")
    return (["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-profile:v", "high", "-g", "30"], "x264")


def render_segment(video: Path, info: dict, clip: dict, out: Path, ff: str,
                   check: Callable[[], None] = lambda: None) -> dict:
    import cv2

    vcodec, enc_name = _encoder_args(ff)
    dur = clip["dur"]
    n = int(round(dur * FPS))
    hold = int(round(clip.get("tail_hold", 0.0) * FPS))
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OW}x{OH}", "-r", str(FPS),
           "-i", "-"] + vcodec + ["-pix_fmt", "yuv420p", "-an", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=common.NO_WINDOW)
    layer = None
    ty = None
    notes: list[str] = []
    if clip.get("text"):
        layer = _text_img(clip["text"])
        ty = text_y(clip, layer[1].shape[0], info["height"], info["width"])
        if ty is None:
            notes.append("ekran yazısı eylem alanını kapatacağı için atlandı")
            layer = None
    total = n + hold
    written = 0
    last = None
    try:
        if clip.get("photo"):
            img = cv2.imread(str(clip["photo"]))
            if img is None:
                raise RuntimeError("Fotoğraf okunamadı: " + str(clip["photo"]))
            base = compose(cv2, img, "fill", 0.5) if img.shape[1] / img.shape[0] > 0.6 else cv2.resize(img, (OW, OH))
            for i in range(total):
                cv = base.copy() if layer is not None else base
                if layer is not None:
                    _overlay(cv, layer, ty, i / FPS, total / FPS)
                proc.stdin.write(cv.tobytes())  # type: ignore[union-attr]
                written += 1
        else:
            gen = edit.decode(ff, video, clip["s"], dur + 0.2, info["width"], info["height"], FPS)
            for i, fr in enumerate(gen):
                if i >= n:
                    gen.close()                      # ffmpeg'i hemen birak
                    break
                u = _smooth(i / max(1, n - 1))
                cx = clip["cx0"] + (clip["cx1"] - clip["cx0"]) * u
                cv = compose(cv2, fr, clip["layout"], cx)
                if layer is not None:
                    _overlay(cv, layer, ty, i / FPS, total / FPS)
                proc.stdin.write(cv.tobytes())  # type: ignore[union-attr]
                last = cv
                written += 1
                if i % 30 == 0:
                    check()
            while written < total and last is not None:     # kaynak erken bitti ya da sonuc kuyrugu: son kareyi tut
                cv = last
                if layer is not None:
                    cv = last.copy()
                    _overlay(cv, layer, ty, written / FPS, total / FPS)
                proc.stdin.write(cv.tobytes())  # type: ignore[union-attr]
                written += 1
        proc.stdin.close()  # type: ignore[union-attr]
        err = proc.stderr.read().decode("utf-8", "replace")  # type: ignore[union-attr]
        if proc.wait(timeout=300) != 0 or not out.is_file():
            raise RuntimeError("Parça kodlanamadı: " + err[-250:])
    except BaseException:
        try:
            proc.kill()
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            pass
        out.unlink(missing_ok=True)
        raise
    if written < total * 0.9:
        notes.append(f"kaynak beklenenden kısa: {written}/{total} kare")
    return {"frames": written, "expected": total, "encoder": enc_name, "notes": notes}


# ---------------------------------------------------------------- tum video

def _mux(ff: str, video_only: Path, audio: Optional[Path], out: Path) -> None:
    cmd = [ff, "-y", "-v", "error", "-i", str(video_only)]
    if audio is not None:
        cmd += ["-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-ar", "48000", "-shortest"]
    else:
        cmd += ["-c:v", "copy"]
    cmd += ["-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, creationflags=common.NO_WINDOW)
    if r.returncode != 0 or not out.is_file():
        raise RuntimeError("Birleştirme başarısız: " + r.stderr.decode("utf-8", "replace")[-250:])


def render(video: Path, info: dict, plan: dict, out_dir: Path, src_key: str, version: str = "asmr",
           voice_wav: Optional[Path] = None, progress: Optional[common.Progress] = None, name: str = "") -> dict:
    """plan['clips'] (enabled olanlar) -> out_dir/<name>.mp4. version: asmr | anlatim."""
    ff = common.find_ffmpeg()
    prog = progress or common.Progress()
    out_dir.mkdir(parents=True, exist_ok=True)
    parts_dir = out_dir / "parcalar"
    parts_dir.mkdir(exist_ok=True)
    clips = [c for c in plan["clips"] if c.get("enabled", True)]
    if not clips:
        raise RuntimeError("Kurgu planında kesit yok.")
    _, enc_name = _encoder_args(ff)
    seg_files: list[Path] = []
    reports = []
    t_out = 0.0
    for k, c in enumerate(clips):
        prog.set(f"Kesit {k + 1}/{len(clips)} hazırlanıyor", 10 + 70 * k / len(clips))
        f = parts_dir / f"{seg_key(c, src_key, enc_name)}.mp4"
        reused = f.is_file() and f.stat().st_size > 2000
        if not reused:
            r = render_segment(video, info, c, f, ff, prog.check)
        else:
            r = {"frames": None, "expected": None, "encoder": enc_name, "notes": []}
        c["out_t0"] = round(t_out, 3)
        t_out += c["dur"] + c.get("tail_hold", 0.0)
        c["out_t1"] = round(t_out, 3)
        reports.append({"id": c["id"], "reused": reused, **r})
        seg_files.append(f)
    total = t_out
    lst = out_dir / "parcalar" / "liste.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in seg_files), encoding="utf-8")
    vo = out_dir / "_video.tmp.mp4"
    prog.set("kesitler birleştiriliyor", 82)
    r = subprocess.run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(vo)],
                       capture_output=True, creationflags=common.NO_WINDOW)
    if r.returncode != 0 or not vo.is_file():
        raise RuntimeError("Kesitler birleştirilemedi: " + r.stderr.decode("utf-8", "replace")[-250:])
    # ses
    audio_path: Optional[Path] = None
    arep: dict = {}
    src_silent = (not info.get("has_audio")) or bool(plan.get("source_silent"))
    if not (src_silent and voice_wav is None):
        prog.set("ses işleniyor (ani sesler, kesim tıkları, seviye)", 86)
        bed, arep = sesmix.build_asmr(video, clips, total, ff, source_silent=src_silent)
        if voice_wav is not None:
            voice = sesmix.load_voice(voice_wav, ff)
            bed, vrep = sesmix.add_voice(bed, voice)
            arep["narration"] = vrep
        bed, mrep = sesmix.master(bed, tmp=out_dir / "_master.tmp.wav", ffmpeg=ff)
        arep["master"] = mrep
        audio_path = out_dir / "_ses.tmp.wav"
        sesmix.write_wav(bed, audio_path)
    else:
        arep = {"note": "kaynak sessiz: çıktıda ses kanalı yok"}
    final = out_dir / ((name or ("short_anlatim" if version == "anlatim" else "short_asmr")) + ".mp4")
    prog.set("dosya yazılıyor", 94)
    _mux(ff, vo, audio_path, final)
    for p in (vo, audio_path):
        if p is not None:
            p.unlink(missing_ok=True)
    return {"file": str(final), "duration": round(total, 2), "segments": reports, "audio": arep, "version": version,
            "encoder": enc_name}
