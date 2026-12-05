"""JARVIS uyandırıcı: JARVIS kapalıyken arka planda küçük bir süreç mikrofonu YEREL dinler, iki el çırpma duyunca JARVIS'i açar.

* Ses hiçbir yere gönderilmez, kaydedilmez, diske yazılmaz; yalnız 20 ms'lik karelerin ses düzeyi (RMS) bakılır. Konuşma tanıma YOK
  (beyin yalnız Gemini; kapalı JARVIS'te kelimeyle uyandırma bu yüzden yok). JARVIS açıkken ("uyku" kipinde) "JARVIS" diyerek
  uyandırma zaten Gemini Live ile çalışır.
* JARVIS açıkken bu süreç mikrofonu BIRAKIR (yankı engelleme/söz kesme ses altyapısıyla çakışmasın): JARVIS'in tek-kopya kilidi
  görünürse akış kapanır, kilit gidince yeniden açılır. JARVIS çökerse (baslat.py yeniden başlatır) karışmaz.
* Çift çırpma kuralı: iki KISA (≤130 ms) ani yükseliş, aralarında 0,25-1,0 sn, hemen ardından ≥0,6 sn çırpma yok (art arda
  vuruntu/alkış/klavye sayılmaz), ses düzeyi hem mutlak eşiği hem oda gürültü tabanının katını aşar. Açılış sürerken (≈25 sn) yeni çırpma yok sayılır; duyulunca kısa bir bip çalar ("duydum").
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
MIN_ABS = 1300                    # int16 RMS: bunun altı çırpma sayılmaz (gerçek çırpmalar 1800-5300 ölçüldü; yumuşak çırpma ≈1800)
FLOOR_MULT = 6.0                 # ve oda gürültü tabanının bu kadar katı
MERGE_S = 0.07                   # çırpmanın içindeki kısa düşüşler (yankı/çınlama) aynı çırpmadır
MAX_CLAP_S = 0.25                # daha uzun yüksek ses = konuşma/müzik/kapı
GAP_MIN, GAP_MAX = 0.15, 1.0     # iki çırpma başlangıcı arası
QUIET_AFTER_S = 0.6              # ikinciden sonra yeni çırpma gelmemeli
AFTER_CLOSE_S = 15.0              # JARVIS kapanınca: kapanış sesi/yankısı çırpma sanılmasın
SIMILAR = 4.0                    # iki çırpmanın şiddeti en çok bu kat farklı olabilir (rastgele iki vuruntu genelde farklıdır)
COOLDOWN_S = 25.0                # açılış sürerken ikinci kez açma; JARVIS kapatılınca yeniden çırpılabilsin
TEK_KOPYA = "Local\\JARVIS_Temiz_Tek_Kopya"
UYANDIRICI = "Local\\JARVIS_Uyandirici"
log = logging.getLogger("jarvis.uyandirici")


class ClapDetector:
    """Karelerin RMS değerinden çift çırpmayı bulur (saf mantık; ses cihazı yok). feed() True dönünce çift çırpma yakalanmıştır.

    Çırpma = gürültü tabanından keskin yükselen (önceki kare eşiğin altında) ve ≤MAX_CLAP_S süren yüksek koşu; koşu içindeki
    ≤MERGE_S'lik düşüşler birleştirilir (çınlama). Süre uzarsa konuşma/müzik sayılır ve atılır."""

    def __init__(self) -> None:
        self.floor_hist: deque[float] = deque(maxlen=150)     # ≈3 sn
        self.prev = 0.0
        self.run_start: float | None = None
        self.run_peak = 0.0
        self.peaks: list[float] = []         # starts ile paralel: çırpma tepe düzeyleri
        self.last_peaks: tuple[float, float] = (0.0, 0.0)
        self.last_loud = 0.0
        self.starts: list[float] = []        # kabul edilen çırpma başlangıçları
        self.pending: float | None = None    # ikinci çırpma tamamlandı; sessizlik doğrulaması bekleniyor
        self.lock_until = 0.0

    def floor(self) -> float:
        if not self.floor_hist:
            return 0.0
        h = sorted(self.floor_hist)
        return h[len(h) // 2]

    def feed(self, rms: float, t: float) -> bool:
        thr = max(MIN_ABS, self.floor() * FLOOR_MULT)
        loud = rms >= thr
        prev, self.prev = self.prev, rms
        fl = self.floor()
        if not loud and self.run_start is None and (not self.floor_hist or rms <= max(300.0, fl * 1.6)):
            self.floor_hist.append(rms)          # tabanı yalnız gerçekten sessiz karelerle öğren (çırpma yankısı tabanı şişirmesin)
        fired = False
        if self.pending is not None and t - self.pending >= QUIET_AFTER_S:
            self.pending = None
            self.starts.clear()
            self.peaks.clear()
            fired = True
        if loud:
            if self.run_start is None:
                if t >= self.lock_until and prev < thr:                # önceki kare sessizdi (yeni yükseliş)
                    self.run_start, self.run_peak = t, rms
            elif t - self.run_start > MAX_CLAP_S:                       # çok uzun: çırpma değil
                self.run_start = None
                self.starts.clear()
                self.peaks.clear()
                self.pending = None
                self.lock_until = t + 0.5
            self.run_peak = max(self.run_peak, rms)
            self.last_loud = t
        elif self.run_start is not None and t - self.last_loud > MERGE_S:
            start, self.run_start = self.run_start, None
            self._clap(start, self.run_peak)
        return fired

    def _clap(self, t0: float, peak: float = 0.0) -> None:
        if self.pending is not None:                                  # üçüncü vuruş: çift çırpma değil (alkış/klavye)
            self.pending = None
            self.starts, self.peaks = [], []
            return
        keep = [i for i, s in enumerate(self.starts) if t0 - s <= GAP_MAX]
        self.starts = [self.starts[i] for i in keep]
        self.peaks = [self.peaks[i] for i in keep]
        if self.starts and GAP_MIN <= t0 - self.starts[-1] <= GAP_MAX:
            lo, hi = sorted((self.peaks[-1], peak))
            if hi <= lo * SIMILAR:                                    # benzer şiddet: gerçek çift çırpma
                self.pending = t0
                self.last_peaks = (self.peaks[-1], peak)
                return
        self.starts, self.peaks = [t0], [peak]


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


def bip() -> None:
    """Çift çırpma duyuldu geri bildirimi (JARVIS'in açılması ≈10 sn sürer; kullanıcı duyulduğunu bilsin)."""
    try:
        import threading
        import winsound
        threading.Thread(target=lambda: (winsound.Beep(988, 70), winsound.Beep(1319, 110)), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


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
    kapali_beri = None
    try:
        while not durdur():
            if acik_fn():                         # JARVIS açık: mikrofonu bırak
                kapali_beri = None
                if stream is not None:
                    stream.close()
                    stream = None
                    det = ClapDetector()
                time.sleep(1.5)
                continue
            if kapali_beri is None:
                kapali_beri = time.monotonic()
            if time.monotonic() - kapali_beri < AFTER_CLOSE_S:      # kapanış sesi/yankısı geçsin (mikrofon açık, sonuç yok sayılır)
                det = ClapDetector()
                time.sleep(0.5)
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
                log.info("cirpma duzeyleri: %d / %d (taban %d)", det.last_peaks[0], det.last_peaks[1], det.floor())
                bip()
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
