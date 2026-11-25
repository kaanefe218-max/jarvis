"""Konu seç → YouTube araştır → güçlü anlar → 5 Shorts (studio/konu, yt_ara, kaynak, bes, voice, arayüz).

Ağ ve gerçek %APPDATA% kullanılmaz: yt-dlp ve Gemini sahtedir; kaynak defteri ve önbellek geçici dizindedir. Video analizi/render GERÇEK ffmpeg/OpenCV ile
sentetik restorasyon kaynağında çalışır (yapıyı sınar; gerçek görüntüde kalite kanıtı değildir).
"""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
_TD = Path(tempfile.mkdtemp(prefix="jarvis_bes_"))
os.environ.setdefault("JARVIS_LOG_FILE", str(_TD / "j.log"))
os.environ["JARVIS_NO_ANIM"] = "1"
os.environ["JARVIS_STUDIO_KAYNAK_FILE"] = str(_TD / "kaynaklar.json")

from studio import bes, common, kaynak, konu, voice, yt_ara  # noqa: E402

try:
    FF = common.find_ffmpeg()
except Exception:  # noqa: BLE001
    FF = None
SRC = {}


def setUpModule():
    if not FF:
        return
    common.CACHE_DIR = _TD / "cache"
    import sentetik_restorasyon as sr
    SRC["path"] = _TD / "kendi_videom.mp4"
    sr.make_source(SRC["path"], w=640, h=360, fps=15)


def fake_info(i, views=100000, date="20240101", dur=300, lic="Standard YouTube License", **kw):
    return {"id": f"id{i}", "title": kw.get("title", f"Headlight restoration {i}"), "channel": "Chan", "upload_date": date, "view_count": views,
            "duration": dur, "license": lic, "webpage_url": f"https://www.youtube.com/watch?v=id{i}", "thumbnail": "t",
            "subtitles": kw.get("subtitles", {}), "automatic_captions": kw.get("automatic_captions", {})}


class Konu(unittest.TestCase):
    def test_uc_konu_ilki_otomotiv_somut_alt_konular(self):
        t = konu.suggest()
        self.assertEqual(len(t), 3)
        self.assertIn("otomotiv", t[0]["title"].lower())
        subs = " ".join(s for s, _ in t[0]["subtopics"]).lower()
        for k in ("far parlatma", "jant", "paslı parça"):
            self.assertIn(k, subs)
        for x in t:
            self.assertTrue(x["why"] and x["footage"])
        txt = konu.suggest_text()
        self.assertIn("ABD", txt)
        self.assertIn("İngilizce", txt)

    def test_konu_cozumleme(self):
        self.assertEqual(konu.resolve("Far parlatma konusunda beş Shorts hazırla")["query"], "headlight restoration")
        self.assertEqual(konu.resolve("kirli jant temizliği")["query"], "dirty wheel cleaning")
        self.assertEqual(konu.resolve("1")["topic_id"], "auto")
        self.assertEqual(konu.resolve("halı")["query"], "carpet deep cleaning satisfying")
        self.assertEqual(konu.resolve("detailing asmr")["query"], "car detailing asmr")
        self.assertEqual(konu.resolve("rusty vise restoration")["query"], "rusty vise restoration")
        self.assertEqual(konu.parse_count("beş Shorts"), 5)
        self.assertEqual(konu.parse_count("3 tane"), 3)
        self.assertEqual(konu.parse_count("far parlatma"), 5)
        self.assertEqual(konu.english_phrase("headlight restoration"), "Headlight Restoration")


