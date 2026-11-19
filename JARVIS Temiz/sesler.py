"""Arayuz ses efektleri: kisa, zarif, teknolojik. Tamamen kod ile uretilir (numpy; ses dosyasi / ek paket yok).

* Gemini ses altyapisina DOKUNMAZ: Windows'un kendi ses cikisini (winsound) ayri bir is parcaciginda kullanir; Speaker/PyAudio akisina,
  mikrofona, AEC'ye hicbir sey gondermez, ana donguyu bloke etmez.
* Gemini konusurken calmaz (`guard`), cok sik tetiklenirse arada bosluk birakir (hiz siniri), ayarlardan kapatilabilir.
* Ayarlar (ayarlar.json): `ui_sound` (acik/kapali, varsayilan acik), `ui_sound_volume` (0-100, varsayilan 35).
Efektler: open, close, click, boot, shutdown, scan, ok, err.
"""
from __future__ import annotations

import io
import logging
import os
import queue
import threading
import time
import wave
from typing import Callable, Optional

import numpy as np

log = logging.getLogger("jarvis.sesler")

RATE = 44100
NAMES = ("open", "close", "click", "boot", "shutdown", "scan", "ok", "err")
MIN_GAP = {"click": 0.07, "open": 0.12, "close": 0.12, "scan": 0.4, "ok": 0.25, "err": 0.25, "boot": 0.0, "shutdown": 0.0}
MAX_GAIN = 0.55            # ana ses sinirlayici: %100 ayarda bile cikis tepe degeri bu orana iner (kulagi yormasin)

try:
    import winsound  # type: ignore
except Exception:  # noqa: BLE001 - Windows disi / eksik
    winsound = None  # type: ignore


# ---------------------------------------------------------------- sentez
def _t(sec: float) -> np.ndarray:
    return np.arange(int(RATE * sec)) / RATE


def _env(n: int, attack: float = 0.004, decay: float = 9.0) -> np.ndarray:
    t = np.arange(n) / RATE
    a = np.minimum(1.0, t / max(attack, 1e-4))
    return a * np.exp(-decay * t)


def _tone(freq, sec: float, harmonics=((1.0, 1.0), (2.0, 0.28)), decay=9.0, attack=0.004) -> np.ndarray:
    """freq sabit ya da dizi (frekans egrisi). Harmonikli yumusak 'cam' tinisi."""
    t = _t(sec)
    f = np.full_like(t, float(freq)) if np.isscalar(freq) else np.interp(t, np.linspace(0, sec, len(freq)), freq)
    phase = 2 * np.pi * np.cumsum(f) / RATE
    y = sum(a * np.sin(phase * h) for h, a in harmonics)
    return y * _env(len(t), attack, decay)


def _sweep(f0: float, f1: float, sec: float, **kw) -> np.ndarray:
    n = int(RATE * sec)
    f = f0 * (f1 / f0) ** (np.arange(n) / max(1, n - 1))           # ussel suprme
    return _tone(f, sec, **kw)


def _mix(*parts: tuple[float, np.ndarray]) -> np.ndarray:
    """(baslangic_sn, dalga) listesini tek diziye bindirir."""
    end = max(int(RATE * s) + len(w) for s, w in parts)
    out = np.zeros(end)
    for s, w in parts:
        i = int(RATE * s)
        out[i:i + len(w)] += w
    return out


def synth(name: str) -> np.ndarray:
    """Efekti -1..1 araliginda float dizi olarak uretir (sessizlige normalize edilmemis; tepe ~0.9)."""
    if name == "open":
        y = _mix((0.0, _sweep(380, 1250, 0.16, decay=14)), (0.05, _sweep(760, 2500, 0.12, harmonics=((1, 0.35),), decay=22)),
                 (0.0, 0.05 * np.random.default_rng(1).standard_normal(int(RATE * 0.02)) * _env(int(RATE * 0.02), 0.001, 90)))
    elif name == "close":
        y = _mix((0.0, _sweep(1100, 320, 0.15, decay=15)), (0.04, _sweep(2000, 700, 0.10, harmonics=((1, 0.3),), decay=24)))
    elif name == "click":
        y = _mix((0.0, _tone(1850, 0.045, ((1, 1), (2, 0.4)), decay=95, attack=0.001)))
    elif name == "boot":
        notes = (330, 495, 660, 990, 1320)
        y = _mix(*[(0.09 * i, _tone(f, 0.45, ((1, 1), (2, 0.3), (3, 0.12)), decay=7)) for i, f in enumerate(notes)],
                 (0.0, 0.5 * _sweep(90, 260, 0.55, harmonics=((1, 1),), decay=5)))
    elif name == "shutdown":
        notes = (1320, 990, 660, 495, 330)
        y = _mix(*[(0.085 * i, _tone(f, 0.38, ((1, 1), (2, 0.25)), decay=9)) for i, f in enumerate(notes)],
                 (0.0, 0.5 * _sweep(260, 70, 0.5, harmonics=((1, 1),), decay=6)))
    elif name == "scan":
        sec = 0.34
        n = int(RATE * sec)
        f = 900 + 900 * np.sin(np.pi * np.arange(n) / n)                    # 900 -> 1800 -> 900
        y = _tone(f, sec, ((1, 1), (2, 0.18)), decay=2.0, attack=0.04) * 0.8
    elif name == "ok":
        y = _mix((0.0, _tone(880, 0.22, ((1, 1), (2, 0.3)), decay=14)), (0.085, _tone(1320, 0.3, ((1, 1), (2, 0.3)), decay=11)))
    elif name == "err":
        y = _mix((0.0, _tone(330, 0.2, ((1, 1), (3, 0.22)), decay=10)), (0.13, _tone(247, 0.28, ((1, 1), (3, 0.22)), decay=8)))
    else:
        raise ValueError(f"bilinmeyen ses efekti: {name}")
    tail = int(RATE * 0.012)                                    # son 12 ms dogrusal kisilir: 'cit' ya da kesik bitis olmaz
    y[-tail:] *= np.linspace(1.0, 0.0, tail)
    peak = float(np.max(np.abs(y))) or 1.0
    return y / peak * 0.9


