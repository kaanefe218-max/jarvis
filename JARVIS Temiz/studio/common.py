"""Ortak yardimcilar: yollar, ffmpeg, CUDA DLL yolu, onbellek, iptal/ilerleme."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("jarvis.studio")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
CACHE_DIR = APP_DIR / "studio_cache"
# Pencere acma + dusuk oncelik (BELOW_NORMAL): agir ffmpeg isleri JARVIS'in ses akisini bogmasin
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) | 0x00004000
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")


class Cancelled(Exception):
    pass


class Progress:
    """Is ilerlemesi + iptal. Arayuz ve sesli komutlar bunu okur."""

    def __init__(self, cb: Optional[Callable[[str, float], None]] = None) -> None:
        self.cb = cb
        self.cancel_event = threading.Event()
        self.stage = ""
        self.pct = 0.0

    def set(self, stage: str, pct: float | None = None) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()
        self.stage = stage
        if pct is not None:
            self.pct = max(0.0, min(100.0, pct))
        if self.cb:
            try:
                self.cb(self.stage, self.pct)
            except Exception:  # noqa: BLE001
                pass

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()


def find_ffmpeg() -> str:
    exe = os.environ.get("JARVIS_FFMPEG")
    if exe and os.path.isfile(exe):
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        pass
    from shutil import which

    exe = which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg bulunamadı.")
    return exe


_dll_done = False


def setup_cuda_dlls() -> None:
    """pip ile kurulan nvidia-cublas/cudnn DLL klasorlerini yukleme yoluna ekler (Windows)."""
    global _dll_done
    if _dll_done or sys.platform != "win32":
        return
    _dll_done = True
    dirs: list[str] = []
    for base in list(sys.path):
        nv = Path(base) / "nvidia"
        if nv.is_dir():
            dirs += [str(p) for p in nv.glob("*/bin") if p.is_dir()]
    for d in dict.fromkeys(dirs):
        try:
            os.add_dll_directory(d)
        except Exception:  # noqa: BLE001
            pass
    if dirs:
        os.environ["PATH"] = os.pathsep.join(dict.fromkeys(dirs)) + os.pathsep + os.environ.get("PATH", "")


def has_cuda() -> bool:
    try:
        setup_cuda_dlls()
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def video_key(path: Path) -> str:
    """Dosyanin kimligi: ad + boyut + degisim zamani + ilk 1 MB'in ozeti. Onbellek anahtari."""
    st = path.stat()
    h = hashlib.sha1(f"{path.name}|{st.st_size}|{int(st.st_mtime)}".encode())
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
    return h.hexdigest()[:16]


def cache_path(key: str, name: str) -> Path:
    d = CACHE_DIR / key
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def cache_load(key: str, name: str) -> Any:
    p = cache_path(key, name)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def cache_save(key: str, name: str, data: Any) -> None:
    p = cache_path(key, name)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def probe(ffmpeg: str, path: Path) -> dict:
    """Sure, cozunurluk, fps, ses var mi."""
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       creationflags=NO_WINDOW)
    err = r.stderr or ""
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if not m:
        raise RuntimeError("Videonun süresini okuyamadım.")
    dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    wh = re.search(r"Video:.*?, (\d{2,5})x(\d{2,5})", err)
    fps = re.search(r"(\d+(?:\.\d+)?) fps", err)
    return {"duration": dur, "width": int(wh[1]) if wh else 0, "height": int(wh[2]) if wh else 0,
            "fps": float(fps[1]) if fps else 30.0, "has_audio": "Audio:" in err}


def load_wav_f32(path: Path):
    """16-bit mono WAV -> float32 dizi (-1..1)."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def extract_audio(ffmpeg: str, path: Path, out: Path, sr: int = 16000) -> Path:
    """16 kHz mono WAV (konusma tanima ve ses analizi icin)."""
    if out.is_file() and out.stat().st_size > 1000:
        return out
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
           "-c:a", "pcm_s16le", str(out)]
    r = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW)
    if r.returncode != 0 or not out.is_file():
        raise RuntimeError("Ses çıkarılamadı: " + r.stderr.decode("utf-8", "replace")[-200:])
    return out