class YoutubeArastirma(unittest.TestCase):
    TODAY = dt.date(2026, 11, 24)

    def test_izlenme_yasla_degerlendirilir(self):
        old = yt_ara.make_ref(fake_info(1, 35_000_000, "20141016"), self.TODAY)
        new = yt_ara.make_ref(fake_info(2, 1_000_000, "20261110"), self.TODAY)
        self.assertGreater(new["vpd"], old["vpd"])                   # toplam degil gunluk ortalama
        self.assertLess(new["views"], old["views"])
        self.assertEqual(yt_ara.age_bucket(old["age_days"]), "3y+")
        self.assertEqual(yt_ara.age_bucket(new["age_days"]), "<30g")

    def test_kusak_ici_kiyas_veri_yok_cok_yeni(self):
        refs = [yt_ara.make_ref(fake_info(i, v, "20240101"), self.TODAY) for i, v in enumerate([1000, 50000, 900000, 20000])]
        refs.append(yt_ara.make_ref(fake_info(8, None, "20240101"), self.TODAY))
        refs.append(yt_ara.make_ref(fake_info(9, 5000, "20261120"), self.TODAY))
        out = yt_ara.evaluate(refs)
        by = {r["id"]: r for r in out}
        self.assertIn("üst dilim", by["id2"]["tier"])
        self.assertIn("alt dilim", by["id0"]["tier"])
        self.assertEqual(by["id8"]["tier"], "izlenme verisi yok")
        self.assertIsNone(by["id8"]["vpd"])
        self.assertIn("çok yeni", by["id9"]["tier"])
        self.assertIn("yeterli video yok", by["id9"]["tier"])          # tek video: kiyas yapilmaz
        self.assertEqual(out[0]["id"], "id2")                          # en yuksek dilim ustte

    def test_erisim_durumu_durust(self):
        r = yt_ara.make_ref(fake_info(1), self.TODAY)
        self.assertEqual(r["access"], "başlık+kapak+metrikler")
        self.assertIn("izlenmedi", r["access_note"])
        cc = yt_ara.make_ref(fake_info(2, lic="Creative Commons Attribution license (reuse allowed)"), self.TODAY)
        self.assertEqual(cc["access"], "CC BY: indirilebilir")
        self.assertTrue(cc["cc"])
        refs = [r, yt_ara.make_ref(fake_info(3, automatic_captions={"en": [{"ext": "json3"}]}), self.TODAY)]
        with mock.patch.object(yt_ara, "fetch_transcript", return_value="wash the headlight with sandpaper and polish"):
            yt_ara.add_transcripts(refs, 3)
        self.assertEqual(refs[0]["access"], "başlık+kapak+metrikler")   # altyazisi yok: degismez
        self.assertEqual(refs[1]["access"], "transkript")
        self.assertIn("görüntüsü/sesi analiz edilmedi", refs[1]["access_note"])
        with mock.patch.object(yt_ara, "fetch_transcript", return_value=None):
            r3 = yt_ara.make_ref(fake_info(4, automatic_captions={"en": [{"ext": "json3"}]}), self.TODAY)
            yt_ara.add_transcripts([r3], 3)
        self.assertEqual(r3["access"], "başlık+kapak+metrikler")
        self.assertIn("alınamadı", r3["access_note"])

    def test_arama_indirme_yapmaz_ve_referans_doner(self):
        calls = []

        class FakeYDL:
            def __init__(self, opts=None):
                self.opts = opts or {}
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def extract_info(self, url, download=True):
                calls.append((url, download, self.opts.get("extract_flat")))
                assert download is False, "arama video indirmemeli"
                if url.startswith("ytsearch"):
                    return {"entries": [{"id": f"v{i}"} for i in range(3)]}
                vid = url.split("=")[-1]
                return fake_info(int(vid[1:]), 1000 * (int(vid[1:]) + 1))
        import yt_dlp
        with mock.patch.object(yt_dlp, "YoutubeDL", FakeYDL):
            refs, st = yt_ara.search("headlight restoration")
        self.assertEqual(len(refs), 3)
        self.assertEqual(st["okunan"], 3)
        self.assertTrue(all(c[1] is False for c in calls))
        self.assertTrue(any(c[0].startswith("ytsearch") for c in calls))

    def test_transkript_yalniz_youtube_sunucusundan(self):
        class FakeYDL:
            def __init__(self, o=None):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def extract_info(self, url, download=True):
                return {"automatic_captions": {"en": [{"ext": "json3", "url": "https://evil.example.com/x.json"}]}}
        import yt_dlp
        with mock.patch.object(yt_dlp, "YoutubeDL", FakeYDL), mock.patch("urllib.request.urlopen", side_effect=AssertionError("ag cagrisi olmamali")):
            self.assertIsNone(yt_ara.fetch_transcript("https://www.youtube.com/watch?v=x"))

    def test_baslik_sozlugu_ust_dilimden(self):
        refs = [yt_ara.make_ref(fake_info(i, 100000 * (i + 1), "20240101", title=t), self.TODAY) for i, t in
                enumerate(["Satisfying headlight restoration", "Satisfying headlight polish", "Headlight restoration trick"])]
        v = yt_ara.title_vocab(yt_ara.evaluate(refs))
        self.assertIn("headlight", v)


