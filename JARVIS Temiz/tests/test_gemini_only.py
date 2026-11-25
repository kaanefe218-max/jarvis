"""Karar: JARVIS'in beyni YALNIZ Gemini. Yerel model (Ollama/qwen) kullanilmaz, baglanti kurulmaz, program baslatilmaz."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TD = tempfile.mkdtemp(prefix="jarvis_gemonly_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
os.environ.setdefault("JARVIS_BELLEK_DB", os.path.join(_TD, "b.db"))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")

from studio import llm  # noqa: E402


class GeminiTek(unittest.TestCase):
    def test_kod_tabaninda_yerel_model_baglantisi_yok(self):
        yasak = re.compile(r"11434|qwen|ollama\.exe|OLLAMA_|def ollama", re.I)
        bulunan = []
        for p in ROOT.rglob("*.py"):
            if "__pycache__" in p.parts or p.parts[-2] == "tests":
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if yasak.search(line):
                    bulunan.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()[:80]}")
        self.assertEqual(bulunan, [])
        self.assertFalse(hasattr(llm, "ollama"))

    def test_gemini_yoksa_yerel_servise_gitmez_program_baslatmaz(self):
        with mock.patch.object(llm, "gemini", side_effect=RuntimeError("kota doldu")), \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("ag cagrisi yapilmamali")) as net, \
                mock.patch("subprocess.Popen", side_effect=AssertionError("program baslatilmamali")) as pop:
            self.assertEqual(llm.ask_json("soru", "auto"), (None, "yok"))
            self.assertEqual(llm.ask_json("soru", "local", fast=True), (None, "yok"))
            net.assert_not_called()
            pop.assert_not_called()

    def test_gemini_cevap_verirse_kullanilir_local_eski_deger_de_gemini_olur(self):
        with mock.patch.object(llm, "gemini", return_value='{"a": 1}') as g:
            self.assertEqual(llm.ask_json("s", "auto"), ({"a": 1}, "gemini"))
            self.assertEqual(llm.ask_json("s", "local"), ({"a": 1}, "gemini"))
            self.assertEqual(g.call_count, 2)

    def test_kapali_modda_hic_cagri_yok(self):
        with mock.patch.object(llm, "gemini", side_effect=AssertionError("cagrilmamali")):
            self.assertEqual(llm.ask_json("s", "off"), (None, "yok"))

    def test_studio_ayari_local_gelirse_gemini_olur(self):
        from studio import voice
        from studio.pipeline import STUDIO
        eski = STUDIO.settings.llm_mode
        try:
            voice.studio_settings(llm_mode="local")
            self.assertEqual(STUDIO.settings.llm_mode, "auto")
            voice.studio_settings(llm_mode="off")
            self.assertEqual(STUDIO.settings.llm_mode, "off")
        finally:
            STUDIO.settings.llm_mode = eski

    def test_studio_arayuzunde_yerel_secenek_yok(self):
        src = (ROOT / "studio" / "ui.py").read_text(encoding="utf-8")
        self.assertNotIn("Yalnız yerel", src)
        self.assertIn('"auto"', src)

    def test_hafiza_cikarimi_yalniz_gemini_kullanir(self):
        import bellek
        cagrilar = []
        with mock.patch.object(llm, "ask_json", side_effect=lambda *a, **k: cagrilar.append(a[1]) or (None, "yok")):
            bellek.extract([{"r": "user", "t": "merhaba"}, {"r": "model", "t": "selam"}])
        self.assertEqual(cagrilar, ["auto"])


if __name__ == "__main__":
    unittest.main()
