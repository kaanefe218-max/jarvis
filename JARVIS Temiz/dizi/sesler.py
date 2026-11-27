"""Bölüm sesi: Kokoro (yerel, Apache-2.0) çok sesli İngilizce diyalog + kodla üretilen müzik ve efektler + miks.

- Diyalog: her karakter Bible'daki kilitli sesiyle konuşur; duyguya göre hız hafifçe değişir (Kokoro'da duygu kontrolü yok: yalnız
  hız; bunu gizlemiyoruz). "via" = telsiz/telefon → bant geçiren filtre + cızırtı, dudak OYNAMAZ.
- Dudak senkronu: konuşma sesinin kare başı enerjisi (ağız açıklığı) + spektral ağırlık merkezi (O ↔ E genişliği). Fonem modeli yok.
- Müzik: sahnenin ruh hâline göre (calm/uneasy/tense/chase/sad/reveal) sentezlenen drone + nabız + vuruş; telif sorunu yok.
- Efekt: yağmur, rüzgâr, gök gürültüsü, kalp atışı, kapı, vurma, telefon titreşimi... hepsi sentez (dosya indirilmez).
Hepsi numpy; örnekleme 48 kHz.
"""
from __future__ import annotations

import hashlib
import logging
import math
import wave
from pathlib import Path

import numpy as np

log = logging.getLogger("jarvis.dizi.sesler")

SR = 48000
_KOKORO = None
EMO_SPEED = {"scared": 1.06, "angry": 1.05, "surprised": 1.04, "happy": 1.03, "sad": 0.92, "worried": 0.97, "suspicious": 0.96,
             "determined": 1.0, "neutral": 1.0, "smirk": 1.0}


def write_wav(path: Path, x: np.ndarray, sr: int = SR) -> Path:
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        n, ch, sr = w.getnframes(), w.getnchannels(), w.getframerate()
        a = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float32) / 32767
    a = a.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        a = resample(a, sr, SR)
    return a


def resample(a: np.ndarray, sr0: int, sr1: int) -> np.ndarray:
    if sr0 == sr1 or len(a) == 0:
        return a
    n = int(len(a) * sr1 / sr0)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


def kokoro():
    global _KOKORO
    if _KOKORO is None:
        from kokoro_onnx import Kokoro

        from studio import anlatim
        d = anlatim.kokoro_dir()
        _KOKORO = Kokoro(str(d / anlatim.KOKORO_FILES[0]), str(d / anlatim.KOKORO_FILES[1]))
    return _KOKORO


def tts_ready() -> bool:
    try:
        from studio import anlatim
        return anlatim.kokoro_ready()
    except Exception:  # noqa: BLE001
        return False


def speak(text: str, voice: str, speed: float, emotion: str, cache: Path) -> np.ndarray:
    """Tek replik → 48 kHz mono numpy. Önbellek: metin+ses+hız özeti."""
    sp = round(max(0.75, min(1.25, speed * EMO_SPEED.get(emotion, 1.0))), 3)
    key = hashlib.sha1(f"{TTS_VERSION}|{voice}|{sp}|{text}".encode()).hexdigest()[:16]
    f = cache / f"tts_{key}.wav"
    if f.exists():
        return read_wav(f)
    k = kokoro()
    v = voice if voice in k.get_voices() else "am_michael"
    samples, sr = k.create(text, voice=v, speed=sp, lang="en-us")
    a = resample(np.asarray(samples, dtype=np.float32), int(sr), SR)
    a = level(fade(trim(a)))
    write_wav(f, a)
    return a


TTS_VERSION = 2          # trim/seviye/yumuşak kenar değişince önbellek yenilensin
TARGET_RMS = 0.11        # konuşulan kısmın ortalama yüksekliği: replikler arası seviye zıplamasın


def trim(a: np.ndarray, rel: float = 0.04) -> np.ndarray:
    """Baş/son sessizliği at; eşik replik tepesine göre (sabit eşik kısık sesli replikte ilk heceyi/nefesi kesiyordu).
    Başta 50 ms, sonda 110 ms pay bırakılır: hece sönümü kesilmez, cümle doğal biter."""
    if len(a) == 0:
        return a
    peak = float(np.max(np.abs(a)))
    if peak <= 0:
        return a
    idx = np.where(np.abs(a) > peak * rel)[0]
    s, e = max(0, idx[0] - int(0.05 * SR)), min(len(a), idx[-1] + int(0.11 * SR))
    return a[s:e]


