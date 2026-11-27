"""Gercek yanki engelleme (AEC): ChatGPT/Zoom'daki gibi WebRTC ses isleme.

Hoparlore giden ses ("far") bilindigi icin, mikrofondan gelen sesten ("near") o sesin odadan
yansiyan kopyasi matematiksel olarak cikarilir; geriye yalnizca kullanicinin sesi kalir.
Ayrica gurultu bastirma uygulanir. Kutuphane: livekit (WebRTC APM). Yoksa None doner ve
JARVIS eski seviye-esikli yonteme geri duser.
"""
from __future__ import annotations

import logging
import threading

log = logging.getLogger("jarvis.yanki")

RATE = 16000
FRAME = RATE // 100          # WebRTC 10 ms'lik kareler ister: 160 ornek


class EchoCanceller:
    def __init__(self, delay_ms: int = 100):
        import numpy as np
        from livekit import rtc

        self.np, self.rtc = np, rtc
        self.apm = rtc.AudioProcessingModule(echo_cancellation=True, noise_suppression=True,
                                             high_pass_filter=True, auto_gain_control=False)
        self.delay_ms = int(delay_ms)
        self._lock = threading.Lock()
        self._far = np.zeros(0, dtype=np.int16)
        self._near = bytearray()
        self.far_frames = 0
        import time
        self.clock = time.monotonic      # far yazim zamani (testte sanal saat verilir)
        try:  # araya girme algilayicisi icin hoparlore giden sesin zaman damgali gecmisi (soz_kesme.py)
            import soz_kesme
            self.history = soz_kesme.FarHistory()
        except Exception:  # noqa: BLE001 - yoksa eski algilayici kullanilir
            self.history = None
        with self._lock:
            self.apm.set_stream_delay_ms(self.delay_ms)

    # ---- hoparlor tarafi (Gemini'nin 24 kHz sesi)
    def far(self, pcm24k: bytes) -> None:
        np = self.np
        x = np.frombuffer(pcm24k, dtype=np.int16).astype(np.float32)
        if x.size == 0:
            return
        n = int(round(x.size * RATE / 24000))
        y = np.interp(np.linspace(0, x.size - 1, n), np.arange(x.size), x).astype(np.int16)
        if self.history is not None:
            self.history.add(y, self.clock())
        with self._lock:
            buf = np.concatenate([self._far, y])
            k = buf.size // FRAME
            for i in range(k):
                fr = self.rtc.AudioFrame(buf[i * FRAME:(i + 1) * FRAME].tobytes(), RATE, 1, FRAME)
                self.apm.process_reverse_stream(fr)
            self.far_frames += k
            self._far = buf[k * FRAME:]

    # ---- mikrofon tarafi (16 kHz)
    def near(self, pcm16k: bytes) -> bytes:
        """Yankisi temizlenmis mikrofon sesi. Girdi uzunlugu ne olursa olsun ayni uzunlukta doner."""
        out = bytearray()
        with self._lock:
            self._near += pcm16k
            step = FRAME * 2
            while len(self._near) >= step:
                chunk = bytes(self._near[:step])
                del self._near[:step]
                fr = self.rtc.AudioFrame(chunk, RATE, 1, FRAME)
                self.apm.set_stream_delay_ms(self.delay_ms)
                self.apm.process_stream(fr)
                out += bytes(fr.data.cast("B")) if hasattr(fr.data, "cast") else bytes(fr.data)
        return bytes(out)


def create(delay_ms: int = 100) -> EchoCanceller | None:
    try:
        aec = EchoCanceller(delay_ms)
        log.info("yanki engelleme acik (WebRTC, gecikme %d ms)", delay_ms)
        return aec
    except ImportError:
        log.info("livekit kurulu degil; yanki engelleme yerine seviye esigi kullanilacak")
    except Exception:  # noqa: BLE001
        log.exception("yanki engelleyici baslatilamadi")
    return None
