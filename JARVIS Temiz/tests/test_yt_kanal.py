"""yt_kanal.py: kendi YouTube kanalin icin analitik (A), onayli ozel taslak yukleme (B), altyazi (C). Ag ve gercek Google YOK (HTTP taklit)."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="jarvis_yt_")
os.environ["JARVIS_YT_FILE"] = os.path.join(TMP, "yt.dpapi")
os.environ["JARVIS_YT_ANALIZ_FILE"] = os.path.join(TMP, "analiz.json")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(TMP, "j.log"))

import onay  # noqa: E402
import yt_kanal as yk  # noqa: E402

CID = "123-abc.apps.googleusercontent.com"
SECRET = "GOCSPX-supergizli-deger"


def client_file(**over):
    c = {"client_id": CID, "client_secret": SECRET, "auth_uri": "https://accounts.google.com/o/oauth2/auth",
         "token_uri": "https://oauth2.googleapis.com/token"}
    c.update(over)
    p = os.path.join(TMP, "client_secret.json")
    Path(p).write_text(json.dumps({"installed": c}), encoding="utf-8")
    return p


class Temel(unittest.TestCase):
    def setUp(self):
        # yt_kanal baska bir test tarafindan once iceri alinmis olabilir (yollar o an sabitlenir): GERCEK %APPDATA%'ya asla yazma
        d = tempfile.mkdtemp(prefix="yt_case_", dir=TMP)
        for name, fn in (("_store", "yt.dpapi"), ("_analiz", "analiz.json")):
            p = mock.patch.object(yk, name, lambda path=Path(d) / fn: path)
            p.start()
            self.addCleanup(p.stop)
        real = (Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz").resolve()
        assert real not in yk._store().resolve().parents
        yk._tok.update(access="", exp=0.0)
        yk._conn.update(state="yok", detail="")
        onay._pending = None

    def connected(self, lvl="okuma"):
        yk.import_client(client_file())
        d = yk._load()
        d.update(refresh_token="rt-gizli", level=lvl)
        yk._save(d)
        yk._tok.update(access="at", exp=9e12)


class Kurulum(Temel):
    def test_istemci_sifreli_saklanir_dosyada_acik_metin_yok(self):
        r = yk.import_client(client_file())
        self.assertIn("kaydettim", r)
        raw = yk._store().read_bytes()
        self.assertNotIn(SECRET.encode(), raw)
        self.assertNotIn(CID.encode(), raw)
        self.assertTrue(yk.has_client())
        self.assertEqual(yk.level(), "")

    def test_gecersiz_istemci_dosyalari_reddedilir(self):
        self.assertIn("bulunamadı", yk.import_client(os.path.join(TMP, "yok.json")))
        self.assertIn("beklenen biçimde değil", yk.import_client(client_file(client_id="x")))
        self.assertIn("Google'a ait değil", yk.import_client(client_file(token_uri="https://evil.example.com/token")))
        Path(os.path.join(TMP, "web.json")).write_text(json.dumps({"web": {"client_id": CID}}), encoding="utf-8")
        self.assertIn("Masaüstü", yk.import_client(os.path.join(TMP, "web.json")))
        self.assertFalse(yk.has_client())

    def test_baglan_istemci_olmadan_yonlendirir(self):
        self.assertIn("client_secret.json", yk.connect("okuma"))

    def test_izin_seviyeleri_ve_url(self):
        self.assertEqual(set(yk.LEVELS), {"okuma", "yukleme", "tam"})
        self.assertNotIn(yk.SC_UP, yk.LEVELS["okuma"])
        self.assertNotIn(yk.SC_CAP, yk.LEVELS["yukleme"])
        u = yk.auth_url(CID, "http://127.0.0.1:5000", yk.LEVELS["okuma"], "CH", "ST")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertNotIn("client_secret", u)
        self.assertEqual(q["redirect_uri"], ["http://127.0.0.1:5000"])

    def test_yalniz_google_https_adresleri(self):
        self.assertTrue(yk._host_ok("https://www.googleapis.com/x"))
        self.assertTrue(yk._host_ok("https://youtubeanalytics.googleapis.com/v2/reports"))
        for bad in ("http://www.googleapis.com/x", "https://evil.com/googleapis.com", "https://googleapis.com.evil.com/x", "file:///c:/x"):
            self.assertFalse(yk._host_ok(bad), bad)

    def test_oauth_dongusu_ve_jeton_saklama(self):
        yk.import_client(client_file())

        def fake_open(url):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)

            def go():
                urllib.request.urlopen(q["redirect_uri"][0] + "/?code=KOD&state=" + q["state"][0], timeout=5).read()
            threading.Thread(target=go, daemon=True).start()

        tok = json.dumps({"access_token": "at", "refresh_token": "rt-cok-gizli", "expires_in": 3600,
                          "scope": " ".join(yk.LEVELS["yukleme"])}).encode()
        calls = []

        def fake_http(method, url, headers=None, data=None, timeout=20):
            calls.append((url, data))
            return 200, {}, tok

        with mock.patch.object(yk.webbrowser, "open", fake_open), mock.patch.object(yk, "_http", fake_http):
            msg = yk.connect("yukleme", wait_s=15, block=True)
        self.assertIn("Bağlandı", msg)
        self.assertEqual(yk.level(), "yukleme")
        form = urllib.parse.parse_qs(calls[0][1].decode())
        self.assertEqual(form["code"], ["KOD"])
        self.assertIn("code_verifier", form)
        self.assertNotIn(b"rt-cok-gizli", yk._store().read_bytes())               # jeton sifreli

    def test_yanlis_state_kabul_edilmez(self):
        yk.import_client(client_file())

        def fake_open(url):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            threading.Thread(target=lambda: urllib.request.urlopen(q["redirect_uri"][0] + "/?code=K&state=SAHTE", timeout=5).read(),
                             daemon=True).start()
        with mock.patch.object(yk.webbrowser, "open", fake_open), mock.patch.object(yk, "_http", side_effect=AssertionError("jeton istenmemeli")):
            msg = yk.connect("okuma", wait_s=3, block=True)
        self.assertIn("süre doldu", msg)
        self.assertEqual(yk.level(), "")


def analytics_http(rows, items):
    def f(method, url, headers=None, data=None, timeout=20):
        assert headers and headers["Authorization"] == "Bearer at"
        if "youtubeanalytics" in url:
            return 200, {}, json.dumps({"rows": rows}).encode()
        return 200, {}, json.dumps({"items": items}).encode()
    return f


class Analitik(Temel):
    ROWS = [["v1", 9000, 300.0, 22.0, 71.5, 400, 120, 9], ["v2", 5000, 150.0, 20.0, 66.0, 200, 40, 3],
            ["v3", 3000, 90.0, 40.0, 38.0, 50, 5, 0], ["v4", 1000, 40.0, 55.0, 30.0, 10, 1, 0]]
    ITEMS = [{"id": "v1", "snippet": {"title": "Far parlatma"}, "contentDetails": {"duration": "PT28S"}},
             {"id": "v2", "snippet": {"title": "Jant temizligi"}, "contentDetails": {"duration": "PT35S"}},
             {"id": "v3", "snippet": {"title": "Uzun anlatim"}, "contentDetails": {"duration": "PT8M12S"}},
             {"id": "v4", "snippet": {"title": "Vlog"}, "contentDetails": {"duration": "PT12M"}}]

    def test_baglanti_yokken_nazik_mesaj(self):
        self.assertIn("bağlı değilim", yk.analyze_text())

    def test_analitik_ozeti_ve_dersler(self):
        self.connected("okuma")
        with mock.patch.object(yk, "_http", analytics_http(self.ROWS, self.ITEMS)):
            r = yk.analyze(28, 3)
            txt = yk.analyze_text(28, 3)
        self.assertEqual(len(r["top"]), 3)
        self.assertEqual(r["top"][0]["title"], "Far parlatma")
        self.assertEqual(r["top"][0]["secs"], 28)
        self.assertIn("Far parlatma", txt)
        self.assertTrue(any("60 sn altı" in x for x in r["lessons"]))
        self.assertTrue(any("eğilim" in x for x in r["lessons"]))          # nedensellik iddiasi yok
        self.assertTrue(yk._analiz().exists())

    def test_az_videoda_temkinli(self):
        self.connected("okuma")
        with mock.patch.object(yk, "_http", analytics_http(self.ROWS[:2], self.ITEMS)):
            r = yk.analyze()
        self.assertIn("az video", r["lessons"][0])

    def test_kota_hatasi_anlasilir(self):
        self.connected("okuma")
        err = json.dumps({"error": {"message": "x", "errors": [{"reason": "quotaExceeded"}]}}).encode()
        with mock.patch.object(yk, "_http", return_value=(403, {}, err)):
            self.assertIn("kotası doldu", yk.analyze_text())

    def test_veri_yoksa_bos_mesaj(self):
        self.connected("okuma")
        with mock.patch.object(yk, "_http", analytics_http([], [])):
            self.assertIn("verisi yok", yk.analyze_text())


class OnayliYukleme(Temel):
    def video(self, name="a.mp4", size=3000):
        p = os.path.join(TMP, name)
        Path(p).write_bytes(b"\0" * size)
        return p

    def test_okuma_izniyle_yukleme_yok(self):
        self.connected("okuma")
        self.assertIn("'yukleme' izni", yk.upload_tool(path=self.video()))

    def test_onaysiz_yukleme_ag_istegi_atmaz(self):
        self.connected("yukleme")
        with mock.patch.object(yk, "_http", side_effect=AssertionError("onaysiz istek")):
            r = yk.upload_tool(path=self.video(), title="Deneme")
        self.assertIn("ONAY GEREKİYOR", r)
        self.assertIn("ÖZEL", r)
        self.assertEqual(onay._pending["tool"], "yt_yukle")

    def test_onaydan_sonra_ozel_taslak_yuklenir(self):
        self.connected("yukleme")
        seen = []

        def fake(method, url, headers=None, data=None, timeout=20):
            seen.append((method, url, data))
            if method == "POST":
                return 200, {"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=U"}, b""
            return 200, {}, json.dumps({"id": "ABC123xyz", "status": {"privacyStatus": "private"}}).encode()
        import araclar
        with mock.patch.object(yk, "_http", fake):
            yk.upload_tool(path=self.video(), title="Deneme <b>")
            out = onay.confirm(True)
        self.assertIn("ÖZEL taslak", out)
        self.assertIn("ABC123xyz", out)
        meta = json.loads(seen[0][2].decode())
        self.assertEqual(meta["status"]["privacyStatus"], "private")
        self.assertNotIn("<", meta["snippet"]["title"])
        self.assertTrue(araclar.HANDLERS["yt_yukle"])

    def test_gizlilik_parametresi_yok_hep_private(self):
        import inspect
        self.assertNotIn("privacy", inspect.signature(yk.upload_tool).parameters)
        self.assertNotIn("privacy", inspect.signature(yk.upload_private).parameters)
        for d in yk.DECLARATIONS:
            self.assertNotIn("privacy", json.dumps(d["parameters"]).lower())
        body = Path(yk.__file__).read_text(encoding="utf-8").split("def upload_private")[1].split("def upload_tool")[0]
        self.assertNotIn("publishAt", body)
        self.assertIn('"privacyStatus": "private"', body)

    def test_parcali_yukleme_308_devam(self):
        self.connected("yukleme")
        big = self.video("b.mp4", yk.CHUNK * 2 + 10)
        ranges = []

        def fake(method, url, headers=None, data=None, timeout=20):
            if method == "POST":
                return 200, {"Location": "https://www.googleapis.com/upload/x"}, b""
            ranges.append(headers["Content-Range"])
            if len(ranges) < 3:
                return 308, {}, b""
            return 201, {}, json.dumps({"id": "ID1", "status": {"privacyStatus": "private"}}).encode()
        with mock.patch.object(yk, "_http", fake):
            r = yk.upload_private(big, "t")
        self.assertEqual(r["id"], "ID1")
        self.assertEqual(len(ranges), 3)

    def test_yabanci_konum_adresi_reddedilir(self):
        self.connected("yukleme")
        with mock.patch.object(yk, "_http", return_value=(200, {"Location": "https://evil.example.com/up"}, b"")):
            self.assertIn("error", yk.upload_private(self.video(), "t"))

    def test_dosya_denetimi(self):
        self.connected("yukleme")
        self.assertIn("bulunamadı", yk.upload_tool(path=os.path.join(TMP, "yok.mp4")))
        txt = os.path.join(TMP, "n.txt")
        Path(txt).write_text("x")
        self.assertIn("Yalnız video", yk.upload_tool(path=txt))

    def test_son_shorts_paketinden_baslik_ve_atif(self):
        d = Path(TMP) / "shorts" / "paket"
        d.mkdir(parents=True, exist_ok=True)
        (d / "s1.mp4").write_bytes(b"0" * 100)
        (d / "bes_shorts.json").write_text(json.dumps({"shorts": [{"n": 1, "title": "Far Before & After", "file": "s1.mp4",
                                                                 "sources": [{"attribution": "Kaynak Kanal (CC BY)"}]}]}), encoding="utf-8")
        import studio.pipeline as sp
        with mock.patch.object(sp, "out_root", return_value=Path(TMP) / "shorts"):
            info = yk.short_info(1)
            self.assertIsNone(yk.short_info(4))
        self.assertTrue(info["path"].endswith("s1.mp4"))
        self.assertIn("Kaynak Kanal (CC BY)", info["description"])
        self.assertIn("#Shorts", info["description"])


class Altyazi(Temel):
    def srt(self):
        p = os.path.join(TMP, "a.srt")
        Path(p).write_text("1\n00:00:00,000 --> 00:00:01,000\nmerhaba\n", encoding="utf-8")
        return p

    def test_tam_izin_gerekir(self):
        self.connected("yukleme")
        self.assertIn("'tam' izni", yk.caption_tool("ABCDEFGH", self.srt()))

    def test_onay_sonrasi_yuklenir(self):
        self.connected("tam")
        seen = []

        def fake(method, url, headers=None, data=None, timeout=20):
            seen.append((url, data))
            return 200, {}, b"{}"
        with mock.patch.object(yk, "_http", fake):
            self.assertIn("ONAY GEREKİYOR", yk.caption_tool("ABCDEFGH", self.srt(), "tr"))
            self.assertEqual(seen, [])
            out = onay.confirm(True)
        self.assertIn("Altyazı yüklendi", out)
        self.assertIn(b"merhaba", seen[0][1])
        self.assertIn(b"ABCDEFGH", seen[0][1])

    def test_gecersiz_girdiler(self):
        self.connected("tam")
        self.assertIn("video kimliği", yk.caption_tool("../x", self.srt()))
        self.assertIn(".srt", yk.caption_tool("ABCDEFGH", os.path.join(TMP, "yok.srt")))


class Kayit(unittest.TestCase):
    def test_araclar_kayitli(self):
        import araclar
        names = {d["name"] for d in araclar.DECLARATIONS}
        self.assertTrue({"yt_kanal_durum", "yt_baglan", "yt_analitik", "yt_yukle", "yt_altyazi_yukle"} <= names)
        self.assertIn("yt_yukle", araclar.HANDLERS)

    def test_riskli_araclar_yalniz_acik_istekte(self):
        for d in yk.DECLARATIONS:
            if d["name"] in ("yt_baglan", "yt_yukle", "yt_altyazi_yukle", "yt_analitik"):
                low = d["description"].lower()
                self.assertTrue("yalnız" in low or "asla" in low, d["name"])

    def test_ajan_beyaz_listesine_girmedi(self):
        import ajan
        self.assertFalse([s for s in ajan.SAFE_STEPS if s.startswith("yt_")])

    def test_yalniz_standart_kutuphane(self):
        import ast
        tree = ast.parse(Path(yk.__file__).read_text(encoding="utf-8"))
        mods = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                mods |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module:
                mods.add(n.module.split(".")[0])
        self.assertEqual(mods & {"google", "googleapiclient", "requests", "httpx", "oauthlib"}, set())


if __name__ == "__main__":
    unittest.main()
