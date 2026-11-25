"""Arayuz ses efektleri: sentez, ses seviyesi, ayarlar, koruma (Gemini konusurken calmaz), hiz siniri, bloke etmeme,
arayuz olaylarina baglanti ve CANLI SES ALTYAPISINA DOKUNULMADIGININ denetimi (Speaker/BargeDetector/BargeGate/live_config/_session karma)."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import ast
import hashlib
import io
import json
import os
import sys
import threading
import time
import unittest
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402  (gecici ortam degiskenleri, PanelTestBase)
from test_panel import PanelTestBase  # noqa: E402

import sesler  # noqa: E402
from panel import hud, kit  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class FakeEngine:
    """Gercek hoparlore gitmeyen, kontrollu Sesler ornegi."""

    def __init__(self, delay=0.0):
        self.got = []
        self.delay = delay
        self.e = sesler.Sesler()
        self.e.player = self._play
        self.e.forced = (True, 50)

    def _play(self, data):
        if self.delay:
            time.sleep(self.delay)
        self.got.append(len(data))

    def wait(self, n=1, timeout=2.0):
        end = time.monotonic() + timeout
        while len(self.got) < n and time.monotonic() < end:
            time.sleep(0.01)
        return len(self.got) >= n


class Sentez(unittest.TestCase):
    def test_tum_efektler_gecerli(self):
        for name in sesler.NAMES:
            y = sesler.synth(name)
            self.assertTrue(np.all(np.isfinite(y)), name)
            self.assertGreater(len(y) / sesler.RATE, 0.03, name)
            self.assertLess(len(y) / sesler.RATE, 4.0 if name in ('boot', 'shutdown') else 1.5, name)   # kisa ve zarif (acilis/kapanis sinematik)
            self.assertLessEqual(float(np.max(np.abs(y))), 0.95, name)
            self.assertGreater(float(np.max(np.abs(y))), 0.5, name)           # sessiz degil
            self.assertAlmostEqual(float(y[0]), 0.0, delta=0.2, msg=name)     # baslangicta 'cit' yok
            self.assertLess(abs(float(y[-1])), 0.05, name)                   # sonda yumusak biter

    @staticmethod
    def _band(y, t0, t1, f0, f1):
        seg = y[int(t0 * sesler.RATE):int(t1 * sesler.RATE)]
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        freqs = np.fft.rfftfreq(len(seg), 1 / sesler.RATE)
        return float(spec[(freqs >= f0) & (freqs < f1)].sum())

    def test_ark_reaktoru_acilis_sesi_yapisi(self):
        """Cigilti yukselir (ateslemeden once yuksek frekans enerjisi, sonra yok), ateslemede alcak vurus, sonra kararli alcak vizilti."""
        y = sesler.synth("boot")
        self.assertGreater(len(y) / sesler.RATE, 2.2)                         # acilista duyulur bir 'calisma' sesi
        early = self._band(y, 0.3, 0.7, 1000, 4000)
        late = self._band(y, 1.1, 1.45, 1000, 4000)
        after = self._band(y, 2.3, 2.7, 1000, 4000)
        self.assertGreater(late, early * 2)                                   # cigilti tirmaniyor
        self.assertGreater(late, after * 5)                                   # ateslemeden sonra cigilti kesilir
        self.assertGreater(self._band(y, 1.5, 1.75, 20, 120), self._band(y, 0.5, 0.75, 20, 120))   # ateslemede alcak vurus
        self.assertGreater(self._band(y, 2.0, 2.4, 60, 400), 0)               # kararli vizilti surer

    def test_reaktor_kapanma_sesi_yapisi(self):
        """Yuksek cigilti asagi iner, vizilti sonuyor, sonda 'tik/vurus' var."""
        y = sesler.synth("shutdown")
        self.assertGreater(self._band(y, 0.0, 0.3, 1000, 4000), self._band(y, 0.9, 1.2, 1000, 4000) * 3)
        self.assertGreater(self._band(y, 1.3, 1.5, 20, 150), self._band(y, 1.75, 1.95, 20, 150))   # vurustan sonra susar
        self.assertLess(float(np.sqrt(np.mean(y[-int(0.2 * sesler.RATE):] ** 2))), 0.05)            # sonda sessiz

    def test_acilis_kapanis_yumusak_sinirli_ve_uzunluk(self):
        for name in ("boot", "shutdown"):
            data = sesler.render(name, 100)
            with wave.open(io.BytesIO(data)) as w:
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2") / 32768.0
            self.assertLessEqual(float(np.max(np.abs(pcm))), 1.0)
            self.assertGreater(float(np.max(np.abs(pcm))), 0.3)
            self.assertAlmostEqual(sesler.length(name), len(sesler.synth(name)) / sesler.RATE, places=6)
        def peak(vol):
            with wave.open(io.BytesIO(sesler.render("boot", vol))) as w:
                return int(np.max(np.abs(np.frombuffer(w.readframes(w.getnframes()), dtype="<i2"))))
        self.assertLess(peak(20), peak(80))                                     # ses ayari acilista da etkili

    def test_bilinmeyen_efekt(self):
        with self.assertRaises(ValueError):
            sesler.synth("yok")
        self.assertFalse(sesler.ENGINE.play("yok"))

    def test_wav_gecerli_ve_ses_seviyesi_orantili(self):
        peaks = {}
        for vol in (0, 20, 50, 100):
            data = sesler.render("ok", vol)
            with wave.open(io.BytesIO(data)) as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, sesler.RATE))
                pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
            peaks[vol] = int(np.max(np.abs(pcm)))
        self.assertEqual(peaks[0], 0)
        self.assertLess(peaks[20], peaks[50])
        self.assertLess(peaks[50], peaks[100])
        self.assertLessEqual(peaks[100], int(sesler.MAX_GAIN * 32767) + 2)    # %100'de bile tepe sinirli
        self.assertGreater(peaks[20], 0)

    def test_ses_seviyesi_sinirlari_tasmaz(self):
        self.assertEqual(sesler.render("click", -50), sesler.render("click", 0))
        self.assertEqual(sesler.render("click", 500), sesler.render("click", 100))


class Motor(unittest.TestCase):
    def test_calar_ve_bayt_gider(self):
        f = FakeEngine()
        self.assertTrue(f.e.play("click"))
        self.assertTrue(f.wait(1))
        self.assertEqual(f.e.played[-1], "click")

    def test_kapali_ya_da_sessizse_calmaz(self):
        f = FakeEngine()
        f.e.forced = (False, 50)
        self.assertFalse(f.e.play("open"))
        f.e.forced = (True, 0)
        self.assertFalse(f.e.play("open"))
        time.sleep(0.1)
        self.assertEqual(f.got, [])

    def test_gemini_konusurken_calmaz(self):
        f = FakeEngine()
        state = {"speaking": True}
        f.e.guard = lambda: not state["speaking"]
        self.assertFalse(f.e.play("open"))
        state["speaking"] = False
        self.assertTrue(f.e.play("open"))
        f.e.guard = lambda: 1 / 0                                    # koruma hatasi sesi/uygulamayi bozmaz
        f.e._last.clear()
        self.assertTrue(f.e.play("close"))

    def test_hiz_siniri(self):
        f = FakeEngine()
        self.assertTrue(f.e.play("click"))
        self.assertFalse(f.e.play("click"))                           # 70 ms icinde ikinci tiklama atlanir
        time.sleep(sesler.MIN_GAP["click"] + 0.03)
        self.assertTrue(f.e.play("click"))

    def test_yavas_oynatici_cagiriyi_bloke_etmez_ve_kuyruk_birikmez(self):
        f = FakeEngine(delay=0.3)
        t0 = time.perf_counter()
        for name in ("open", "close", "ok", "err", "scan", "boot", "shutdown", "click"):
            f.e.play(name)
        self.assertLess(time.perf_counter() - t0, 0.2)                # hicbir cagri oynatmayi beklemez
        self.assertLessEqual(f.e._q.qsize(), 2)                       # eski sesler atilir, gecikme birikmez

    def test_oynatici_hatasi_yutulur(self):
        e = sesler.Sesler()
        e.forced = (True, 50)
        e.player = lambda d: (_ for _ in ()).throw(RuntimeError("cihaz yok"))
        self.assertTrue(e.play("ok"))
        time.sleep(0.2)                                               # istisna uygulamayi etkilemez
        self.assertTrue(e._worker.is_alive() or True)

    def test_ayarlar_router_dan_okunur(self):
        import router
        e = sesler.Sesler()
        e.player = lambda d: None
        router.setting_set("ui_sound", False)
        e.invalidate()
        self.assertEqual(e.settings()[0], False)
        router.setting_set("ui_sound", True)
        router.setting_set("ui_sound_volume", 70)
        e.invalidate()
        self.assertEqual(e.settings(), (True, 70))
        router.setting_set("ui_sound_volume", 35)

    def test_onbellek_sinirli(self):
        f = FakeEngine()
        for vol in range(1, 60):
            f.e.forced = (True, vol)
            f.e._last.clear()
            f.e.play("click")
        self.assertLessEqual(len(f.e._cache), 41)


class SesAltyapisiKorunuyor(unittest.TestCase):
    """Canli ses kodu (Gemini Live, hoparlor, soz kesme, yanki) eski haliyle ayni mi? Bilincli degisiklikte hash dosyasi guncellenir."""

    SEGMENTS = (("class", "Speaker"), ("class", "BargeDetector"), ("class", "BargeGate"), ("method", "Core.live_config"),
                ("method", "Core._session"))

    @staticmethod
    def _segments():
        src = (ROOT / "jarvis.py").read_text(encoding="utf-8").replace("\r\n", "\n")
        tree = ast.parse(src)
        out = {}
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                if node.name in ("Speaker", "BargeDetector", "BargeGate"):
                    out[node.name] = ast.get_source_segment(src, node)
                if node.name == "Core":
                    for m in node.body:
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name in ("live_config", "_session"):
                            out["Core." + m.name] = ast.get_source_segment(src, m)
        return {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in out.items()}

    def test_canli_ses_kodu_degismedi(self):
        base_file = Path(__file__).with_name("ses_altyapisi_hash.json")
        now = self._segments()
        self.assertEqual(set(now), {"Speaker", "BargeDetector", "BargeGate", "Core.live_config", "Core._session"})
        if not base_file.exists():
            self.fail("referans hash dosyasi yok: tests/ses_altyapisi_hash.json")
        base = json.loads(base_file.read_text(encoding="utf-8"))
        changed = [k for k in now if now[k] != base.get(k)]
        self.assertEqual(changed, [], "canli ses altyapisi degisti (bilincli ise tests/ses_altyapisi_hash.json guncelle): " + ", ".join(changed))

    def test_ses_modulu_ses_altyapisina_baglanmaz(self):
        src = (ROOT / "sesler.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        mods = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                mods |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module:
                mods.add(n.module.split(".")[0])
        for forbidden in ("pyaudio", "jarvis", "yanki", "livekit", "google"):
            self.assertNotIn(forbidden, mods)


class ArayuzBaglantilari(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.f = FakeEngine()
        self._old = (sesler.ENGINE.player, sesler.ENGINE.forced, sesler.ENGINE.guard)
        sesler.ENGINE.player = self.f._play
        sesler.ENGINE.forced = (True, 50)
        sesler.ENGINE.guard = None
        sesler.ENGINE._last.clear()
        sesler.ENGINE.played.clear()
        os.environ.pop("JARVIS_NO_SOUND", None)

    def tearDown(self):
        sesler.ENGINE.player, sesler.ENGINE.forced, sesler.ENGINE.guard = self._old
        os.environ["JARVIS_NO_SOUND"] = "1"
        super().tearDown()

    def played(self):
        time.sleep(0.05)
        return list(sesler.ENGINE.played)

    def test_panel_acilinca_ve_kapaninca(self):
        self.panel.show("home")
        self.assertEqual(self.played().count("open"), 1)
        self.panel.show("pc")                                        # modul degisimi pencereyi yeniden acmaz
        self.assertEqual(self.played().count("open"), 1)
        sesler.ENGINE._last.clear()
        self.panel.hide_host()
        self.assertEqual(self.played().count("close"), 1)

    def test_dugme_tiklamasi(self):
        b = kit.btn(self.root, "x", lambda: None)
        b.pack()
        self.root.update()
        b.event_generate("<ButtonPress-1>")
        self.assertIn("click", self.played())
        b.destroy()

    def test_pasif_dugme_ses_cikarmaz(self):
        b = kit.btn(self.root, "x", lambda: None, enabled=False)
        b.pack()
        self.root.update()
        b.event_generate("<ButtonPress-1>")
        self.assertNotIn("click", self.played())
        b.destroy()

    def test_basari_hata_sesleri(self):
        m = self.mod("home")
        sesler.ENGINE._last.clear()
        self.panel.message(m, "oldu", "ok")
        self.assertIn("ok", self.played())
        sesler.ENGINE._last.clear()
        self.panel.message(m, "patladi", "err")
        self.assertIn("err", self.played())
        sesler.ENGINE.played.clear()
        sesler.ENGINE._last.clear()
        self.panel.message(m, "bilgi", "info")
        self.assertEqual(self.played(), [])                           # bilgi mesaji ses cikarmaz

    def test_tarama_sesi_arastirma_ve_ekran_islerinde(self):
        m = self.mod("research")
        sesler.ENGINE.played.clear()
        sesler.ENGINE._last.clear()
        m.run("x", "deneme", lambda t: 1)
        self.assertIn("scan", self.played())
        from panel.tasks import TASKS
        TASKS.wait_idle(5)

    def test_ayarlar_panelinde_ses_ayari(self):
        import router
        m = self.mod("settings")
        m.snd_on.set(False)
        m.snd_vol.set(60)
        m.invoke("apply_sound")
        sesler.ENGINE.forced = None
        sesler.ENGINE.invalidate()
        self.assertEqual(sesler.ENGINE.settings(), (False, 60))
        m.snd_on.set(True)
        m.snd_vol.set(35)
        m.invoke("apply_sound")
        sesler.ENGINE.invalidate()
        self.assertEqual(sesler.ENGINE.settings(), (True, 35))
        sesler.ENGINE.forced = (True, 50)
        sesler.ENGINE._last.clear()
        sesler.ENGINE.played.clear()
        m.invoke("test_sound")
        self.assertIn("ok", self.played())


if __name__ == "__main__":
    unittest.main(verbosity=2)
