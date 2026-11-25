"""Yeni ozellikler: haber + doviz (haber.py), gunluk ozet (ozet.py), pano (pc.pc_clipboard).
Ag ve gercek pano KULLANILMAZ: ag cagrilari ve Win32 pano sahtelenir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import datetime as dt
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402,F401  (ortam yalitimi)
import test_pc  # noqa: E402,F401
from test_pc import Base  # noqa: E402

import ajan  # noqa: E402
import araclar  # noqa: E402
import haber  # noqa: E402
import ozet  # noqa: E402
import pc  # noqa: E402

RSS = """<?xml version="1.0" encoding="UTF-8"?><rss><channel>
<item><title>Birinci haber basligi - Hurriyet</title><source url="x">Hurriyet</source><pubDate>{d1}</pubDate></item>
<item><title>Ikinci - baslik - kaynakca - TRT Haber</title><source url="x">TRT Haber</source><pubDate>{d2}</pubDate></item>
<item><title>  </title></item>
<item><title>Kaynaksiz haber</title></item>
</channel></rss>"""


def rss_bytes():
    from email.utils import format_datetime
    now = dt.datetime.now(dt.timezone.utc)
    return RSS.format(d1=format_datetime(now - dt.timedelta(minutes=30)), d2=format_datetime(now - dt.timedelta(hours=5))).encode("utf-8")


class Haberler(unittest.TestCase):
    def setUp(self):
        haber._cache.clear()
        p = mock.patch.object(haber, "_gnews_key", return_value="")      # gercek GNews anahtarina/aga dokunma
        p.start()
        self.addCleanup(p.stop)

    def test_rss_ayristirma(self):
        items = haber.parse_rss(rss_bytes(), 8)
        self.assertEqual([i["title"] for i in items], ["Birinci haber basligi", "Ikinci - baslik - kaynakca", "Kaynaksiz haber"])
        self.assertEqual(items[0]["source"], "Hurriyet")
        self.assertEqual(items[1]["source"], "TRT Haber")
        self.assertEqual(items[0]["ago"], "30 dk önce")
        self.assertEqual(items[1]["ago"], "5 sa önce")
        self.assertEqual(haber.parse_rss(b"<rss><bozuk", 5), [])
        self.assertEqual(haber.parse_rss(b"", 5), [])

    def test_get_news_metin_ve_onbellek(self):
        with mock.patch.object(haber, "_get", return_value=rss_bytes()) as g:
            out = haber.get_news("ekonomi", 2)
            self.assertIn("'ekonomi' haberleri", out)
            self.assertIn("1. Birinci haber basligi (Hurriyet, 30 dk önce)", out)
            self.assertNotIn("3.", out)
            haber.get_news("ekonomi", 5)
            self.assertEqual(g.call_count, 1)                           # ikinci cagri onbellekten
        with mock.patch.object(haber, "_get", return_value=rss_bytes()) as g:
            haber.get_news("kedi köpek & test", 3)
            self.assertIn("kedi%20k", g.call_args[0][0])                # konu URL'ye guvenle kodlanir
            self.assertNotIn(" ", g.call_args[0][0])

    def test_hatalar_cokertmez(self):
        with mock.patch.object(haber, "_get", side_effect=OSError("ag yok")):
            self.assertIn("ulaşamadım", haber.get_news())
        with mock.patch.object(haber, "_get", return_value=b"<rss><channel></channel></rss>"):
            self.assertIn("bulamadım", haber.get_news("xyz"))
        self.assertIsInstance(haber.get_news("a" * 500, "abc"), str)         # uzun konu / kotu sayi

    def test_baslik_uzunlugu_sinirli(self):
        big = ("<rss><channel><item><title>" + "A" * 1000 + "</title></item></channel></rss>").encode()
        self.assertLessEqual(len(haber.parse_rss(big)[0]["title"]), 160)

    def test_para_birimi_tanima(self):
        for w, code in (("dolar", "USD"), ("Doları", "USD"), ("EURO", "EUR"), ("sterlin", "GBP"), ("TL", "TRY"), ("türk lirası", "TRY"),
                        ("lirayı", "TRY"), ("isviçre frangı", "CHF"), ("frank", "CHF"), ("JPY", "JPY"), ("altın", ""), ("tlx", "")):
            self.assertEqual(haber.to_code(w), code, w)
        self.assertEqual(haber.to_code("", "USD"), "USD")

    def _rate_patch(self, rates, date="2026-11-20"):
        body = json.dumps({"rates": rates, "date": date}).encode()
        return mock.patch.object(haber, "_get", return_value=body)

    def test_varsayilan_kur(self):
        haber._cache.clear()
        with self._rate_patch({"USD": 0.02, "EUR": 0.018}):
            out = haber.get_rates()
        self.assertIn("1 dolar yaklaşık 50 lira", out)
        self.assertIn("1 euro yaklaşık 55,56 lira", out)

    def test_kur_cevirme(self):
        haber._cache.clear()
        with self._rate_patch({"TRY": 50.0}):
            out = haber.get_rates("dolar", "tl", 3)
        self.assertIn("3 dolar yaklaşık 150 lira", out)
        self.assertIn("Bankada kur farklı", out)
        self.assertIn("zaten aynı", haber.get_rates("dolar", "usd"))
        self.assertIn("tanıyamadım", haber.get_rates("altın", "tl"))
        self.assertIn("geçersiz", haber.get_rates("dolar", "tl", -5))
        self.assertIn("geçersiz", haber.get_rates("dolar", "tl", 1e15))

    def test_kur_hata_ve_yedek_adres(self):
        haber._cache.clear()
        calls = []

        def fake(url, timeout=8.0):
            calls.append(url)
            if "frankfurter.dev" in url:
                raise OSError("down")
            return json.dumps({"rates": {"TRY": 40.0}, "date": "d"}).encode()
        with mock.patch.object(haber, "_get", side_effect=fake):
            self.assertIn("40", haber.get_rates("euro", "tl"))
        self.assertEqual(len(calls), 2)                                    # birincil dustu, yedek calisti
        haber._cache.clear()
        with mock.patch.object(haber, "_get", side_effect=OSError("down")):
            self.assertIn("ulaşamadım", haber.get_rates())
            self.assertIn("ulaşamadım", haber.get_rates("dolar", "euro"))
        with mock.patch.object(haber, "_get", return_value=b"{bozuk"):
            self.assertIn("ulaşamadım", haber.get_rates())

    def test_kayit(self):
        for n in ("get_news", "get_rates", "daily_brief"):
            self.assertIn(n, araclar.HANDLERS)
            self.assertIn(n, [d["name"] for d in araclar.DECLARATIONS])
            self.assertIn(n, ajan.SAFE_STEPS)
            self.assertFalse(ajan.SAFE_STEPS[n]["writes"])


class GunlukOzet(unittest.TestCase):
    NOW = dt.datetime(2026, 11, 21, 8, 30)

    def fake(self, **over):
        data = {"get_weather": "Lüleburgaz için hava: 13 derece.", "list_reminders": "Kayıtlı hatırlatıcın yok.",
                "list_events": "Yaklaşan etkinliğin yok.", "task_manage": "Açık görevin yok.",
                "get_rates": "1 dolar yaklaşık 50 lira.", "get_news": "Manşetler:\n1. Bir haber"}
        data.update(over)

        def call(name, **kw):
            v = data[name]
            if isinstance(v, Exception):
                raise v
            return v
        return call

    def test_tam_ozet(self):
        out = ozet.build(now=self.NOW, caller=self.fake())
        self.assertIn("Günaydın! Bugün 21 Kasım Cumartesi, saat 08:30.", out)
        for h in ("## Hava", "## Hatırlatıcılar", "## Takvim", "## Görevler", "## Kurlar", "## Manşetler"):
            self.assertIn(h, out)

    def test_selamlama_saate_gore(self):
        self.assertTrue(ozet.build(now=dt.datetime(2026, 1, 1, 14, 0), caller=self.fake()).startswith("Tünaydın"))
        self.assertTrue(ozet.build(now=dt.datetime(2026, 1, 1, 20, 0), caller=self.fake()).startswith("İyi akşamlar"))
        self.assertTrue(ozet.build(now=dt.datetime(2026, 1, 1, 2, 0), caller=self.fake()).startswith("İyi geceler"))

    def test_patlayan_parca_digerlerini_bozmaz(self):
        out = ozet.build(now=self.NOW, caller=self.fake(get_weather=RuntimeError("x"), get_news="Haberlere şu anda ulaşamadım."))
        self.assertNotIn("## Hava", out)
        self.assertNotIn("## Manşetler", out)                              # 'ulasamadim' parcasi sesli hata olarak okutulmaz
        self.assertIn("## Kurlar", out)

    def test_hepsi_patlarsa_nazik_mesaj(self):
        boom = {k: RuntimeError("x") for k in ("get_weather", "list_reminders", "list_events", "task_manage", "get_rates", "get_news")}
        out = ozet.build(now=self.NOW, caller=self.fake(**boom))
        self.assertIn("toplayamadım", out)

    def test_takilan_parca_zaman_asimi(self):
        def call(name, **kw):
            if name == "get_news":
                time.sleep(3)
            return "tamam"
        t0 = time.monotonic()
        out = ozet.build(now=self.NOW, caller=call, timeout=0.5)
        self.assertLess(time.monotonic() - t0, 2.5)
        self.assertIn("## Kurlar", out)
        self.assertNotIn("## Manşetler", out)

    def test_arac_cagrisi_ve_uzun_parca_kesilir(self):
        with mock.patch.object(ozet, "_call", side_effect=lambda n, **k: "x" * 5000):
            out = ozet.daily_brief()
        self.assertLess(len(out), 6 * 700)

    def test_gercek_arac_yolu_cokmez(self):
        # gercek (ag/disk) cagrilar yerine yalnizca arac katmani: bilinmeyen parca '' doner
        with mock.patch.object(ozet, "_call", return_value=""):
            self.assertIn("toplayamadım", araclar.run("daily_brief", {}))


class Pano(Base):
    def setUp(self):
        super().setUp()
        self.clip = {"v": None}
        self._g, self._s = pc._clip_get, pc._clip_set
        pc._clip_get = lambda: self.clip["v"]
        pc._clip_set = lambda t: self.clip.__setitem__("v", t)

    def tearDown(self):
        pc._clip_get, pc._clip_set = self._g, self._s
        super().tearDown()

    def test_yaz_oku_temizle(self):
        self.assertIn("Panoda metin yok", pc.clipboard_tool("read"))
        self.assertIn("Panoya koydum", pc.clipboard_tool("write", text="merhaba ğüşiöç"))
        self.assertEqual(self.clip["v"], "merhaba ğüşiöç")
        self.assertIn("merhaba ğüşiöç", pc.clipboard_tool("read"))
        self.assertIn("temizledim", pc.clipboard_tool("clear"))
        self.assertIn("Panoda metin yok", pc.clipboard_tool("read"))

    def test_hassas_icerik_okunmaz(self):
        for secret in ("parolam: abc12345", "AIza" + "x" * 30, "4111 1111 1111 1111", "password=hunter2"):
            self.clip["v"] = secret
            out = pc.clipboard_tool("read")
            self.assertIn("hassas", out, secret)
            self.assertNotIn("hunter2", out)

    def test_uzun_metin_kesilir_ve_siniri(self):
        self.clip["v"] = "a" * 4000
        out = pc.clipboard_tool("read")
        self.assertIn("toplam 4000 karakter", out)
        self.assertLess(len(out), pc.MAX_CLIP_READ + 120)
        self.assertIn("çok uzun", pc.clipboard_tool("write", text="x" * (pc.MAX_CLIP_WRITE + 1)))
        self.assertIn("ne koyayım", pc.clipboard_tool("write", text=""))

    def test_icerik_gunluge_yazilmaz(self):
        pc.clipboard_tool("write", text="cok_ozel_metin_xyz")
        log = router_log()
        self.assertNotIn("cok_ozel_metin_xyz", log)
        self.assertIn("pc_clipboard", log)

    def test_win32_hatasi_cokertmez(self):
        pc._clip_get = lambda: (_ for _ in ()).throw(OSError("meşgul"))
        self.assertIn("başarısız", pc.clipboard_tool("read"))
        self.assertIn("read, write", pc.clipboard_tool("bilinmeyen"))

    def test_kontrol_kapaliysa(self):
        import router
        old = router.pc_enabled
        router.pc_enabled = lambda: False
        try:
            self.assertIn("kapatılmış", pc.clipboard_tool("write", text="x"))
        finally:
            router.pc_enabled = old
        self.assertIsNone(self.clip["v"])

    def test_arac_kaydi(self):
        self.assertIn("pc_clipboard", araclar.HANDLERS)
        self.assertIn("pc_clipboard", [d["name"] for d in araclar.DECLARATIONS])


def router_log() -> str:
    import router
    try:
        return router.PCLOG_FILE.read_text(encoding="utf-8")
    except OSError:
        return ""


if __name__ == "__main__":
    unittest.main(verbosity=2)
