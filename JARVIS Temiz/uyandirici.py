"""JARVIS uyandırıcı: JARVIS kapalıyken arka planda küçük bir süreç mikrofonu YEREL dinler; "Hey JARVIS" deyince ya da
(kalibre edildiyse) iki el çırpınca JARVIS'i açar.

* Ses hiçbir yere gönderilmez, kaydedilmez, diske yazılmaz. "Hey JARVIS" = `uyandirma_kelime.HeyJarvis` (openWakeWord'ün hazır
  yerel modeli + konuşma filtresi; konuşma tanıma/LLM DEĞİL). Çırpma = 20 ms'lik karelerin düzeyi + o anki sesin biçimi.
* **Neden biçim (2026-12-05):** eski kural yalnız ses yüksekliğine bakıyordu; laptopta klavye/fare tıkları mikrofona çırpma kadar
  yüksek geliyor (kayıtta 17 yanlış açılma, düzeyler 1717-4468 = gerçek çırpmalarla aynı aralık). Artık her vuruşun biçimi ölçülür
  (`ozellik`: frekans dağılımı, düzlük, yükselme keskinliği, sönme süresi) ve kullanıcının KENDİ çırpma/klavye ölçümünden çıkan
  sınırlara (`uyandirici_kalibrasyon.json`, `--kalibre`) uymayan vuruş çırpma sayılmaz; çırpma dizisini de bozar (yazarken araya
  giren tıklar çift çırpmayı iptal eder). **Kalibrasyon yoksa çırpma KAPALI**, yalnız "Hey JARVIS" çalışır.
* JARVIS açıkken bu süreç mikrofonu BIRAKIR (ses altyapısıyla çakışmasın): tek-kopya kilidi görünürse akış kapanır.
* Kurulum: `kur_uyandirici.ps1`; kalibrasyon: `UYANDIRICI_KALIBRE.bat` (ya da `uyandirici.py --kalibre`). Kayıt: `%APPDATA%\\JARVIS Temiz\\uyandirici.log`.
"""
from __future__ import annotations

import ctypes
import json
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
MIN_ABS = 1300                   # int16 RMS: bunun altı çırpma sayılmaz
FLOOR_MULT = 6.0                 # ve oda gürültü tabanının bu kadar katı
MERGE_S = 0.07                   # çırpmanın içindeki kısa düşüşler (yankı/çınlama) aynı çırpmadır
MAX_CLAP_S = 0.25                # daha uzun yüksek ses = konuşma/müzik/kapı
GAP_MIN, GAP_MAX = 0.15, 1.0     # iki çırpma başlangıcı arası
QUIET_AFTER_S = 0.6              # ikinciden sonra yeni çırpma gelmemeli
AFTER_CLOSE_S = 15.0             # JARVIS kapanınca: kapanış sesi/yankısı çırpma sanılmasın
SIMILAR = 4.0                    # iki çırpmanın şiddeti en çok bu kat farklı olabilir
COOLDOWN_S = 25.0                # açılış sürerken ikinci kez açma
PAY = 0.5                        # kalibrasyon sınırlarına eklenen pay (kırpılmış aralık genişliğinin oranı)
KIRP = (5.0, 95.0)               # çırpma adımındaki aykırı vuruşlar (yankı/tık) sınırı genişletmesin: yüzdelik aralık
TEK_KOPYA = "Local\\JARVIS_Temiz_Tek_Kopya"
UYANDIRICI = "Local\\JARVIS_Uyandirici"
OZELLIKLER = ("alcak", "orta", "yuksek", "merkez", "duzluk", "keskinlik", "sonme_ms")
log = logging.getLogger("jarvis.uyandirici")


def veri_dir() -> Path:
    return Path(os.environ.get("APPDATA", ".")) / "JARVIS Temiz"


def kalibrasyon_yolu() -> Path:
    env = os.environ.get("JARVIS_UYANDIRICI_KALIBRE")
    return Path(env) if env else veri_dir() / "uyandirici_kalibrasyon.json"


