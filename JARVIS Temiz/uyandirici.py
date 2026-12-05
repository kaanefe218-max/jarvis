"""JARVIS uyandırıcı: JARVIS kapalıyken arka planda küçük bir süreç mikrofonu YEREL dinler, iki el çırpma duyunca JARVIS'i açar.

* Ses hiçbir yere gönderilmez, kaydedilmez, diske yazılmaz; yalnız 20 ms'lik karelerin ses düzeyi (RMS) bakılır. Konuşma tanıma YOK
  (beyin yalnız Gemini; kapalı JARVIS'te kelimeyle uyandırma bu yüzden yok). JARVIS açıkken ("uyku" kipinde) "JARVIS" diyerek
  uyandırma zaten Gemini Live ile çalışır.
* JARVIS açıkken bu süreç mikrofonu BIRAKIR (yankı engelleme/söz kesme ses altyapısıyla çakışmasın): JARVIS'in tek-kopya kilidi
  görünürse akış kapanır, kilit gidince yeniden açılır. JARVIS çökerse (baslat.py yeniden başlatır) karışmaz.
* Çift çırpma kuralı: iki KISA (≤130 ms) ani yükseliş, aralarında 0,25-1,0 sn, hemen ardından ≥0,6 sn çırpma yok (art arda
  vuruntu/alkış/klavye sayılmaz), ses düzeyi hem mutlak eşiği hem oda gürültü tabanının katını aşar. Açılıştan sonra 60 sn soğuma.
* Kurulum: `kur_uyandirici.ps1` (oturum açınca başlar, yönetici gerekmez); kaldırma `-Kaldir`. Kayıt: `%APPDATA%\\JARVIS Temiz\\uyandirici.log`.
"""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RATE = 16000
FRAME = 320                      # 20 ms
MIN_ABS = 4000                   # int16 RMS: bunun altı çırpma sayılmaz
FLOOR_MULT = 5.0                 # ve oda gürültü tabanının bu kadar katı
MAX_CLAP_S = 0.130               # daha uzun yüksek ses = konuşma/müzik/kapı
GAP_MIN, GAP_MAX = 0.25, 1.0     # iki çırpma başlangıcı arası
QUIET_AFTER_S = 0.4              # ikinciden sonra yeni çırpma gelmemeli
COOLDOWN_S = 60.0
TEK_KOPYA = "Local\\JARVIS_Temiz_Tek_Kopya"
UYANDIRICI = "Local\\JARVIS_Uyandirici"
log = logging.getLogger("jarvis.uyandirici")


