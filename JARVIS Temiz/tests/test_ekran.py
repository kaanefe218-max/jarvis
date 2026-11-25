"""screen_look (ekrana bakma) testleri: gercek ekran/Gemini gerektirmez; sahte goruntu ve sahte oturum kullanir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import asyncio
import io
import os
import queue
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_ekran_test_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl")):
    os.environ.setdefault(k, os.path.join(_TD, v))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")

import jarvis  # noqa: E402
from google.genai import types  # noqa: E402
from PIL import Image, ImageGrab  # noqa: E402


class EkranBakma(unittest.TestCase):
    def setUp(self):
        self.q = queue.Queue()
        self.core = jarvis.Core(self.q, dict(jarvis.DEFAULTS))
        self._grab = ImageGrab.grab
        ImageGrab.grab = lambda **kw: Image.new("RGB", (2560, 1440), (30, 60, 90))

    def tearDown(self):
        ImageGrab.grab = self._grab

    def events(self):
        out = []
        while not self.q.empty():
            out.append(self.q.get())
        return out

    def test_yakalama_jpeg_kucultulur_ve_pencere_saydam_olup_geri_gelir(self):
        jpeg = self.core.screen_capture()
        self.assertIsNotNone(jpeg)
        im = Image.open(io.BytesIO(jpeg))
        self.assertEqual(im.format, "JPEG")
        self.assertLessEqual(im.width, 1600)
        self.assertLessEqual(im.height, 1000)
        alphas = [v for k, v in self.events() if k == "ui_alpha"]
        self.assertEqual(alphas, [0.0, 1.0])                      # once saydam, sonra mutlaka geri gorunur

    def test_yakalama_hatasinda_pencere_yine_geri_gelir(self):
        def boom(**kw):
            raise OSError("ekran yok")
        ImageGrab.grab = boom
        self.assertIsNone(self.core.screen_capture())
        alphas = [v for k, v in self.events() if k == "ui_alpha"]
        self.assertEqual(alphas[-1], 1.0)

    def test_kare_cozumlenip_metin_doner(self):
        import ekran
        got = {}
        orig = ekran.describe
        ekran.describe = lambda jpeg, q="": got.update(n=len(jpeg), q=q) or "Not defteri açık, 'merhaba' yazıyor."
        try:
            out = asyncio.run(self.core._screen_look("ne yazıyor"))
        finally:
            ekran.describe = orig
        self.assertIn("Not defteri", out)
        self.assertGreater(got["n"], 500)
        self.assertEqual(got["q"], "ne yazıyor")

    def test_basarisiz_yakalamada_cozumleme_cagrilmaz(self):
        import ekran
        ImageGrab.grab = lambda **kw: (_ for _ in ()).throw(OSError("x"))
        orig = ekran.describe
        ekran.describe = lambda *a, **k: self.fail("cagrilmamaliydi")
        try:
            self.assertIn("alamadım", asyncio.run(self.core._screen_look()))
        finally:
            ekran.describe = orig

    def test_pc_kontrolu_kapaliysa_ekrana_bakmaz(self):
        import ekran, router
        orig, o2 = router.pc_enabled, ekran.describe
        router.pc_enabled = lambda: False
        ekran.describe = lambda *a, **k: self.fail("cagrilmamaliydi")
        try:
            self.assertIn("kapatılmış", asyncio.run(self.core._screen_look()))
        finally:
            router.pc_enabled, ekran.describe = orig, o2

    def test_ekran_cozumleyici_hatalari_metne_cevirir(self):
        import ekran
        from studio import llm
        k = llm._KEY
        llm._KEY = ""
        os.environ.pop("GEMINI_API_KEY", None)
        try:
            self.assertIn("anahtar", ekran.describe(b"x"))          # anahtar yoksa istisna degil metin
        finally:
            llm._KEY = k

    def test_arac_tanimli_ve_core_isliyor(self):
        import araclar
        self.assertIn("screen_look", [d["name"] for d in araclar.DECLARATIONS])
        self.assertNotIn("screen_look", araclar.HANDLERS)            # Core ozel isler
        with open(os.path.join(ROOT, "jarvis.py"), encoding="utf-8") as f:
            self.assertIn('fc.name == "screen_look"', f.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
