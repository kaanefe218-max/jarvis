"""Finans ve haber araclari: hisse (Finnhub), altin/gumus (Alpha Vantage + yedek), Tavily web aramasi, GNews haber yedegi.
Ag ve gercek anahtar YOK: tum istekler sahte, anahtarlar yamali."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_finans_test_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
# araclar/ajan/bellek iceri alinirken gercek %APPDATA% yollarina baglanmasin (test_butunluk bunu denetler)
os.environ.setdefault("JARVIS_AJAN_FILE", os.path.join(_TD, "ajan.json"))
os.environ.setdefault("JARVIS_BELLEK_DB", os.path.join(_TD, "b.db"))
os.environ.setdefault("JARVIS_BELLEK_PENDING", os.path.join(_TD, "bekleyen.json"))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
os.environ.setdefault("JARVIS_PERF_FILE", os.path.join(_TD, "perf.jsonl"))
os.environ.setdefault("JARVIS_PCLOG_FILE", os.path.join(_TD, "pclog.jsonl"))

import ajan  # noqa: E402
import araclar  # noqa: E402
import arastirma  # noqa: E402
import finans  # noqa: E402
import haber  # noqa: E402
import tavily_ara  # noqa: E402

SECRET = "sk-finans-TEST-KEY-1234567890"


def http_error(code: int):
    return urllib.error.HTTPError("https://x.test/", code, "hata", {}, None)


QUOTE = {"c": 342.56, "d": -6.65, "dp": -1.9043, "h": 354.34, "l": 340.56, "o": 352.8, "pc": 349.21, "t": 1795208400}
SEARCH = {"count": 3, "result": [
    {"description": "APPLE HOSPITALITY REIT INC", "symbol": "APLE", "type": "Common Stock"},
    {"description": "APPLE INC", "symbol": "AAPL", "type": "Common Stock"},
    {"description": "APPLE FLAVOR", "symbol": "603020.SS", "type": "Common Stock"}]}


class Temel(unittest.TestCase):
    def setUp(self):
        finans._cache.clear()
        finans._rejected.clear()
        tavily_ara._cache.clear()
        tavily_ara._off_until[0] = 0.0
        haber._cache.clear()
        self.keys = {"finnhub": SECRET, "alphavantage": SECRET, "tavily": SECRET, "gnews": SECRET}
        self.patches = [mock.patch.object(finans, "_key", side_effect=lambda sid: self.keys.get(sid, "")),
                        mock.patch.object(tavily_ara, "_key", side_effect=lambda: self.keys.get("tavily", "")),
                        mock.patch.object(haber, "_gnews_key", side_effect=lambda: self.keys.get("gnews", "")),
                        mock.patch.object(finans.time, "sleep")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()


class Hisse(Temel):
    def fake(self, quote=QUOTE, search=SEARCH):
        def f(url, headers=None, timeout=8.0):
            self.calls.append(url)
            self.assertNotIn(SECRET, url)                                    # anahtar adrese yazilmaz (Finnhub: baslik)
            self.assertEqual((headers or {}).get("X-Finnhub-Token"), SECRET)
            if "/search" in url:
                return search
            return quote
        return f

    def setUp(self):
        super().setUp()
        self.calls = []

    def test_sembol_dogrudan_fiyat_dilinde_ve_tavsiyesiz(self):
        with mock.patch.object(finans, "_http_json", self.fake()):
            out = finans.get_stock("AAPL")
        self.assertIn("AAPL: 342,56 dolar", out)
        self.assertIn("-%1,9", out)
        self.assertIn("340,56–354,34", out)
        self.assertIn("önceki kapanış 349,21", out)
        self.assertIn("yatırım tavsiyesi değildir", out)
        self.assertNotIn(SECRET, out)
        self.assertEqual(len(self.calls), 1)                                 # buyuk harfli sembolde arama yok

    def test_sirket_adi_aramayla_bulunur_ve_dogru_secilir(self):
        with mock.patch.object(finans, "_http_json", self.fake()):
            out = finans.get_stock("apple")
        self.assertIn("Apple Inc (AAPL)", out)                               # ilk sonuc (REIT) degil, ABD ana hissesi
        self.assertEqual(len(self.calls), 2)

    def test_onbellek_ayni_soruyu_tekrar_sormaz(self):
        with mock.patch.object(finans, "_http_json", self.fake()):
            finans.get_stock("apple")
            n = len(self.calls)
            finans.get_stock("apple")
            finans.get_stock("AAPL")
        self.assertEqual(len(self.calls), n)

    def test_borsa_istanbul_acikca_reddedilir(self):
        with mock.patch.object(finans, "_http_json") as h:
            for s in ("THYAO.IS", "Garanti BIST", "BIST 100"):
                self.assertIn("Borsa İstanbul", finans.get_stock(s))
        h.assert_not_called()

    def test_hatalar_nazik_mesaj(self):
        with mock.patch.object(finans, "_http_json", side_effect=http_error(403)):
            self.assertIn("planında yok", finans.get_stock("AAPL"))
        finans._cache.clear()
        with mock.patch.object(finans, "_http_json", side_effect=http_error(429)):
            self.assertIn("kota", finans.get_stock("AAPL"))
        with mock.patch.object(finans, "_http_json", side_effect=http_error(500)):
            self.assertIn("ulaşamadım", finans.get_stock("AAPL"))
        with mock.patch.object(finans, "_http_json", side_effect=OSError("ag yok")):
            self.assertIn("ulaşamadım", finans.get_stock("MSFT"))

    def test_anahtar_yoksa_api_sekmesine_yonlendirir(self):
        self.keys.clear()
        out = finans.get_stock("AAPL")
        self.assertIn("API sekmesinden", out)

    def test_401_anahtari_oturum_boyunca_reddeder_tekrar_denemez(self):
        with mock.patch.object(finans, "_http_json", side_effect=http_error(401)) as h:
            self.assertIn("API sekmesinden", finans.get_stock("AAPL"))
            self.assertIn("finnhub", finans._rejected)
            self.assertEqual(h.call_count, 1)
        self.keys["finnhub"] = ""          # _key gercekte reddedileni bos dondurur; burada sahte zaten
        with mock.patch.object(finans, "_http_json") as h:
            finans.get_stock("TSLA")
            h.assert_not_called()

    def test_bilinmeyen_ve_bos_ve_sifir_fiyat(self):
        with mock.patch.object(finans, "_http_json", self.fake(search={"result": []})):
            self.assertIn("bulamadım", finans.get_stock("zzzzqq"))
        self.assertIn("Hangi hisse", finans.get_stock(""))
        with mock.patch.object(finans, "_http_json", self.fake(quote={"c": 0, "d": None, "dp": None})):
            self.assertIn("bulamadım", finans.get_stock("ZZZZ"))
        with mock.patch.object(finans, "_http_json", self.fake(quote={"c": "yok"})):
            self.assertIn("bulamadım", finans.get_stock("ABCD"))

    def test_sembol_girdisi_guvenli(self):
        with mock.patch.object(finans, "_http_json", self.fake(search={"result": []})):
            self.assertIsInstance(finans.get_stock("a" * 500), str)
            self.assertIsInstance(finans.get_stock("'; DROP TABLE x;--"), str)
        for url in self.calls:
            self.assertTrue(url.startswith("https://finnhub.io/api/v1/"))


class Maden(Temel):
    def av_ok(self, price="3110.35"):
        return lambda url, headers=None, timeout=8.0: {"nominal": "XAUUSD", "price": price}

    def test_gram_hesabi_ons_bolu_31_1035_carpi_kur(self):
        with mock.patch.object(finans, "_http_json", self.av_ok("3110.35")), \
                mock.patch.object(haber, "_rates", return_value={"rates": {"TRY": 50.0}, "date": "x"}):
            out = finans.get_gold()
        self.assertIn("3.110,35 dolar", out)
        self.assertIn("5.000 lira", out.replace(",00", ""))              # 3110.35/31.1035*50 = 5000
        self.assertIn("Alpha Vantage", out)
        self.assertIn("yatırım tavsiyesi değildir", out)

    def test_gumus_ve_varsayilan_altin(self):
        seen = []

        def f(url, headers=None, timeout=8.0):
            seen.append(url)
            return {"price": "40"}
        with mock.patch.object(finans, "_http_json", f), mock.patch.object(haber, "_rates", return_value=None):
            out = finans.get_gold("gümüş")
            self.assertIn("gümüş", out)
            self.assertIn("symbol=SILVER", seen[-1])
            finans._cache.clear()
            self.assertIn("altın", finans.get_gold(""))
            self.assertIn("symbol=GOLD", seen[-1])
        self.assertNotIn("lira", out)                                       # kur yoksa TL hesabi uydurulmaz

    def test_alpha_limit_dolunca_anahtarsiz_yedege_gecer(self):
        def f(url, headers=None, timeout=8.0):
            if "alphavantage" in url:
                return {"Information": "Thank you for using Alpha Vantage! ... rate limit"}
            return {"price": 3539.0, "symbol": "XAU"}
        with mock.patch.object(finans, "_http_json", f), mock.patch.object(haber, "_rates", return_value=None):
            out = finans.get_gold()
        self.assertIn("gold-api.com", out)
        self.assertIn("3.539", out)

    def test_anahtar_yoksa_da_yedekle_calisir(self):
        self.keys.pop("alphavantage")
        with mock.patch.object(finans, "_http_json", lambda url, headers=None, timeout=8.0: {"price": 3000.0}), \
                mock.patch.object(haber, "_rates", return_value=None):
            self.assertIn("gold-api.com", finans.get_gold())

    def test_hepsi_olmazsa_nazik_mesaj(self):
        with mock.patch.object(finans, "_http_json", side_effect=OSError("ag yok")):
            self.assertIn("ulaşamadım", finans.get_gold())
            self.assertIn("ulaşamadım", finans.get_gold("gümüş"))

    def test_gecersiz_alpha_anahtari_oturum_boyunca_dusurulur(self):
        with mock.patch.object(finans, "_http_json", return_value={"Error Message": "the parameter apikey is invalid"}):
            self.assertIsNone(finans._spot_alpha("GOLD"))
        self.assertIn("alphavantage", finans._rejected)

    def test_onbellek(self):
        n = []

        def f(url, headers=None, timeout=8.0):
            n.append(1)
            return {"price": "3000"}
        with mock.patch.object(finans, "_http_json", f), mock.patch.object(haber, "_rates", return_value=None):
            finans.get_gold()
            finans.get_gold("altin")
        self.assertEqual(len(n), 1)


class Kayit(unittest.TestCase):
    def test_araclar_kayitli_ve_kisa(self):
        for name in ("get_stock", "get_gold"):
            self.assertIn(name, araclar.HANDLERS)
        decl = {d["name"]: d for d in araclar.DECLARATIONS}
        self.assertLess(len(decl["get_stock"]["description"]), 260)               # baglanti baglamini sisirmez
        self.assertLess(len(decl["get_gold"]["description"]), 160)
        self.assertIn("tavsiye", decl["get_stock"]["description"])                # model tavsiye vermesin
        self.assertEqual(len({d["name"] for d in araclar.DECLARATIONS}), len(araclar.DECLARATIONS))   # ad cakismasi yok

    def test_ajan_beyaz_listesinde_salt_okunur(self):
        for n in ("get_stock", "get_gold"):
            self.assertIn(n, ajan.SAFE_STEPS)
            self.assertFalse(ajan.SAFE_STEPS[n]["writes"])

    def test_altin_para_birimi_degil_get_gold_onerilir(self):
        out = haber.get_rates("altın", "tl")
        self.assertIn("tanıyamadım", out)
        self.assertIn("get_gold", out)


class Tavily(Temel):
    RES = {"answer": "TCMB faizi yüzde 36'ya indirdi.", "results": [
        {"title": "Faiz kararı", "url": "https://www.trthaber.com/haber/x", "content": "Merkez Bankası faizi indirdi. " * 5},
        {"title": "BBC", "url": "https://www.bbc.com/turkce/a", "content": "Dokuz ay sonra ilk indirim."},
        {"title": "", "url": "", "content": ""}]}

    def test_sonuc_sesli_sohbet_bicimine_cevrilir(self):
        with mock.patch.object(tavily_ara, "_post", return_value=self.RES) as p:
            out = tavily_ara.lookup_text("merkez bankası faiz")
        self.assertIn("Özet: TCMB faizi yüzde 36", out)
        self.assertIn("[trthaber.com] Faiz kararı", out)
        self.assertIn("[bbc.com]", out)
        self.assertLessEqual(len(out), 3200)
        self.assertEqual(p.call_args[0][1], SECRET)                             # anahtar yalniz Authorization'da
        self.assertNotIn(SECRET, json.dumps(p.call_args[0][0]))

    def test_anahtar_yoksa_none_ve_ag_cagrisi_yok(self):
        self.keys.clear()
        with mock.patch.object(tavily_ara, "_post") as p:
            self.assertIsNone(tavily_ara.lookup_text("deneme"))
        p.assert_not_called()

    def test_kota_ve_anahtar_hatasinda_bir_sure_kapanir(self):
        for code in (401, 429, 432):
            tavily_ara._off_until[0] = 0.0
            with mock.patch.object(tavily_ara, "_post", side_effect=http_error(code)) as p:
                self.assertIsNone(tavily_ara.search("deneme sorgusu"))
                self.assertIsNone(tavily_ara.search("baska sorgu"))               # kapali: tekrar istek yok
                self.assertEqual(p.call_count, 1, code)
            self.assertGreater(tavily_ara._off_until[0], time.monotonic())

    def test_diger_hatalar_kapatmaz_ag_hatasi_none(self):
        with mock.patch.object(tavily_ara, "_post", side_effect=http_error(500)):
            self.assertIsNone(tavily_ara.search("a b c"))
        self.assertEqual(tavily_ara._off_until[0], 0.0)
        with mock.patch.object(tavily_ara, "_post", side_effect=OSError("zaman asimi")):
            self.assertIsNone(tavily_ara.search("a b d"))

    def test_bos_ya_da_bozuk_yanit_none(self):
        with mock.patch.object(tavily_ara, "_post", return_value={"results": [], "answer": ""}):
            self.assertIsNone(tavily_ara.search("bos sonuc"))
        with mock.patch.object(tavily_ara, "_post", return_value={"results": ["metin", 5, None]}):
            self.assertIsNone(tavily_ara.search("bozuk sonuc"))

    def test_onbellek_krediyi_bosa_harcamaz(self):
        with mock.patch.object(tavily_ara, "_post", return_value=self.RES) as p:
            tavily_ara.search("Ayni Soru")
            tavily_ara.search("ayni soru")
        self.assertEqual(p.call_count, 1)

    def test_arastirma_lookup_once_tavily_sonra_duckduckgo(self):
        with mock.patch.object(tavily_ara, "lookup_text", return_value="TAVILY SONUCU"), \
                mock.patch.object(arastirma, "web_search") as ws:
            self.assertEqual(arastirma.lookup("merkez bankası"), "TAVILY SONUCU")
        ws.assert_not_called()
        with mock.patch.object(tavily_ara, "lookup_text", return_value=None), \
                mock.patch.object(arastirma, "web_search", return_value=[]) as ws:
            self.assertIn("sonuç bulamadım", arastirma.lookup("merkez bankası"))
        ws.assert_called_once()
        with mock.patch.object(tavily_ara, "lookup_text", side_effect=RuntimeError("bozuk")), \
                mock.patch.object(arastirma, "web_search", return_value=[]):
            self.assertIn("sonuç bulamadım", arastirma.lookup("merkez bankası"))              # Tavily bozulsa da calisir


class GNews(Temel):
    ART = {"totalArticles": 2, "articles": [
        {"title": "Birinci haber", "source": {"name": "Hürriyet"}, "publishedAt": "2026-11-19T23:15:24Z"},
        {"title": "  ", "source": {"name": "X"}, "publishedAt": ""},
        {"title": "İkinci   haber", "source": {"name": "TRT"}, "publishedAt": "bozuk tarih"}, "metin", None]}

    def gnews_get(self, url, timeout=8.0):
        if "news.google" in url:
            raise OSError("rss yok")
        self.urls.append(url)
        return json.dumps(self.ART).encode("utf-8")

    def setUp(self):
        super().setUp()
        self.urls = []

    def test_rss_olmazsa_gnews_kullanilir_ve_gecikme_notu(self):
        with mock.patch.object(haber, "_get", self.gnews_get):
            out = haber.get_news("ekonomi", 5)
        self.assertIn("1. Birinci haber (Hürriyet,", out)
        self.assertIn("2. İkinci haber (TRT)", out)
        self.assertNotIn("3.", out)
        self.assertIn("GNews", out)
        self.assertIn("gecikmeli", out)
        self.assertIn("search?", self.urls[0])
        self.assertIn("lang=tr", self.urls[0])

    def test_manset_icin_top_headlines(self):
        with mock.patch.object(haber, "_get", self.gnews_get):
            haber.get_news("", 3)
        self.assertIn("top-headlines", self.urls[0])

    def test_rss_calisirsa_gnews_hic_cagrilmaz(self):
        rss = (b"<rss><channel><item><title>Taze haber - Kaynak</title></item></channel></rss>")
        with mock.patch.object(haber, "_get", return_value=rss) as g:
            out = haber.get_news("ekonomi", 3)
        self.assertEqual(g.call_count, 1)
        self.assertNotIn("GNews", out)

    def test_anahtar_yoksa_eski_davranis(self):
        self.keys.pop("gnews")
        with mock.patch.object(haber, "_get", side_effect=OSError("ag yok")):
            self.assertIn("ulaşamadım", haber.get_news("ekonomi"))

    def test_gnews_de_olmazsa_nazik_mesaj(self):
        def f(url, timeout=8.0):
            raise OSError("ag yok")
        with mock.patch.object(haber, "_get", f):
            self.assertIn("ulaşamadım", haber.get_news("ekonomi"))

    def test_gnews_bos_donerse_bulamadim(self):
        def f(url, timeout=8.0):
            if "news.google" in url:
                return b"<rss><channel></channel></rss>"
            return json.dumps({"articles": []}).encode()
        with mock.patch.object(haber, "_get", f):
            self.assertIn("bulamadım", haber.get_news("zzz"))

    def test_dogrulamada_gecersiz_cikan_anahtar_kullanilmaz(self):
        """Gercek _key fonksiyonlari: API sekmesinde 'GEÇERSİZ' isaretli anahtar hicbir serviste kullanilmaz."""
        import anahtarlar
        for p in self.patches:
            p.stop()
        try:
            with mock.patch.object(anahtarlar, "status", return_value={"state": "gecersiz"}),                     mock.patch.object(anahtarlar, "get", return_value=SECRET):
                self.assertEqual(haber._gnews_key(), "")
                self.assertEqual(finans._key("finnhub"), "")
                self.assertEqual(tavily_ara._key(), "")
            with mock.patch.object(anahtarlar, "status", return_value={"state": "gecerli"}),                     mock.patch.object(anahtarlar, "get", return_value=SECRET):
                self.assertEqual(haber._gnews_key(), SECRET)
                self.assertEqual(finans._key("finnhub"), SECRET)
                self.assertEqual(tavily_ara._key(), SECRET)
            with mock.patch.object(anahtarlar, "status", return_value=None),                     mock.patch.object(anahtarlar, "get", return_value=SECRET):      # henuz dogrulanmamis: kullanilir
                self.assertEqual(haber._gnews_key(), SECRET)
        finally:
            for p in self.patches:
                p.start()

    def test_iso_gecen_sure(self):
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        self.assertEqual(haber._iso_ago((now - timedelta(minutes=30)).isoformat()), "30 dk önce")
        self.assertEqual(haber._iso_ago((now - timedelta(days=3)).isoformat().replace("+00:00", "Z")), "3 gün önce")
        self.assertEqual(haber._iso_ago("bozuk"), "")
        self.assertEqual(haber._iso_ago((now + timedelta(hours=2)).isoformat()), "")


if __name__ == "__main__":
    unittest.main()