def fade(a: np.ndarray, fin: float = 0.012, fout: float = 0.04) -> np.ndarray:
    """Kenarlarda yumuşak giriş/çıkış: kesim tıkı olmasın."""
    a = np.array(a, dtype=np.float32)
    n_in, n_out = min(len(a) // 2, int(fin * SR)), min(len(a) // 2, int(fout * SR))
    if n_in > 0:
        a[:n_in] *= np.linspace(0, 1, n_in, dtype=np.float32)
    if n_out > 0:
        a[-n_out:] *= np.linspace(1, 0, n_out, dtype=np.float32) ** 1.5
    return a


def level(a: np.ndarray) -> np.ndarray:
    """Konuşan kısmın RMS'ini hedefe getir (tepe normalizasyonu yerine); tepe 0,95'i geçerse yumuşak sınırla."""
    if len(a) == 0:
        return a
    hop = SR // 50
    fr = a[: len(a) // hop * hop].reshape(-1, hop) if len(a) >= hop else a[None, :]
    r = np.sqrt(np.mean(fr ** 2, axis=1))
    act = r[r > max(1e-5, float(r.max()) * 0.15)]
    rms = float(np.sqrt(np.mean(act ** 2))) if len(act) else 0.0
    if rms <= 0:
        return a
    y = a * (TARGET_RMS / rms)
    pk = float(np.max(np.abs(y)))
    if pk > 0.7:        # yalnız 0,7 üstü yumuşakça sıkışır (en çok 0,95); altındaki ses aynen kalır
        m = np.abs(y)
        y = np.where(m > 0.7, np.sign(y) * (0.7 + 0.25 * np.tanh((m - 0.7) / 0.25)), y)
    return y.astype(np.float32)


def _biquad_bp(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """FFT ile basit bant geçiren (telsiz/telefon sesi)."""
    n = len(x)
    if n == 0:
        return x
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    g = ((f > lo) & (f < hi)).astype(np.float32)
    g = np.convolve(g, np.ones(40) / 40, mode="same")
    return np.fft.irfft(X * g, n).astype(np.float32)


def radio(a: np.ndarray, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y = _biquad_bp(a, 320, 3200)
    y = np.tanh(y * 2.4) * 0.6
    y = y + rng.normal(0, 0.018, len(y)).astype(np.float32) * (0.6 + 0.4 * np.sin(np.arange(len(y)) / SR * 7.0))
    return y.astype(np.float32)


def envelope(a: np.ndarray, fps: int) -> tuple[np.ndarray, np.ndarray]:
    """Kare başı (ağız açıklığı 0..1, genişlik 0..1). Atak hızlı, bırakma yavaş; sessizlikte kapanır."""
    hop = SR // fps
    n = max(1, int(math.ceil(len(a) / hop)))
    op = np.zeros(n, np.float32)
    wd = np.full(n, 0.5, np.float32)
    for i in range(n):
        seg = a[i * hop:(i + 1) * hop]
        if len(seg) < 8:
            continue
        rms = float(np.sqrt(np.mean(seg ** 2)))
        op[i] = rms
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
        f = np.fft.rfftfreq(len(seg), 1 / SR)
        sw = spec.sum()
        if sw > 0:
            cen = float((spec * f).sum() / sw)
            wd[i] = min(1.0, max(0.0, (cen - 900) / 2200))
    ref = float(np.percentile(op[op > 0], 90)) if np.any(op > 0) else 1.0
    op = np.clip(op / max(ref, 1e-4), 0, 1.2)
    op = np.where(op < 0.12, 0.0, op)
    out = np.zeros_like(op)
    cur = 0.0
    for i, v in enumerate(op):
        cur = cur + (v - cur) * (0.75 if v > cur else 0.38)
        out[i] = min(1.0, cur)
    return out, wd


# ---------------------------------------------------------------- efekt sentezi
def _noise(n, rng):
    return rng.normal(0, 1, n).astype(np.float32)


def _lp(x, k):
    """Tek kutuplu alçak geçiren (k küçük = daha karanlık); hızlı olması için vektörel üstel ortalama yaklaşımı."""
    if k >= 1:
        return x
    w = max(1, int(1 / k))
    c = np.cumsum(np.insert(x, 0, 0.0))
    y = (c[w:] - c[:-w]) / w
    return np.concatenate([np.full(w - 1, y[0] if len(y) else 0.0), y]).astype(np.float32)


def sfx(kind: str, dur: float, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(abs(hash((kind, seed))) % (2 ** 32))
    n = int(dur * SR)
    t = np.arange(n) / SR
    z = np.zeros(n, np.float32)
    if kind == "rain":
        x = _lp(_noise(n, rng), 0.35) * 0.08
        drops = (rng.random(n) > 0.9993).astype(np.float32)
        x += np.convolve(drops, np.exp(-np.arange(300) / 40.0), mode="same").astype(np.float32) * 0.12 * rng.choice([-1, 1], n)
        return x
    if kind == "wind":
        lfo = 0.5 + 0.5 * np.sin(2 * np.pi * 0.17 * t + rng.random() * 6)
        return (_lp(_noise(n, rng), 0.02) * 0.9 * lfo).astype(np.float32)
    if kind == "thunder":
        env = np.exp(-t / 1.4) * (1 - np.exp(-t / 0.04))
        crack = _lp(_noise(n, rng), 0.25) * np.exp(-t / 0.12) * 0.6
        rumble = _lp(_noise(n, rng), 0.004) * 6.0
        return ((rumble + crack) * env).astype(np.float32)
    if kind in ("heartbeat", "knock", "footsteps", "clock", "drip", "door"):
        period = {"heartbeat": 0.85, "knock": 0.28, "footsteps": 0.48, "clock": 1.0, "drip": 0.9, "door": 9.0}[kind]
        count = {"knock": 3, "door": 1}.get(kind, 999)
        k = 0
        start = 0.1
        while start < dur and k < count:
            i = int(start * SR)
            if kind == "heartbeat":
                for off, amp in ((0.0, 1.0), (0.18, 0.7)):
                    j = i + int(off * SR)
                    m = min(n - j, int(0.25 * SR))
                    if m > 0:
                        tt = np.arange(m) / SR
                        z[j:j + m] += (np.sin(2 * np.pi * 52 * tt) * np.exp(-tt / 0.06) * amp * 0.9).astype(np.float32)
            elif kind == "drip":
                m = min(n - i, int(0.2 * SR))
                tt = np.arange(m) / SR
                z[i:i + m] += (np.sin(2 * np.pi * (1400 - 2600 * tt) * tt) * np.exp(-tt / 0.03) * 0.3).astype(np.float32)
            elif kind == "door":
                m = min(n - i, int(1.4 * SR))
                tt = np.arange(m) / SR
                creak = np.sin(2 * np.pi * (220 + 90 * np.sin(2 * np.pi * 3 * tt)) * tt) * np.exp(-tt / 0.6) * 0.12
                thud = np.sin(2 * np.pi * 70 * tt) * np.exp(-np.maximum(0, tt - 1.0) / 0.08) * (tt > 1.0) * 0.8
                z[i:i + m] += (creak + thud).astype(np.float32)
            else:
                m = min(n - i, int(0.12 * SR))
                tt = np.arange(m) / SR
                f0 = {"knock": 160, "footsteps": 95, "clock": 2400}[kind]
                amp = {"knock": 0.9, "footsteps": 0.45, "clock": 0.12}[kind]
                body = np.sin(2 * np.pi * f0 * tt) * np.exp(-tt / (0.02 if kind == "clock" else 0.035))
                z[i:i + m] += ((body + _lp(_noise(m, rng), 0.3) * np.exp(-tt / 0.01) * 0.4) * amp).astype(np.float32)
            k += 1
            start += period * (1 + rng.uniform(-0.05, 0.05))
        return z
    if kind == "phone_buzz":
        on = (np.sin(2 * np.pi * 0.8 * t) > 0.2).astype(np.float32)
        return (np.sign(np.sin(2 * np.pi * 170 * t)) * 0.12 * on).astype(np.float32)
    if kind == "glass":
        e = np.exp(-t / 0.5)
        ring = sum(np.sin(2 * np.pi * f * t) / (i + 1) for i, f in enumerate((2900, 4100, 5300)))
        return ((ring * 0.15 + _noise(n, rng) * np.exp(-t / 0.05) * 0.5) * e).astype(np.float32)
    if kind == "siren":
        f = 700 + 300 * np.sin(2 * np.pi * 0.5 * t)
        ph = 2 * np.pi * np.cumsum(f) / SR
        return (np.sin(ph) * 0.08).astype(np.float32)
    if kind == "whoosh":
        e = np.sin(np.pi * np.clip(t / max(dur, 0.01), 0, 1)) ** 2
        return (_lp(_noise(n, rng), 0.08) * e * 0.9).astype(np.float32)
    if kind in ("static", "radio"):
        bursts = (np.sin(2 * np.pi * 1.3 * t + rng.random()) > 0.3).astype(np.float32) * 0.7 + 0.3
        x = _noise(n, rng) * 0.05 * bursts
        if kind == "radio":
            x += np.sin(2 * np.pi * 1000 * t) * 0.02 * (t < 0.25)
        return x.astype(np.float32)
    if kind == "crowd":
        return (_lp(_noise(n, rng), 0.05) * 0.35 * (0.7 + 0.3 * np.sin(2 * np.pi * 0.4 * t))).astype(np.float32)
    if kind == "car":
        e = np.exp(-((t - dur / 2) / (dur / 3)) ** 2)
        return ((np.sin(2 * np.pi * 55 * t) * 0.2 + _lp(_noise(n, rng), 0.03) * 0.6) * e).astype(np.float32)
    return z


# ---------------------------------------------------------------- müzik
A_MINOR = (110.0, 130.81, 146.83, 164.81, 174.61, 196.0, 220.0)
MOOD = {"calm": (0.55, 0.0, 0.0, 0.0), "uneasy": (0.7, 0.0, 0.15, 0.0), "tense": (0.8, 0.55, 0.2, 0.0),
        "chase": (0.7, 0.9, 0.3, 0.0), "sad": (0.6, 0.0, 0.0, 0.7), "reveal": (0.9, 0.3, 0.55, 0.0)}


def music(segments: list[tuple[float, float, str, int]], total: float, seed: int = 3) -> np.ndarray:
    """segments: (başlangıç, bitiş, ruh hâli, gerilim 0-10). Sahne sınırlarında 0,6 sn çapraz geçiş."""
    n = int(total * SR) + SR
    out = np.zeros(n, np.float32)
    rng = np.random.default_rng(seed)
    for k, (s, e, mood, ten) in enumerate(segments):
        i0, i1 = int(max(0, s - 0.3) * SR), min(n, int((e + 0.3) * SR))
        m = i1 - i0
        if m <= 0:
            continue
        t = np.arange(m) / SR + s
        drone_a, pulse_a, shimmer_a, keys_a = MOOD.get(mood, MOOD["uneasy"])
        root = A_MINOR[0] / (2 if mood in ("tense", "chase", "reveal") else 1)
        lift = 1 + ten / 40
        drone = (np.sin(2 * np.pi * root * t) + 0.5 * np.sin(2 * np.pi * root * 1.5 * t * lift / lift)
                 + 0.35 * np.sin(2 * np.pi * root * 2.005 * t)) * 0.06 * drone_a
        drone *= 0.75 + 0.25 * np.sin(2 * np.pi * 0.12 * t)
        x = drone
        if pulse_a:
            bpm = 84 + ten * 6 + (30 if mood == "chase" else 0)
            beat = (t * bpm / 60) % 1.0
            x = x + np.sin(2 * np.pi * 55 * t) * np.exp(-beat / 0.09) * 0.22 * pulse_a
            if mood == "chase":
                x = x + _lp(_noise(m, rng), 0.3) * np.exp(-((t * bpm / 30) % 1.0) / 0.03) * 0.05
        if shimmer_a:
            x = x + (np.sin(2 * np.pi * 1760 * t) * 0.5 + np.sin(2 * np.pi * 2637 * t) * 0.3) * 0.012 * shimmer_a * (
                0.5 + 0.5 * np.sin(2 * np.pi * 0.7 * t))
        if keys_a:
            notes = (A_MINOR[0] * 2, A_MINOR[2] * 2, A_MINOR[4] * 2, A_MINOR[2] * 2)
            per = 1.6
            idx = ((t / per).astype(int)) % len(notes)
            f = np.array(notes)[idx]
            ph = (t % per)
            x = x + np.sin(2 * np.pi * f * t) * np.exp(-ph / 0.9) * 0.07 * keys_a
        fade = np.ones(m, np.float32)
        r = int(0.6 * SR)
        fade[:r] = np.linspace(0, 1, min(r, m))[:r] if m >= r else np.linspace(0, 1, m)
        fade[-r:] = np.minimum(fade[-r:], np.linspace(1, 0, min(r, m))) if m >= r else fade[-r:]
        out[i0:i1] += (x * fade).astype(np.float32)
    return out[: int(total * SR)]


def sting(kind: str = "reveal") -> np.ndarray:
    """Ters köşe / bölüm sonu vuruşu."""
    n = int(2.2 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(5)
    hit = np.sin(2 * np.pi * 41 * t) * np.exp(-t / 0.9) * 0.7
    brass = sum(np.sin(2 * np.pi * f * t) for f in (110, 130.81, 164.81)) * np.exp(-t / 1.2) * 0.08
    air = _lp(_noise(n, rng), 0.2) * np.exp(-t / 0.3) * 0.15
    return (hit + brass + air).astype(np.float32)


def place(track: np.ndarray, clip: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(at * SR)
    if i >= len(track) or len(clip) == 0:
        return
    m = min(len(clip), len(track) - i)
    track[i:i + m] += clip[:m] * gain


def duck(music_track: np.ndarray, dialog: np.ndarray, depth_db: float = -9.0) -> np.ndarray:
    """Diyalog varken müziği kıs (yumuşak)."""
    hop = SR // 50
    n = len(music_track)
    env = np.zeros(n, np.float32)
    d = np.abs(dialog[:n]) if len(dialog) >= n else np.pad(np.abs(dialog), (0, n - len(dialog)))
    for i in range(0, n, hop):
        env[i:i + hop] = 1.0 if d[i:i + hop].max(initial=0) > 0.02 else 0.0
    k = np.ones(int(0.25 * SR)) / int(0.25 * SR)
    env = np.convolve(env, k, mode="same")
    g = 10 ** (depth_db / 20)
    return music_track * (1 - env * (1 - g))
