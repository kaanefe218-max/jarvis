"""Araya girme (soz kesme): JARVIS konusurken kullanici konusunca ses kesilir, JARVIS'in kendi yankisi/klavye/masa kesmez.

Veri: tests/ses_fixture/cihaz/*.npz = GERCEK laptop hoparloru + mikrofonundan (2026-11-27, tests/canli_araya_girme_cihaz.py)
kaydedilmis ham mikrofon, AEC sonrasi temiz ses ve hoparlore yazilan ses (zaman damgali). Algilayici burada birebir yeniden oynatilir.
Kullanici sesi bu kayitlarda hoparlorden calinan vekildir (gercek insan degil); gercek insanla dogrulama EVDE §1b.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TD = tempfile.mkdtemp(prefix="jarvis_barge_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
for _k, _f in (("JARVIS_ANAHTAR_FILE", "anahtarlar.dpapi"), ("JARVIS_GEMINI_KEY_FILE", "anahtar.dpapi"),   # gercek AppData'ya dokunma
               ("JARVIS_ANAHTAR_DURUM_FILE", "anahtar_durum.json"), ("JARVIS_YT_FILE", "youtube_kanal.dpapi"),
               ("JARVIS_YT_ANALIZ_FILE", "yt_analitik.json"), ("JARVIS_AJAN_FILE", "ajan_gecmisi.json"),
               ("JARVIS_ZAMANLI_FILE", "zamanli.json"), ("JARVIS_PROJE_DIR", "kanallar"), ("JARVIS_BELLEK_DB", "b.db"),
               ("JARVIS_BELLEK_PENDING", "pending.json"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
               ("JARVIS_SETTINGS_FILE", "ayar.json")):
    os.environ.setdefault(_k, os.path.join(_TD, _f))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
os.environ["JARVIS_COKLU"] = "1"

import jarvis  # noqa: E402
import soz_kesme  # noqa: E402

CIHAZ = ROOT / "tests" / "ses_fixture" / "cihaz"
FIX = ROOT / "tests" / "ses_fixture"
try:
    import webrtcvad  # noqa: F401
    HAS_VAD = True
except ImportError:
    HAS_VAD = False


def replay(path: Path, detector_factory=None):
    """Kaydi uretimdeki sirayla oynatir: far parcalari yazilma anlarinda, mikrofon kareleri okunma anlarinda. -> (kesmeler, olaylar)."""
    z = np.load(path, allow_pickle=False)
    ev = json.loads(str(z["olaylar"]))
    far = soz_kesme.FarHistory()
    det = detector_factory() if detector_factory else soz_kesme.EchoAwareBargeDetector(far)
    parts, o = [], 0
    for t, n in zip(z["far_t"], z["far_n"]):
        parts.append((float(t), z["far"][o:o + n]))
        o += n
    clean, raw = z["clean"], z["raw"]
    pi, frames, cuts = 0, 0, []
    for i, (t, busy) in enumerate(zip(z["t"], z["busy"])):
        t = float(t)
        while pi < len(parts) and parts[pi][0] <= t:
            far.add(parts[pi][1], parts[pi][0])
            frames += len(parts[pi][1]) // 160
            pi += 1
        c, r = clean[i * 480:(i + 1) * 480], raw[i * 480:(i + 1) * 480]
        cl, rl = float(np.sqrt(np.mean(c.astype(float) ** 2))), float(np.sqrt(np.mean(r.astype(float) ** 2)))
        if busy:
            _duck, cut = det.inspect(c.tobytes(), rl, cl, frames >= 20, raw=r.tobytes(), now=t)
            if cut:
                cuts.append(t)
        else:
            det.reset()
            if hasattr(det, "idle"):
                det.idle(cl, t)
    return cuts, ev


def false_and_hits(cuts, ev):
    users = [(s + 0.3, e + 0.7) for _, s, e in ev["user"]]             # ses mikrofona ~0,3-0,4 sn sonra varir
    false = [t for t in cuts if not any(a <= t <= b for a, b in users)]
    hits = [next((t for t in cuts if a <= t <= b), None) for a, b in users]
    return false, hits


@unittest.skipUnless(HAS_VAD and CIHAZ.exists(), "webrtcvad ya da cihaz kayitlari yok")
class GercekCihazKayitlari(unittest.TestCase):
    def test_kendi_yankisi_klavye_masa_kesmez_kullanici_keser(self):
        cuts, ev = replay(CIHAZ / "kullanici_klavye_masa_yuk.npz")
        false, hits = false_and_hits(cuts, ev)
        self.assertEqual(false, [], f"yanlis kesme anlari {false}")
        self.assertTrue(all(h is not None for h in hits), f"kullanici sozu kacti: {hits}")
        for (_, s, _e), h in zip(ev["user"], hits):
            self.assertLess(h - s, 1.2, "kesme hoparlore verilisten 1,2 sn'den gec (ses mikrofona ~0,4 sn'de varir)")

    def test_yanki_kacaklari_kesme_sayilmaz(self):
        for name in ("yanki_kacagi.npz", "yanki_kacagi2.npz"):
            cuts, ev = replay(CIHAZ / name)
            false, _ = false_and_hits(cuts, ev)
            self.assertEqual(false, [], f"{name}: JARVIS'in kendi yankisi kesme sanildi {false}")

    def test_eski_kural_ayni_kayitta_kendini_keserdi(self):
        """Veri anlamli mi: eski BargeDetector bu gercek kacaklarin en az birinde JARVIS'i keserdi (2026-11-24 sikayeti)."""
        total = 0
        for name in ("yanki_kacagi.npz", "yanki_kacagi2.npz", "kullanici_klavye_masa_yuk.npz"):
            cuts, ev = replay(CIHAZ / name, jarvis.BargeDetector)
            total += len(false_and_hits(cuts, ev)[0])
        self.assertGreater(total, 0)