def ozellik(x, onceki=None) -> dict:
    """Bir vuruşun biçimi (int16 örnekler; `onceki` = vuruştan hemen önceki kare). Ses saklanmaz, yalnız bu sayılar."""
    import numpy as np
    x = np.asarray(x, dtype=np.float32)
    pre = np.asarray(onceki if onceki is not None else np.zeros(0), dtype=np.float32)
    full = np.concatenate([pre, x])
    sub = 40                                                            # 2,5 ms
    n = len(full) // sub
    if n < 4:
        return {k: 0.0 for k in OZELLIKLER}
    s = np.sqrt(np.mean(full[:n * sub].reshape(n, sub) ** 2, axis=1)) + 1.0
    p = int(np.argmax(s))
    once = s[max(0, p - 8):p]
    keskin = float(s[p] / (np.min(once) if once.size else s[0]))
    son = p
    while son < n and s[son] >= 0.25 * s[p]:
        son += 1
    peak_i = p * sub + sub // 2
    w0 = max(0, min(len(full) - 512, peak_i - 128))
    seg = full[w0:w0 + 512]
    if len(seg) < 512:
        seg = np.pad(seg, (0, 512 - len(seg)))
    spec = np.abs(np.fft.rfft(seg * np.hanning(512))) ** 2 + 1e-9
    f = np.fft.rfftfreq(512, 1.0 / RATE)
    bant = (f >= 100) & (f <= 7500)
    tot = float(spec[bant].sum())
    def oran(a, b):
        return float(spec[(f >= a) & (f < b)].sum() / tot)
    sp = spec[(f >= 300) & (f <= 7000)]
    return {
        "alcak": oran(100, 600),
        "orta": oran(600, 2500),
        "yuksek": oran(2500, 7500),
        "merkez": float((f[bant] * spec[bant]).sum() / tot),
        "duzluk": float(np.exp(np.mean(np.log(sp))) / np.mean(sp)),
        "keskinlik": float(np.log10(keskin)),
        "sonme_ms": float((son - p) * 2.5),
    }


class Kalibrasyon:
    """Kullanıcının kendi çırpmalarından çıkan özellik aralıkları (her özellik [alt, üst] + pay). Hepsine uyan vuruş çırpmadır."""

    def __init__(self, sinir: dict[str, list[float]]) -> None:
        self.sinir = sinir

    def uyar(self, oz: dict) -> bool:
        return all(lo <= oz.get(k, float("nan")) <= hi for k, (lo, hi) in self.sinir.items())

    @staticmethod
    def ogren(cirpma: list[dict], diger: list[dict], pay: float = PAY) -> tuple["Kalibrasyon | None", str]:
        """Çırpma örneklerinden kutu sınırlar. Klavye/fare (diger) örneklerinden HİÇBİRİ geçmemeli; geçerse ayırt edilemez → None."""
        if len(cirpma) < 6:
            return None, f"yeterli cirpma yok ({len(cirpma)}; en az 6 gerekir)"
        # Gerçek ölçüm (2026-12-05): min-maks kutu, çırpma adımındaki 1-2 aykırı vuruş yüzünden bir klavye sesini içeri aldı;
        # %5-95 aralığı + %50 pay: 36/38 çırpma kabul, 49 klavye/farenin hiçbiri geçmiyor.
        import numpy as np
        sinir = {}
        for k in OZELLIKLER:
            v = np.array([o[k] for o in cirpma], dtype=float)
            lo, hi = (np.percentile(v, KIRP[0]), np.percentile(v, KIRP[1])) if len(v) >= 10 else (v.min(), v.max())
            g = max(hi - lo, abs(hi) * 0.05, 1e-3) * pay
            sinir[k] = [float(lo - g), float(hi + g)]
        kal = Kalibrasyon(sinir)
        gecen = sum(kal.uyar(o) for o in diger)
        kabul = sum(kal.uyar(o) for o in cirpma)
        if gecen:
            return None, f"klavye/fare seslerinin {gecen}/{len(diger)} tanesi cirpmadan ayirt edilemedi"
        if kabul < 0.8 * len(cirpma):
            return None, f"cirpmalar birbirine benzemiyor ({kabul}/{len(cirpma)} tutarli)"
        return kal, (f"{kabul}/{len(cirpma)} cirpma tutarli; {len(diger)} klavye/fare sesinin hicbiri cirpma sayilmiyor")

    def kaydet(self, yol: Path, bilgi: str) -> None:
        yol.parent.mkdir(parents=True, exist_ok=True)
        tmp = yol.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sinir": self.sinir, "bilgi": bilgi, "tarih": time.strftime("%Y-%m-%d %H:%M")},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, yol)

    @staticmethod
    def yukle(yol: Path | None = None) -> "Kalibrasyon | None":
        yol = yol or kalibrasyon_yolu()
        try:
            d = json.loads(yol.read_text(encoding="utf-8"))
            sinir = {k: [float(a), float(b)] for k, (a, b) in d["sinir"].items() if k in OZELLIKLER}
            return Kalibrasyon(sinir) if len(sinir) == len(OZELLIKLER) else None
        except Exception:  # noqa: BLE001
            return None