class ClapDetector:
    """Karelerin RMS değerinden çift çırpmayı bulur (saf mantık; ses cihazı yok). feed() True dönünce çift çırpma yakalanmıştır."""

    def __init__(self) -> None:
        self.floor_hist: deque[float] = deque(maxlen=150)     # ≈3 sn
        self.in_clap = False
        self.clap_start = 0.0
        self.starts: list[float] = []        # kabul edilen çırpma başlangıçları
        self.pending: float | None = None    # ikinci çırpma tamamlandı; sessizlik doğrulaması bekleniyor
        self.refractory_until = 0.0

    def floor(self) -> float:
        if not self.floor_hist:
            return 0.0
        h = sorted(self.floor_hist)
        return h[len(h) // 2]

    def feed(self, rms: float, t: float) -> bool:
        thr = max(MIN_ABS, self.floor() * FLOOR_MULT)
        loud = rms >= thr
        if not loud and not self.in_clap:
            self.floor_hist.append(rms)          # tabanı yalnız sessiz karelerle öğren
        if self.pending is not None and t - self.pending >= QUIET_AFTER_S:
            self.pending = None
            self.starts.clear()
            return True
        if loud and not self.in_clap and t >= self.refractory_until:
            self.in_clap, self.clap_start = True, t
        elif self.in_clap:
            if loud:
                if t - self.clap_start > MAX_CLAP_S:                 # çok uzun: çırpma değil
                    self.in_clap = False
                    self.starts.clear()
                    self.pending = None
                    self.refractory_until = t + 0.5
            else:
                self.in_clap = False
                self.refractory_until = t + 0.12
                self._clap(self.clap_start)
        return False

    def _clap(self, t0: float) -> None:
        if self.pending is not None:                                  # üçüncü vuruş: çift çırpma değil (alkış/klavye)
            self.pending = None
            self.starts = []
            return
        self.starts = [s for s in self.starts if t0 - s <= GAP_MAX]
        if self.starts and GAP_MIN <= t0 - self.starts[-1] <= GAP_MAX:
            self.pending = t0
        else:
            self.starts = [t0]


def jarvis_acik() -> bool:
    """JARVIS'in tek-kopya kilidi (Windows adlı mutex) var mı?"""
    try:
        k32 = ctypes.windll.kernel32
        k32.OpenMutexW.restype = ctypes.c_void_p
        h = k32.OpenMutexW(0x00100000, False, TEK_KOPYA)      # SYNCHRONIZE
        if h:
            k32.CloseHandle(ctypes.c_void_p(h))
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _kendi_kilit() -> bool:
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        h = k32.CreateMutexW(None, False, UYANDIRICI)
        if k32.GetLastError() == 183:
            return False
        globals()["_H"] = h
    except Exception:  # noqa: BLE001
        pass
    return True


def jarvis_ac() -> None:
    """Koruyucu başlatıcıyı doğrudan açar (JARVIS.bat'ın son satırının aynısı; bat konsolsuz/ayrık süreçte hiçbir şey başlatmıyordu)."""
    py = ROOT.parent / "JARVIS V3 gelistirme" / "sistem" / ".venv" / "Scripts" / "pythonw.exe"
    if not py.is_file():
        log.error("python ortami bulunamadi: %s", py)
        return
    flags = 0x00000200                      # CREATE_NEW_PROCESS_GROUP (DETACHED_PROCESS ile JARVIS 10-20 sn sonra sessizce kapaniyordu)
    subprocess.Popen([str(py), str(ROOT / "baslat.py")], cwd=str(ROOT), creationflags=flags, close_fds=True)
    log.info("cift cirpma: JARVIS aciliyor")


def calistir(ac=jarvis_ac, acik_fn=jarvis_acik, durdur=lambda: False) -> None:
    import numpy as np
    import pyaudio
    pa = pyaudio.PyAudio()
    det = ClapDetector()
    stream = None
    soguma = 0.0
    try:
        while not durdur():
            if acik_fn():                         # JARVIS açık: mikrofonu bırak
                if stream is not None:
                    stream.close()
                    stream = None
                    det = ClapDetector()
                time.sleep(3.0)
                continue
            if stream is None:
                try:
                    stream = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, frames_per_buffer=FRAME)
                except Exception as exc:  # noqa: BLE001
                    log.warning("mikrofon acilamadi: %s", exc)
                    time.sleep(10.0)
                    continue
            try:
                data = stream.read(FRAME, exception_on_overflow=False)
            except Exception as exc:  # noqa: BLE001
                log.warning("mikrofon okunamadi: %s", exc)
                try:
                    stream.close()
                except Exception:  # noqa: BLE001
                    pass
                stream = None
                time.sleep(5.0)
                continue
            a = np.frombuffer(data, dtype=np.int16).astype(np.float32)
            rms = float(np.sqrt(np.mean(a * a))) if a.size else 0.0
            now = time.monotonic()
            if det.feed(rms, now) and now >= soguma:
                soguma = now + COOLDOWN_S
                ac()
    finally:
        try:
            if stream is not None:
                stream.close()
        finally:
            pa.terminate()


def main() -> int:
    appdata = Path(os.environ.get("APPDATA", ".")) / "JARVIS Temiz"
    appdata.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=str(appdata / "uyandirici.log"), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    if not _kendi_kilit():
        return 0
    log.info("uyandirici basladi (yalniz yerel ses duzeyi; kayit yok)")
    while True:
        try:
            calistir()
        except Exception:  # noqa: BLE001
            log.exception("uyandirici hata; 15 sn sonra yeniden")
            time.sleep(15.0)


if __name__ == "__main__":
    sys.exit(main())
