"""YouTube linkinden dikey Shorts klipleri: indir -> dokum -> en cok izlenecek anlari sec -> kirp -> altyazili 1080x1920.

JARVIS'e "su linkten shorts hazirla" denince make_shorts aracini cagirir. Is arka planda calisir; bitince
Masaustu\\JARVIS Shorts\\<tarih> - <baslik>\\ klasoru acilir:
  klip1.mp4, klip2.mp4 ... (1080x1920, altyazili) | metin.txt (basliklar, aciklamalar, kaynak linki)
Indirilen kaynak video islem bitince silinir. Yalnizca kendi videolarin ya da kullanma hakkin olan
icerikler icin kullan; kaynak link metin.txt'ye yazilir.
Dokum/altyazi: YouTube'un kendi altyazilari (yt-dlp). Secim: Gemini metin modeli (reels.llm).
Kirpma ve kodlama: ffmpeg (imageio-ffmpeg) + Pillow altyazi katmani.
"""
from __future__ import annotations

import bisect
import datetime as dt
import glob
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Optional

import reels

log = logging.getLogger("jarvis.shorts")

W, H, FPS = reels.W, reels.H, reels.FPS
CLIP_MIN, CLIP_MAX = 20.0, 55.0          # Shorts 60 sn'yi asmamali
MAX_SOURCE_SEC = 90 * 60                 # cok uzun videolari reddet
ACCENT = reels.THEMES["makara"][0]

_lock = threading.RLock()
_cancel = threading.Event()
JOB: dict[str, Any] = {}


class Cancelled(Exception):
    pass


def _root() -> Path:
    root = reels.shorts_root().parent / "shorts"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _check_cancel() -> None:
    if _cancel.is_set():
        raise Cancelled()


def _stage(stage: str, **kw: Any) -> None:
    _check_cancel()
    with _lock:
        JOB.update(stage=stage, **kw)


def busy() -> bool:
    with _lock:
        return bool(JOB) and not JOB.get("done")


# ================================================================ yt-dlp: bilgi, indirme, dokum

def _fetch_info(url: str) -> dict:
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False) or {}


