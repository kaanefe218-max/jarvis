"""Özgün arayüz sesleri (SILENT AWAKENING) — telifli kayıt YOK, yalnız sinüs sentezi (numpy).

Kristal çing (halka 360°'ye ulaşınca / görev bitince): şartname parametreleri birebir:
  frekanslar 523,25 / 784 / 1046,5 Hz · göreli genlik 0,22 / 0,065 / 0,018 · yükselme ≈12 ms ·
  sönüm sabitleri 0,16 / 0,11 / 0,075 sn · toplam ≈0,65 sn · yalnız sinüs · başlangıç ses düzeyi ≈%40 (ayarlanabilir).
Enerji sesi (açılış/kapanış): 48→71 Hz yumuşak yükselen temel sinüs + düşük seviyeli 2. harmonik, yumuşak zarf, ani genlik yok.

Web arayüzü (`web/js/audio.js`) AYNI sabitleri kullanır; bu modül (a) mini masaüstü penceresinde çalmak, (b) parametrelerin
testle doğrulanması için tek gerçek kaynaktır (`PARAMS`). `web/js/audio.js` içindeki sabitler testle bu değerlerle karşılaştırılır.
"""
from __future__ import annotations

import io
import threading
import wave

import numpy as np

try:  # Windows dışında (testler) yok
    import winsound
except ImportError:  # pragma: no cover
    winsound = None

RATE = 44100
PARAMS = {
    "freqs": (523.25, 784.0, 1046.5),
    "amps": (0.22, 0.065, 0.018),
    "attack_s": 0.012,
    "decay_tau": (0.16, 0.11, 0.075),
    "total_s": 0.65,
    "volume": 0.40,
    "hum_f0": 48.0,
    "hum_f1": 71.0,
    "hum_h2": 0.28,
}


def chime(volume: float = PARAMS["volume"], rate: int = RATE) -> np.ndarray:
    """Kristal çing, -1..1 float. `volume` 0-1 (varsayılan 0,40)."""
    n = int(rate * PARAMS["total_s"])
    t = np.arange(n) / rate
    y = np.zeros(n)
    for f, a, tau in zip(PARAMS["freqs"], PARAMS["amps"], PARAMS["decay_tau"]):
        y += a * np.sin(2 * np.pi * f * t) * np.exp(-t / tau)
    att = PARAMS["attack_s"]
    y *= np.minimum(1.0, t / att) ** 1.0            # ≈12 ms doğrusal yükselme (tık yok: sinüs sıfırdan başlar)
    tail = int(rate * 0.04)
    y[-tail:] *= np.cos(np.linspace(0, np.pi / 2, tail)) ** 2     # son 40 ms yumuşak sönüm (kesik bitiş yok)
    return y * float(max(0.0, min(1.0, volume)))


def energy(duration: float = 4.0, peak: float = 0.12, rise: float = 0.65, fall: float = 0.25, rate: int = RATE,
           reverse: bool = False) -> np.ndarray:
    """Düşük frekans ağırlıklı enerji uğultusu. Temel 48→71 Hz (faz sürekli), 2. harmonik düşük; zarf yumuşak (kosinüs).
    `reverse=True` kapanış: 71→48 Hz ve zarf yavaşça söner."""
    n = int(rate * duration)
    t = np.arange(n) / rate
    f = np.linspace(PARAMS["hum_f0"], PARAMS["hum_f1"], n)
    if reverse:
        f = f[::-1]
    phase = 2 * np.pi * np.cumsum(f) / rate
    y = np.sin(phase) + PARAMS["hum_h2"] * np.sin(2 * phase)
    r, fa = max(1, int(n * rise)), max(1, int(n * fall))
    env = np.ones(n)
    env[:r] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, r))               # yumuşak giriş
    env[-fa:] = 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, fa))            # yumuşak çıkış
    if reverse:                                                          # kapanış: baştan sona yavaş sönme
        env = 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, n)) * 1.0
        env[:int(rate * 0.05)] *= np.linspace(0, 1, int(rate * 0.05))
    else:
        env = env * (0.35 + 0.65 * t / max(t[-1], 1e-9))                 # parçacıklar çoğaldıkça güçlenir
    return y / 1.28 * env * peak


def wav_bytes(y: np.ndarray, rate: int = RATE) -> bytes:
    pcm = (np.clip(y, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


_playing = threading.Lock()


def play_chime(volume: float = PARAMS["volume"]) -> bool:
    """Çingi ayrı iş parçacığında çalar (mini pencere). Windows dışında False. Hiçbir zaman istisna fırlatmaz."""
    if winsound is None:
        return False
    data = wav_bytes(chime(volume))

    def run():
        try:
            with _playing:
                winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True, name="mavi-ces").start()
    return True