def render(name: str, volume: int) -> bytes:
    """Efekti 0-100 ses seviyesiyle 16 bit mono WAV bayt dizisine cevirir (algilanan siddet icin ussel egri + tepe siniri)."""
    v = max(0, min(100, int(volume))) / 100.0
    gain = MAX_GAIN * (v ** 1.6)
    pcm = np.clip(synth(name) * gain, -1.0, 1.0)
    data = (pcm * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data)
    return buf.getvalue()


# ---------------------------------------------------------------- calma
class Sesler:
    def __init__(self) -> None:
        self.guard: Optional[Callable[[], bool]] = None          # False donerse calmaz (ornegin Gemini konusuyor)
        self.player: Optional[Callable[[bytes], None]] = None     # testlerde degistirilir
        self._cache: dict[tuple[str, int], bytes] = {}
        self._last: dict[str, float] = {}
        self._q: "queue.Queue[bytes]" = queue.Queue(maxsize=2)
        self._worker: Optional[threading.Thread] = None
        self._cfg_at = 0.0
        self._cfg = (True, 35)
        self.forced: Optional[tuple[bool, int]] = None            # testler / elle
        self.played: list[str] = []                               # son calinanlar (hata ayiklama, sinirli)

    # ---- ayar
    def settings(self) -> tuple[bool, int]:
        if self.forced is not None:
            return self.forced
        if time.monotonic() - self._cfg_at < 2.0:
            return self._cfg
        self._cfg_at = time.monotonic()
        try:
            import router
            on = router.setting_get("ui_sound", True)
            vol = router.setting_get("ui_sound_volume", 35)
            self._cfg = (bool(True if on is None else on), int(35 if vol is None else vol))
        except Exception:  # noqa: BLE001
            self._cfg = (True, 35)
        return self._cfg

    def invalidate(self) -> None:
        self._cfg_at = 0.0

    @property
    def available(self) -> bool:
        return self.player is not None or (winsound is not None and not os.environ.get("JARVIS_NO_SOUND"))

    # ---- calma
    def play(self, name: str) -> bool:
        """Efekti sirada calar (aninda doner). Kapali / sessiz / korumali / cok sik ise False."""
        if name not in NAMES or not self.available:
            return False
        on, vol = self.settings()
        if not on or vol <= 0:
            return False
        if self.guard is not None:
            try:
                if not self.guard():
                    return False
            except Exception:  # noqa: BLE001
                pass
        now = time.monotonic()
        if now - self._last.get(name, -1e9) < MIN_GAP.get(name, 0.1):
            return False
        self._last[name] = now
        key = (name, vol)
        data = self._cache.get(key)
        if data is None:
            data = self._cache[key] = render(name, vol)
            if len(self._cache) > 40:
                self._cache.pop(next(iter(self._cache)))
        self.played.append(name)
        del self.played[:-20]
        try:
            self._q.put_nowait(data)
        except queue.Full:                                       # kuyruk doluysa eskiyi at, yenisini al (gecikme birikmez)
            try:
                self._q.get_nowait()
                self._q.put_nowait(data)
            except (queue.Empty, queue.Full):
                return False
        self._ensure_worker()
        return True

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._run, daemon=True, name="ui-ses")
            self._worker.start()

    def _run(self) -> None:
        while True:
            try:
                data = self._q.get(timeout=30)
            except queue.Empty:
                return                                            # bosta kapan; sonraki calmada yeniden baslar
            try:
                if self.player is not None:
                    self.player(data)
                elif winsound is not None:
                    winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            except Exception:  # noqa: BLE001 - ses hic bir zaman uygulamayi etkilememeli
                log.debug("ui sesi calinamadi", exc_info=True)

    def wait_idle(self, timeout: float = 1.5) -> None:
        """Kuyruk bosalana kadar bekler (kapanis sesi yarida kesilmesin)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end and (not self._q.empty()):
            time.sleep(0.02)
        time.sleep(min(0.45, max(0.0, end - time.monotonic())))


ENGINE = Sesler()


def play(name: str) -> bool:
    try:
        return ENGINE.play(name)
    except Exception:  # noqa: BLE001
        log.debug("ses hatasi", exc_info=True)
        return False
