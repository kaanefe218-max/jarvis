"""En iyi ucretsiz Gemini modeli: metin siralama + sogutma (modeller.py), canli model ayari (jarvis.live_config), web_lookup."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import queue
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_modeller_test_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
             ("JARVIS_SETTINGS_FILE", "ayar.json"), ("JARVIS_LOG_FILE", "j.log")):
    os.environ.setdefault(k, os.path.join(_TD, v))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")

import modeller  # noqa: E402


class TextModelleri(unittest.TestCase):
    def setUp(self):
        modeller.reset()

    def test_en_iyi_once_hizli_yedekler_sonda(self):
        m = modeller.text_models()
        self.assertEqual(m[0], "gemini-3.8-flash")
        self.assertEqual(m[:2], ["gemini-3.8-flash", "gemini-3.7-flash"])
        self.assertNotIn("gemini-3.6-flash", m)                       # bir cagrida en fazla 2 'en iyi' model denenir
        self.assertLess(m.index("gemini-3.7-flash"), m.index("gemini-3.5-flash-lite"))
        self.assertEqual(len(m), len(set(m)))

    def test_hata_veren_model_atlanir_sonra_geri_gelir(self):
        modeller.mark_failed("gemini-3.8-flash", RuntimeError("503 UNAVAILABLE high demand"))
        self.assertNotIn("gemini-3.8-flash", modeller.text_models())
        self.assertEqual(modeller.text_models()[0], "gemini-3.7-flash")
        modeller.mark_ok("gemini-3.8-flash")
        self.assertEqual(modeller.text_models()[0], "gemini-3.8-flash")

    def test_sogutma_suresi_dolunca_yeniden_denenir(self):
        modeller.mark_failed("gemini-3.8-flash", RuntimeError("504 DEADLINE_EXCEEDED"))
        with mock.patch.object(modeller.time, "monotonic", return_value=modeller.time.monotonic() + modeller.COOLDOWN_S + 5):
            self.assertEqual(modeller.text_models()[0], "gemini-3.8-flash")

    def test_404_uzun_sure_atlanir(self):
        modeller.mark_failed("gemini-2.5-flash-lite", RuntimeError("404 NOT_FOUND"))
        with mock.patch.object(modeller.time, "monotonic", return_value=modeller.time.monotonic() + modeller.COOLDOWN_S + 5):
            self.assertNotIn("gemini-2.5-flash-lite", modeller.text_models())

    def test_ilgisiz_hata_modeli_cezalandirmaz(self):
        modeller.mark_failed("gemini-3.8-flash", RuntimeError("guvenlik filtresi engelledi"))
        self.assertEqual(modeller.text_models()[0], "gemini-3.8-flash")

    def test_hepsi_sogumadaysa_liste_bos_kalmaz(self):
        for m in modeller.BEST + modeller.LITE:
            modeller.mark_failed(m, RuntimeError("429 quota"))
        self.assertTrue(modeller.text_models())
        self.assertTrue(all(m in modeller.LITE for m in modeller.text_models()))

    def test_limit_ve_ayar_ile_model_one_alma(self):
        self.assertEqual(len(modeller.text_models(limit=3)), 3)
        with mock.patch.object(modeller, "_override", return_value="gemini-3.6-flash"):
            self.assertEqual(modeller.text_models()[0], "gemini-3.6-flash")
        self.assertEqual(modeller.text_models(extra_first="gemini-x")[0], "gemini-x")

    def test_en_iyi_modellere_kisa_zaman_asimi(self):
        self.assertEqual(modeller.attempt_timeout("gemini-3.8-flash", 60_000), modeller.BEST_TIMEOUT_MS)
        self.assertEqual(modeller.attempt_timeout("gemini-3.5-flash-lite", 60_000), 60_000)
        self.assertEqual(modeller.attempt_timeout("gemini-3.8-flash", 10_000), 10_000)


class Yoklama(unittest.TestCase):
    def setUp(self):
        modeller.reset()

    def test_yoklama_calismayan_modeli_soguma_listesine_alir_calisani_birakir(self):
        class Resp:
            text = "OK"

        class Models:
            def generate_content(self, model, contents):
                if model in ("gemini-3.8-flash", "gemini-3.6-flash"):
                    raise RuntimeError("503 UNAVAILABLE")
                return Resp()

        class Client:
            models = Models()

        with mock.patch("google.genai.Client", return_value=Client()):
            modeller.probe_all("x", join_s=5)
        self.assertEqual(set(modeller.status()), {"gemini-3.8-flash", "gemini-3.6-flash"})
        self.assertEqual(modeller.text_models()[0], "gemini-3.7-flash")

    def test_toparlanan_model_yoklamada_listeye_geri_doner(self):
        modeller.mark_failed("gemini-3.8-flash", RuntimeError("503"))

        class Resp:
            text = "OK"

        class Client:
            class models:  # noqa: N801
                @staticmethod
                def generate_content(model, contents):
                    return Resp()

        with mock.patch("google.genai.Client", return_value=Client()):
            modeller.probe_all("x", join_s=5)
        self.assertEqual(modeller.status(), {})

    def test_yakinda_basarili_model_yeniden_yoklanmaz(self):
        """Gereksiz API cagrisi olmasin: basarili modeller TTL boyunca atlanir, hata verenler yoklanir, force hepsini yoklar."""
        calls = []

        class Resp:
            text = "OK"

        class Client:
            class models:  # noqa: N801
                @staticmethod
                def generate_content(model, contents):
                    calls.append(model)
                    return Resp()

        with mock.patch("google.genai.Client", return_value=Client()):
            self.assertEqual(modeller.probe_all("x", join_s=5), 4)           # ilk yoklama: hepsi
            self.assertEqual(len(calls), 4)
            calls.clear()
            self.assertEqual(modeller.probe_all("x", join_s=5), 0)           # hepsi saglam: cagri yok
            self.assertEqual(calls, [])
            modeller.mark_failed("gemini-3.7-flash", RuntimeError("503"))
            self.assertEqual(modeller.probe_all("x", join_s=5), 1)           # yalniz hata verenler
            self.assertEqual(calls, ["gemini-3.7-flash"])
            calls.clear()
            self.assertEqual(modeller.probe_all("x", join_s=5, force=True), 4)
        modeller.mark_ok("gemini-3.8-flash")                                 # gercek bir cagri basarili olunca da yoklama atlanir
        with mock.patch("google.genai.Client", return_value=Client()):
            calls.clear()
            modeller.probe_all("x", join_s=5)
        self.assertNotIn("gemini-3.8-flash", calls)

    def test_zaman_asimi_istisnasi_metinsiz_olsa_da_sogutulur(self):
        class ReadTimeout(Exception):
            pass
        modeller.mark_failed("gemini-3.8-flash", ReadTimeout())
        self.assertIn("gemini-3.8-flash", modeller.status())


class StudioLlmSiralama(unittest.TestCase):
    def setUp(self):
        modeller.reset()

    def test_ilk_model_olmazsa_siradakine_gecer_ve_soguma_yazar(self):
        from studio import llm
        denenen = []

        class Resp:
            text = "tamam"

        class Models:
            def generate_content(self, model, contents, config):
                denenen.append(model)
                if model == "gemini-3.8-flash":
                    raise RuntimeError("503 UNAVAILABLE")
                return Resp()

        class Client:
            models = Models()

        llm.set_key("x")
        with mock.patch("google.genai.Client", return_value=Client()):
            self.assertEqual(llm.gemini("merhaba"), "tamam")
        self.assertEqual(denenen, ["gemini-3.8-flash", "gemini-3.7-flash"])
        self.assertIn("gemini-3.8-flash", modeller.status())
        llm.set_key("")


class CanliModelAyari(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jarvis
        from google.genai import types
        cls.jarvis, cls.types = jarvis, types
        cls.core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))

    @staticmethod
    def _tools(cfg):
        fds = [f.name for t in cfg.tools if t.function_declarations for f in t.function_declarations]
        search = any(t.google_search is not None for t in cfg.tools)
        return fds, search

    def test_tercih_sirasinda_en_yeni_canli_model_basta(self):
        self.assertEqual(self.jarvis.PREFERRED_MODELS[0], "gemini-3.8-live")

    def test_gemini3_canli_modelde_yerlesik_arama_ve_dusunme_yok_web_lookup_var(self):
        cfg = self.core.live_config(self.types, True, "gemini-3.8-live")
        fds, search = self._tools(cfg)
        self.assertFalse(search)                       # ucretsiz anahtarda 1011 kota hatasi veriyordu
        self.assertIn("web_lookup", fds)
        self.assertIsNone(getattr(cfg, "thinking_config", None))   # 3.8 thinking_budget'i reddeder (1007)

    def test_eski_modelde_davranis_degismedi(self):
        cfg = self.core.live_config(self.types, True, "gemini-2.5-flash-native-audio-latest")
        fds, search = self._tools(cfg)
        self.assertTrue(search)
        self.assertNotIn("web_lookup", fds)
        self.assertIsNotNone(getattr(cfg, "thinking_config", None))

    def test_arama_ayari_kapaliysa_web_lookup_da_eklenmez(self):
        cfg = self.core.live_config(self.types, False, "gemini-3.8-live")
        fds, search = self._tools(cfg)
        self.assertFalse(search)
        self.assertNotIn("web_lookup", fds)

    def test_model_verilmezse_eski_cagri_calisir(self):
        cfg = self.core.live_config(self.types, True)
        self.assertTrue(self._tools(cfg)[1])

    def test_sade_ayarda_da_web_lookup_var(self):
        self.core.minimal = True
        try:
            cfg = self.core.live_config(self.types, True, "gemini-3.1-flash-live-preview")
        finally:
            self.core.minimal = False
        self.assertIn("web_lookup", self._tools(cfg)[0])

    def test_arac_sayisi_ve_isleyici(self):
        import araclar
        self.assertIn("web_lookup", araclar.HANDLERS)
        self.assertNotIn("web_lookup", [d["name"] for d in araclar.DECLARATIONS])   # yalniz yerlesik arama yoksa bildirilir


class WebLookup(unittest.TestCase):
    def setUp(self):
        import tavily_ara
        p = mock.patch.object(tavily_ara, "lookup_text", return_value=None)   # gercek Tavily anahtarina/aga dokunma
        p.start()
        self.addCleanup(p.stop)

    def test_sonuclardan_kisa_alinti_dondurur(self):
        import arastirma
        sayfa = "Dolar bugün 50,44 TL. " * 40
        with mock.patch.object(arastirma, "web_search", return_value=[{"title": "Kur", "uri": "https://kur.doviz.com/usd"}]), \
                mock.patch.object(arastirma, "fetch_text", return_value=sayfa):
            out = arastirma.lookup("dolar kuru")
        self.assertIn("kur.doviz.com", out)
        self.assertIn("50,44", out)
        self.assertLessEqual(len(out), 3200)

    def test_internet_yoksa_nazik_mesaj(self):
        import arastirma
        with mock.patch.object(arastirma, "web_search", side_effect=OSError("agsiz")):
            self.assertIn("ulaşamadım", arastirma.lookup("herhangi bir sey"))
        with mock.patch.object(arastirma, "web_search", return_value=[]):
            self.assertIn("sonuç bulamadım", arastirma.lookup("herhangi bir sey"))

    def test_kisa_sorgu_reddedilir(self):
        import arastirma
        self.assertIn("söyle", arastirma.lookup(""))


if __name__ == "__main__":
    unittest.main()