class KaynakDefteri(unittest.TestCase):
    def setUp(self):
        Path(os.environ["JARVIS_STUDIO_KAYNAK_FILE"]).unlink(missing_ok=True)

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_kendi_video_dogrulanir_olmayan_reddedilir(self):
        e = kaynak.add_user([str(SRC["path"])])
        self.assertEqual(e[0]["kind"], "user")
        self.assertEqual(len(kaynak.usable()), 1)
        with self.assertRaises(RuntimeError):
            kaynak.add_user([str(_TD / "yok.mp4")])
        with self.assertRaises(RuntimeError):
            kaynak.add_user([str(_TD / "j.log")])

    @unittest.skipUnless(FF, "ffmpeg yok")
    def test_dogrulanmamis_kayit_kullanilamaz(self):
        kaynak._upsert({"path": str(SRC["path"]), "title": "x", "kind": "user", "license": "?", "verified": False})
        self.assertEqual(kaynak.usable(), [])

    def test_youtube_cc_olmayan_deftere_girmez(self):
        class FakeYDL:
            def __init__(self, o=None):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def extract_info(self, url, download=True):
                return {"license": "Standard YouTube License", "title": "t", "webpage_url": url}
        import yt_dlp
        with mock.patch.object(yt_dlp, "YoutubeDL", FakeYDL):
            with self.assertRaises(RuntimeError):
                kaynak.register_youtube_cc(Path(__file__), "https://www.youtube.com/watch?v=x")
        self.assertEqual(kaynak.load(), [])

    def test_indirilen_klip_atifla_kaydedilir(self):
        c = {"title": "Pliers", "page": "https://y/x", "author": "DIY", "license": "Creative Commons Attribution", "attribution_needed": True,
             "source": "YouTube (CC BY)"}
        e = kaynak.add_download(c, Path(__file__))
        self.assertEqual(e["kind"], "cc-by")
        self.assertIn("DIY", e["attribution"])
        p = dict(c, attribution_needed=False, license="Pixabay Lisansı")
        self.assertEqual(kaynak.add_download(p, Path(ROOT) / "CLAUDE.md")["kind"], "pixabay")


class BaslikVeAciklama(unittest.TestCase):
    def test_baslik_kaynagin_gercek_icerigiyle_uyusur(self):
        self.assertEqual(bes.subject_phrase("Rusty Electric Pliers Restoration", "rusty car part restoration"),
                         "Rusty Electric Pliers Restoration")                    # 'car part' uydurulmaz
        self.assertEqual(bes.subject_phrase("Headlight Restoration Trick", "headlight restoration"), "Headlight Restoration")
        self.assertEqual(bes.subject_phrase("", "headlight restoration"), "Headlight Restoration")
        t = bes.make_title("hizli", "headlight restoration", [], "Headlight Restoration Trick", 15.6)
        self.assertEqual(t, "Headlight Restoration in 16 Seconds")
        self.assertTrue(all(len(bes.make_title(x["id"], "headlight restoration", [], "", 20)) < 80 for x in bes.TEMPLATES))
        self.assertEqual(len({bes.make_title(x["id"], "headlight restoration", [], "", 20) for x in bes.TEMPLATES}), len(bes.TEMPLATES))

    def test_puan_yuksek_ses_ve_hareket_tek_basina_yetmez(self):
        f = {"sharp": 0.0, "expo": 0.0, "act_peak": 5.0, "act": 5.0, "progress": 0.0, "trend_luma": 0.0, "trend_sat": 0.0,
             "audio": {"silent": False, "spikes": 0, "tonal": 0.0}, "jitter": 0.0, "blur_rel": 1.0, "inside": True}
        self.assertLess(bes.score_window(f)["toplam"], 0.55)                      # sadece ses+hareket: dusuk
        good = dict(f, sharp=0.9, expo=0.9, progress=0.8, trend_luma=30)
        self.assertGreater(bes.score_window(good)["toplam"], bes.score_window(f)["toplam"] + 0.25)
        shaky = dict(good, jitter=2.0)
        self.assertLess(bes.score_window(shaky)["toplam"], bes.score_window(good)["toplam"])

    def test_potansiyel_gerekceli_ve_kadraj_sorununda_yuksek_denmez(self):
        p = bes.potential(0.9, 0.8, True)
        self.assertEqual(p["seviye"], "yüksek")
        self.assertIn("garanti", p["not"])
        self.assertTrue(p["gerekce"])
        self.assertNotEqual(bes.potential(0.9, 0.8, False)["seviye"], "yüksek")


