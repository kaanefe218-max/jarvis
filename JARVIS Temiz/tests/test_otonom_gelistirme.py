"""Otonom gelistirme oturumu (2026-11-28) duzeltmelerinin testleri."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="jarvis_otonom_")
for _k, _v in (("JARVIS_LOG_FILE", "j.log"), ("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_BELLEK_PENDING", "p.json"), ("JARVIS_PCLOG_FILE", "pc.jsonl"),
               ("JARVIS_PERF_FILE", "perf.jsonl"), ("JARVIS_SETTINGS_FILE", "a.json"), ("JARVIS_YT_FILE", "yt.dpapi"),
               ("JARVIS_PROJE_DIR", "kanallar"), ("JARVIS_GEMINI_KEY_FILE", "k.dpapi"), ("JARVIS_ANAHTAR_FILE", "an.dpapi"),
               ("JARVIS_ANAHTAR_DURUM_FILE", "ad.json")):
    os.environ.setdefault(_k, os.path.join(_TMP, _v))     # gercek %APPDATA% verisine dokunma (VeriYalitimi)
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
os.environ.setdefault("JARVIS_NO_SOUND", "1")

import jarvis  # noqa: E402


class OturumDevamAnahtari(unittest.TestCase):
    """1008 'session not found or expired' model hatasi DEGILDIR: ayni modelle yeni oturum acilmali."""

    def test_suresi_dolmus_oturum_taninir(self):
        self.assertTrue(jarvis.stale_resume("1008 None. BidiGenerateContent session not found or expired"))
        self.assertTrue(jarvis.stale_resume("received 1008 (policy violation) Requested entity was not found."))

    def test_model_bulunamadi_karistirilmaz(self):
        self.assertFalse(jarvis.stale_resume("404 NOT_FOUND. models/gemini-x is not found for API version v1alpha"))
        self.assertFalse(jarvis.stale_resume("1011 Internal error encountered."))
        self.assertFalse(jarvis.stale_resume(""))

    def test_ana_dongu_model_degistirmeden_once_bakar(self):
        src = (ROOT / "jarvis.py").read_text(encoding="utf-8")
        i = src.index("if self.resume_handle and stale_resume(msg):")
        j = src.index('if "not found" in msg or "not supported" in msg')
        self.assertLess(i, j)


class HatirlaticiGunu(unittest.TestCase):
    """Canli test 2026-11-28: 'yarin dortte hatirlat' bugun 16:00'a kuruluyordu (arac yalniz SS:DD aliyordu)."""

    def setUp(self):
        import notlar
        self.n = notlar
        self._df = notlar.DATA_FILE
        notlar.DATA_FILE = Path(_TMP) / f"n{os.getpid()}_{id(self)}.json"

    def tearDown(self):
        self.n.DATA_FILE = self._df

    def test_yarin_ve_obur_gun(self):
        import datetime as dt
        today = dt.date.today()
        self.assertEqual(self.n._parse_when("yarın 16:00").date(), today + dt.timedelta(days=1))
        self.assertEqual(self.n._parse_when("yarin saat 09:30").hour, 9)
        self.assertEqual(self.n._parse_when("öbür gün 10:00").date(), today + dt.timedelta(days=2))
        self.assertEqual(self.n._parse_when("bugün 23:59").date(), today)
        self.assertEqual(self.n._parse_when("01.02.2030 08:15"), dt.datetime(2030, 2, 1, 8, 15))
        self.assertEqual(self.n._parse_when("25.12 09:30").month, 12)          # eski bicim aynen

    def test_cevap_gunu_soyler(self):
        r = self.n.set_reminder("Dişçi", "yarın 16:00")
        self.assertIn("yarın", r)
        self.assertIn("16:00", r)
        self.assertIn("anlayamadım", self.n.set_reminder("x", "yarın saçma"))
        desc = next(d for d in self.n.DECLARATIONS if d["name"] == "set_reminder")["parameters"]["properties"]["at"]["description"]
        self.assertIn("yarin SS:DD", desc)


