"""Gunun videosu (studio/konu_uyum, an_ara, izle, gunluk): konu disi eleme, an karsilastirma, zirvenin TAM ORTADA olmasi (gercek render ile), kanal bagi.
Ag / Gemini / gercek kanal YOK; render yereldir (sentetik video)."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import test_proje as tp  # noqa: E402  (ortam yalitimi: proje/yt/kaynak dosyalari gecici)
import proje  # noqa: E402
from studio import an_ara, common, gunluk, izle, kaynak, konu_uyum, pipeline, voice  # noqa: E402

SUB = konu_uyum.subject("GTA 6")


class KonuUyumu(unittest.TestCase):
    def test_ozne_cumleden_cikar(self):
        for t in ("GTA 6", "gta6quick", "GTA 6 en dikkat çekici ve popüler anlar", "Grand Theft Auto VI", "GTA 6 dünyasının kapılarını aralayın"):
            self.assertEqual(konu_uyum.subject(t)["name"], "GTA 6", t)
        self.assertEqual(konu_uyum.subject("GTA 5 anları")["num"], "5")
        self.assertEqual(konu_uyum.subject("bugün yeni video")["words"], [])

    def test_dogru_surum(self):
        for t in ("PLAYING GTA 6", "Grand Theft Auto VI #1", "gta6 funny", "🔴LIVE: GTA VI PS5", "GTA 6's best detail", "GTA 5 vs GTA 6"):
            self.assertTrue(konu_uyum.match(SUB, t), t)
        for t in ("GTA 5 funny moments", "GTA V stream", "GTA San Andreas", "GTA Online heist", "Amazing Rust Restoration! Old Chuck", "Part 6 of my stream"):
            self.assertFalse(konu_uyum.match(SUB, t), t)

    def test_elemeler(self):
        self.assertFalse(konu_uyum.check(SUB, "Playing GTA 5 until GTA 6 drops")[0])
        self.assertFalse(konu_uyum.check(SUB, "GTA 5 RP", ["gta 6", "gta6"], "gta 6")[0])              # baslik baska surum: etiket kurtarmaz
        self.assertTrue(konu_uyum.check(SUB, "I robbed the bank", ["gta 6"], "GTA 6 gameplay")[0])

    def test_cc_etiketi_tek_basina_yetmez(self):
        self.assertTrue(konu_uyum.reuse_doubt("xQc Explains Why Everyone HATES GTA 6", "Dragonaire"))
        self.assertTrue(konu_uyum.reuse_doubt("GTA 6 WTF & FUNNY MOMENTS! #15", "Grand Theft Auto Clips"))
        self.assertEqual(konu_uyum.reuse_doubt("GTA 6 let me get ROBBED in a barbershop", "xChaseMoney"), "")
        self.assertEqual(konu_uyum.reuse_doubt("xQc plays GTA 6", "xQcOW"), "")

    def test_bes_hatti_cumle_konuda_kaynagi_kaybetmez(self):
        from studio import bes
        e = {"kind": "cc-by", "title": "GTA 6 - What Happens If You Go On The Cruise Ship"}
        self.assertTrue(bes.relevant(e, "GTA 6 en dikkat ekici ve popler anlar"))
        self.assertFalse(bes.relevant({"kind": "cc-by", "title": "GTA 5 heist"}, "GTA 6"))
        self.assertTrue(bes.relevant({"kind": "cc-by", "title": "Rusty Pliers Restoration"}, "rusty pliers restoration"))


def vid(**kw):
    return {"id": "AAAAAAAAAAA", "title": "GTA 6 stream", "channel": "Yayinci", "url": "u", "duration": 3600.0, "cc": True, "usable": True, "doubt": "", "stamps": [], "heatmap": [],
            "caps_url": "", "license": "Creative Commons", "views": 1000, "lang": "en", "date": "20261120", "vpd": 1.0, "is_short": False, "access": "x", "access_note": "", **kw}


class Anlar(unittest.TestCase):
    def test_zaman_damgalari(self):
        st = an_ara.stamps([{"text": "2:05 lol 1:02:03", "like_count": 10}, {"text": "2:08 ve 99:99", "like_count": 0}, {"text": "kod 12:3456"}], 4000)
        self.assertEqual(st, [(125.0, 10), (3723.0, 10), (128.0, 0)])
        c = an_ara.clusters(st)
        self.assertEqual((c[0]["t"], c[0]["n"]), (125.0, 2))

    def test_toplam_izlenme_an_puanina_girmez(self):
        w = {"a": 100.0, "b": 190.0}
        r = {"zirve_sn": 45, "guc": 70, "tepki": True, "goruntu": "kendi_oynayisi", "ucuncu_taraf": "", "muzik": "yok"}
        self.assertEqual(an_ara.moment(vid(views=10), w, r)["score"], an_ara.moment(vid(views=90_000_000), w, r)["score"])
        self.assertGreater(an_ara.moment(vid(stamps=[(144.0, 50)]), w, r)["score"], an_ara.moment(vid(), w, r)["score"])

    def test_kaynak_ve_zaman_gercek(self):
        m = an_ara.moment(vid(), {"a": 700.0, "b": 790.0}, {"zirve_sn": 54, "guc": 70})
        self.assertEqual((m["t"], m["stamp"], m["link"]), (754.0, "12:34", "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=754s"))
        self.assertIn("zaman damgalı etkileşim verisi yok", an_ara.evidence(m))
        self.assertIn("1 yorum", an_ara.evidence(an_ara.moment(vid(stamps=[(750.0, 3)]), {"a": 700.0, "b": 790.0}, {"zirve_sn": 54})))

    def test_izlenen_goruntu_kullanimi_engeller(self):
        w = {"a": 0.0, "b": 90.0}
        ok = {"zirve_sn": 40, "guc": 70, "goruntu": "kendi_oynayisi", "ucuncu_taraf": "", "muzik": "hafif"}
        self.assertTrue(an_ara.moment(vid(), w, ok)["usable"])
        self.assertTrue(an_ara.moment(vid(), w, {**ok, "ucuncu_taraf": "Yayinci"})["usable"])            # kendi filigrani
        for who in ("YouTube yayıncısı", "yayıncı", "yok"):                           # gercek denemede gorulen yanlis alarm: yayincinin kendisi
            self.assertTrue(an_ara.moment(vid(), w, {**ok, "ucuncu_taraf": who})["usable"], who)
        for bad in ({"ucuncu_taraf": "Fox News"}, {"goruntu": "baskasinin_yayini"}, {"goruntu": "emin_degilim"}, {"muzik": "belirgin"}, {"uygunsuz": True}):
            self.assertFalse(an_ara.moment(vid(), w, {**ok, **bad})["usable"], bad)
        self.assertFalse(an_ara.moment(vid(usable=False, doubt="lisans", cc=False), w, ok)["usable"])

    def test_kullanilmis_pencere_tekrar_izlenmez(self):
        v = vid(stamps=[(500.0, 5), (502.0, 5), (2000.0, 1)])
        self.assertEqual([w["t"] for w in an_ara.windows(v, 2)], [500.0, 2000.0])
        self.assertEqual([w["t"] for w in an_ara.windows(v, 2, ((490.0, 530.0),))], [2000.0])

    def test_kullanilan_an_kenardan_da_geri_gelmez(self):
        # gercek kayit (2026-11-25 23:47): 3044-3067 kullanilmisti, pencere ortusmesi 23,4 sn < 25 oldugu icin ayni an (3055) yeniden secildi
        v = vid(id="kbnucTwDNYI", duration=5859.0, stamps=[(3050.0, 5), (3052.0, 1)])
        with mock.patch.object(an_ara, "inspect", lambda v, w, s: an_ara.moment(v, w, {"zirve_sn": 3055.0 - w["a"], "guc": 80, "goruntu": "kendi_oynayisi"})):
            self.assertEqual(an_ara.compare([v], SUB, None, {"kbnucTwDNYI": [(3044.03, 3067.43)]}), [])
            self.assertEqual(len(an_ara.compare([v], SUB, None, {})), 1)
        with mock.patch.object(an_ara, "inspect", lambda v, w, s: an_ara.moment(v, w, {"zirve_sn": w["b"] - w["a"] - 2, "guc": 80, "goruntu": "kendi_oynayisi"})):
            self.assertEqual(len(an_ara.compare([vid(stamps=[(500.0, 1)])], SUB, None, {"AAAAAAAAAAA": [(440.0, 462.0)]})), 1)      # ayni videonun baska ani serbest

    def test_tarama_konu_disini_okumadan_eler(self):
        def flat(q, cc, n):
            return [{"id": "g6%09d" % i, "title": f"GTA 6 stream {i}", "view_count": i, "duration": 100, "channel": "c"} for i in range(30)] + \
                   [{"id": "rust0000000", "title": "Rust Restoration", "channel": "c"}, {"id": "gta50000000", "title": "GTA 5 stream", "channel": "c"}]
        read = []

        def info(v):
            read.append(v)
            return {"id": v, "title": "GTA 6 stream" if v != "g6000000001" else "GTA 5 only", "duration": 100, "license": "", "channel": "c"}
        with mock.patch.object(an_ara, "_flat", flat), mock.patch.object(an_ara, "_info", info):
            r = an_ara.scan(SUB)
        self.assertFalse({"rust0000000", "gta50000000"} & set(read))
        self.assertTrue({"Rust Restoration", "GTA 5 stream"} <= {e["title"] for e in r["eliminated"]})
        self.assertTrue(all(konu_uyum.match(SUB, v["title"]) for v in r["videos"]))
        self.assertGreaterEqual(len(r["queries"]), 10)

    def test_izleme_yoksa_bos(self):
        with mock.patch.object(izle.llm, "_KEY", ""), mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertIsNone(izle.watch_url("AAAAAAAAAAA", 0, 10, "p", {"x": {"type": "STRING"}}))


def words_at(*spans):
    out = []
    for a, b, t in spans:
        ws = t.split()
        st = (b - a) / len(ws)
        out += [{"w": w, "s": round(a + i * st, 2), "e": round(a + (i + 1) * st - 0.02, 2), "p": 1} for i, w in enumerate(ws)]
    return out


class Plan(unittest.TestCase):
    def check(self, pl, peak):
        pre = sum(min(b, peak) - a for a, b in pl["keeps"] if a < peak - 1e-6)
        post = sum(b - max(a, peak) for a, b in pl["keeps"] if b > peak + 1e-6)
        self.assertAlmostEqual(pre, post, delta=1.2 / gunluk.FPS)
        self.assertAlmostEqual(pl["pre"], pl["total"] / 2, places=3)
        self.assertEqual(round(pl["total"] * gunluk.FPS) % 2, 0)
        for i, (a, b) in enumerate(pl["keeps"]):                         # zirve oncesinde zirve/sonrasi goruntusu YOK
            if i and a < peak:
                self.assertLessEqual(pl["keeps"][i - 1][1], peak + 1e-3)

    def test_rastgele_konusmalarda_tam_orta_ve_kelime_bolunmez(self):
        rng = np.random.default_rng(3)
        done = 0
        for k in range(40):
            t, ws = 0.5, []
            while t < 88:
                n = int(rng.integers(3, 9))
                d = n * 0.3
                ws += words_at((t, t + d, " ".join(["kelime"] * (n - 1) + ["son."])))
                t += d + float(rng.uniform(0.15, 1.4))
            peak = round(round(float(rng.uniform(25, 60)) * gunluk.FPS) / gunluk.FPS, 4)
            pl = gunluk.plan(ws, peak, peak - float(rng.uniform(6, 22)), peak + float(rng.uniform(4, 12)), np.zeros(9000, bool), 90.0)
            if pl is None:
                continue
            done += 1
            self.check(pl, peak)
            for a, b in ((pl["keeps"][0][0], 0), (pl["keeps"][-1][1], 0)):
                self.assertFalse(any(w["s"] + 0.08 < a < w["e"] - 0.06 for w in ws), a)
        self.assertGreater(done, 30)

    def test_olu_aralik_iki_yandan_da_atilir(self):
        dead = np.zeros(9000, bool)
        dead[3300:3600] = True
        pl = gunluk.plan(words_at((20, 32, "a b c d e f."), (37, 39, "g h."), (41, 48, "i j k.")), 40.0, 25.0, 48.0, dead, 90.0)
        self.check(pl, 40.0)
        self.assertGreater(pl["removed"], 2.5)
        self.assertFalse(any(a < 34.5 < b for a, b in pl["keeps"]))

    def test_uzak_baglam_kisa_cumleyle_one_alinir(self):
        ws = words_at((2, 5, "bu kapıyı kimse açamadı bugüne kadar."), (28, 30, "bakalım şimdi."), (38, 39.5, "ne oluyor."), (41, 46, "inanmıyorum buna."))
        pl = gunluk.plan(ws, 40.0, 2.0, 47.0, np.zeros(9000, bool), 90.0)
        self.check(pl, 40.0)
        self.assertTrue(pl["jump"])
        self.assertLess(pl["keeps"][0][1], 6)

    def test_malzeme_yoksa_doldurmaz(self):
        self.assertIsNone(gunluk.plan([], 2.0, 0.0, 20.0, np.zeros(3000, bool), 30.0))
        self.assertIsNone(gunluk.plan([], 28.0, 10.0, 30.0, np.zeros(3000, bool), 30.0))

    def test_hizli_konusmada_da_kisa_biter(self):
        rng = np.random.default_rng(5)                                      # kelimeler bitisik: 40-90 ms bosluk
        t, ws = 0.0, []
        while t < 80:
            d = float(rng.uniform(0.18, 0.42))
            ws.append({"w": "söz", "s": round(t, 2), "e": round(t + d, 2), "p": 1})
            t += d + float(rng.uniform(0.04, 0.09))
        pl = gunluk.plan(ws, 40.0, 34.0, 45.0, np.zeros(9000, bool), 90.0, 0, (46.0,))
        self.check(pl, 40.0)
        self.assertLess(pl["keeps"][-1][1], 48.0)
        self.assertLess(gunluk.plan(ws, 40.0, 34.0, 42.0, np.zeros(9000, bool), 90.0, 0, (41.4, 49.0))["keeps"][-1][1], 46.0)     # gercek denemede: tepki 1,4 sn sonra baska sahneye geciyor

    def test_sonraki_sahneye_tasmaz(self):
        a = gunluk.plan([], 40.0, 28.0, 46.0, np.zeros(9000, bool), 90.0, 0, (46.5,))
        self.assertLess(a["keeps"][-1][1], 47.2)

    def test_yazi_surprizi_soylemez(self):
        self.assertEqual(gunluk.no_spoil("Ölü martı bagajdan çıktı", "ölü martı", SUB), "")
        self.assertEqual(gunluk.no_spoil("Bagajı açınca donup kaldı", "ölü martı", SUB), "Bagajı açınca donup kaldı")
        self.assertEqual(gunluk.no_spoil("Yayıncı restoranda soyguna girdi", "yayıncı menüye girmesi", SUB), "Yayıncı restoranda soyguna girdi")
        self.assertEqual(gunluk.mask([{"w": "fucking", "s": 0, "e": 1}, {"w": "class", "s": 1, "e": 2}])[0]["w"], "f***ing")

    def test_ikinci_goz_ayni_serinin_eski_adini_ret_saymaz(self):
        self.assertFalse(gunluk.off_topic({"baska_konu": "GTA V / dating app"}, SUB))
        self.assertTrue(gunluk.off_topic({"baska_konu": "Fortnite", "gorulen": "Fortnite"}, SUB))
        self.assertFalse(gunluk.off_topic({"baska_konu": ""}, SUB))


DET = {"gorulen": "GTA 6", "baska_konu": "", "zirve_sn": 30.0, "baglam_sn": 20.0, "son_sn": 39.0, "gizli": "patlama", "kanca": "Bu kapının ardında ne var?", "baglam": "Oyuncu kapıya yaklaşıyor.",
       "baslik": "GTA 6'da bu kapı açılınca", "odak_x": 0.5, "goruntu": "kendi_oynayisi", "ucuncu_taraf": "", "muzik": "yok", "guc": 80}


class Render(tp.Temel):
    """Gercek ffmpeg render: 60 sn'lik sentetik video; 30. saniyede parlama + gurultu (zirve)."""
    @classmethod
    def setUpClass(cls):
        cls.td = Path(tempfile.mkdtemp(prefix="gunluk_", dir=tp._TD))
        cls.src = cls.td / "kaynak.mp4"
        r = subprocess.run([common.find_ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=60",
                            "-f", "lavfi", "-i", "aevalsrc='0.05*sin(2*PI*(200+6*t)*t)+if(between(t,30,30.6),0.7*random(0),0)':s=44100:d=60",
                            "-vf", "eq=brightness='if(between(t,30,30.4),0.4,0)':eval=frame", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(cls.src)],
                           capture_output=True)
        assert r.returncode == 0, r.stderr[-300:]

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: [setattr(pipeline.STUDIO, k, v) for k, v in (("message", ""), ("stage", ""), ("pct", 0.0), ("ui_mode", ""), ("opener", None))])   # ortak nesne: panel testleri bos bekler
        self.two()
        info = common.probe(common.find_ffmpeg(), self.src)
        self.m = {"vid": "AAAAAAAAAAA", "title": "GTA 6 stream", "channel": "Yayinci", "t": 1029.0, "stamp": "17:09", "ctx": 1019.0, "end": 1040.0, "duration": 7200.0, "olay": "kapı açılıyor",
                  "neden": "beklenmedik", "eng": {"stamps": 0, "likes": 0, "heat": None, "w": 0}, "score": 70.0, "guc": 70, "usable": True, "doubt": "", "tur": "diger", "konu": True,
                  "link": "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=1029s", "license": "Creative Commons", "views": 1, "lang": "en", "url": "u", "watched": [980, 1070]}
        e = {"kind": "cc-by", "license": "CC BY", "page": "https://www.youtube.com/watch?v=AAAAAAAAAAA", "author": "Yayinci", "attribution": "ATIF", "path": str(self.src), "title": "GTA 6 stream"}
        look = {"zirve_sn": 10.0, "gorulen": "GTA 6", "baska_konu": "", "acilis_bozdu": False, "bos_bekleme": False}
        self.words = words_at((14, 18, "şimdi şu kapıya bakalım arkadaşlar."), (22, 25, "ne var orada."), (32, 35, "inanamıyorum buna."))
        for p in (mock.patch.object(gunluk, "fetch", return_value={"path": self.src, "a": 1000.0, "b": 1060.0, "entry": e, "info": info}),
                  mock.patch.object(gunluk.asr, "transcribe", lambda *a, **k: {"words": self.words, "language": "tr"}), mock.patch.object(gunluk.asr, "release_model"),
                  mock.patch.object(izle, "proxy", lambda v, out, *a, **k: out), mock.patch.object(izle, "watch_file", lambda *a, **k: dict(DET)),
                  mock.patch.object(gunluk, "second_look", return_value=look), mock.patch.object(izle, "watch_url", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def test_zirve_son_dosyada_tam_ortada(self):
        f = self.d / "out"
        f.mkdir()
        b = gunluk.build(self.m, SUB, "tr", f, common.Progress())
        v = b["verify"]
        self.assertTrue(v["ok"], v)
        self.assertLessEqual(abs(v["ses_sn"] - v["orta"]), 0.1, v)
        self.assertLessEqual(abs(v["kare_sn"] - v["orta"]), 0.1, v)
        self.assertAlmostEqual(b["src_t"], 1030.0, delta=0.3)                   # kaynak zamani = kesit basi + zirve
        self.assertIn("&t=", b["link"])
        self.assertEqual(len(list(f.glob("*.mp4"))), 1)
        p = common.probe(common.find_ffmpeg(), Path(b["file"]))
        self.assertEqual((p["width"], p["height"], p["has_audio"]), (1080, 1920, True))
        self.assertTrue(10 <= p["duration"] <= 40)
        self.assertEqual(b["hook"], DET["kanca"])

    def test_yeniden_yazan_yalniz_zirveden_oncesini_izler(self):
        cut = {}                                                                    # gercek kayit: metinden yazdirilinca otoyol sahnesine 'Kuzeyin vahşi doğası' uydurdu

        def proxy(v, out, a=0.0, dur=0.0, height=360):
            cut.update(a=a, b=a + dur)
            out.write_bytes(b"x")
            return out
        dst = self.d / "v.mp4"
        with mock.patch.object(izle, "proxy", proxy), mock.patch.object(izle, "watch_file", return_value={"kanca": "Kapı", "baglam": "", "baslik": ""}) as w:
            self.assertEqual(gunluk.rewrite(dst, 20.0, 30.0, "patlama", SUB, "tr")["kanca"], "Kapı")
        self.assertEqual(cut["a"], 20.0)
        self.assertLess(cut["b"], 30.0)                                             # zirve goruntude yok
        self.assertEqual(list(self.d.glob("_oncesi*")), [])
        self.assertNotIn("olay", w.call_args[0][2])

    def test_son_bakistaki_belirsiz_konu_sozu_videoyu_silmez(self):
        f = self.d / "out"                                                       # gercek kayit: 'gerçek dışı/kurgu video' dedigi icin kutup ayisi ani silinmisti
        f.mkdir()
        with mock.patch.object(gunluk, "second_look", return_value={"zirve_sn": 8, "gorulen": "kutup ayısı saldırısı", "baska_konu": "gerçek dışı/kurgu video"}):
            b = gunluk.build(self.m, SUB, "tr", f, common.Progress())
        self.assertTrue(Path(b["file"]).is_file())
        self.assertTrue(any("kurgu video" in w for w in b["warn"]))
        with mock.patch.object(izle, "watch_file", lambda *a, **k: {**DET, "gorulen": "sokak"}), \
                mock.patch.object(gunluk, "second_look", return_value={"zirve_sn": 8, "gorulen": "Fortnite", "baska_konu": "Fortnite"}), self.assertRaises(gunluk.Skip):
            gunluk.build(self.m, SUB, "tr", f, common.Progress())                 # iki izleme de konuyu gormediyse yine reddedilir

    def test_hak_sorusunda_izlemeler_celisirse_ucuncu_bakis(self):
        f = self.d / "out"
        f.mkdir()
        no = {**DET, "goruntu": "baskasinin_yayini"}
        with mock.patch.object(izle, "watch_file", side_effect=[dict(no), {"goruntu": "kendi_oynayisi", "ucuncu_taraf": ""}]):
            self.assertTrue(gunluk.build(self.m, SUB, "tr", f, common.Progress())["verify"]["ok"])
        for third in (dict(goruntu="baskasinin_yayini", ucuncu_taraf=""), dict(goruntu="kendi_oynayisi", ucuncu_taraf="Fox News"), None):
            with mock.patch.object(izle, "watch_file", side_effect=[dict(no), third]), self.assertRaises(gunluk.Skip):
                gunluk.build(self.m, SUB, "tr", f, common.Progress())
        with mock.patch.object(izle, "watch_file", side_effect=[{**no, "ucuncu_taraf": "Fox News"}]), self.assertRaises(gunluk.Skip):
            gunluk.build(self.m, SUB, "tr", f, common.Progress())                 # adi belli ucuncu taraf: dogrudan ret

    def test_kesit_engeli_yalniz_o_kesite(self):
        proje.update(tp.A, topic="GTA 6")
        self.go([])
        f = self.d / "k.mp4"
        f.write_bytes(b"x")
        kaynak._upsert({"path": str(f), "title": "GTA 6", "verified": True, "page": "https://www.youtube.com/watch?v=AAAAAAAAAAA", "section": [100.0, 200.0], "upload_block": "x"})
        got = []
        ms = [{**self.m, "t": 150.0}, {**self.m, "t": 900.0}]
        with mock.patch.object(an_ara, "compare", return_value=ms), mock.patch.object(gunluk, "build", lambda m, *a: got.append(m["t"]) or (_ for _ in ()).throw(gunluk.Skip("y"))):
            gunluk.run(tp.A, "GTA 6", common.Progress(), lambda m: None, self.d)
        self.assertEqual(got, [900.0])

    def test_sizan_yazi_yeniden_yazdirilir(self):
        f = self.d / "out"
        f.mkdir()
        leak = {**DET, "kanca": "Kapı patlama ile açıldı", "baglam": "Patlama oluyor.", "baslik": "GTA 6'da patlama"}
        with mock.patch.object(izle, "watch_file", lambda *a, **k: dict(leak)), mock.patch.object(gunluk, "rewrite", return_value={"kanca": "Kapıya yaklaşma", "baglam": "patlama", "baslik": ""}):
            b = gunluk.build(self.m, SUB, "tr", f, common.Progress())
        self.assertEqual((b["hook"], b["context"]), ("Kapıya yaklaşma", "Yayinci · GTA 6"))
        self.assertNotIn("patlama", b["title"].lower())

    def test_yanlis_iddiali_yazi_notr_yaziyla_yeniden_kurulur(self):
        f = self.d / "out"
        f.mkdir()
        looks = [{"zirve_sn": 8, "gorulen": "GTA 6", "baska_konu": "", "yazi_uygun": False}, {"zirve_sn": 8, "gorulen": "GTA 6", "baska_konu": "", "yazi_uygun": True}]
        with mock.patch.object(gunluk, "second_look", side_effect=looks), mock.patch.object(gunluk, "rewrite", return_value={}):
            b = gunluk.build(self.m, SUB, "tr", f, common.Progress())
        self.assertIn("sonunu bekle", b["hook"])
        self.assertEqual(len(list(f.glob("*.mp4"))), 1)
        self.assertTrue(b["verify"]["ok"])

    def test_aciklama_dar_kesitte_teyit_edilir(self):
        m = {**self.m, "olay": "yanlış hatırlanan olay"}
        with mock.patch.object(izle, "watch_url", return_value={"olay": "adam suya itiliyor", "neden": "npc aniden itiyor"}) as w:
            gunluk.confirm(m, SUB)
            gunluk.confirm(m, SUB)
        self.assertEqual((m["olay"], m["neden"], w.call_count), ("adam suya itiliyor", "npc aniden itiyor", 1))
        self.assertLessEqual(w.call_args[0][2] - w.call_args[0][1], 18.01)

    def test_yanlis_yere_dusen_zirve_yakalanir(self):
        f = self.d / "out"
        f.mkdir()
        real = gunluk.verify
        shift = lambda out, src, info, peak, pl, *a: real(out, src, info, peak - 1.5, pl, *a)      # noqa: E731  (zirve aslinda ortada degilmis gibi)
        with mock.patch.object(gunluk, "verify", shift), self.assertRaises(gunluk.Skip):
            gunluk.build(self.m, SUB, "tr", f, common.Progress())
        self.assertEqual(list(f.glob("*.mp4")), [])                               # dogrulanmayan video birakilmaz

    def test_ucuncu_taraf_ve_konu_disi_goruntu_render_edilmez(self):
        kaynak._upsert({"path": str(self.src), "title": "GTA 6 stream", "verified": True, "kind": "cc-by"})
        for bad in ({"ucuncu_taraf": "Fox News"}, {"baska_konu": "Fortnite", "gorulen": "Fortnite"}, {"goruntu": "baskasinin_yayini"}, {"goruntu": "emin_degilim"}, {"muzik": "belirgin"}, {"guc": 30}):
            with mock.patch.object(izle, "watch_file", lambda *a, bad=bad, **k: {**DET, **bad}), mock.patch.object(gunluk.edit, "render_moment") as rm, self.assertRaises(gunluk.Skip):
                gunluk.build(self.m, SUB, "tr", self.d, common.Progress())
            rm.assert_not_called()
        self.assertTrue(kaynak.find(str(self.src))["upload_block"])
        with mock.patch.object(izle, "watch_file", return_value=None), self.assertRaises(gunluk.Skip):      # dogrulanamayan da olmaz
            gunluk.build(self.m, SUB, "tr", self.d, common.Progress())
        with self.assertRaises(gunluk.Skip):
            gunluk.build({**self.m, "title": "Rust Restoration"}, SUB, "tr", self.d, common.Progress())

    def moments(self, *extra):
        ref = {**self.m, "vid": "BBBBBBBBBBB", "title": "Buyuk Yayinci GTA 6", "stamp": "12:34", "t": 754.0, "score": 95.0, "usable": False, "doubt": "lisansı yeniden kullanıma izin vermiyor",
               "link": "https://www.youtube.com/watch?v=BBBBBBBBBBB&t=754s"}
        return [ref, *extra]

    def go(self, ms, **kw):
        sc = {"videos": [vid()], "eliminated": [], "queries": ["q"], "found": 5}
        for p in (mock.patch.object(an_ara, "scan", return_value=sc), mock.patch.object(an_ara, "compare", return_value=ms), mock.patch.object(gunluk, "history", return_value={"enough": False, "note": "yok"})):
            p.start()
            self.addCleanup(p.stop)

    def wait(self):
        for _ in range(1200):
            if not pipeline.STUDIO.busy:
                return
            time.sleep(0.05)
        self.fail("is bitmedi")

    def test_normal_komut_tek_mp4_ve_kanala_bagli(self):
        proje.update(tp.A, description="GTA 6 dünyasının kapılarını aralayın. En eğlenceli yayıncı anları.")
        self.go(self.moments(self.m))
        said, opened = [], []
        with mock.patch.object(pipeline.STUDIO, "notifier", said.append), mock.patch.object(voice, "UI_OPEN", lambda: opened.append(1)):
            r = voice.kanal_uret()
            self.assertIn("gta6quick", r)
            self.assertIn("GTA 6", r)
            proje.switch(tp.B)                                                    # is surerken baska kanala gec
            self.wait()
        self.assertEqual(proje.get(tp.A)["topic"], "GTA 6")
        mp4 = list((proje.folder(tp.A) / "uretim").rglob("*.mp4"))
        self.assertEqual(len(mp4), 1, mp4)
        self.assertEqual(list((proje.folder(tp.B) / "uretim").rglob("*.mp4")), [])
        self.assertTrue(any("12:34" in s and "çünkü" in s for s in said), said)       # en iyi referans gercek zamaniyla soylendi
        self.assertTrue(any("17:09'undaki an iyi bir aday" in s and "Tek videoyu" in s for s in said), said)
        self.assertIn("gta6quick kanalı için", said[-1])
        j = json.loads((mp4[0].parent / "bes_shorts.json").read_text(encoding="utf-8"))
        self.assertEqual(j["channel_id"], tp.A)
        g = j["shorts"][0]["gunluk"]
        self.assertAlmostEqual(g["peak_out"], g["mid"], delta=0.2)
        self.assertTrue(g["link"].startswith("https://www.youtube.com/watch?v=AAAAAAAAAAA&t="))
        self.assertEqual(g["best_ref"]["stamp"], "12:34")
        self.assertEqual(proje.jobs(tp.A)[-1]["what"], "Günün videosu")
        self.assertEqual(gunluk.used(tp.A)["AAAAAAAAAAA"][0][0], j["shorts"][0]["ranges"][0]["s"])
        self.assertGreaterEqual(len(opened), 1)
        pipeline.STUDIO.pid, pipeline.STUDIO._states = "", {}                       # yeniden acilis
        proje.switch(tp.A)
        self.assertEqual(pipeline.STUDIO.bes_result["shorts"][0]["gunluk"]["stamp"], g["stamp"])

    def test_kabul1_normal_mod_tek_soru_kapak_hazir(self):
        """Uretim -> tek Shorts, zirve ortada, kapak dosyasi projede, yayin paketi hazir ve normal modda paylasim BIR KEZ sorulur; hicbir sey yuklenmez."""
        import onay
        import yt_yayin
        proje.update(tp.A, topic="GTA 6")
        kaynak._upsert({"path": str(self.src), "title": "GTA 6 stream", "verified": True, "kind": "cc-by", "project": tp.A})     # fetch'in yaptigi gibi: hakki kayitli
        self.go(self.moments(self.m))
        said = []
        onay._pending = None
        with mock.patch.object(pipeline.STUDIO, "notifier", said.append), mock.patch.object(voice, "UI_OPEN", lambda: None), \
                mock.patch("studio.llm.ask_json", lambda *a, **k: ({"basliklar": ["GTA 6: Kapının ardında ne var?"], "aciklama": "Kapı açılınca olanlar. Sen ne yapardın?",
                                                                     "etiketler": ["GTA6"], "kapak_yazisi": "Bu kapı"}, "g")):
            voice.kanal_uret()
            self.wait()
        asks = [s for s in said if "paylaşayım mı?" in s]
        self.assertEqual(len(asks), 1, said)
        self.assertIn("gta6quick kanalında herkese açık paylaşayım mı?", asks[0])
        p = yt_yayin.load(tp.A)
        self.assertEqual((p["state"], onay._pending["tool"], onay._pending["args"]["fp"]), ("onay", "yt_yayin", p["asked"]))
        self.assertTrue(Path(p["cover"]).is_file())
        self.assertTrue(Path(p["cover"]).is_relative_to(proje.folder(tp.A)))
        self.assertEqual(p["title"], "GTA 6: Kapının ardında ne var?")
        j = proje.jobs(tp.A)[-1]
        self.assertTrue({"render", "doğrulama", "yayın paketi"} <= set(j["sureler"]), j["sureler"])       # asama sureleri kayitli
        onay._pending = None

    def test_kabul4_render_surerken_kanal_degisir_sohbet_ve_nerede_kaldin(self):
        proje.update(tp.A, topic="GTA 6")
        self.go(self.moments(self.m))
        gate, real = threading.Event(), gunluk.edit.render_moment

        def slow(*a, **k):
            gate.wait(10)
            return real(*a, **k)
        with mock.patch.object(gunluk.edit, "render_moment", slow), mock.patch.object(pipeline.STUDIO, "notifier", lambda s: None):
            voice.kanal_uret()
            for _ in range(400):
                if pipeline.STUDIO.stage.startswith("video oluşturuluyor") or "kurgu" in pipeline.STUDIO.stage:
                    break
                time.sleep(0.05)
            r = proje.tool("status")                                              # "Nerede kaldın?"
            self.assertIn("Şu an:", r)
            self.assertIn("sürüyor", r)
            proje.switch(tp.B)
            self.assertIn("Garage Reset", proje.tool("status"))                   # sohbet/araclar calisiyor
            gate.set()
            self.wait()
        self.assertEqual(len(list((proje.folder(tp.A) / "uretim").rglob("*.mp4"))), 1)
        self.assertEqual(list((proje.folder(tp.B) / "uretim").rglob("*.mp4")), [])

    def test_kabul5_yarim_kalan_is_arastirmayi_yeniden_kullanir(self):
        proje.update(tp.A, topic="GTA 6")
        self.go(self.moments(self.m))
        with mock.patch.object(gunluk, "build", side_effect=RuntimeError("uygulama kapandi")), mock.patch.object(pipeline.STUDIO, "notifier", lambda s: None):
            voice.kanal_uret()
            self.wait()
        self.assertTrue(gunluk.checkpoint(tp.A, "GTA 6"))
        with mock.patch.object(an_ara, "scan", side_effect=AssertionError("tarama tekrarlanmamali")), \
                mock.patch.object(an_ara, "compare", side_effect=AssertionError("anlar yeniden izlenmemeli")), mock.patch.object(pipeline.STUDIO, "notifier", lambda s: None):
            voice.kanal_uret()
            self.wait()
        self.assertIn("hazır", pipeline.STUDIO.message)
        self.assertEqual(len(list((proje.folder(tp.A) / "uretim").rglob("*.mp4"))), 1)
        with mock.patch.object(an_ara, "scan", side_effect=AssertionError("tarama tekrarlanmamali")), mock.patch.object(pipeline.STUDIO, "notifier", lambda s: None):
            voice.kanal_uret()                                                     # ayni an kullanildi: yeniden secilmez
            self.wait()
        self.assertIn("En iyi referans", pipeline.STUDIO.message)
        self.assertEqual(len(list((proje.folder(tp.A) / "uretim").rglob("*.mp4"))), 1)

    def test_asama_adlari(self):
        self.assertEqual([pipeline.phase(s) for s in ("YouTube taranıyor (2/12): GTA 6", "videoların içindeki anlar izleniyor (3/9)", "seçilen anın görüntüsü alınıyor",
                                                      "konuşma yazıya çevriliyor", "video oluşturuluyor", "zirvenin yeri son videoda ölçülüyor", "yayın paketi hazırlanıyor (başlık, açıklama, kapak)")],
                         ["araştırma", "an analizi", "indirme", "yerel analiz", "render", "doğrulama", "yayın paketi"])

    def test_kullanilabilir_goruntu_yoksa_video_yok_eksik_soylenir(self):
        proje.update(tp.A, topic="GTA 6")
        self.go(self.moments())
        with mock.patch.object(pipeline.STUDIO, "notifier", lambda s: None):
            voice.kanal_uret()
            self.wait()
        msg = pipeline.STUDIO.message
        for x in ("12:34", "kullanılamıyor", "Eksik olan", "Alakasız video üretmedim", "BBBBBBBBBBB"):
            self.assertIn(x, msg)
        self.assertEqual(list((proje.folder(tp.A) / "uretim").rglob("*")), [])
        self.assertEqual(pipeline.STUDIO.byt["gunluk"]["topic"], "GTA 6")

    def test_anlasilmayan_dil_geriye_duser(self):
        proje.update(tp.A, topic="GTA 6")
        self.go([])
        seen = {}

        def compare(vids, sub, prog, used_, bonus):
            seen.update({t: bonus({"tur": "diger", "lang": l, "title": t}) for t, l in (("GTA6 首发尝鲜", ""), ("GTA 6 AO VIVO", "pt"), ("GTA 6 live", "en"), ("GTA 6 yayını", ""))})
            return []
        with mock.patch.object(an_ara, "compare", compare):
            gunluk.run(tp.A, "GTA 6", common.Progress(), lambda m: None, self.d)
        self.assertEqual(list(seen.values()), [-12.0, -12.0, 0.0, 0.0])

    def test_ilk_aday_olmazsa_siradaki(self):
        proje.update(tp.A, topic="GTA 6")
        bad = {**self.m, "vid": "CCCCCCCCCCC", "stamp": "1:11", "score": 80.0}
        self.go(self.moments(bad, self.m))
        real = gunluk.build

        def build(m, *a):
            if m["vid"] == "CCCCCCCCCCC":
                raise gunluk.Skip("üçüncü taraf görüntüsü: TV")
            return real(m, *a)
        with mock.patch.object(gunluk, "build", build), mock.patch.object(pipeline.STUDIO, "notifier", lambda s: None):
            voice.kanal_uret()
            self.wait()
        self.assertIn("hazır", pipeline.STUDIO.message)
        self.assertEqual([t["why"] for t in pipeline.STUDIO.byt["gunluk"]["tried"]], ["üçüncü taraf görüntüsü: TV", "SEÇİLDİ"])

    def test_baska_projenin_ve_konu_disi_dosyalar_elenir(self):
        f = self.d / "x.mp4"
        f.write_bytes(b"x")
        for i, (t, kw) in enumerate((("Amazing Rust Restoration", {}), ("GTA 5 heist", {}), ("GTA 6 cruise", {"project": tp.B}), ("GTA 6 news", {"upload_block": "Fox"}),
                                     ("benim kaydim", {"kind": "user"}), ("GTA 6 cruise ship", {}), ("ekran kaydi", {"kind": "user", "project": tp.A}))):
            p = self.d / f"{i}.mp4"
            p.write_bytes(b"x")
            kaynak._upsert({"path": str(p), "title": t, "verified": True, "kind": "cc-by", **kw})
        ok, gone = gunluk.ledger_gate(tp.A, SUB)
        self.assertEqual([e["title"] for e in ok], ["GTA 6 cruise ship", "ekran kaydi"])
        self.assertEqual(len(gone), 5)


class Kaynak(tp.Temel):
    def test_indirme_aninda_lisans_yeniden_dogrulanir(self):
        m = {"vid": "AAAAAAAAAAA", "t": 100.0, "ctx": 90.0, "end": 110.0, "duration": 600.0, "title": "GTA 6"}
        with mock.patch.object(gunluk, "_ff") as ff, self.assertRaisesRegex(RuntimeError, "CC BY"):
            gunluk.fetch(m, common.Progress(), lambda v: ({"license": ""}, []))
        with mock.patch.object(gunluk, "_ff") as ff, self.assertRaisesRegex(RuntimeError, "izinli değil"):
            gunluk.fetch(m, common.Progress(), lambda v: ({"license": "Creative Commons Attribution"}, [{"url": "https://evil.example/x"}]))
        ff.assert_not_called()
        self.assertEqual(kaynak.load(), [])

    def test_gecmis_yetersizse_uygulanmaz(self):
        self.two()
        import yt_kanal as yk
        with mock.patch.object(yk, "analyze", return_value={"videos": []}):
            self.assertFalse(gunluk.history(tp.A)["enough"])
        vs = [{"title": t, "views": 500, "avg_pct": p, "secs": s} for t, p, s in (("GTA 6 streamer react", 90, 22), ("x", 40, 50), ("gizli detay", 88, 24), ("y", 30, 55), ("z", 20, 58), ("q", 10, 40))]
        with mock.patch.object(yk, "analyze", return_value={"videos": vs}):
            h = gunluk.history(tp.A)
        self.assertEqual((h["enough"], set(h["kinds"])), (True, {"yayinci_tepkisi", "sasirtici_detay"}))


class SesKomutu(tp.Temel):
    def test_sayi_soylenirse_eski_grup_akisi(self):
        self.two()
        proje.update(tp.A, topic="GTA 6")
        with mock.patch.object(pipeline.STUDIO, "bes_run_async", return_value="grup") as g, mock.patch.object(pipeline.STUDIO, "daily_async", return_value="tek") as t:
            self.assertEqual(voice.kanal_uret(count=5), "grup")
            self.assertEqual(voice.kanal_uret(), "tek")
            self.assertEqual(voice.kanal_uret(count=1), "tek")
            g.assert_called_once()
            self.assertEqual(t.call_args[0][0], "GTA 6")

    def test_bildirimde_kaynak_ve_zaman_aynen_soylenir(self):
        import jarvis
        src = Path(jarvis.__file__).read_text(encoding="utf-8")
        self.assertIn("zamanlarını AYNEN söyle", src)

    def test_talimat_konu_sormadan_bu_kanala(self):
        import jarvis
        self.assertIn("'bu kanala'", jarvis.KANAL_KURALI)
        self.assertIn("konu SORMADAN kanal_uret", jarvis.KANAL_KURALI)


if __name__ == "__main__":
    unittest.main()
