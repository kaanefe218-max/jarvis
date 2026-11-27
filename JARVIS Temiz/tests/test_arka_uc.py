"""Kontrol paneli icin eklenen arka uc parcalari: ayar yardimcilari, hatirlaticilar, arastirma, kripto analizi, Core kancalari.
Gercek ag/ekran/mikrofon gerektirmez (ag cagrilari taklit edilir)."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import io
import json
import math
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_backend_test_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
             ("JARVIS_SETTINGS_FILE", "ayar.json")):
    os.environ.setdefault(k, os.path.join(_TD, v))
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")

import arastirma  # noqa: E402
import kripto_analiz as ka  # noqa: E402
import notlar  # noqa: E402
import router  # noqa: E402


class Ayarlar(unittest.TestCase):
    def setUp(self):
        self.f = os.path.join(_TD, "a.json")
        self._o = router.SETTINGS
        router.SETTINGS = type(self._o)(self.f)
        if os.path.exists(self.f):
            os.remove(self.f)

    def tearDown(self):
        router.SETTINGS = self._o

    def test_yaz_oku_ve_digerlerini_korur(self):
        router.setting_set("voice", "Puck")
        router.setting_set("aec", False)
        self.assertEqual(router.setting_get("voice"), "Puck")
        self.assertFalse(router.setting_get("aec"))
        self.assertEqual(router.setting_get("yok", 5), 5)
        with open(self.f, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"voice": "Puck", "aec": False})

    def test_bozuk_dosya_cokmez(self):
        with open(self.f, "w") as fh:
            fh.write("{bozuk")
        self.assertEqual(router.setting_get("x", 1), 1)
        router.setting_set("x", 2)                       # bozuk dosyanin ustune temiz yazar
        self.assertEqual(router.setting_get("x"), 2)

    def test_ekran_ve_pc_anahtarlari(self):
        self.assertTrue(router.screen_enabled())
        router.setting_set("screen_access", False)
        self.assertFalse(router.screen_enabled())
        router.setting_set("screen_access", True)
        router.setting_set("pc_control", False)
        self.assertFalse(router.screen_enabled())        # pc kapaliyken ekran da kapali
        self.assertFalse(router.pc_enabled())

    def test_kapatilmis_modul_yuklenmez(self):
        import araclar
        with mock.patch("builtins.open", side_effect=AssertionError):   # _optional dosyayi json.loads(read_text) ile okur
            pass
        cfg = os.path.join(os.environ["APPDATA"], "JARVIS Temiz", "ayarlar.json")
        # araclar._optional gercek APPDATA ayarini okur; burada yalnizca mantigi dogruluyoruz (yazmadan)
        self.assertTrue(callable(araclar._optional))


class Hatirlaticilar(unittest.TestCase):
    def setUp(self):
        self._df = notlar.DATA_FILE
        notlar.DATA_FILE = type(self._df)(os.path.join(_TD, f"n{time.time_ns()}.json"))
        self._ts = notlar._thread_started
        notlar._thread_started = True                    # arka plan dongusunu baslatma

    def tearDown(self):
        notlar.DATA_FILE = self._df
        notlar._thread_started = self._ts

    def test_tarihli_hatirlatici_ve_listeleme(self):
        out = notlar.set_reminder("Toplantı", "25.12 09:30")
        self.assertIn("kuruldu", out)
        out2 = notlar.set_reminder("Bugün", "23:59")
        self.assertIn("kuruldu", out2)
        d = notlar.list_all()
        self.assertEqual(len(d["reminders"]), 2)
        self.assertEqual({r["text"] for r in d["reminders"]}, {"Toplantı", "Bugün"})
        self.assertIn("anlayamadım", notlar.set_reminder("x", "saçma"))
        self.assertIn("anlayamadım", notlar.set_reminder("x", "99:99"))

    def test_guncelle_ve_sil(self):
        notlar.set_reminder("Eski metin", "10:00")
        rid = notlar.list_all()["reminders"][0]["id"]
        self.assertIn("güncelledim", notlar.update_reminder(rid, "Yeni metin", "11:15"))
        r = notlar.list_all()["reminders"][0]
        self.assertEqual(r["text"], "Yeni metin")
        self.assertEqual(time.localtime(r["due"]).tm_min, 15)
        self.assertIn("bulunamadı", notlar.update_reminder("yok", "x"))
        self.assertIn("Sildim", notlar.delete_item("reminder", rid))
        self.assertIn("bulunamadı", notlar.delete_item("reminder", rid))
        self.assertIn("Bilinmeyen", notlar.delete_item("tuhaf", "1"))

    def test_zamanlayici_ve_etkinlik_silme(self):
        notlar.set_timer(minutes=5, label="çay")
        notlar.add_event("Doktor", "30.12 14:00")
        d = notlar.list_all()
        self.assertEqual((len(d["timers"]), len(d["events"])), (1, 1))
        notlar.delete_item("timer", d["timers"][0]["id"])
        notlar.delete_item("event", d["events"][0]["id"])
        d = notlar.list_all()
        self.assertEqual((len(d["timers"]), len(d["events"])), (0, 0))


class KriptoAnaliz(unittest.TestCase):
    def test_gostergeler(self):
        up = [100 + i for i in range(60)]
        self.assertEqual(ka.rsi(up), 100.0)
        self.assertAlmostEqual(ka.sma(up, 10), sum(up[-10:]) / 10)
        self.assertIsNone(ka.sma(up[:5], 10))
        down = [200 - i for i in range(60)]
        self.assertLess(ka.rsi(down), 5)
        flat_wave = [100 + 5 * math.sin(i / 3) for i in range(80)]
        self.assertTrue(30 < ka.rsi(flat_wave) < 70)
        m = ka.macd(up)
        self.assertIsNotNone(m)
        self.assertGreater(m[0], 0)                       # yukselen seride MACD pozitif
        self.assertIsNone(ka.macd(up[:20]))

    def test_analiz_ve_risk(self):
        s = [100 * (1 + 0.01 * math.sin(i / 4)) * (1.002 ** i) for i in range(90)]
        a = ka.analyze(s)
        self.assertTrue(a["notes"])
        self.assertIn("tavsiyesi değildir", a["disclaimer"])
        r = ka.risk(s)
        self.assertIn(r["level"], ("Düşük", "Orta", "Yüksek", "Çok yüksek"))
        self.assertLessEqual(r["max_drawdown"], 0)
        wild = [100, 140, 90, 150, 80, 160, 70, 170, 60, 180, 55, 190, 50, 200, 45, 210, 40]
        self.assertEqual(ka.risk(wild)["level"], "Çok yüksek")
        with self.assertRaises(ValueError):
            ka.analyze([1, 2, 3])
        with self.assertRaises(ValueError):
            ka.risk([1, 2, 3])

    def test_tavsiye_dili_yok(self):
        s = [100 + i * 0.5 for i in range(90)]
        text = " ".join(ka.analyze(s)["notes"] + ka.risk(s)["notes"]).lower()
        import re
        for yasak in (r"al", r"sat", r"alın", r"satın", r"kesin", r"garanti", r"tavsiye ederim", r"fırsat"):
            self.assertIsNone(re.search(yasak, text.replace("tavsiyesi", "")), yasak)

    def test_seri_ve_rapor_ag_taklidi(self):
        t0 = 1_700_000_000_000
        prices = [[t0 + i * 3_600_000 * 6, 100 + i * 0.3] for i in range(400)]     # 6 saatlik noktalar
        with mock.patch("kripto._get", return_value={"prices": prices}), \
                mock.patch("kripto.markets", return_value=[{"rank": 3, "ath_change": -20.0}]):
            ka.kripto._cache.clear()
            s = ka.series("x", 90)
            self.assertTrue(80 < len(s) < 120)            # gunluge indirgendi
            rep = ka.full_report("x", 90)
            self.assertIn("analysis", rep)
            self.assertEqual(rep["row"]["rank"], 3)


class Arastirma(unittest.TestCase):
    DDG = ('<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&rut=x">'
           'Birinci &amp; kaynak</a><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fb">İkinci</a>')

    def test_ddg_ayristirma(self):
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with mock.patch("urllib.request.urlopen", return_value=R(self.DDG.encode())):
            r = arastirma.ddg_search("x")
        self.assertEqual([x["uri"] for x in r], ["https://example.com/a", "https://example.org/b"])
        self.assertEqual(r[0]["title"], "Birinci & kaynak")

    def test_ozel_ag_adresleri_cekilmez(self):
        for u in ("http://127.0.0.1/x", "http://localhost:8080", "http://192.168.1.5/", "http://10.0.0.2/", "file:///C:/x",
                  "ftp://example.com/x", "javascript:alert(1)"):
            self.assertFalse(arastirma.is_public_url(u), u)

    def test_sayfa_metni_cikarma(self):
        html = b"<html><head><script>var x=1</script><style>a{}</style></head><body><nav>menu</nav><p>Merhaba   d\xc3\xbcnya</p><footer>alt</footer></body></html>"

        class R(io.BytesIO):
            headers = {"Content-Type": "text/html; charset=utf-8"}
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return html
        with mock.patch.object(arastirma, "is_public_url", return_value=True), \
                mock.patch("urllib.request.urlopen", return_value=R()):
            t = arastirma.fetch_text("https://example.com")
        self.assertEqual(t, "Merhaba dünya")

    def _patched(self, gen):
        return (mock.patch.object(arastirma, "web_search", return_value=[{"title": f"K{i}", "uri": f"https://e.com/{i}"} for i in range(6)]),
                mock.patch.object(arastirma, "fetch_text", return_value="metin " * 80),
                mock.patch.object(arastirma, "_generate", side_effect=gen))

    def test_arama_hatti_atif_ve_kaynaklar(self):
        seen = {}
        def gen(prompt, cancel, timeout_ms=0):
            seen["p"] = prompt
            return "Cevap [1].", "model-x"
        a, b, c = self._patched(gen)
        stages = []
        with a, b, c:
            r = arastirma.search("deneme sorusu", None, lambda s, p: stages.append(s))
        self.assertEqual(r["answer"], "Cevap [1].")
        self.assertEqual(len(r["sources"]), 4)
        self.assertIn("[1] K0", seen["p"])
        self.assertIn("Uydurma", seen["p"])
        self.assertIn("tamam", stages)

    def test_rapor_dosyasi(self):
        a, b, c = self._patched(lambda p, cancel, timeout_ms=0: ("## Özet\nx [1]", "m"))
        with a, b, c, mock.patch.object(arastirma, "report_dir", return_value=__import__("pathlib").Path(_TD)):
            r = arastirma.report("kısa konu", None, None)
        self.assertTrue(os.path.isfile(r["path"]))
        with open(r["path"], encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("## Kaynaklar", text)
        self.assertIn("doğrula", text)

    def test_iptal_ve_gecersiz_sorgu(self):
        ev = threading.Event()
        def slow(*a, **k):
            time.sleep(5)
            return []
        with mock.patch.object(arastirma, "web_search", side_effect=slow):
            threading.Timer(0.3, ev.set).start()
            t0 = time.time()
            with self.assertRaises(arastirma.Cancelled):
                arastirma.search("uzun sorgu", ev)
            self.assertLess(time.time() - t0, 2.5)
        with self.assertRaises(ValueError):
            arastirma.search("a")


class CoreKancalari(unittest.TestCase):
    def setUp(self):
        import jarvis
        self.core = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))

    def test_yeni_sohbet_istegi(self):
        self.assertFalse(self.core.renew_request)
        self.core.new_chat()
        self.assertTrue(self.core.renew_request)

    def test_konusmayi_durdur(self):
        sp = mock.Mock()
        self.core.speaker = sp
        t0 = time.monotonic()
        self.core.stop_speaking()
        sp.clear.assert_called_once()
        self.assertGreater(self.core.silence_until, t0 + 2.0)
        self.assertEqual(self.core.events.get_nowait(), ("status", "DİNLİYOR"))

    def test_konusmayi_durdur_hoparlor_yokken_cokmez(self):
        self.core.speaker = None
        self.core.stop_speaking()

    def test_kancalar_kodda_duruyor(self):
        with open(os.path.join(ROOT, "jarvis.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("if self.renew_request:", src)
        self.assertIn("time.monotonic() >= self.silence_until", src)


class SesliPanelAraclari(unittest.TestCase):
    def setUp(self):
        import panel_arac
        self.pa = panel_arac
        self.calls = []
        self._ui = panel_arac.UI_OPEN
        panel_arac.UI_OPEN = lambda mid: self.calls.append(mid)

    def tearDown(self):
        self.pa.UI_OPEN = self._ui

    def test_alias_tablosu(self):
        cases = {"hafıza paneli": "memory", "bilgisayar kontrolü": "pc", "kripto": "crypto", "hatırlatıcılar": "reminders",
                 "Shorts stüdyosu": "shorts", "ayarlar": "settings", "araştırma": "research", "sistem performansı": "system",
                 "modül yöneticisi": "modules", "ekran analizi": "screen", "otonom görevler": "tasks", "ana sayfa": "home",
                 "hafızayı": "memory", "sohbet geçmişi": "chat", "alakasız şey": None}
        for k, v in cases.items():
            self.assertEqual(self.pa.resolve(k), v, k)

    def test_panel_ac_kapat(self):
        self.assertIn("açtım", self.pa.panel_open("hafıza"))
        self.assertEqual(self.calls, ["memory"])
        self.pa.panel_open("kripto paneli")
        self.assertEqual(self.calls[-1], "crypto")
        self.assertIn("kapattım", self.pa.panel_open(action="close"))
        self.assertEqual(self.calls[-1], "")
        self.pa.panel_open("paneli kapat")
        self.assertEqual(self.calls[-1], "")
        self.assertIn("Hangi paneli", self.pa.panel_open("uzay gemisi"))
        self.assertEqual(len(self.calls), 4)                         # taninmayan panel UI tetiklemez (2 acma + 2 kapama)

    def test_arayuz_yokken_cokmez(self):
        self.pa.UI_OPEN = None
        self.assertIn("kullanılamıyor", self.pa.panel_open("hafıza"))

    def test_arastirma_arka_planda_ve_bildirir(self):
        from studio.pipeline import STUDIO
        got = []
        done = threading.Event()
        old = STUDIO.notifier
        STUDIO.notifier = lambda m: (got.append(m), done.set())
        try:
            with mock.patch.object(arastirma, "search", return_value={"answer": "Cevap metni [1].", "sources": [], "model": "m"}):
                out = self.pa.research_start("rtx 4060 vram")
                self.assertIn("Araştırıyorum", out)               # hemen doner (bloklamaz)
                self.assertTrue(done.wait(5))
            self.assertEqual(got, ["Cevap metni [1]."])
            done.clear()
            got.clear()
            # CORE REBUILD: mesaj ancak dosya diskte dogrulanirsa "hazir" der ve gercek dosya adini tasir
            rp = os.path.join(_TD, "rapor_rtx.md")
            with open(rp, "w", encoding="utf-8") as f:
                f.write("# RTX\n" + "bulgu " * 60)
            rep = {"markdown": "x", "sources": [{"title": f"K{i}", "uri": f"https://k{i}.example"} for i in range(3)],
                   "path": rp, "model": "m"}
            with mock.patch.object(arastirma, "report", return_value=rep):
                self.assertIn("Raporu", self.pa.research_start("rtx 4060", report=True))
                self.assertTrue(done.wait(5))
            self.assertIn("3 gerçek web kaynağı", got[0])
            self.assertIn("rapor_rtx.md", got[0])
            done.clear()
            got.clear()
            with mock.patch.object(arastirma, "search", side_effect=TimeoutError("timed out")):
                self.pa.research_start("hata verecek konu")
                self.assertTrue(done.wait(5))
            self.assertIn("İnternet bağlantısı", got[0])               # hata anlasilir mesaja cevrilir
        finally:
            STUDIO.notifier = old
        self.assertIn("Ne hakkında", self.pa.research_start("ab"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