def _download(url: str, folder: Path, ffmpeg: str) -> Path:
    import yt_dlp

    opts = {
        "format": "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/b[height<=720]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(folder / "kaynak.%(ext)s"),
        "quiet": True, "no_warnings": True, "noplaylist": True, "retries": 3,
        "ffmpeg_location": ffmpeg,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    cands = [Path(p) for p in glob.glob(str(folder / "kaynak.*"))
             if not p.endswith((".part", ".ytdl"))]
    if not cands:
        raise RuntimeError("Video indirilemedi.")
    return max(cands, key=lambda p: p.stat().st_size)


_PREF_LANGS = ["tr", "tr-TR", "tr-orig", "en", "en-US", "en-GB"]


def _transcript(info: dict) -> list[tuple[float, float, str]]:
    """(baslangic_sn, sure_sn, metin) listesi. Manuel altyazi, yoksa otomatik altyazi."""
    for key in ("subtitles", "automatic_captions"):
        tracks = info.get(key) or {}
        for lang in _PREF_LANGS + sorted(tracks):
            fmts = [f for f in tracks.get(lang) or [] if f.get("ext") == "json3" and f.get("url")]
            if not fmts:
                continue
            try:
                with urllib.request.urlopen(fmts[0]["url"], timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8", "replace"))
            except Exception as exc:  # noqa: BLE001
                log.info("altyazi alinamadi (%s): %s", lang, exc)
                continue
            cues: list[tuple[float, float, str]] = []
            prev = ""
            for ev in data.get("events") or []:
                if "segs" not in ev:
                    continue
                text = re.sub(r"\s+", " ", "".join(s.get("utf8", "") for s in ev["segs"])).strip()
                if not text or text == prev:
                    continue
                prev = text
                cues.append((ev.get("tStartMs", 0) / 1000.0, ev.get("dDurationMs", 0) / 1000.0, text))
            if cues:
                log.info("dokum: %s/%s, %d satir", key, lang, len(cues))
                return cues
    return []


# ================================================================ secim (Gemini)

def _pick_prompt(title: str, desc: str, duration: float, cues: list, clips: int) -> str:
    buckets: dict[int, list[str]] = {}
    for start, _dur, text in cues:
        buckets.setdefault(int(start // 15), []).append(text)
    lines = []
    for k in sorted(buckets):
        mm, ss = divmod(k * 15, 60)
        lines.append(f"[{mm:02d}:{ss:02d}] " + " ".join(buckets[k]))
    dump = "\n".join(lines)[:60000] or "(Dokum yok; sadece baslik ve aciklamaya gore sec.)"
    return f"""Sen viral YouTube Shorts kurgucususun. Asagida bir videonun baslik, aciklama ve zaman damgali dokumu var.
VIDEO SURESI: {int(duration)} saniye.

GOREV: Izlenme olasiligi en yuksek {clips} kisa klip sec. Her klip:
- {int(CLIP_MIN)} ile {int(CLIP_MAX)} saniye arasi olsun
- ilk 3 saniyede izleyiciyi durduran bir an (soru, sok, espri, heyecanli an, net bir iddia) ile baslasin
- komik, heyecan verici, saskinlik yaratan, duygusal ya da cok bilgilendirici anlar olsun
- tek basina anlasilir olsun; cumle ortasinda kesilmesin
- birbiriyle cakismasin

SADECE asagidaki JSON'u yaz, baska hicbir sey yazma:
{{"klipler": [{{"baslangic": 12.5, "bitis": 45.0, "puan": 8, "baslik": "en fazla 60 karakter", "neden": "kisa aciklama"}}]}}

BASLIK: {title}
ACIKLAMA: {desc[:800]}
DOKUM:
{dump}
"""


def pick_clips(title: str, desc: str, duration: float, cues: list, clips: int) -> list[dict]:
    raw = reels.llm(_pick_prompt(title, desc, duration, cues, clips), 0.7)
    obj = reels._extract_json(raw) or {}
    found = []
    for k in obj.get("klipler") or []:
        try:
            s = float(k.get("baslangic", 0))
            e = float(k.get("bitis", 0))
        except (TypeError, ValueError):
            continue
        s = max(0.0, s)
        e = min(duration, max(e, s + CLIP_MIN))
        e = min(e, s + CLIP_MAX)
        if e - s < 15:
            continue
        found.append({"start": s, "end": e, "score": float(k.get("puan") or 0),
                      "title": reels._clean_line(str(k.get("baslik") or ""))[:60] or title[:60],
                      "reason": reels._clean_line(str(k.get("neden") or ""))})
    if not found:
        raise RuntimeError("Dil modeli uygun klip bulamadı.")
    found.sort(key=lambda c: c["score"], reverse=True)
    chosen: list[dict] = []
    for c in found:
        if all(c["end"] <= o["start"] or c["start"] >= o["end"] for o in chosen):
            chosen.append(c)
        if len(chosen) >= clips:
            break
    return chosen


# ================================================================ kirpma + altyazili kodlama

_FILTER = ("[0:v]fps=30,split=2[a][b];"
           "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:6[bg];"
           "[b]scale=1080:-2[fg];"
           "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=rgb24[v]")


def _captions(cues: list, start: float, end: float) -> list[dict]:
    dur = end - start
    out: list[dict] = []
    for cs, cd, text in cues:
        if cs + cd < start or cs > end:
            continue
        rel = max(0.0, cs - start)
        span = min(max(cd, 0.3), dur - rel)
        if span <= 0:
            continue
        out += reels.caption_chunks(text, rel, span)
    caps = []
    for c in out:
        if c["end"] <= 0 or c["start"] >= dur or not c["text"]:
            continue
        img = reels._text_block(reels._tr_upper(c["text"]), 96, W - 140, (255, 255, 255),
                                accent=ACCENT, stroke_w=11, max_lines=3)
        caps.append({"start": c["start"], "end": min(c["end"], dur), "img": img})
    return caps


def _header_img(text: str):
    return reels._text_block(reels._tr_upper(text), 64, W - 200, (255, 255, 255),
                             accent=ACCENT, stroke_w=7, max_lines=2)


def render_clip(src: Path, start: float, end: float, ffmpeg: str, cues: list, headline: str, out: Path) -> None:
    from PIL import Image

    dur = end - start
    caps = _captions(cues, start, end)
    starts = [c["start"] for c in caps]
    head = _header_img(headline)
    dec = subprocess.Popen(
        [ffmpeg, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
         "-filter_complex", _FILTER, "-map", "[v]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    enc = subprocess.Popen(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
         "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    frame_bytes = W * H * 3
    total_frames = int(dur * FPS)
    k = 0
    try:
        for f in range(total_frames):
            if f % 30 == 0:
                _stage("klip kodlanıyor", progress=int(100 * f / max(1, total_frames)))
            raw = dec.stdout.read(frame_bytes)  # type: ignore[union-attr]
            if len(raw) < frame_bytes:
                break
            img = Image.frombytes("RGB", (W, H), raw)
            t = f / FPS
            img.paste(head, ((W - head.width) // 2, 170), head)
            while k < len(caps) - 1 and caps[k]["end"] < t:
                k += 1
            if caps and caps[k]["start"] <= t < caps[k]["end"] + 0.2:
                c = caps[k]["img"]
                img.paste(c, ((W - c.width) // 2, 1420 - c.height // 2), c)
            enc.stdin.write(img.tobytes())  # type: ignore[union-attr]
        enc.stdin.close()  # type: ignore[union-attr]
        enc_err = enc.stderr.read().decode("utf-8", "replace")  # type: ignore[union-attr]
        if enc.wait(timeout=300) != 0 or not out.is_file():
            raise RuntimeError("ffmpeg klibi kodlayamadı: " + enc_err[-300:])
    except BaseException:
        for p in (enc, dec):
            try:
                p.kill()
            except Exception:  # noqa: BLE001
                pass
        out.unlink(missing_ok=True)
        raise
    finally:
        try:
            dec.kill()
        except Exception:  # noqa: BLE001
            pass


# ================================================================ is akisi

def _safe(text: str) -> str:
    return reels._safe_name(text)


def run_job(url: str, clips: int) -> dict:
    ffmpeg = reels.find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg bulunamadı.")
    _stage("video bilgisi alınıyor", progress=0)
    info = _fetch_info(url)
    title = str(info.get("title") or "video")
    duration = float(info.get("duration") or 0)
    if duration <= 0:
        raise RuntimeError("Videonun süresini alamadım; canlı yayın ya da özel video olabilir.")
    if duration > MAX_SOURCE_SEC:
        raise RuntimeError("Video 90 dakikadan uzun; daha kısa bir video dene.")
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = _root() / f"{stamp} - {_safe(title)}"
    folder.mkdir(parents=True, exist_ok=True)

    _stage("video indiriliyor", folder=str(folder), progress=0)
    src = _download(url, folder, ffmpeg)
    _check_cancel()

    _stage("altyazı okunuyor")
    cues = _transcript(info)
    notes = []
    if not cues:
        notes.append("Altyazı bulunamadı; klipler yalnızca başlığa göre seçildi, altyazı eklenmedi.")

    _stage("en çok izlenecek anlar seçiliyor")
    picks = pick_clips(title, str(info.get("description") or ""), duration, cues, max(1, min(3, clips)))

    outs = []
    for i, p in enumerate(picks, 1):
        _stage(f"klip {i}/{len(picks)} hazırlanıyor", progress=int(100 * (i - 1) / len(picks)))
        out = folder / f"klip{i}.mp4"
        render_clip(src, p["start"], p["end"], ffmpeg, cues, p["title"], out)
        outs.append((out, p))
    src.unlink(missing_ok=True)

    lines = [f"KAYNAK VİDEO: {title}", f"KAYNAK LİNK: {url}",
             "Not: Kaynak videonun haklarını kendin taşımıyorsan yayınlamadan önce izin al.", ""]
    for i, (out, p) in enumerate(outs, 1):
        lines += [f"--- KLİP {i}: {p['title']} ({p['start']:.0f}-{p['end']:.0f} sn, puan {p['score']:.0f})",
                  f"Neden: {p['reason']}", f"Dosya: {out.name}", ""]
    (folder / "metin.txt").write_text("\n".join(lines), encoding="utf-8")
    return {"folder": folder, "clips": [o for o, _ in outs], "notes": notes, "title": title}


def _worker(url: str, clips: int) -> None:
    try:
        res = run_job(url, clips)
        msg = f"{len(res['clips'])} Shorts klibin hazır: {res['title'][:60]}. JARVIS Shorts klasöründe."
        if res["notes"]:
            msg += " " + " ".join(res["notes"])
        with _lock:
            JOB.update(stage="bitti", progress=100, done=True, message=msg, folder=str(res["folder"]))
        reels._open_path(Path(res["folder"]))
        reels._notify(msg)
    except Cancelled:
        with _lock:
            JOB.update(stage="iptal edildi", done=True, message="Shorts işi iptal edildi.")
    except Exception as exc:  # noqa: BLE001
        log.exception("shorts isi basarisiz")
        msg = f"Shorts hazırlanamadı: {exc}"
        with _lock:
            JOB.update(stage="hata", done=True, message=msg)
        reels._notify(msg)


# ================================================================ yerel video dosyasi (kendi cekimin)

_VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")


def _probe_duration(ffmpeg: str, path: Path) -> float:
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
    if not m:
        raise RuntimeError("Videonun süresini okuyamadım.")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def _audio_energy(ffmpeg: str, path: Path) -> list[float]:
    """Saniye basina ses seviyesi (RMS). Ses yoksa bos liste."""
    import numpy as np

    r = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                        "-f", "s16le", "-"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not r.stdout:
        return []
    a = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)
    n = len(a) // 8000
    if n == 0:
        return []
    return [float(v) for v in np.sqrt((a[:n * 8000].reshape(n, 8000) ** 2).mean(axis=1))]


def pick_windows(energy: list[float], duration: float, clips: int, length: float = 40.0) -> list[tuple]:
    """En hareketli, birbiriyle cakismayan pencereler. Ses yoksa esit aralikli."""
    total = int(duration)
    L = min(length, duration)
    if L < 15 or clips <= 1:
        return [(0.0, duration, 0.0)]
    starts_max = max(0.0, duration - L)
    if not energy:
        return [(round(i * starts_max / (clips - 1), 2), round(i * starts_max / (clips - 1) + L, 2), 0.0)
                for i in range(clips)]
    # Video esit parcalara bolunur; her parcada en hareketli pencere secilir (cakisma olmaz).
    part = duration / clips
    L = min(L, part)
    chosen: list[tuple] = []
    for k in range(clips):
        lo = k * part
        hi = max(lo, min(duration - L, (k + 1) * part - L))
        best, best_s = -1.0, lo
        for s in range(int(lo), int(hi) + 1):
            seg = energy[s:s + int(L)]
            if seg and sum(seg) / len(seg) > best:
                best, best_s = sum(seg) / len(seg), float(s)
        chosen.append((best_s, min(duration, best_s + L), max(best, 0.0)))
    return chosen


def run_file_job(path: Path, clips: int) -> dict:
    ffmpeg = reels.find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg bulunamadı.")
    _stage("video okunuyor", progress=0)
    duration = _probe_duration(ffmpeg, path)
    if duration > MAX_SOURCE_SEC:
        raise RuntimeError("Video 90 dakikadan uzun; daha kısa bir kayıt dene.")
    energy = _audio_energy(ffmpeg, path)
    wins = pick_windows(energy, duration, clips)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = _root() / f"{stamp} - {_safe(path.stem)}"
    folder.mkdir(parents=True, exist_ok=True)
    outs = []
    for i, (s, e, score) in enumerate(wins, 1):
        _stage(f"klip {i}/{len(wins)} hazırlanıyor", progress=int(100 * (i - 1) / len(wins)))
        out = folder / f"klip{i}.mp4"
        render_clip(path, s, e, ffmpeg, [], f"{path.stem} - {i}", out)
        outs.append((out, s, e, score))
    lines = [f"KAYNAK DOSYA: {path}", "Not: Konuşma metni yok; klipler ses yoğunluğuna göre seçildi, altyazı eklenmedi.", ""]
    for i, (out, s, e, score) in enumerate(outs, 1):
        lines += [f"--- KLİP {i} ({s:.0f}-{e:.0f} sn)", f"Dosya: {out.name}", ""]
    (folder / "metin.txt").write_text("\n".join(lines), encoding="utf-8")
    return {"folder": folder, "clips": [o[0] for o in outs], "notes": [], "title": path.stem}


def _file_worker(path: Path, clips: int) -> None:
    try:
        res = run_file_job(path, clips)
        msg = f"{len(res['clips'])} Shorts seçeneğin hazır: {res['title'][:60]}. Masaüstündeki shorts klasöründe."
        with _lock:
            JOB.update(stage="bitti", progress=100, done=True, message=msg, folder=str(res["folder"]))
        reels._open_path(Path(res["folder"]))
        reels._notify(msg)
    except Cancelled:
        with _lock:
            JOB.update(stage="iptal edildi", done=True, message="Shorts işi iptal edildi.")
    except Exception as exc:  # noqa: BLE001
        log.exception("yerel shorts isi basarisiz")
        msg = f"Shorts hazırlanamadı: {exc}"
        with _lock:
            JOB.update(stage="hata", done=True, message=msg)
        reels._notify(msg)


def start_file(path: str = "", clips: int = 3, **_) -> str:
    p = Path((path or "").strip().strip('"'))
    if not p.is_absolute():
        p = reels.shorts_root().parent / p  # Masaüstü'ne göre dene
    if not p.is_file() or p.suffix.lower() not in _VIDEO_EXT:
        return "Video dosyasını bulamadım. Kullanıcıdan dosyanın tam yolunu ya da adını iste."
    try:
        clips = max(1, min(3, int(clips or 3)))
    except (TypeError, ValueError):
        clips = 3
    with _lock:
        if busy():
            return f"Şu an bir Shorts işi sürüyor ({JOB.get('stage')}). Bitince yenisine geçerim."
        _cancel.clear()
        JOB.clear()
        JOB.update(url=str(p), stage="başlıyor", progress=0, started=time.time(), done=False)
    threading.Thread(target=_file_worker, args=(p, clips), daemon=True, name="jarvis-shorts-file").start()
    return (f"Tamam, videonu tarıyorum ve en hareketli {clips} bölümü kırpıyorum. "
            "Birkaç dakika sürebilir, bitince haber vereceğim.")


_URL_RE = re.compile(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", re.I)


def _clipboard_text() -> str:
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                           capture_output=True, text=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def start(url: str = "", clips: int = 2, **_) -> str:
    url = (url or "").strip()
    if not url or url.lower() in ("pano", "panodaki", "clipboard", "panodaki link"):
        url = _clipboard_text().splitlines()[0].strip() if _clipboard_text() else ""
    if not _URL_RE.match(url):
        return "Bu bir YouTube linki gibi görünmüyor. Kullanıcıdan tam YouTube linkini iste."
    try:
        clips = int(clips or 2)
    except (TypeError, ValueError):
        clips = 2
    with _lock:
        if busy():
            return f"Şu an bir Shorts işi sürüyor ({JOB.get('stage')}). Bitince yenisine geçerim."
        _cancel.clear()
        JOB.clear()
        JOB.update(url=url, stage="başlıyor", progress=0, started=time.time(), done=False)
    threading.Thread(target=_worker, args=(url, clips), daemon=True, name="jarvis-shorts-yt").start()
    return (f"Tamam, linki indirip en çok izlenecek {max(1, min(3, clips))} anı kırpıyorum. "
            "Birkaç dakika sürebilir, bitince haber vereceğim.")


def status_text(**_) -> str:
    with _lock:
        if not JOB:
            return "Şu an hazırlanan bir Shorts işi yok."
        if JOB.get("done"):
            return JOB.get("message", "Son Shorts işi bitti.")
        p = JOB.get("progress")
        return f"Shorts işi: {JOB.get('stage')}" + (f", yüzde {p}." if p else ".")


def cancel(**_) -> str:
    if not busy():
        return "İptal edilecek bir Shorts işi yok."
    _cancel.set()
    return "Shorts işini iptal ediyorum."


DECLARATIONS = [
    {"name": "make_shorts",
     "description": ("(ESKI BASIT SURUM; AI Shorts Studio varken studio_make tercih et.) Bir YouTube videosundan en komik, heyecanli ya da izlenme potansiyeli yuksek anlari secip "
                     "dikey Shorts klipleri hazirlar. Kullanici bir YouTube linki verip shorts/klip/kisa video "
                     "istediginde kullan. Sadece kullanicinin kendi videolari ya da kullanma hakki olan icerikler "
                     "icin. Is arka planda birkac dakika surer; sen 'hazirlamaya basladim' de."),
     "parameters": {"type": "OBJECT", "properties": {
         "url": {"type": "STRING", "description": ("YouTube video linki. Kullanici linki panoya kopyaladigini "
                                                   "soylerse ya da link soyleyemiyorsa 'pano' yaz.")},
         "clips": {"type": "INTEGER", "description": "Kac klip (1-3, varsayilan 2)"}},
         "required": ["url"]}},
    {"name": "shorts_status",
     "description": "Shorts klip hazirlama isinin durumunu soyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "shorts_cancel",
     "description": "Hazirlanmakta olan Shorts isini iptal eder.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]

DECLARATIONS.append(
    {"name": "make_shorts_from_file",
     "description": ("(ESKI BASIT SURUM; AI Shorts Studio varken studio_make tercih et.) Kullanicinin kendi cektigi bir video dosyasindan (masaustunde ya da verilen yolda) dikey Shorts "
                     "secenekleri hazirlar. Kullanici 'su videoyu shorts yap', 'cektigim videodan klip cikar' "
                     "dediginde kullan. Varsayilan 3 secenek uretir; kullanici secer."),
     "parameters": {"type": "OBJECT", "properties": {
         "path": {"type": "STRING", "description": "Video dosyasinin tam yolu ya da Masaustu'ndeki dosya adi"},
         "clips": {"type": "INTEGER", "description": "Kac secenek (1-3, varsayilan 3)"}},
         "required": ["path"]}})

HANDLERS = {"make_shorts": start, "shorts_status": status_text, "shorts_cancel": cancel,
            "make_shorts_from_file": start_file}