class ClapDetector:
    """Karelerin RMS değerinden (ve verilirse örneklerinden) çift çırpmayı bulur. feed() True dönünce çift çırpma yakalanmıştır.

    Çırpma = gürültü tabanından keskin yükselen ve ≤MAX_CLAP_S süren yüksek koşu; koşu içindeki ≤MERGE_S'lik düşüşler birleştirilir.
    `kal` verilirse her vuruşun biçimi kalibrasyona uymalı; uymayan vuruş (klavye/fare) diziyi sıfırlar. `on_vurus(oz, kabul)`
    kalibrasyon aracına her vuruşun özelliklerini bildirir."""

    def __init__(self, kal: Kalibrasyon | None = None, on_vurus=None) -> None:
        self.kal = kal
        self.on_vurus = on_vurus
        self.floor_hist: deque[float] = deque(maxlen=150)     # ≈3 sn
        self.prev = 0.0
        self.prev_frame = None
        self.run_start: float | None = None
        self.run_peak = 0.0
        self.run_frames: list = []
        self.run_pre = None
        self.peaks: list[float] = []
        self.last_peaks: tuple[float, float] = (0.0, 0.0)
        self.last_loud = 0.0
        self.starts: list[float] = []
        self.pending: float | None = None
        self.lock_until = 0.0

    def floor(self) -> float:
        if not self.floor_hist:
            return 0.0
        h = sorted(self.floor_hist)
        return h[len(h) // 2]

    def feed(self, rms: float, t: float, frame=None) -> bool:
        thr = max(MIN_ABS, self.floor() * FLOOR_MULT)
        loud = rms >= thr
        prev, self.prev = self.prev, rms
        prev_frame, self.prev_frame = self.prev_frame, frame
        fl = self.floor()
        if not loud and self.run_start is None and (not self.floor_hist or rms <= max(300.0, fl * 1.6)):
            self.floor_hist.append(rms)
        fired = False
        if self.pending is not None and t - self.pending >= QUIET_AFTER_S:
            self.pending = None
            self.starts.clear()
            self.peaks.clear()
            fired = True
        if self.run_start is not None and frame is not None and len(self.run_frames) < 16:
            self.run_frames.append(frame)
        if loud:
            if self.run_start is None:
                if t >= self.lock_until and prev < thr:
                    self.run_start, self.run_peak = t, rms
                    self.run_frames = [frame] if frame is not None else []
                    self.run_pre = prev_frame
            elif t - self.run_start > MAX_CLAP_S:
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

    def _bicim_uygun(self) -> bool:
        if not self.run_frames or (self.kal is None and self.on_vurus is None):
            return True
        import numpy as np
        oz = ozellik(np.concatenate(self.run_frames), self.run_pre)
        oz["duzey"] = float(self.run_peak)
        kabul = self.kal.uyar(oz) if self.kal is not None else True
        if self.on_vurus is not None:
            self.on_vurus(oz, kabul)
        return kabul

    def _clap(self, t0: float, peak: float = 0.0) -> None:
        if not self._bicim_uygun():                                  # klavye/fare biçimi: çırpma dizisi bozulur
            self.pending = None
            self.starts, self.peaks = [], []
            return
        if self.pending is not None:                                  # üçüncü vuruş: çift çırpma değil
            self.pending = None
            self.starts, self.peaks = [], []
            return
        keep = [i for i, s in enumerate(self.starts) if t0 - s <= GAP_MAX]
        self.starts = [self.starts[i] for i in keep]
        self.peaks = [self.peaks[i] for i in keep]
        if self.starts and GAP_MIN <= t0 - self.starts[-1] <= GAP_MAX:
            lo, hi = sorted((self.peaks[-1], peak))
            if hi <= lo * SIMILAR:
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


def bip(f1: int = 988, f2: int = 1319) -> None:
    """Duyuldu geri bildirimi (JARVIS'in açılması ≈10 sn sürer; kullanıcı duyulduğunu bilsin)."""
    try:
        import threading
        import winsound
        threading.Thread(target=lambda: (winsound.Beep(f1, 70), winsound.Beep(f2, 110)), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def jarvis_ac() -> None:
    """Koruyucu başlatıcıyı doğrudan açar (JARVIS.bat'ın son satırının aynısı)."""
    py = ROOT.parent / "JARVIS V3 gelistirme" / "sistem" / ".venv" / "Scripts" / "pythonw.exe"
    if not py.is_file():
        log.error("python ortami bulunamadi: %s", py)
        return
    flags = 0x00000200                      # CREATE_NEW_PROCESS_GROUP (DETACHED_PROCESS ile JARVIS 10-20 sn sonra sessizce kapaniyordu)
    subprocess.Popen([str(py), str(ROOT / "baslat.py")], cwd=str(ROOT), creationflags=flags, close_fds=True)
    log.info("JARVIS aciliyor")


def _kelime_algilayici():
    if os.environ.get("JARVIS_UYANDIRICI_KELIME", "1") == "0":
        return None
    try:
        import uyandirma_kelime as uk
        if not uk.hazir():
            log.warning("'Hey JARVIS' modelleri yok (%s); yalniz cirpma", uk.model_dir())
            return None
        sab = uk.Sablon.yukle()
        log.info("kisisel 'Jarvis' sablonu: %s", "var" if sab else "yok (yalniz 'Hey JARVIS')")
        hey = uk.hey_yukle()
        if hey:
            log.info("kisisel 'Hey JARVIS' esigi: %.2f", hey[0])
            return uk.HeyJarvis(sablon=sab, esik=hey[0], art_arda=hey[1])
        return uk.HeyJarvis(sablon=sab)
    except Exception as exc:  # noqa: BLE001
        log.warning("'Hey JARVIS' algilayici yuklenemedi: %s", exc)
        return None


def calistir(ac=jarvis_ac, acik_fn=jarvis_acik, durdur=lambda: False) -> None:
    import numpy as np
    import pyaudio
    kal = Kalibrasyon.yukle()
    kelime = _kelime_algilayici()
    log.info("cirpma: %s; 'Hey JARVIS': %s", "acik (kalibre)" if kal else "KAPALI (kalibrasyon yok)", "acik" if kelime else "kapali")
    if kal is None and kelime is None:
        log.error("ne kalibrasyon ne kelime modeli var: uyandirici bir sey yapamaz")
    pa = pyaudio.PyAudio()
    det = ClapDetector(kal)
    stream = None
    soguma = 0.0
    kapali_beri = None
    tani_t, tani_rms, tani_hey, tani_sab = time.monotonic(), 0.0, 0.0, 0.0
    aday_hey = aday_sab = aday_son = 0.0
    try:
        while not durdur():
            if acik_fn():                         # JARVIS açık: mikrofonu bırak
                kapali_beri = None
                if stream is not None:
                    stream.close()
                    stream = None
                    det = ClapDetector(kal)
                    if kelime is not None:
                        kelime.reset()
                time.sleep(1.5)
                continue
            if kapali_beri is None:
                kapali_beri = time.monotonic()
            if time.monotonic() - kapali_beri < AFTER_CLOSE_S:      # kapanış sesi/yankısı geçsin
                det = ClapDetector(kal)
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
            a16 = np.frombuffer(data, dtype=np.int16)
            a = a16.astype(np.float32)
            rms = float(np.sqrt(np.mean(a * a))) if a.size else 0.0
            now = time.monotonic()
            neden = None
            if kal is not None and det.feed(rms, now, a16) and now >= soguma:
                neden = "cift cirpma (duzeyler %d / %d, taban %d)" % (det.last_peaks[0], det.last_peaks[1], det.floor())
            if kelime is not None and kelime.feed(a16) and now >= soguma and neden is None:
                neden = kelime.neden
            if kelime is not None:                                   # tanı: yalnız sayılar (ses yok)
                tani_rms = max(tani_rms, rms)
                tani_hey = max(tani_hey, kelime.son_puan)
                tani_sab = max(tani_sab, kelime.son_sablon)
                if kelime.son_puan >= 0.05 or kelime.son_sablon >= 0.6:
                    aday_hey = max(aday_hey, kelime.son_puan)
                    aday_sab = max(aday_sab, kelime.son_sablon)
                    aday_son = now
                elif aday_son and now - aday_son > 0.6:
                    log.info("aday ses: 'Hey JARVIS' puan %.2f (esik %.2f), 'Jarvis' benzerlik %.2f", aday_hey, kelime.esik, aday_sab)
                    aday_hey = aday_sab = aday_son = 0.0
                if now - tani_t >= 120.0:
                    log.info("dinliyor: 2 dk icinde mikrofon en yuksek %d (taban %d), 'Hey JARVIS' en yuksek %.2f, 'Jarvis' %.2f",
                             tani_rms, det.floor(), tani_hey, tani_sab)
                    tani_t, tani_rms, tani_hey, tani_sab = now, 0.0, 0.0, 0.0
            if neden:
                soguma = now + COOLDOWN_S
                log.info("uyandirma: %s", neden)
                bip()
                ac()
    finally:
        try:
            if stream is not None:
                stream.close()
        finally:
            pa.terminate()


def kalibre() -> int:
    """Rehberli ölçüm (konsolda): çift çırpma, 8 kez "Jarvis", klavye/fare, normal konuşma. Ses saklanmaz; yalnız vuruş biçim sayıları
    ve modelin sesten çıkardığı sayısal özetler (gömme) tutulur."""
    import numpy as np
    import pyaudio
    if jarvis_acik():
        print("Once JARVIS'i kapat (mikrofonu kullaniyor), sonra tekrar calistir.")
        return 1
    try:
        import uyandirma_kelime as uk
        kel_ok = uk.hazir()
    except Exception:  # noqa: BLE001
        kel_ok = False
    kayit: list = []                                   # (gömme, enerji) — "Jarvis" öğrenmek için
    puan = {"max": 0.0}                                # o anki adımda 'Hey JARVIS' en yüksek puanı
    kel = uk.HeyJarvis(on_step=lambda e, en: kayit.append((e, en))) if kel_ok else None
    pa = pyaudio.PyAudio()
    st = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, frames_per_buffer=FRAME)

    def dinle(sure: float, toplanan: list | None, yaz: bool = True) -> None:
        def vurus(oz, k):
            if toplanan is not None:
                toplanan.append(oz)
                if yaz:
                    print("  vurus: duzey %5d  yuksek %.2f  sonme %4.1f ms" % (oz["duzey"], oz["yuksek"], oz["sonme_ms"]))
        det = ClapDetector(None, on_vurus=vurus)
        for k in range(100):
            det.feed(150.0, -2.0 + k * 0.02)
        t_end = time.monotonic() + sure
        while time.monotonic() < t_end:
            a16 = np.frombuffer(st.read(FRAME, exception_on_overflow=False), dtype=np.int16)
            a = a16.astype(np.float32)
            det.feed(float(np.sqrt(np.mean(a * a))), time.monotonic(), a16)
            if kel is not None:
                kel.feed(a16)
                puan["max"] = max(puan["max"], kel.son_puan)

    def bloklar(parca: list) -> list:
        return [np.stack([e for e, _ in parca[i:i + uk.K]]) for i in range(0, max(0, len(parca) - uk.K + 1))]

    try:
        print("\nJARVIS UYANDIRICI KALIBRASYONU (ses kaydedilmez)\n")
        dinle(1.5, None)                                                  # mikrofon/model ısınsın
        print("1) Bip sesinden sonra 25 saniye boyunca, her seferinde 2-3 saniye ara vererek, oturdugun yerden")
        print("   IKI KEZ el cirp (cift cirpma). En az 5 kez tekrarla.")
        input("   Hazirsan Enter'a bas...")
        bip(); time.sleep(0.4)
        cirpma: list = []
        k0 = len(kayit)
        puan["max"] = 0.0
        dinle(25.0, cirpma)
        neg = bloklar(kayit[k0:])
        hey_neg = puan["max"]
        print(f"   {len(cirpma)} cirpma vurusu duyuldu.\n")
        pozitif: list = []
        hey_poz: list = []
        if kel is not None:
            print("2) Simdi 8 kez, her bipten sonra bir kez, normal sesinle 'JARVIS' de (bipten sonra hemen degil, rahatca).")
            input("   Hazirsan Enter'a bas...")
            for i in range(8):
                bip(880, 880)
                time.sleep(0.25)
                k0 = len(kayit)
                dinle(2.4, None)
                b = uk.blok_cikar(kayit[k0:])
                pozitif.append(b)
                print(f"   {i + 1}/8 " + ("duyuldu" if b is not None else "DUYULMADI (biraz daha yuksek soyle)"))
            print()
            print("2b) Simdi 5 kez, her bipten sonra bir kez, 'HEY JARVIS' de (tek ifade gibi, normal sesle).")
            input("   Hazirsan Enter'a bas...")
            for i in range(5):
                bip(880, 1100)
                time.sleep(0.25)
                puan["max"] = 0.0
                dinle(2.6, None)
                hey_poz.append(puan["max"])
                print(f"   {i + 1}/5 puan {puan['max']:.2f}")
            print()
        print("3) Bip sesinden sonra 30 saniye NORMAL yaz (klavye), fareye tikla, masaya dokun. El cirpma, konusma.")
        input("   Hazirsan Enter'a bas...")
        bip(660, 520); time.sleep(0.4)
        diger: list = []
        k0 = len(kayit)
        puan["max"] = 0.0
        dinle(30.0, diger)
        neg += bloklar(kayit[k0:])
        hey_neg = max(hey_neg, puan["max"])
        print(f"   {len(diger)} klavye/fare vurusu duyuldu.\n")
        if kel is not None:
            print("4) Bip sesinden sonra 20 saniye NORMAL konus (ne istersen; 'Jarvis' DEME). Ornegin gununu anlat.")
            input("   Hazirsan Enter'a bas...")
            bip(660, 520); time.sleep(0.4)
            k0 = len(kayit)
            puan["max"] = 0.0
            dinle(20.0, diger, yaz=False)
            neg += bloklar(kayit[k0:])
            hey_neg = max(hey_neg, puan["max"])
            print()
        yol = kalibrasyon_yolu()
        (yol.with_name("uyandirici_olcum.json")).write_text(json.dumps({"cirpma": cirpma, "diger": diger, "hey_poz": hey_poz,
                                                                        "hey_neg": hey_neg}, indent=0), encoding="utf-8")
        if kel is not None:                               # modelin sayısal özetleri (ses değil): ayar için
            try:
                np.savez_compressed(str(yol.with_name("uyandirici_olcum_ses.npz")),
                                    pozitif=np.array([b for b in pozitif if b is not None], dtype=np.float32),
                                    negatif=np.array(neg, dtype=np.float32), hey_poz=np.array(hey_poz), hey_neg=hey_neg)
            except Exception:  # noqa: BLE001
                pass
        logging.basicConfig(filename=str(veri_dir() / "uyandirici.log"), level=logging.INFO, encoding="utf-8",
                            format="%(asctime)s %(levelname)s %(message)s")
        sonuc = 2
        kal, bilgi = Kalibrasyon.ogren(cirpma, diger)
        if kal is None:
            print("CIRPMA: kaydedilmedi: " + bilgi + " (cirpma kapali kalir)")
            log.info("kalibrasyon cirpma: kaydedilmedi: %s", bilgi)
        else:
            kal.kaydet(yol, bilgi)
            print("CIRPMA: kaydedildi. " + bilgi)
            log.info("kalibrasyon cirpma: kaydedildi: %s", bilgi)
            sonuc = 0
        if kel is not None:
            he, bilgi3 = uk.hey_esik_ogren(hey_poz, hey_neg)
            if he is None:
                print("'HEY JARVIS': kisisel esik kaydedilmedi: " + bilgi3 + " (hazir esik 0,70 kalir)")
                log.info("kalibrasyon hey: kaydedilmedi: %s", bilgi3)
            else:
                uk.hey_kaydet(he, bilgi3)
                print("'HEY JARVIS': kaydedildi. " + bilgi3)
                log.info("kalibrasyon hey: kaydedildi: %s", bilgi3)
                sonuc = 0
            sab, bilgi2 = uk.Sablon.ogren(pozitif, neg)
            if sab is None:
                print("'JARVIS' SOZU: kaydedilmedi: " + bilgi2)
                log.info("kalibrasyon jarvis: kaydedilmedi: %s", bilgi2)
            else:
                sab.kaydet(uk.ses_yolu(), bilgi2)
                print("'JARVIS' SOZU: kaydedildi. " + bilgi2)
                log.info("kalibrasyon jarvis: kaydedildi: %s", bilgi2)
                sonuc = 0
        print("\nUyandirici birkac saniye icinde yeni ayarlarla yeniden baslatilacak.")
        return sonuc
    finally:
        st.close()
        pa.terminate()


def main() -> int:
    appdata = veri_dir()
    appdata.mkdir(parents=True, exist_ok=True)
    if "--kalibre" in sys.argv:
        return kalibre()
    logging.basicConfig(filename=str(appdata / "uyandirici.log"), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    if not _kendi_kilit():
        return 0
    log.info("uyandirici basladi (yerel; kayit yok)")
    while True:
        try:
            calistir()
        except Exception:  # noqa: BLE001
            log.exception("uyandirici hata; 15 sn sonra yeniden")
            time.sleep(15.0)


if __name__ == "__main__":
    sys.exit(main())