@unittest.skipUnless(FF, "ffmpeg yok")
class BesShorts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Path(os.environ["JARVIS_STUDIO_KAYNAK_FILE"]).unlink(missing_ok=True)
        kaynak.add_user([str(SRC["path"])])
        cls.refs = yt_ara.evaluate([yt_ara.make_ref(fake_info(i, 50000 * (i + 1), "20240101"), dt.date(2026, 11, 24)) for i in range(4)])
        cls.out = _TD / "bes_cikti"
        cls.res = bes.run(konu.resolve("paslı parça yenileme"), cls.refs, kaynak.usable(), 5, cls.out)

    def test_birden_fazla_farkli_short_uretildi(self):
        sh = self.res["shorts"]
        self.assertGreaterEqual(len(sh), 2, self.res["unavailable"])
        self.assertEqual(len({s["template"] for s in sh}), len(sh))              # her biri farkli sablon
        self.assertEqual(len({s["title"] for s in sh}), len(sh))                 # basliklar farkli
        for s in sh:
            self.assertTrue(Path(s["file"]).is_file())
            self.assertTrue(s["qc"]["ok"], s["qc"]["sorunlar"])
            self.assertEqual(s["qc"]["olcumler"]["cozunurluk"], "1080x1920")
            self.assertTrue(s["title"].isascii())                                   # Ingilizce baslik

    def test_kaynak_araliklari_cakismaz_ayni_klip_cogaltilmaz(self):
        self.assertEqual(self.res["overlaps"], [])
        flat = [(r["s"], r["e"]) for s in self.res["shorts"] for r in s["ranges"]]
        for i, a in enumerate(flat):
            for b in flat[i + 1:]:
                self.assertLessEqual(min(a[1], b[1]) - max(a[0], b[0]), 0.05, (a, b))
        opens = [s["ranges"][0]["s"] for s in self.res["shorts"]]
        self.assertEqual(len(set(opens)), len(opens))                              # acilislar farkli

    def test_her_short_icin_gerekce_zaman_kaynak_ve_karar_alanlari(self):
        for s in self.res["shorts"]:
            self.assertTrue(s["reason"].endswith("."))
            self.assertEqual(s["reason"].count("\n"), 0)
            self.assertIn("İlk", "İlk " + s["opening_2s"])
            self.assertTrue(s["opening_2s"])
            self.assertTrue(s["result"])
            self.assertIn(s["potential"]["seviye"], ("yüksek", "orta", "düşük"))
            self.assertTrue(s["sources"][0]["license"])
            self.assertTrue(s["ranges"] and all(r["e"] > r["s"] for r in s["ranges"]))
            self.assertIn("crop_ok", s)
        for m in self.res["moments"]:
            for k in ("source", "t0", "t1", "opening_2s", "sonuc", "crop_ok", "usable", "confidence", "scores", "why", "potential"):
                self.assertIn(k, m)

    def test_ozet_dosyalari_ve_referanslar(self):
        j = json.loads((self.out / "bes_shorts.json").read_text(encoding="utf-8"))
        self.assertEqual(len(j["shorts"]), len(self.res["shorts"]))
        self.assertEqual(len(j["refs"]), len(self.refs))
        txt = (self.out / "bes_ozet.txt").read_text(encoding="utf-8")
        self.assertIn("YOUTUBE REFERANSLARI", txt)
        self.assertIn("Zamanlar:", txt)
        self.assertIn("garantisi değildir", txt)
        for r in j["refs"]:
            self.assertIn("access", r)

    def test_uretilemeyen_icin_eksik_cekim_tarifi(self):
        for u in self.res["unavailable"]:
            self.assertTrue(u["neden"] and u["eksik"])