class HavaYarin(unittest.TestCase):
    """Canli test 2026-11-28: 'yarin Istanbul'da hava' -> su anki hava donuyor, JARVIS onu 'yarin' diye anlatiyordu."""
    PAYLOAD = {"current_condition": [{"temp_C": "15", "FeelsLikeC": "14", "humidity": "81", "weatherDesc": [{"value": "Overcast"}]}],
               "weather": [
                   {"maxtempC": "16", "mintempC": "10", "hourly": [{"time": "1200", "chanceofrain": "20", "weatherDesc": [{"value": "Cloudy"}]}]},
                   {"maxtempC": "12", "mintempC": "7", "hourly": [{"time": "0", "chanceofrain": "10", "weatherDesc": [{"value": "Clear"}]},
                                                                  {"time": "1200", "chanceofrain": "85", "weatherDesc": [{"value": "Light rain"}]}]}]}

    def test_yarin_tahmini(self):
        from unittest import mock
        import hava
        with mock.patch.object(hava, "_fetch", lambda t: self.PAYLOAD):
            r = hava.get_weather("Istanbul", gun="yarın")
            self.assertIn("yarın hava tahmini", r)
            self.assertIn("en yüksek 12", r)
            self.assertIn("yüzde 85", r)
            self.assertIn("light rain", r)
            self.assertNotIn("15 derece", r)                      # su anki hava yarin diye verilmez
            s = hava.get_weather("Istanbul")
            self.assertIn("şu anki hava: 15 derece", s)
            self.assertIn("en yüksek 16", s)
            self.assertIn("alınamadı", hava.get_weather("Istanbul", gun="öbür gün"))   # 3. gun yok: uydurmaz
        desc = hava.DECLARATIONS[0]["parameters"]["properties"]["gun"]["description"]
        self.assertIn("yarin", desc)


class NeuralSesliBildirim(unittest.TestCase):
    """Canli test 2026-11-28: neural_gorev 'bitince haber verecegim' dedi, sonuc yalniz ekrana yazildi."""

    def test_sesli_gorev_sonucu_soylenir(self):
        import queue
        from types import SimpleNamespace
        said = []
        app = SimpleNamespace(events=queue.Queue(), core=SimpleNamespace(say_text=said.append))
        jarvis.App._neural_notify(app, "🧠 Neural: \"Araştırma\" tamamlandı. özet", origin="ses")
        jarvis.App._neural_notify(app, "🧠 Neural: \"Studio\" tamamlandı.", origin="jarvis")   # Studio kendisi soyler: tekrar yok
        self.assertEqual(said, ["Neural: \"Araştırma\" tamamlandı. özet"])
        self.assertEqual(app.events.qsize(), 2)

    def test_motor_kaynagi_iletir_eski_imza_da_calisir(self):
        src = (ROOT / "neural" / "motor.py").read_text(encoding="utf-8")
        self.assertIn("self.notify(text, origin=t.origin)", src)
        self.assertIn("except TypeError:", src)


class BugunNeYaptin(unittest.TestCase):
    def setUp(self):
        import gelisim_rapor
        self.g = gelisim_rapor
        self.d = Path(tempfile.mkdtemp(prefix="jarvis_rapor_"))
        self.f = self.d / "r.md"
        self._old = os.environ.get("JARVIS_GELISTIRME_RAPORU")
        os.environ["JARVIS_GELISTIRME_RAPORU"] = str(self.f)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("JARVIS_GELISTIRME_RAPORU", None)
        else:
            os.environ["JARVIS_GELISTIRME_RAPORU"] = self._old

    def test_rapor_yoksa_uydurmaz(self):
        r = self.g.gelistirme_raporu()
        self.assertIn("bulunamadı", r)
        self.assertIn("anlatma", r)

    def test_ozet_ve_konu_secimi(self):
        self.f.write_text("# R\n## Kısa özet\n- **Söz kesme** düzeldi `x`\n## Güncel durum\nsürüyor\n"
                          "## Bulunan ve düzeltilen hatalar\n1. model geçişi\n## Testler\n10/10\n", encoding="utf-8")
        r = self.g.gelistirme_raporu()
        self.assertIn("Söz kesme düzeldi x", r)          # markdown sadeleşti
        self.assertIn("sürüyor", r)
        self.assertNotIn("10/10", r)
        h = self.g.gelistirme_raporu("hangi hataları düzelttin")
        self.assertIn("model geçişi", h)
        self.assertLess(len(self.g.gelistirme_raporu()), self.g.LIMIT + 400)

    def test_arac_kayitli_ve_salt_okunur(self):
        import araclar
        import niyet
        self.assertIn("gelistirme_raporu", araclar.HANDLERS)
        self.assertIn("gelistirme_raporu", niyet.GREET_OK)
        self.assertIn("gelistirme_raporu", jarvis.SYSTEM_PROMPT)
        self.assertTrue(jarvis.SYSTEM_PROMPT.rstrip().endswith(jarvis.REELS_RULE.strip()))   # REELS_RULE hala en sonda
        self.assertTrue((ROOT / "JARVIS_GELISTIRME_RAPORU.md").is_file())


if __name__ == "__main__":
    unittest.main()
