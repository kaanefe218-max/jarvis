"""ASMR ses isleme (numpy + FFmpeg; yerel, ucretsiz).

Amac: kaynagin GERCEK islem sesini (firca/su/metal) korumak; yalnizca rahatsiz eden seyleri gidermek.
  - ani ses sicramalari (metal "tak", dusen alet): yerel medyanin ustunde kalan kisa tepeler yumusak sinirlayiciyla bastirilir
  - kesim tiklari: her kesitin sesi gercek devamiyle +-30 ms esit guclu capraz gecis yapar (goruntu sert kesilir, ses yumusak birlesir)
  - kesitler arasi seviye farki: kesit seviyeleri birbirine +-6 dB'e kadar yaklastirilir
  - 60 Hz alti uğultu kesilir; gurultu kapisi/agir sikistirma YOK (isleme dokusu korunur)
Anlatimli surum: tek kisa cumle (kullanici kaydi ya da yerel TTS) + kaynak sesi altinda "ducking" ile yer acilir.
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

from . import common

log = logging.getLogger("jarvis.studio.sesmix")

SR = 48000
XF = 0.03            # kesim capraz gecisi (sn, her yana)
TARGET_LUFS = -16.0
PEAK_DB = -2.5


def decode_range(ffmpeg: str, src: Path, t0: float, dur: float, af: str = "") -> np.ndarray:
    """[t0, t0+dur] -> (n, 2) float32, 48 kHz. t0 < 0 ise basa sessizlik eklenir. Ses yoksa/okunamazsa sessizlik."""
    n = int(round(dur * SR))
    pre = 0
    if t0 < 0:
        pre = int(round(-t0 * SR))
        dur += t0
        t0 = 0.0
    out = np.zeros((n, 2), np.float32)
    if dur <= 0:
        return out
    filt = "highpass=f=60" + ("," + af if af else "")
    cmd = [ffmpeg, "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(src), "-vn", "-af", filt,
           "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True, creationflags=common.NO_WINDOW)
    if r.returncode != 0 or not r.stdout:
        return out
    x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    m = min(len(x), n - pre)
    out[pre:pre + m] = x[:m]
    return out


def _med_filter(a: np.ndarray, k: int) -> np.ndarray:
    k |= 1
    p = np.pad(a, (k // 2, k // 2), mode="edge")
    sw = np.lib.stride_tricks.sliding_window_view(p, k)
    return np.median(sw, axis=1)


def tame_spikes(x: np.ndarray, over_db: float = 9.0) -> tuple[np.ndarray, dict]:
    """Yerel (400 ms) medyan zarfin `over_db` ustundeki ani tepeleri yumusakca bastirir. Surekli dokuya dokunmaz."""
    blk = 96                                            # 2 ms
    n = (len(x) // blk) * blk
    if n < blk * 8:
        return x, {"reduced_db": 0.0, "events": 0}
    env = np.abs(x[:n]).max(axis=1).reshape(-1, blk).max(axis=1) + 1e-6
    ref = _med_filter(env, 201) + 1e-4
    lim = ref * (10 ** (over_db / 20))
    g = np.minimum(1.0, lim / env)
    gm = g.copy()
    for k in (1, 2, 3):                                 # saldiri: kisa onceden etki
        gm[:-k] = np.minimum(gm[:-k], g[k:])
    rel = np.empty_like(gm)
    cur = 1.0
    a = 1 - np.exp(-1 / 30.0)                           # ~60 ms salma
    for i, v in enumerate(gm):
        cur = v if v < cur else cur + (v - cur) * a
        rel[i] = cur
    full = np.repeat(rel, blk)
    y = x.copy()
    y[:n] *= full[:, None]
    ev = int(((g < 0.7).astype(int)[1:] - (g < 0.7).astype(int)[:-1] > 0).sum())
    return y, {"reduced_db": round(float(-20 * np.log10(max(rel.min(), 1e-3))), 1), "events": ev}


def _rms_db(x: np.ndarray, gate_db: float = -55.0) -> float:
    if len(x) == 0:
        return -90.0
    blk = SR // 10
    n = (len(x) // blk) * blk
    if n == 0:
        return float(20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9))
    b = 20 * np.log10(np.sqrt((x[:n].reshape(-1, blk, 2) ** 2).mean(axis=(1, 2))) + 1e-9)
    v = b[b > gate_db]
    return float(10 * np.log10(np.mean(10 ** (v / 10)))) if len(v) else float(b.mean())   # guc ortalamasi


def soft_peak(x: np.ndarray, peak_db: float = PEAK_DB) -> np.ndarray:
    lim = 10 ** (peak_db / 20)
    return (np.tanh(x / lim * 0.9) / np.tanh(0.9) * lim).astype(np.float32) if np.abs(x).max() > lim else x


def build_asmr(src: Path, clips: list[dict], total: float, ffmpeg: Optional[str] = None,
               source_silent: bool = False) -> tuple[np.ndarray, dict]:
    """Planin kesitlerinden surekli ASMR sesi. (ses (n,2) float32, rapor) dondurur."""
    ff = ffmpeg or common.find_ffmpeg()
    n_total = int(round(total * SR))
    mix = np.zeros((n_total + SR, 2), np.float32)
    rep = {"spike_events": 0, "spike_reduced_db": 0.0, "level_gains_db": [], "silent_clips": []}
    pieces: list[tuple[float, np.ndarray, float]] = []
    t = 0.0
    for c in clips:
        d = c["dur"] + c.get("tail_hold", 0.0)
        if c.get("photo") or source_silent:
            pieces.append((t, np.zeros((int(round(d * SR)), 2), np.float32), 0.0))
            t += d
            continue
        pre, post = XF, XF
        x = decode_range(ff, src, c["s"] - pre, d + pre + post)
        x, sp = tame_spikes(x)
        rep["spike_events"] += sp["events"]
        rep["spike_reduced_db"] = max(rep["spike_reduced_db"], sp["reduced_db"])
        lvl = _rms_db(x[int(pre * SR):int((pre + d) * SR)])
        if lvl < -62:
            rep["silent_clips"].append(c.get("id"))
        pieces.append((t - pre, x, lvl))
        t += d
    # kesit seviyelerini birbirine yaklastir (+-6 dB), yalniz anlamli seviyedekiler
    lv = [p[2] for p in pieces if p[2] > -62]
    ref = float(np.median(lv)) if lv else -30.0
    xin = np.linspace(0, np.pi / 2, int(XF * 2 * SR))
    fin, fout = np.sin(xin)[:, None].astype(np.float32), np.cos(xin)[:, None].astype(np.float32)
    for i, (t0, x, lvl) in enumerate(pieces):
        g = float(np.clip(ref - lvl, -6, 6)) if lvl > -62 else 0.0
        rep["level_gains_db"].append(round(g, 1))
        y = x * (10 ** (g / 20))
        a = int(round(t0 * SR))
        s0, s1 = max(0, -a), min(len(y), len(mix) - a)
        if s1 <= s0:
            continue
        yy = y[s0:s1].copy()
        nx = len(yy)
        fl = min(len(fin), nx)
        if i > 0 and a >= 0:                           # onceki kesitle gecis: bas tarafta esit guclu yukselme
            yy[:fl] *= fin[:fl]
        elif a >= 0:                                   # ilk kesit: 10 ms yumusak giris
            k = min(nx, int(0.01 * SR))
            yy[:k] *= np.linspace(0, 1, k)[:, None]
        if i < len(pieces) - 1:
            yy[-fl:] *= fout[-fl:] if fl == len(fout) else fout[:fl]
        mix[a + s0:a + s1] += yy
    out = mix[:n_total]
    # son: yumusak ses solmasi (sonuc kesidi dogal biter)
    k = min(len(out), int(0.45 * SR))
    out[-k:] *= np.linspace(1, 0, k)[:, None] ** 1.5
    return out, rep


def master(x: np.ndarray, target_lufs: float = TARGET_LUFS, tmp: Optional[Path] = None,
           ffmpeg: Optional[str] = None) -> tuple[np.ndarray, dict]:
    """Bolum-LUFS'a gore genel seviye (ebur128 ile OLCULEREK); tepe -1.5 dBFS altinda. Sessiz sesi yukseltmeye calismaz."""
    from . import meta

    ff = ffmpeg or common.find_ffmpeg()
    tmp = tmp or Path(common.CACHE_DIR) / "_master.tmp.wav"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    y = x
    rep: dict = {"gain_db": 0.0}
    for _ in range(2):
        write_wav(y, tmp)
        m = meta.measure_loudness(ff, tmp)
        lufs = m.get("lufs")
        if lufs is None or lufs < -60:
            break
        g = float(np.clip(target_lufs - lufs, -8, 18))
        if abs(g) < 0.4:
            rep.update(lufs=round(lufs, 1))
            break
        y = soft_peak(y * (10 ** (g / 20)))
        rep["gain_db"] = round(rep["gain_db"] + g, 1)
    write_wav(y, tmp)
    m = meta.measure_loudness(ff, tmp)
    rep.update(lufs=m.get("lufs"), peak_db=m.get("peak"))
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    return y, rep