class KonuUyumu(unittest.TestCase):
    def test_kaynak_konuyla_uyusmali(self):
        pl = {"kind": "cc-by", "title": "Rusty Electric Pliers Restoration"}
        self.assertFalse(bes.relevant(pl, "headlight restoration"))
        self.assertTrue(bes.relevant(pl, "rust removal restoration"))
        self.assertTrue(bes.relevant(pl, "rusty pliers restoration"))
        self.assertTrue(bes.relevant({"kind": "user", "title": "IMG_1234"}, "headlight restoration"))   # kullanicinin kendi videosu
        self.assertTrue(bes.relevant({"kind": "pixabay", "title": "headlight, car, polish"}, "headlight restoration"))
        # kisa adli konular (GTA 6, BMW): ayirt edici kelime 3 harf olsa da alakasiz kaynak KABUL EDILMEZ (eskiden her kaynak kabul ediliyordu)
        self.assertFalse(bes.relevant(pl, "GTA 6"))
        self.assertTrue(bes.relevant({"kind": "cc-by", "title": "GTA 6 trailer analysis"}, "GTA 6"))
        from studio import konu as _k
        self.assertIn("GTA 6", _k.missing_footage({"label": "GTA 6", "topic_id": ""}))
        self.assertEqual(_k.missing_footage({"topic_id": _k.TOPICS[0]["id"]}), _k.TOPICS[0]["footage"])


