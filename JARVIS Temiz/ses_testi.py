"""Hoparlor + mikrofon cihaz testi (kulakliksiz konusma ve araya girme icin). Kullanici calistirir: SES_TESTI.bat (~25 sn).

Neden: kayitta (2026-11-24) hoparlorlu laptopta yanki engelleme JARVIS'in kendi sesini yeterince silmedi ve 'kullanici sozu kesti' sanip kendini
kesti; bu yuzden yerel soz kesme kapali (araya girilemiyor). Simulasyonda AEC 35-50 dB siliyor; gercek cihazda neyin farkli oldugu (gercek yanki
gecikmesi, hoparlor bozulmasi) ancak cihazda olculur.

Adimlar: 1) JARVIS'in ornek cevabi hoparlorden calar, sen SUSARSIN: gercek yanki gecikmesi (GCC-PHAT), AEC'nin sildigi miktar (ERLE) ve
yanlis 'soz kesme' sayisi olculur (uretimdeki EchoCanceller + BargeDetector ile, ayni 30 ms parcalar). 2) Ayni ses yeniden calar, ekranda
'SIMDI KONUS' yazinca normal sesle bir cumle soylersin: kesmenin kac ms'de algilandigi olculur.
Sonuc %APPDATA%\\JARVIS Temiz\\ses_testi.json. Yanki guvenli silindiyse (0 yanlis kesme, ERLE >= 20 dB) ve araya girme algilandiysa ayarlar
(aec_delay_ms = olculen, local_barge = true) yedek alinarak uygulanir; degilse ayar degismez ve kulaklik onerilir.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
FIX = ROOT / "tests" / "ses_fixture"
IN_RATE, OUT_RATE = 16000, 24000
MIN_ERLE = 20.0


def _wav(p: Path) -> np.ndarray:
    with wave.open(str(p), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


def to16(x24: np.ndarray) -> np.ndarray:
    idx = np.linspace(0, len(x24) - 1, int(len(x24) * IN_RATE / OUT_RATE))
    return np.interp(idx, np.arange(len(x24)), x24.astype(np.float32))


def echo_delay(far16: np.ndarray, mic16: np.ndarray, max_ms: int = 800) -> tuple[int, float]:
    """(gecikme ms, tepe guveni). GCC-PHAT: hoparlore giden ses ile mikrofon arasindaki gercek gecikme."""
    n = min(len(far16), len(mic16), IN_RATE * 6)
    a, b = far16[:n].astype(np.float64), mic16[:n].astype(np.float64)
    N = 1 << int(np.ceil(np.log2(2 * n)))
    X = np.fft.rfft(b, N) * np.conj(np.fft.rfft(a, N))
    cc = np.fft.irfft(X / (np.abs(X) + 1e-9), N)
    m = int(IN_RATE * max_ms / 1000)
    seg = cc[:m]
    k = int(np.argmax(seg))
    conf = float(seg[k] / (np.median(np.abs(seg)) + 1e-12))
    return int(round(k * 1000 / IN_RATE)), round(conf, 1)


def analyze(far24: np.ndarray, mic16: np.ndarray, delay_hint: int, user_onset: float | None = None) -> dict:
    """Uretimdeki yolu birebir izler: 30 ms parcalar, once far(), sonra near(); BargeDetector kararlari sayilir."""
    import jarvis
    import yanki
    aec = yanki.EchoCanceller(delay_hint)
    clock = {"t": 0.0}
    aec.clock = lambda: clock["t"]                       # far gecmisi kayit zamanina gore (uretimdeki gibi)
    det = jarvis.make_barge_detector({"barge_rule": "akilli"}, aec)
    step24, step16 = jarvis.CHUNK * OUT_RATE // IN_RATE, jarvis.CHUNK
    cuts, ducks, first, e_raw, e_cl = 0, 0, None, 0.0, 0.0
    for i in range(min(len(far24) // step24, len(mic16) // step16)):
        t = i * step16 / IN_RATE
        clock["t"] = t
        aec.far(far24[i * step24:(i + 1) * step24].tobytes())
        raw = mic16[i * step16:(i + 1) * step16].tobytes()
        clean = aec.near(raw) or raw
        duck, cut = det.inspect(clean, jarvis.rms(raw), jarvis.rms(clean), aec.far_frames >= 20, raw=raw, now=t + 0.03)
        before = user_onset is None or t < user_onset
        if before:
            cuts += cut
            ducks += duck
            if t > 1.0:
                e_raw += jarvis.rms(raw) ** 2
                e_cl += jarvis.rms(clean) ** 2
        elif cut and first is None:
            first = t - user_onset
    return {"yanlis_kesme": int(cuts), "yanlis_kisma": int(ducks), "erle_db": round(10 * np.log10(max(e_raw, 1) / max(e_cl, 1)), 1),
            "kesme_gecikmesi_ms": None if first is None else int(first * 1000)}


def record_while_playing(pa, far24: np.ndarray, extra_s: float = 0.6, prompt_at: float | None = None) -> tuple[np.ndarray, float]:
    """far24'u hoparlorden calarken mikrofonu kaydeder (JARVIS'teki ayni ayarlar). (kayit, istem ani sn)."""
    import pyaudio
    import jarvis
    mic = pa.open(format=pyaudio.paInt16, channels=1, rate=IN_RATE, input=True, frames_per_buffer=jarvis.CHUNK)
    out = pa.open(format=8, channels=1, rate=OUT_RATE, output=True, frames_per_buffer=1024)
    rec: list[bytes] = []
    stop = threading.Event()
    t0 = time.perf_counter()

    def grab():
        while not stop.is_set():
            rec.append(mic.read(jarvis.CHUNK, False))
    th = threading.Thread(target=grab, daemon=True)
    th.start()
    said = None
    data = far24.tobytes()
    for i in range(0, len(data), 2048):
        if prompt_at is not None and said is None and time.perf_counter() - t0 >= prompt_at:
            said = time.perf_counter() - t0
            print("\n>>> ŞİMDİ KONUŞ (normal sesle): 'Jarvis, bir saniye dur.' <<<\n", flush=True)
        out.write(data[i:i + 2048])
    time.sleep(extra_s)
    stop.set()
    th.join(1)
    for s in (mic, out):
        s.stop_stream()
        s.close()
    return np.frombuffer(b"".join(rec), np.int16), (said or 0.0)


def speech_onset(mic16: np.ndarray, after: float, far_level: float) -> float | None:
    """Istemden sonra mikrofonda yankinin belirgin ustune cikan ilk an (kaba; yalniz kesme gecikmesini olcmek icin)."""
    frame = IN_RATE // 50
    for i in range(int(after * IN_RATE) // frame, len(mic16) // frame):
        if float(np.sqrt(np.mean(mic16[i * frame:(i + 1) * frame].astype(np.float64) ** 2))) > max(1500.0, far_level * 2.5):
            return i * frame / IN_RATE
    return None


def decide(r1: dict, r2: dict | None) -> tuple[bool, str]:
    if r1["yanlis_kesme"] > 0:
        return False, f"JARVIS'in kendi sesi {r1['yanlis_kesme']} kez 'araya girme' sanıldı: araya girme KAPALI kalmalı (kulaklık önerilir)."
    if r1["erle_db"] < MIN_ERLE:
        return False, f"Yankı engelleme yankıyı yalnız {r1['erle_db']} dB siliyor (en az {MIN_ERLE:.0f} gerekir): araya girme KAPALI kalmalı."
    if not r2 or r2.get("kesme_gecikmesi_ms") is None:
        return False, "Yankı güvenli ama konuşman algılanmadı (çok kısık konuşmuş olabilirsin); testi tekrarla."
    return True, f"Yankı güvenli silindi ({r1['erle_db']} dB, yanlış kesme yok) ve araya girme {r2['kesme_gecikmesi_ms']} ms'de algılandı: araya girme AÇILABİLİR."


def apply(ok: bool, delay_ms: int, settings_file: Path) -> str:
    d = json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.is_file() else {}
    new = {**d, "aec_delay_ms": int(delay_ms), "aec_delay_fixed": True} if ok else dict(d)
    if ok:
        new["local_barge"] = True
        new["barge_rule"] = "akilli"
    if new == d:
        return "Ayar değişmedi."
    if settings_file.is_file():
        shutil.copy(settings_file, settings_file.with_name("ayarlar.onceki-ses-testi.json"))
    import saglamlik
    saglamlik.yaz_json(settings_file, new)                     # BOM'suz, atomik (BOM'lu dosya bozuk sayiliyordu)
    return f"Ayarlar güncellendi (yedek: ayarlar.onceki-ses-testi.json): yankı gecikmesi {delay_ms} ms, araya girme açık. JARVIS'i yeniden aç."


def main() -> None:
    import pyaudio
    sys.stdout.reconfigure(encoding="utf-8")
    app = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
    far24 = _wav(FIX / "jarvis_cevap_24k.wav")[: OUT_RATE * 6]
    pa = pyaudio.PyAudio()
    print("1/2: JARVIS'in sesi hoparlörden çalacak. Lütfen 6 saniye SESSİZ kal...", flush=True)
    time.sleep(1.5)
    mic1, _ = record_while_playing(pa, far24)
    delay, conf = echo_delay(to16(far24), mic1)
    level = float(np.sqrt(np.mean(mic1.astype(np.float64) ** 2)))
    r1 = analyze(far24, mic1, delay)
    print(f"   yankı gecikmesi {delay} ms (güven {conf}), mikrofondaki yankı seviyesi {level:.0f}, AEC silme {r1['erle_db']} dB, yanlış kesme {r1['yanlis_kesme']}", flush=True)
    r2 = None
    if r1["yanlis_kesme"] == 0:
        print("2/2: Ses yeniden çalacak; ekranda 'ŞİMDİ KONUŞ' yazınca normal sesle konuş.", flush=True)
        time.sleep(1.5)
        mic2, said = record_while_playing(pa, far24, prompt_at=2.5)
        onset = speech_onset(mic2, said, level)
        r2 = analyze(far24, mic2, delay, onset) if onset else {"kesme_gecikmesi_ms": None}
        print(f"   konuşma başladı {onset if onset is None else round(onset, 2)} sn; araya girme algılama {r2['kesme_gecikmesi_ms']} ms", flush=True)
    pa.terminate()
    ok, why = decide(r1, r2)
    print("\nSONUÇ:", why, flush=True)
    res = {"zaman": time.strftime("%Y-%m-%d %H:%M"), "gecikme_ms": delay, "gecikme_guveni": conf, "yanki_seviyesi": round(level), "sessiz": r1, "konusma": r2,
           "uygun": ok, "aciklama": why}
    app.mkdir(parents=True, exist_ok=True)
    (app / "ses_testi.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(apply(ok, delay, app / "ayarlar.json"), flush=True)


if __name__ == "__main__":
    main()
