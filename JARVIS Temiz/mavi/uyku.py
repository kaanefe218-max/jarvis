"""Uyku modu: düşük kaynaklı "JARVIS" uyandırma dinleyicisi (şartname §6).

* Uykuda Gemini oturumuna ses gönderilmez (`Core.muted`); bu dinleyici AYRI, hafif bir mikrofon akışı açar (yalnız uykuda).
* Yerel enerji eşiği (numpy yok, saf Python RMS): sessizlikte hiçbir şey yapılmaz. Bir söz öbeği (0,3-3 sn) yakalanırsa,
  hız sınırıyla (en az 6 sn arayla, saatte ≤30), TEK kısa Gemini çağrısıyla "Jarvis" geçiyor mu diye sorulur.
* İzin: `allowed()` False ise (mikrofon kullanıcı tarafından kapalı, ayar kapalı, anahtar yok) dinleyici HİÇ çalışmaz ve
  mikrofon akışı açılmaz. Ses kaydı diske yazılmaz; yalnız bellekte, tek istekte gönderilir.
* Doğrulama: yalnız cevap açıkça "EVET" ise uyanır (belirsiz cevap = uyanma yok).
"""
from __future__ import annotations

import io
import logging
import math
import struct
import threading
import time
import wave
from typing import Callable, Optional

log = logging.getLogger("jarvis.mavi.uyku")
RATE = 16000
FRAME = 320                      # 20 ms


def rms16(frame: bytes) -> float:
    n = len(frame) // 2
    if n == 0:
        return 0.0
    s = struct.unpack(f"<{n}h", frame[:n * 2])
    return math.sqrt(sum(x * x for x in s) / n)


def wav_of(pcm: bytes, rate: int = RATE) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return b.getvalue()


def says_wake_word(reply: str) -> bool:
    """Gemini cevabı yalnız açıkça EVET ise True (belirsizlik = uyanma yok)."""
    r = (reply or "").strip().upper().replace("İ", "I")
    return r.startswith("EVET") or r.startswith("YES")


class Wake:
    def __init__(self, on_wake: Callable[[], None], check: Callable[[bytes], bool], allowed: Callable[[], bool],
                 min_gap: float = 6.0, max_per_hour: int = 30, min_rms: float = 450.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.on_wake, self.check, self.allowed = on_wake, check, allowed
        self.min_gap, self.max_per_hour, self.min_rms, self.clock = min_gap, max_per_hour, min_rms, clock
        self.floor = 200.0
        self._buf: list = []
        self._speech = False
        self._quiet = 0
        self._checks: list = []
        self._busy = threading.Event()
        self.stats = {"candidates": 0, "checked": 0, "woke": 0, "skipped_rate": 0}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.sync = False                          # testler: kontrolü aynı iş parçacığında çalıştır

    # ------------------------------------------------------------------ saf mantık (testli)
    def feed(self, frame: bytes) -> None:
        if not self.allowed():
            self._reset()
            return
        lvl = rms16(frame)
        thr = max(self.floor * 3.0, self.min_rms)
        if lvl > thr:
            self._speech = True
            self._quiet = 0
            self._buf.append(frame)
        elif self._speech:
            self._quiet += 1
            self._buf.append(frame)
            if self._quiet >= 25 or len(self._buf) > 150:           # 0,5 sn sessizlik ya da 3 sn
                self._finish()
        else:
            self.floor += (lvl - self.floor) * 0.02                   # sessizlikte gürültü tabanı yavaş uyum sağlar
        if len(self._buf) > 160:
            self._finish()

    def _reset(self) -> None:
        self._buf, self._speech, self._quiet = [], False, 0

    def _finish(self) -> None:
        pcm = b"".join(self._buf)
        n_speech = len(self._buf) - self._quiet
        self._reset()
        dur = n_speech * FRAME / 2 / RATE
        if dur < 0.3:
            return
        self.stats["candidates"] += 1
        now = self.clock()
        self._checks = [t for t in self._checks if now - t < 3600]
        if (self._checks and now - self._checks[-1] < self.min_gap) or len(self._checks) >= self.max_per_hour or self._busy.is_set():
            self.stats["skipped_rate"] += 1
            return
        self._checks.append(now)
        if self.sync:
            self._run_check(pcm)
        else:
            threading.Thread(target=self._run_check, args=(pcm,), daemon=True, name="mavi-uyan-kontrol").start()

    def _run_check(self, pcm: bytes) -> None:
        self._busy.set()
        try:
            self.stats["checked"] += 1
            if self.check(wav_of(pcm)) and self.allowed():
                self.stats["woke"] += 1
                self.on_wake()
        except Exception:  # noqa: BLE001
            log.debug("uyandırma kontrolü hatası", exc_info=True)
        finally:
            self._busy.clear()

    # ------------------------------------------------------------------ mikrofon akışı (yalnız uykuda ve izin varsa)
    def start(self) -> bool:
        if not self.allowed():
            return False
        if self._thread and self._thread.is_alive():
            return True
        try:
            import pyaudio  # noqa: F401
        except Exception:  # noqa: BLE001
            log.info("pyaudio yok: sesle uyanma kullanılamaz")
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="mavi-uyan")
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        import pyaudio
        pa = pyaudio.PyAudio()
        stream = None
        try:
            stream = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, frames_per_buffer=FRAME)
            while not self._stop.is_set() and self.allowed():
                self.feed(stream.read(FRAME, exception_on_overflow=False))
        except Exception:  # noqa: BLE001
            log.warning("uyandırma mikrofonu açılamadı", exc_info=True)
        finally:
            try:
                if stream is not None:
                    stream.stop_stream()
                    stream.close()
                pa.terminate()
            except Exception:  # noqa: BLE001
                pass


def gemini_check(wav: bytes) -> bool:
    """Kısa kayıtta 'Jarvis' deniyor mu? (tek Gemini çağrısı; hata = False)."""
    import os
    try:
        from google import genai
        from google.genai import types
        from studio import llm
        import modeller
        key = llm._KEY or os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            return False
        client = genai.Client(api_key=key, http_options=llm._opts(types, 8000))
        prompt = "Bu kısa ses kaydında biri 'Jarvis' (JARVIS) diye sesleniyor mu? Yalnızca EVET ya da HAYIR yaz."
        for model in modeller.text_models(limit=2) or []:
            try:
                r = client.models.generate_content(model=model, contents=[types.Part.from_bytes(data=wav, mime_type="audio/wav"), prompt],
                                                   config=types.GenerateContentConfig(temperature=0.0))
                modeller.mark_ok(model)
                return says_wake_word(getattr(r, "text", "") or "")
            except Exception as exc:  # noqa: BLE001
                modeller.mark_failed(model, exc)
        return False
    except Exception:  # noqa: BLE001
        log.debug("uyandırma Gemini kontrolü", exc_info=True)
        return False
