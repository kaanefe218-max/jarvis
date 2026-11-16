"""Ses ve goruntu sinyalleri (saniye basina). Sonuc video basina onbellege yazilir.

Ses  : rms (dB), pitch (ses tonu degisimi, yarim ton std), flat (genis bant gurultu = kahkaha/alkis benzeri),
       cent (spektral merkez).
Goruntu: motion (kareler arasi fark), faces (yuz sayisi), area (en buyuk yuzun kare orani),
         cx (en buyuk yuzun yatay konumu 0-1), cuts (sahne kesim zamanlari).
Goruntu ffmpeg ile 2 kare/sn okunur (bellek sabit), sureye gore dogrusal calisir.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np

from . import common, vision

log = logging.getLogger("jarvis.studio.signals")

SR = 16000
VW, VH = 480, 270     # analiz karesi
VFPS = 2.0


# ---------------------------------------------------------------- ses

def audio_features(wav: Path, n_sec: int, progress: Optional[common.Progress] = None) -> dict:
    import wave

    rms = np.zeros(n_sec, np.float32)
    pitch = np.zeros(n_sec, np.float32)
    flat = np.zeros(n_sec, np.float32)
    cent = np.zeros(n_sec, np.float32)
    win = np.hanning(1024).astype(np.float32)
    freqs = np.fft.rfftfreq(1024, 1 / SR).astype(np.float32)
    band = (freqs >= 300) & (freqs <= 6000)
    lag_lo, lag_hi = int(SR / 400), int(SR / 70)
    with wave.open(str(wav), "rb") as w:
        block = 20  # saniye
        for t0 in range(0, n_sec, block):
            if progress and (t0 // block) % 10 == 0:
                progress.check()
            raw = w.readframes(SR * block)
            if not raw:
                break
            x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
            secs = len(x) // SR
            if secs == 0:
                break
            x = x[: secs * SR].reshape(secs, SR)
            rms[t0:t0 + secs] = 20 * np.log10(np.sqrt((x ** 2).mean(axis=1)) + 1e-6)
            # 1024'luk cerceveler, hop 320 (20 ms) -> saniyede 50 cerceve
            idx = np.arange(0, SR - 1024, 320)[:48]
            fr = x[:, idx[:, None] + np.arange(1024)[None, :]]            # (secs, 48, 1024)
            fr = fr - fr.mean(axis=2, keepdims=True)
            spec = np.fft.rfft(fr * win, axis=2)
            mag = np.abs(spec) + 1e-9
            # spektral duzluk (300-6000 Hz) ve merkez
            m = mag[:, :, band]
            flat_f = np.exp(np.log(m).mean(axis=2)) / m.mean(axis=2)
            flat[t0:t0 + secs] = flat_f.mean(axis=1)
            cent_f = (mag * freqs).sum(axis=2) / mag.sum(axis=2)
            cent[t0:t0 + secs] = cent_f.mean(axis=1)
            # ton: otokorelasyon (Wiener-Khinchin)
            ac = np.fft.irfft(mag ** 2, axis=2)[:, :, : lag_hi + 1]
            ac0 = ac[:, :, 0] + 1e-9
            seg = ac[:, :, lag_lo:lag_hi + 1]
            pk = seg.argmax(axis=2)
            val = np.take_along_axis(seg, pk[:, :, None], axis=2)[:, :, 0] / ac0
            f0 = SR / (pk + lag_lo)
            energy = np.sqrt((fr ** 2).mean(axis=2))
            voiced = (val > 0.45) & (energy > 0.01)
            semis = 12 * np.log2(np.where(voiced, f0, 100.0))
            for s in range(secs):
                v = voiced[s]
                if v.sum() >= 8:
                    pitch[t0 + s] = float(np.std(semis[s][v]))
    return {"rms": rms, "pitch": pitch, "flat": flat, "cent": cent}


# ---------------------------------------------------------------- goruntu

def video_features(ffmpeg: str, video: Path, n_sec: int, progress: Optional[common.Progress] = None) -> dict:
    motion = np.zeros(n_sec, np.float32)
    faces = np.zeros(n_sec, np.float32)
    area = np.zeros(n_sec, np.float32)
    cx = np.full(n_sec, 0.5, np.float32)
    cuts: list[float] = []
    det = vision.FaceDetector()
    fb = VW * VH * 3
    proc = None
    first = b""
    # GPU kod cozme (NVDEC) ~2x hizlidir; olmazsa d3d11va, o da olmazsa yazilim
    for hw in (["-hwaccel", "cuda"], ["-hwaccel", "d3d11va"], []):
        cmd = [ffmpeg, "-v", "error"] + hw + ["-i", str(video), "-an", "-vf",
                                              f"fps={VFPS},scale={VW}:{VH}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=common.NO_WINDOW)
        first = proc.stdout.read(fb)  # type: ignore[union-attr]
        if len(first) == fb:
            log.info("goruntu cozme: %s", hw[1] if hw else "yazilim")
            break
        proc.kill()
    prev = None
    diffs: list[float] = []
    i = 0
    try:
        while True:
            raw = first if i == 0 else proc.stdout.read(fb)  # type: ignore[union-attr]
            if len(raw) < fb:
                break
            fr = np.frombuffer(raw, np.uint8).reshape(VH, VW, 3)
            t = i / VFPS
            sec = min(n_sec - 1, int(t))
            small = fr[::3, ::3].mean(axis=2)
            d = 0.0
            if prev is not None:
                d = float(np.abs(small - prev).mean())
                if d > 28 and (not diffs or d > 3.5 * float(np.median(diffs[-20:]) + 1.0)):
                    cuts.append(round(t, 2))
                diffs.append(d)
                motion[sec] = max(motion[sec], d)
            prev = small
            fl = det.detect(fr)
            fl = [f for f in fl if f["s"] >= 0.7]
            if fl:
                faces[sec] = max(faces[sec], len(fl))
                a = fl[0]["w"] * fl[0]["h"] / (VW * VH)
                if a >= area[sec]:
                    area[sec] = a
                    cx[sec] = (fl[0]["x"] + fl[0]["w"] / 2) / VW
            i += 1
            if progress and i % 120 == 0:
                progress.check()
    finally:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    return {"motion": motion, "faces": faces, "area": area, "cx": cx, "cuts": cuts}


# ---------------------------------------------------------------- birlestirme

def analyze(video: Path, key: str, info: dict, progress: Optional[common.Progress] = None,
            force: bool = False) -> dict:
    cached = None if force else common.cache_load(key, "signals.json")
    if cached and cached.get("v") == 1:
        log.info("sinyaller onbellekten alindi")
        return {k: (np.array(v, np.float32) if isinstance(v, list) and k != "cuts" else v)
                for k, v in cached.items()}
    ff = common.find_ffmpeg()
    n_sec = int(info["duration"]) + 1
    wav = common.extract_audio(ff, video, common.cache_path(key, "audio16k.wav"))
    t0 = time.time()
    box: dict = {}

    def run_video() -> None:
        try:
            box["v"] = video_features(ff, video, n_sec, progress)
        except BaseException as exc:  # noqa: BLE001
            box["e"] = exc

    th = threading.Thread(target=run_video, daemon=True)
    th.start()
    if progress:
        progress.set("ses analiz ediliyor (ton, enerji, tepkiler)", 38)
    a = audio_features(wav, n_sec, progress)
    if progress:
        progress.set("görüntü analiz ediliyor (yüz, hareket, sahne)", 46)
    while th.is_alive():
        th.join(0.5)
        if progress:
            progress.check()
    if "e" in box:
        raise box["e"]
    res = {"v": 1, **a, **box["v"]}
    log.info("sinyaller: %d sn, %d sahne kesimi, %.1f sn", n_sec, len(res["cuts"]), time.time() - t0)
    common.cache_save(key, "signals.json",
                      {k: ([round(float(x), 4) for x in v] if isinstance(v, np.ndarray) else v)
                       for k, v in res.items()})
    return res