class StudioAkisi(unittest.TestCase):
    def _wait(self, st, sec=20):
        import time
        for _ in range(int(sec * 10)):
            time.sleep(0.1)
            if not st.busy:
                return
        self.fail("is bitmedi")

    def setUp(self):
        Path(os.environ["JARVIS_STUDIO_KAYNAK_FILE"]).unlink(missing_ok=True)

    def test_kaynak_yoksa_eksik_cekim_ve_cc_onayi_istenir_indirme_yok(self):
        from studio import pipeline
        refs = [yt_ara.make_ref(fake_info(1, lic="Creative Commons Attribution license (reuse allowed)", title="Headlight CC"), dt.date(2026, 11, 24)),
                yt_ara.make_ref(fake_info(2), dt.date(2026, 11, 24))]
        st = pipeline.Studio()
        cand = {"id": "pixabay-1", "source": "Pixabay", "title": "headlight polish car", "url": "https://cdn.pixabay.com/x.mp4",
                "page": "https://pixabay.com/videos/id-1/", "duration": 20.0, "width": 1280, "size": 5_000_000, "license": "Pixabay Lisansı",
                "author": "u", "attribution_needed": False, "score": 6}
        with mock.patch.object(yt_ara, "search", return_value=(yt_ara.evaluate(refs), {})), mock.patch.object(yt_ara, "add_transcripts"), \
                mock.patch("studio.bul.search", return_value=([cand], [])), \
                mock.patch("studio.bul.download", side_effect=AssertionError("onaysiz indirme")):
            st.bes_run_async("far parlatma", 5)
            self._wait(st)
        self.assertIn("hakkı doğrulanmış görüntün yok", st.message)
        self.assertIn("onay", st.message)
        self.assertIn("headlight polish car", st.message)
        self.assertEqual(len(st.byt["cands"]), 1)
        self.assertTrue(st.byt["need_source"])
        self.assertIsNone(st.bes_result)
        self.assertIn("seçilmedi", st.bes_fetch_async([9]))
        kaynak._upsert({"path": str(Path(__file__)), "title": "Rusty Electric Pliers Restoration", "kind": "cc-by", "license": "CC BY", "verified": True})
        with mock.patch.object(yt_ara, "search", return_value=(yt_ara.evaluate(refs), {})), mock.patch.object(yt_ara, "add_transcripts"), \
                mock.patch("studio.bul.search", return_value=([], [])):
            st.bes_run_async("far parlatma", 5)                   # kayitli kaynak (pense) far konusuyla uyusmaz
            self._wait(st)
        self.assertIn("uyuşmuyor", st.message)
        self.assertIsNone(st.bes_result)

    def test_oyun_konusu_cc_klip_onayi_sonra_konusma_hattiyla_shorts(self):
        """'GTA 6': restorasyon degil -> CC BY adaylar bulunur, onaysiz indirme yok; onaydan sonra klasik konusma hattiyla Shorts + atif/risk notu."""
        from studio import bul, pipeline
        refs = yt_ara.evaluate([yt_ara.make_ref(fake_info(1), dt.date(2026, 11, 24))])
        cand = {"id": "youtube-abc", "source": "YouTube (CC BY)", "title": "GTA 6 gameplay no spoilers", "url": "https://www.youtube.com/watch?v=abc",
                "page": "https://www.youtube.com/watch?v=abc", "duration": 900.0, "width": 1920, "size": 0,
                "license": "Creative Commons Attribution license (reuse allowed)", "author": "Kanal X", "attribution_needed": True, "views": 50000, "score": 8}
        self.assertFalse(bul.restoration_topic("GTA 6"))
        self.assertTrue(bul.restoration_topic("rust removal restoration"))
        st = pipeline.Studio()
        with mock.patch.object(yt_ara, "search", return_value=(refs, {})), mock.patch.object(yt_ara, "add_transcripts"),                 mock.patch("studio.bul.search", return_value=([cand], [])), mock.patch("studio.bul.download", side_effect=AssertionError("onaysiz indirme")):
            st.bes_run_async("GTA 6", 5)
            self._wait(st)
        self.assertIn("GTA 6 gameplay no spoilers", st.message)
        self.assertIn("onay", st.message)
        self.assertEqual(len(st.byt["cands"]), 1)
        vid = _TD / "gta.mp4"
        vid.write_bytes(b"x")
        out = _TD / "ciktilar"
        out.mkdir(exist_ok=True)
        analysis = {"video": str(vid), "name": "gta", "moments": [{"id": 1, "title": "t", "text": "x"}]}

        def fake_download(c, folder, progress=None):
            kaynak.add_download(c, vid)
            return vid
        with mock.patch("studio.bul.download", fake_download), mock.patch.object(pipeline, "analyze", return_value=analysis) as an,                 mock.patch.object(pipeline, "render", return_value={"folder": str(out), "results": [{"id": i, "file": str(out / "s1.mp4"), "title": f"T{i}", "s": 1.0, "e": 9.0, "score": 60} for i in range(1, 6)], "summary": ""}),                 mock.patch.object(bes, "run", side_effect=AssertionError("restorasyon hatti kullanilmamali")):
            st.bes_fetch_async([1])
            self._wait(st)
        self.assertEqual(st.message, "Beş Shorts hazır. Hangisini beğendin?")
        self.assertEqual([s["n"] for s in st.bes_result["shorts"]], [1, 2, 3, 4, 5])
        self.assertEqual(st.bes_result["shorts"][2]["ranges"][0]["e"], 9.0)
        self.assertIn("Kanal X", st.bes_result["shorts"][0]["description"])
        an.assert_called_once()
        self.assertEqual(an.call_args[0][0], str(vid))
        txt = (out / "kaynaklar.txt").read_text(encoding="utf-8")
        self.assertIn("Kanal X", txt)                              # atif
        self.assertIn("Rockstar", txt)                             # telif riski notu
        self.assertIn("otomatik yüklenmedi", txt)

    def test_cc_arama_canli_yayini_ve_cc_olmayani_eler(self):
        from studio import bul
        infos = {"a": {"id": "a", "title": "GTA 6 stream", "duration": 0, "license": "Creative Commons Attribution license (reuse allowed)", "live_status": "is_live"},
                 "b": {"id": "b", "title": "GTA 6 gameplay", "duration": 600, "license": "Standard YouTube License", "live_status": "not_live"},
                 "c": {"id": "c", "title": "GTA 6 gameplay tips", "duration": 600, "license": "Creative Commons Attribution license (reuse allowed)",
                       "live_status": "not_live", "uploader": "U", "view_count": 1000, "tags": []}}

        class FakeYDL:
            def __init__(self, o): self.flat = bool(o.get("extract_flat"))
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def extract_info(self, url, download=False):
                if self.flat:
                    return {"entries": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
                return infos[url.rsplit("=", 1)[1]]
        fake = mock.MagicMock()
        fake.YoutubeDL = FakeYDL
        with mock.patch.dict(sys.modules, {"yt_dlp": fake}):
            got = bul._youtube_cc("GTA 6 gameplay", budget_s=20, limit=5, max_dur=2400)
        self.assertEqual([c["id"] for c in got], ["youtube-c"])
        self.assertGreaterEqual(got[0]["score"], 6)                # konu kelimeleri basliktaysa one cikar
        self.assertEqual(got[0]["views"], 1000)

    def test_bes_hazir_mesaji_ve_secim_acar(self):
        from studio import pipeline
        st = pipeline.Studio()
        f = _TD / "s.mp4"
        f.write_bytes(b"x")
        shorts = [{"n": i, "title": f"T{i}", "file": str(f)} for i in range(1, 6)]
        refs = yt_ara.evaluate([yt_ara.make_ref(fake_info(1), dt.date(2026, 11, 24))])
        kaynak._upsert({"path": str(f), "title": "k", "kind": "user", "license": "x", "verified": True})
        with mock.patch.object(yt_ara, "search", return_value=(refs, {})), mock.patch.object(yt_ara, "add_transcripts"), \
                mock.patch.object(bes, "run", return_value={"shorts": shorts, "unavailable": [], "folder": str(_TD)}):
            st.bes_run_async("far parlatma", 5)
            self._wait(st)
        self.assertEqual(st.message, "Beş Shorts hazır. Hangisini beğendin?")
        with mock.patch("os.startfile", create=True) as op:
            self.assertIn("3. Shorts", st.bes_select(3))
            op.assert_called_once_with(str(f))
        self.assertEqual(st.bes_sel, 3)
        self.assertIn("yok", st.bes_select(9))

    def test_sesli_arac_akisi(self):
        from studio import voice as v
        self.assertIn("üç konu", v.studio_yt().lower().replace("üç konu", "üç konu"))
        with mock.patch.object(v.STUDIO, "bes_run_async", return_value="ok") as run, mock.patch.object(v, "_open_ui"):
            self.assertEqual(v.studio_yt(topic="Far parlatma konusunda beş Shorts hazırla"), "ok")
            run.assert_called_once_with("Far parlatma konusunda beş Shorts hazırla", 5)
        with mock.patch.object(v.STUDIO, "bes_fetch_async", return_value="dl") as fe, mock.patch.object(v, "_open_ui"):
            self.assertEqual(v.studio_yt(get="1, 2"), "dl")
            fe.assert_called_once_with([1, 2])
        with mock.patch.object(v.STUDIO, "bes_select", return_value="acti") as sel:
            self.assertEqual(v.studio_yt_open(number=4), "acti")
            sel.assert_called_once_with(4)
        names = {d["name"] for d in v.DECLARATIONS}
        self.assertTrue({"studio_yt", "studio_yt_open"} <= names)


@unittest.skipIf(os.environ.get("JARVIS_TEST_GUI") == "0", "arayuz testleri kapali")
class BesArayuz(unittest.TestCase):
    def test_mod_kartlar_ve_secim(self):
        import tkinter as tk
        from studio import pipeline, ui
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.geometry("+6000+0")
        st = pipeline.Studio()
        f = _TD / "kart.mp4"
        f.write_bytes(b"x")
        shorts = [{"n": i, "title": f"Title {i}", "file": str(f), "duration": 25.0, "ad": "Önce–sonra hikâyesi", "reason": "Neden cümlesi.",
                   "opening_2s": "ilk 2 sn", "result": "sonuç", "crop_ok": True,
                   "potential": {"seviye": "orta", "gerekce": ["a"], "not": "tahmin"}, "scores": {"toplam": 0.5},
                   "sources": [{"title": "Kaynak", "url": "https://y/x", "license": "CC BY", "attribution": "a", "kind": "cc-by", "path": "p"}],
                   "ranges": [{"clip": 1, "role": "acilis", "s": 1.0, "e": 3.0, "layout": "wide"}],
                   "qc": {"ok": True, "sorunlar": [], "uyarilar": [], "olcumler": {}}} for i in range(1, 6)]
        refs = yt_ara.evaluate([yt_ara.make_ref(fake_info(i, 1000 * (i + 1)), dt.date(2026, 11, 24)) for i in range(3)])
        st.byt = {"topic": konu.resolve("far parlatma"), "refs": refs, "vocab": [], "count": 5}
        st.bes_result = {"shorts": shorts, "unavailable": [], "moments": [], "folder": str(_TD)}
        try:
            w = ui.StudioWindow(root, st)
            w.win.geometry("1320x900+6000+0")
            w.v_mode.set(next(k for k, v in ui.MODES.items() if v == "bes"))
            w._apply_mode()
            w._rebuild_bes()
            for _ in range(4):
                w.win.update()
            self.assertEqual(w._mode(), "bes")
            self.assertEqual(sorted(w.cards), [1, 2, 3, 4, 5])
            w._bes_select(3)
            self.assertEqual(w.bv_sel.get(), 3)
            w.bv_text.set("far parlatma")
            with mock.patch.object(st, "bes_run_async", return_value="") as run:
                w._bes_go()
                run.assert_called_once_with("far parlatma", 5)
            w.v_mode.set(next(k for k, v in ui.MODES.items() if v == "talk"))
            w._apply_mode()
            w.win.update()
            w.close()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