def _wav(p):
    with wave.open(str(p), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)


def simulate(gain=0.6, delay_ms=110, est_delay=100, user_at=None, seed=0):
    """Dogrusal oda modeli (test_sohbet.simulate gibi) ama uretimdeki akilli algilayici + far gecmisi + sanal saatle."""
    import yanki
    spk24 = _wav(FIX / "jarvis_cevap_24k.wav")
    usr16 = _wav(FIX / "kullanici_16k.wav")
    spk16 = np.interp(np.linspace(0, len(spk24) - 1, int(len(spk24) * 2 / 3)), np.arange(len(spk24)), spk24)
    rng = np.random.default_rng(seed)
    d = int(16000 * delay_ms / 1000)
    n = int(16000 * 0.155)
    h = np.zeros(n, np.float32)
    h[d] = 1.0
    h[d:] += rng.normal(0, 0.10, n - d) * np.exp(-np.arange(n - d) / (16000 * 0.035))
    mic = np.convolve(spk16, h)[: len(spk16)] * gain + rng.normal(0, 40, len(spk16))
    if user_at is not None:
        s = int(user_at * 16000)
        e = min(len(mic), s + len(usr16))
        mic[s:e] += usr16[: e - s]
    mic = np.clip(mic, -32000, 32000).astype(np.int16)
    spk24i = spk24.astype(np.int16)
    aec = yanki.EchoCanceller(est_delay)
    clock = {"t": 0.0}
    aec.clock = lambda: clock["t"]
    det = jarvis.make_barge_detector({"barge_rule": "akilli"}, aec)
    cuts, first = 0, None
    for i in range(len(mic) // jarvis.CHUNK):
        clock["t"] = i * 0.03
        aec.far(spk24i[i * 720:(i + 1) * 720].tobytes())
        raw = mic[i * jarvis.CHUNK:(i + 1) * jarvis.CHUNK].tobytes()
        clean = aec.near(raw) or raw
        _d, cut = det.inspect(clean, jarvis.rms(raw), jarvis.rms(clean), aec.far_frames >= 20, raw=raw, now=i * 0.03 + 0.03)
        if cut:
            cuts += 1
            first = first if first is not None else i * 0.03
    return cuts, first


try:
    import yanki as _y
    _aec_ok = _y.create(100) is not None
except Exception:  # noqa: BLE001
    _aec_ok = False


@unittest.skipUnless(_aec_ok and HAS_VAD and (FIX / "kullanici_16k.wav").exists(), "livekit/webrtcvad/ses kayitlari yok")
class OdaSimulasyonu(unittest.TestCase):
    def test_yalniz_yanki_kesmez(self):
        for gain in (0.3, 0.6, 1.0):
            for est in (60, 100, 160):
                cuts, _ = simulate(gain=gain, est_delay=est)
                self.assertEqual(cuts, 0, f"yanki kesme sanildi (kazanc {gain}, tahmin {est})")

    def test_kullanici_araya_girince_bir_saniyeden_once_keser(self):
        for gain in (0.3, 0.6, 1.0):
            cuts, first = simulate(gain=gain, user_at=3.0)
            self.assertGreaterEqual(cuts, 1, f"algilanmadi (kazanc {gain})")
            self.assertLess(first - 3.0, 1.0, f"gec: {first - 3.0:.2f} sn")


class FarGecmisi(unittest.TestCase):
    def test_bosluk_sifirla_doldurulur_ve_pencere_dogru_yerden(self):
        f = soz_kesme.FarHistory(seconds=2.0)
        a = np.full(480, 1000, np.int16)
        b = np.full(480, 2000, np.int16)
        f.add(a, 10.0)                       # 10.00-10.03
        f.add(b, 10.5)                       # 0.47 sn bosluk -> sifir; 10.50-10.53
        w = f.window(10.53)
        self.assertTrue(np.all(w == 2000))
        self.assertTrue(np.all(f.window(10.03) == 1000))
        self.assertTrue(np.all(f.window(10.4) == 0))
        self.assertIsNone(f.window(5.0))     # gecmisten eski

    def test_ard_arda_hizli_yazimlar_zaman_cizgisinde_bitisik(self):
        f = soz_kesme.FarHistory(seconds=2.0)
        for i in range(5):
            f.add(np.full(480, 100 * (i + 1), np.int16), 1.0)   # ayni anda yazildi (hoparlor tamponu doluyor)
        self.assertTrue(np.all(f.window(1.15) == 500))
        self.assertTrue(np.all(f.window(1.03) == 100))


class Arayuz(unittest.TestCase):
    def test_varsayilan_akilli_kural_ve_araya_girme_acik(self):
        self.assertTrue(jarvis.DEFAULTS["local_barge"])
        self.assertEqual(jarvis.DEFAULTS["barge_rule"], "akilli")
        self.assertTrue(jarvis.DEFAULTS["aec"])
        self.assertFalse(jarvis.DEFAULTS["full_duplex"])

    def test_kural_secimi(self):
        self.assertIsInstance(jarvis.make_barge_detector({"barge_rule": "akilli"}), soz_kesme.EchoAwareBargeDetector)
        self.assertIsInstance(jarvis.make_barge_detector({"barge_rule": "detector"}), jarvis.BargeDetector)
        self.assertIsInstance(jarvis.make_barge_detector({}), soz_kesme.EchoAwareBargeDetector)

    def test_akilli_modul_bozuksa_araya_girme_kapali_eski_kurala_dusmez(self):
        from unittest import mock
        with mock.patch.dict(sys.modules, {"soz_kesme": None}):        # import hatasi
            d = jarvis.make_barge_detector({"barge_rule": "akilli"})
        self.assertNotIsInstance(d, jarvis.BargeDetector)
        self.assertEqual(d.inspect(bytes(960), 5000, 5000, True, raw=b"", now=1.0), (False, False))

    def test_eski_algilayici_yeni_argumanlari_kabul_eder(self):
        d = jarvis.BargeDetector()
        self.assertEqual(d.inspect(b"\0\0" * 480, 10, 10, True, raw=b"", now=1.0), (False, False))

    def test_kesme_gate_kullanici_duyulunca_uzar(self):
        g = jarvis.BargeGate()
        g.start(100.0)
        g.heard(100.5)
        self.assertTrue(g.suppress(103.0))                       # eskiden 2,5 sn'de acilip eski cevap geri gelirdi
        self.assertFalse(g.suppress(100.0 + jarvis.BargeGate.HEARD_LIMIT + 0.1))
        g2 = jarvis.BargeGate()
        g2.start(100.0)
        self.assertFalse(g2.suppress(100.0 + jarvis.BargeGate.LIMIT + 0.1))   # kimse duyulmadiysa (yanlis kesme) LIMIT sonunda acilir

    def test_beklemeli_kesme_dogrulanmazsa_devam(self):
        """Gercek log 2026-11-28: dogrulanmayan yerel kesme (yanki) cevabi atmamali; bekleme sonunda kapi acilir."""
        g = jarvis.BargeGate()
        g.start(100.0, turn_open=True)
        self.assertTrue(g.pending)
        self.assertFalse(g.suppress(100.2))                      # bekleme: gelen ses kuyruga (hoparlor bekletiliyor)
        self.assertFalse(g.wait_over(100.0 + g.CONFIRM_WAIT - 0.1))
        self.assertTrue(g.wait_over(100.0 + g.CONFIRM_WAIT + 0.01))
        g.finished()                                             # turn_complete beklemede kapiyi acmaz
        self.assertTrue(g.pending)
        g2 = jarvis.BargeGate()
        g2.start(100.0, turn_open=False)
        self.assertFalse(g2.wait_over(100.0 + g2.CONFIRM_WAIT + 0.1))   # cevap bitmisse daha uzun bekler
        g2.confirm(100.5)                                        # eski cevap bitmis + kesme gercek: yeni cevap yutulmasin
        self.assertFalse(g2.active)
        g3 = jarvis.BargeGate()
        g3.start(100.0, turn_open=True)
        g3.heard(100.4)                                          # soz yaziya dokuldu: kesme kesin, eski cevap susturulur
        self.assertFalse(g3.pending)
        self.assertTrue(g3.suppress(103.0))

    def test_hoparlor_bekletme_yeri_korur(self):
        import time

        class S:
            def __init__(self):
                self.out = bytearray()

            def write(self, p):
                self.out += p
                time.sleep(len(p) / 2 / jarvis.OUT_RATE)

        class PA:
            def __init__(self):
                self.s = S()

            def open(self, **_k):
                return self.s

        pa = PA()
        sp = jarvis.Speaker(pa)
        sp.play(b"\x01\x00" * 24000)                             # 1 sn
        time.sleep(0.3)
        sp.hold()
        time.sleep(0.1)
        n = len(pa.s.out)
        time.sleep(0.4)
        self.assertLessEqual(len(pa.s.out) - n, 4096)            # bekletilirken calmadi
        self.assertTrue(sp.busy())
        sp.resume()
        time.sleep(1.2)
        self.assertEqual(len(pa.s.out), 48000)                   # kaldigi yerden, eksiksiz calindi
        sp.close()

    def test_kare_saati_sessizlikten_sonra_geride_kalmaz(self):
        """inspect() yalniz JARVIS konusurken cagrilir; aradaki sessizlik saati geride birakmamali (gercek denemede 45 sn kaymisti)."""
        d = soz_kesme.EchoAwareBargeDetector(None)
        for i in range(50):
            d._frame_time(100.0 + i * 0.03)
        for i in range(1, 950):                           # JARVIS sustu: kareler incelenmez ama idle() ile sayilir
            d.idle(100, 101.47 + i * 0.03, learn=True)
        t = d._frame_time(130.0)
        self.assertAlmostEqual(t, 130.0, delta=0.05)
        burst = [d._frame_time(130.2) for _ in range(5)]   # olay dongusu takildi, 5 kare ayni anda geldi
        self.assertGreater(burst[1] - burst[0], 0.02)     # kareler yine 30 ms aralikli sayilir
        self.assertLessEqual(burst[-1], 130.2 + 1e-6)
        d2 = soz_kesme.EchoAwareBargeDetector(None)       # idle cagrilmasa bile (mikrofon yeniden acildi) geride kalmaz
        for i in range(50):
            d2._frame_time(100.0 + i * 0.03)
        self.assertAlmostEqual(d2._frame_time(130.0), 130.0, delta=0.05)

    def test_lead_frames_ilk_kanittan(self):
        d = soz_kesme.EchoAwareBargeDetector(None)
        self.assertEqual(d.lead_frames(), 0)
        d.hist.extend([(1.00, False), (1.03, True), (1.06, False), (1.09, True)])
        self.assertEqual(d.lead_frames(), 3 + 5)

    def test_algilayici_kodu_korunur(self):
        base = json.loads((ROOT / "tests" / "ses_altyapisi_hash.json").read_text(encoding="utf-8"))
        src = (ROOT / "soz_kesme.py").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(hashlib.sha256(src.encode("utf-8")).hexdigest(), base.get("soz_kesme.py"),
                         "soz_kesme.py degisti: gercek cihaz kayitlariyla dogrulayip tests/ses_altyapisi_hash.json guncelle")


if __name__ == "__main__":
    unittest.main()
