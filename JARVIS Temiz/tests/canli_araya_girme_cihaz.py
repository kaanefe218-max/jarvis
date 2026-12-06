"""GERCEK cihazda araya girme olcumu (elle; hoparlorden ~36 sn ses calar). Gemini'ye baglanmaz.

Uretimdeki yolu birebir kullanir: jarvis.Speaker (gercek hoparlor, far() beslemesi), yanki.EchoCanceller (gecikme uretimdeki gibi
PortAudio'dan olculur), mikrofon 30 ms parcalar, jarvis.make_barge_detector() (ayarlardaki kural). JARVIS'in cevabi Gemini gibi
gercek zamandan hizli parcalarla Speaker'a verilir. Oda kaynaklari (kullanici sesi proxy'si, klavye tiklamasi, masa vuruntusu)
AYRI bir cikis akisindan calar ve AEC'ye 'far' olarak verilmez: AEC icin gercek bir oda kaynagidir.

Olculen: JARVIS konusurken (kullanici susarken) yanlis kesme sayisi, klavye/masa yanlis kesmesi, kullanici araya girince kesme gecikmesi.
Kullanim:  python tests/canli_araya_girme_cihaz.py [--yuk] [--kullanici-db -6] [--kayit klasor]
  --yuk : ayni anda CPU yuku (uretimde Reels/whisper calisirken olan zamanlama kaymasi)
Sonuc JSON stdout'a; --kayit verilirse ham mikrofon, temiz ses ve far()/near() zaman damgalari kaydedilir (cevrimdisi esik ayari icin).
NOT: kullanici sesi hoparlorden calindigi icin gercek insan sesi DEGILDIR (yonu/uzakligi farkli); gercek insanla dogrulama ayrica gerekir.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_FILE", str(Path(os.environ.get("TEMP", ".")) / "jarvis_cihaz_test.log"))

import jarvis  # noqa: E402
import yanki  # noqa: E402

FIX = ROOT / "tests" / "ses_fixture"
IN, OUT, CH = jarvis.IN_RATE, jarvis.OUT_RATE, jarvis.CHUNK


def _wav(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32), w.getframerate()


def _up(x: np.ndarray, r: int) -> np.ndarray:
    return x if r == OUT else np.interp(np.linspace(0, len(x) - 1, int(len(x) * OUT / r)), np.arange(len(x)), x)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) if len(x) else 0.0


def build(user_db: float, seed: int = 1, only_jarvis: bool = False):
    """(jarvis 24k, oda 24k, olaylar). Zaman 0 = JARVIS'in ilk sesi. only_jarvis: ~45 sn yalniz JARVIS (yanki kacagi istatistigi)."""
    rng = np.random.default_rng(seed)
    j, _ = _wav(FIX / "jarvis_uzun_24k.wav")
    j = j / np.abs(j).max() * 0.85 * 32767
    if only_jarvis:
        c, _ = _wav(FIX / "jarvis_cevap_24k.wav")
        gap = np.zeros(int(OUT * 0.7))
        j = np.concatenate([j, gap, c / np.abs(c).max() * 0.85 * 32767, gap, j[: OUT * 12]])
        return j.astype(np.int16), np.zeros(len(j) + OUT, np.int16), {"jarvis": [0.0, len(j) / OUT], "user": [], "click": [-9, -9], "knock": []}
    total = len(j) + int(OUT * 4.0)
    room = np.zeros(total)
    jr = _rms(j[np.abs(j) > 200])
    ev = {"jarvis": [0.0, len(j) / OUT], "user": [], "click": [4.5, 7.5], "knock": [8.0, 8.7, 9.4]}
    for name, at in (("kullanici_dakika_16k", 10.5), ("kullanici_hava_16k", 16.5)):
        u, r = _wav(FIX / f"{name}.wav")
        u = _up(u, r)
        voiced = np.abs(u) > 300
        u = u / _rms(u[voiced]) * jr * 10 ** (user_db / 20)
        s = int(OUT * at)
        room[s:s + len(u)] += u[: total - s]
        first = int(np.argmax(voiced))           # TTS dosyasinin basindaki sessizlik konusma sayilmaz
        ev["user"].append([name, round(at + first / OUT, 3), round(at + len(u) / OUT, 3)])
    t = ev["click"][0]
    while t < ev["click"][1]:
        n = int(OUT * 0.012)
        tt = np.arange(n) / OUT
        c = rng.normal(0, 1, n) * np.exp(-tt / 0.002) + 0.6 * np.sin(2 * np.pi * 3200 * tt) * np.exp(-tt / 0.004)
        s = int(OUT * t)
        room[s:s + n] += c / np.abs(c).max() * 0.55 * 32767
        t += rng.uniform(0.08, 0.2)
    for at in ev["knock"]:
        n = int(OUT * 0.15)
        tt = np.arange(n) / OUT
        k = np.sin(2 * np.pi * 120 * tt) * np.exp(-tt / 0.03) + 0.5 * rng.normal(0, 1, n) * np.exp(-tt / 0.004)
        s = int(OUT * at)
        room[s:s + n] += k / np.abs(k).max() * 0.8 * 32767
    return j.astype(np.int16), np.clip(room, -32767, 32767).astype(np.int16), ev