# ---------------------------------------------------------------- anlatim

def load_voice(path: Path, ffmpeg: Optional[str] = None) -> np.ndarray:
    """Herhangi bir ses dosyasi -> mono 48 kHz float32. Bastaki/sondaki sessizlik kirpilir."""
    ff = ffmpeg or common.find_ffmpeg()
    r = subprocess.run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, creationflags=common.NO_WINDOW)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("Anlatım ses dosyası okunamadı: " + r.stderr.decode("utf-8", "replace")[-160:])
    v = np.frombuffer(r.stdout, np.float32).copy()
    idx = np.where(np.abs(v) > 0.01)[0]
    if len(idx) == 0:
        raise RuntimeError("Anlatım ses dosyası sessiz görünüyor.")
    v = v[max(0, idx[0] - int(0.05 * SR)):min(len(v), idx[-1] + int(0.15 * SR))]
    return v


def add_voice(bed: np.ndarray, voice: np.ndarray, start: float = 0.30, duck_db: float = -11.0) -> tuple[np.ndarray, dict]:
    """Anlatimi yatagin (kaynak sesi) ustune bindirir; konusurken kaynak sesi kisilir, bitince geri gelir."""
    out = bed.copy()
    a = int(start * SR)
    b = min(len(out), a + len(voice))
    vv = voice[: b - a]
    vl = _rms_db(np.repeat(vv[:, None], 2, axis=1))
    vv = vv * (10 ** ((-17.0 - vl) / 20)) if vl > -70 else vv                 # anlatim ~ -17 dB RMS
    env = np.zeros(len(out), np.float32)
    env[a:b] = 1.0
    cur = 0.0                                                                   # hizli giris, yavas cikis
    ca, cr = 1 - np.exp(-1 / (0.12 * SR / 64)), 1 - np.exp(-1 / (0.55 * SR / 64))
    e64 = env[::64]
    s64 = np.empty_like(e64)
    for i, v in enumerate(e64):
        cur += (v - cur) * (ca if v > cur else cr)
        s64[i] = cur
    sm = np.repeat(s64, 64)[: len(out)]
    if len(sm) < len(out):
        sm = np.pad(sm, (0, len(out) - len(sm)), mode="edge")
    gain = 10 ** (duck_db * sm / 20)
    out *= gain[:, None]
    out[a:b] += vv[:, None]
    return out, {"voice_sec": round(len(voice) / SR, 2), "duck_db": duck_db, "voice_rms_db": round(vl, 1)}


def write_wav(x: np.ndarray, path: Path) -> None:
    import wave

    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
