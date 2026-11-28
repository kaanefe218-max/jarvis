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