def _burn(stop: threading.Event) -> None:
    x = np.random.rand(400, 400)
    while not stop.is_set():
        x = (x @ x) % 1.0


def run(user_db: float = 0.0, load: bool = False, save_dir: str | None = None, act: bool = False,
        settings: dict | None = None, only_jarvis: bool = False, headphone: bool = False) -> dict:
    import pyaudio
    settings = {**jarvis.DEFAULTS, **(settings or {})}
    jv, room, ev = build(user_db, only_jarvis=only_jarvis)
    pa = pyaudio.PyAudio()
    mic = pa.open(format=pyaudio.paInt16, channels=1, rate=IN, input=True, frames_per_buffer=CH)
    aec = yanki.create(int(settings.get("aec_delay_ms", 100)))
    if headphone:
        # Kulaklik vekili: JARVIS'in sesi duyulmayan sanal cikisa (mikrofon duymaz), oda sesleri laptop hoparlorune.
        idx = next((i for i in range(pa.get_device_count()) if pa.get_device_info_by_index(i)["maxOutputChannels"] > 0
                    and "steam streaming speakers" in pa.get_device_info_by_index(i)["name"].lower()), None)
        if idx is None:
            raise SystemExit("kulaklik vekili icin sanal cikis (Steam Streaming Speakers) yok")

        class _Paced:                     # sanal cihaz sesi gercek zamandan hizli tuketiyor: hoparlor gibi gercek zamanda calsin
            def __init__(self, st):
                self.st, self.t = st, None

            def write(self, part):
                self.st.write(part)
                now = time.perf_counter()
                self.t = max(self.t or now, now - 0.15) + len(part) / 2 / OUT
                if self.t - now > 0.15:
                    time.sleep(self.t - now - 0.15)

            def __getattr__(self, k):
                return getattr(self.st, k)

        class _PA:
            def open(self, **kw):
                return _Paced(pa.open(output_device_index=idx, **kw))
        spk = jarvis.Speaker(_PA(), aec)
    else:
        spk = jarvis.Speaker(pa, aec)
    lat = (spk.stream.get_output_latency() + mic.get_input_latency()) * 1000 + 1024 / OUT * 1000
    if not settings.get("aec_delay_fixed"):
        aec.delay_ms = int(min(500, max(40, lat)))
    room_out = pa.open(format=8, channels=1, rate=OUT, output=True, frames_per_buffer=1024)
    det = jarvis.make_barge_detector(settings, aec)
    far_log: list[tuple[float, bytes]] = []
    orig_far = aec.far

    def far_spy(pcm):
        far_log.append((time.perf_counter(), pcm))
        orig_far(pcm)
    aec.far = far_spy

    stop = threading.Event()
    burners = [threading.Thread(target=_burn, args=(stop,), daemon=True) for _ in range(max(1, (os.cpu_count() or 4) - 2))] if load else []
    for b in burners:
        b.start()
    t0 = time.perf_counter() + 0.6

    def feeder():                                   # Gemini gibi: gercek zamandan ~2 kat hizli, 200 ms'lik parcalar
        step = int(OUT * 0.2)
        while time.perf_counter() < t0 - 0.05:
            time.sleep(0.005)
        for i in range(0, len(jv), step):
            if stop.is_set() or cut_state["cleared"]:
                return
            spk.play(jv[i:i + step].tobytes())
            time.sleep(0.1)

    def room_player():
        while time.perf_counter() < t0 + 0.0:
            time.sleep(0.001)
        data = room.tobytes()
        for i in range(0, len(data), 2048):
            room_out.write(data[i:i + 2048])

    cut_state = {"cleared": False}
    threading.Thread(target=feeder, daemon=True).start()
    rp = threading.Thread(target=room_player, daemon=True)
    rp.start()
    raws, cleans, decisions = [], [], []
    end = t0 + len(room) / OUT + 0.5
    while time.perf_counter() < end:
        data = mic.read(CH, False)
        now = time.perf_counter()
        raw = data
        clean = aec.near(data) or data
        busy = spk.busy()
        far_lvl = spk.level
        if busy:
            duck, cut = det.inspect(clean, jarvis.rms(raw), jarvis.rms(clean), aec.far_frames >= 20, raw=raw, now=time.monotonic())
        else:
            det.reset()
            duck = cut = False
        raws.append(raw)
        cleans.append(clean)
        decisions.append((round(now - t0, 3), bool(busy), bool(duck), bool(cut), round(jarvis.rms(raw)), round(jarvis.rms(clean)), round(far_lvl)))
        if cut and act:
            spk.clear()
            cut_state["cleared"] = True
    stop.set()
    rp.join(2)
    spk.close()
    time.sleep(0.2)
    for s in (mic, room_out):
        s.stop_stream()
        s.close()
    pa.terminate()
    # Mikrofona varis gecikmesi (hoparlor + oda + mikrofon tamponu): olaylari mikrofon zamanina kaydirmak icin
    res = score(decisions, ev, lat_ms=aec.delay_ms)
    res.update(olculen_portaudio_gecikmesi_ms=round(lat), aec_gecikme_ms=aec.delay_ms, yuk=load, kullanici_db=user_db, kulaklik=headphone,
               not_="kesme_gecikmesi hoparlore verildigi andan olculur; ses bu laptopta mikrofona ~0,4 sn sonra varir",
               kural=settings.get("barge_rule"))
    if save_dir:
        d = Path(save_dir)
        d.mkdir(parents=True, exist_ok=True)
        for name, chunks in (("mic", raws), ("temiz", cleans)):
            with wave.open(str(d / f"{name}_16k.wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(IN); w.writeframes(b"".join(chunks))
        np.save(d / "far_zaman.npy", np.array([t - t0 for t, _ in far_log]))
        with open(d / "far_24k.raw", "wb") as f:
            for _, p in far_log:
                f.write(p)
        np.save(d / "far_uzunluk.npy", np.array([len(p) for _, p in far_log]))
        (d / "kararlar.json").write_text(json.dumps({"olaylar": ev, "kararlar": decisions, "sonuc": res}, ensure_ascii=False), encoding="utf-8")
    return res


def score(decisions, ev, lat_ms: float = 400) -> dict:
    """Olaylar hoparlor zamaninda; mikrofona en gec ~lat+300 ms sonra varir. Kullanici penceresi disindaki her kesme yanlistir."""
    slack = 0.25 + max(lat_ms, 400) / 1000.0
    users = [(s, e + slack) for _, s, e in ev["user"]]
    cuts = [t for t, _b, _d, c, *_ in decisions if c]
    false = [t for t in cuts if not any(s <= t <= e for s, e in users)]
    in_click = [t for t in false if ev["click"][0] <= t <= ev["click"][1] + slack]
    in_knock = [t for t in false if any(k <= t <= k + 0.15 + slack for k in ev["knock"])]
    hits = []
    for name, s, e in ev["user"]:
        c = [t for t in cuts if s <= t <= e + slack]
        hits.append({"soz": name, "kesme_gecikmesi_ms": int((c[0] - s) * 1000) if c else None})
    return {"yanlis_kesme": len(false), "yanlis_kesme_anlari": [round(t, 2) for t in false][:20],
            "klavye_yanlis": len(in_click), "masa_yanlis": len(in_knock), "araya_girme": hits}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--yuk", action="store_true")
    ap.add_argument("--kullanici-db", type=float, default=0.0)
    ap.add_argument("--kayit")
    ap.add_argument("--kural")
    ap.add_argument("--sadece-jarvis", action="store_true")
    ap.add_argument("--kulaklik", action="store_true", help="JARVIS sesi sanal cikisa (kulaklik vekili)")
    a = ap.parse_args()
    s = {"barge_rule": a.kural} if a.kural else None
    print(json.dumps(run(a.kullanici_db, a.yuk, a.kayit, settings=s, only_jarvis=a.sadece_jarvis, headphone=a.kulaklik), ensure_ascii=False, indent=1))
