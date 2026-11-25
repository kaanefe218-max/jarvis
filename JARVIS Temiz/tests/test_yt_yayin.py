"""Onayli yayin akisi (yt_yayin): 'Videoyu aç -> Beğendim -> Onaylıyorum, yayınla'. Sahte YouTube sunucusu; GERCEK ag/kanal/yukleme YOK."""
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import test_proje as tp  # noqa: E402  (ortam yalitimi)
os.environ.setdefault("JARVIS_BELLEK_PENDING", os.path.join(tp._TD, "bp.json"))
import araclar  # noqa: E402
import onay  # noqa: E402
import proje  # noqa: E402
import yt_kanal as yk  # noqa: E402
import yt_yayin as y  # noqa: E402
from studio import kaynak, pipeline  # noqa: E402

A, B = tp.A, tp.B


class SahteYT:
    """Kucuk YouTube: kanal, resumable yukleme, videos.list/update, thumbnails.set. Her cagri kaydedilir."""

    def __init__(self):
        self.owner, self.videos, self.calls, self.meta = {"ra": A, "rb": B}, {}, [], []
        self.processing, self.upload_status, self.refuse_public, self.drop, self.misroute, self.reject_paid = "succeeded", "processed", False, 0, "", False
        self.token, self.covers, self.sessions, self.got = "at-" + A, [], 0, 0

    def __call__(self, method, url, headers=None, data=None, timeout=20):
        path = url.split("?")[0].rsplit("/v3/", 1)[-1]
        self.calls.append((method, path, url))
        auth = (headers or {}).get("Authorization", "")
        who = B if B in auth else A
        js = lambda d, st=200, hd=None: (st, hd or {}, json.dumps(d).encode())      # noqa: E731
        if path == "channels":
            return js({"items": [{"id": who, "snippet": {"title": "gta6quick" if who == A else "Garage Reset"}, "contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]})
        if "uploadType=resumable" in url and method == "POST":
            m = json.loads(data)
            if self.reject_paid and "paidProductPlacementDetails" in m:
                return js({"error": {"message": "bad part"}}, 400)
            self.meta.append((who, m, url))
            self.sessions += 1
            return 200, {"Location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=S"}, b""
        if "upload_id=S" in url:
            cr = headers["Content-Range"]
            if cr.startswith("bytes */"):
                if self.videos:
                    return js({"id": next(iter(self.videos))})
                return (308, {"Range": f"bytes=0-{self.got - 1}"} if self.got else {}, b"")
            a, b, size = (int(x) for x in re.match(r"bytes (\d+)-(\d+)/(\d+)", cr).groups())
            if self.drop:
                self.drop -= 1
                self.got = max(self.got, 262144)                              # sunucu bir kismini aldi, sonra baglanti koptu
                raise ConnectionResetError
            self.got = b + 1
            if b + 1 < size:
                return 308, {"Range": f"bytes=0-{b}"}, b""
            who, m, _u = self.meta[-1]
            vid = f"vid{len(self.videos):08d}"
            self.videos[vid] = {"id": vid, "snippet": {**m["snippet"], "channelId": self.misroute or who}, "status": {**m["status"], "uploadStatus": self.upload_status},
                                "processingDetails": {"processingStatus": self.processing}}
            return js({"id": vid, "status": m["status"]}, 201)
        if path == "videos" and method == "GET":
            vid = re.search(r"id=([\w-]+)", url)[1]
            v = self.videos.get(vid)
            return js({"items": [v] if v else []})
        if path == "videos" and method == "PUT":
            m = json.loads(data)
            if not self.refuse_public:
                self.videos[m["id"]]["status"].update(m["status"])
            return js(self.videos[m["id"]])
        if path.endswith("thumbnails/set"):
            vid = re.search(r"videoId=([\w-]+)", url)[1]
            if self.videos[vid]["processingDetails"]["processingStatus"] != "succeeded":
                raise AssertionError("kapak isleme bitmeden gonderildi")
            self.covers.append((vid, len(data)))
            return js({})
        raise AssertionError((method, url))

    def n(self, method, what):
        return sum(1 for m, p, u in self.calls if m == method and what in u)


class Yayin(tp.Temel):
    def setUp(self):
        super().setUp()
        self.two()
        self.yt = SahteYT()
        self.said, self.opened = [], []
        for p in (mock.patch.object(yk, "_http", self.yt), mock.patch.object(yk, "_access_token", lambda: "at-" + yk._cid(yk._read())), mock.patch.object(yk, "RETRY_BASE", 0),
                  mock.patch.object(y, "POLL_S", 0.02), mock.patch.object(y, "POLL_MAX", 40), mock.patch.object(y, "READY_WAIT", 0), mock.patch.object(y, "UI_OPEN", lambda: self.opened.append(1)),
                  mock.patch.object(onay, "WAIT_S", 0.05), mock.patch.object(pipeline.STUDIO, "notifier", self.said.append), mock.patch.dict(os.environ, {"JARVIS_NO_STARTFILE": "1"}),
                  mock.patch.object(y, "covers", self.fake_covers), mock.patch("studio.llm.ask_json", lambda *a, **k: ({"aciklama": "Otoyolda işler karıştı. Sen olsan kaçar mıydın?",
                                                                                                                        "etiketler": ["GTA5", "GTA6Türkiye", "oyun dünyası!", "gaming", "x"]}, "g"))):
            p.start()
            self.addCleanup(p.stop)
        proje.update(A, topic="GTA 6", description="GTA 6 dünyasının kapılarını aralayın. Dikkat çeken detaylar.")
        self.addCleanup(lambda: (y.wait(5), setattr(pipeline.STUDIO, "ui_mode", ""), setattr(pipeline.STUDIO, "bes_sel", 0)))
        self.pack_()

    def fake_covers(self, video, until=0.0, n=3):
        from PIL import Image
        out = []
        for i in range(3):
            f = Path(video).with_name(f"k{i + 1}.jpg")
            Image.new("RGB", (108, 192), (40 * i, 80, 90)).save(f)
            out.append(str(f))
        return out

    def pack_(self, data=b"", cid=A, **kw):
        d = proje.sub(cid, "uretim") / f"p{time.time_ns()}"
        d.mkdir()
        f = d / "short_a.mp4"
        f.write_bytes(data or os.urandom(700_000))
        src = d / "src.mp4"
        src.write_bytes(b"s")
        kaynak._upsert({"path": str(src), "title": "GTA 6 bear", "verified": True, "kind": "cc-by", "project": cid})
        s = {"n": 1, "title": "GTA 6: Kamyondan inen hayvan ne yapacak?", "file": str(f), "duration": 9.9, "result": "kutup ayısı saldırıyor", "reason": "r", "opening_2s": "o",
             "gunluk": {"peak_out": 4.97}, "sources": [{"title": "I Freed GTA 6's Polar Bear", "url": "https://www.youtube.com/watch?v=WnDKdykVMNs&t=137s", "kind": "cc-by", "path": str(src),
                                                       "attribution": "I Freed — nvRanger & Co. — YouTube (CC BY) — CC — https://x"}], **kw}
        self.res = {"topic": {"label": "GTA 6"}, "folder": str(d), "channel_id": cid, "shorts": [s]}
        (d / "bes_shorts.json").write_text(json.dumps(self.res), encoding="utf-8")
        with proje.bound(cid):
            self.p = y.prepare(cid, self.res)
        return f

    def uploads(self):
        return self.yt.n("POST", "uploadType=resumable")

    def call(self, action, **kw):                     # modelin cagirdigi gibi (confirmed/fp/decision modelden gelmez)
        return araclar.run("yt_yayin", {"action": action, **kw})

    def hear(self, t):
        onay.user_spoke(t)


class Senaryo(Yayin):
    def test_ac_begendim_onayliyorum_yayinla(self):
        self.assertEqual(y.load(A)["state"], "onizleme")
        self.assertIn("açtım", self.call("open"))
        self.assertEqual(self.uploads(), 0)
        self.hear("Beğendim.")
        r = self.call("like")
        self.assertIn("Video hazır. Bu başlık ve açıklamayla gta6quick kanalında herkese açık yayınlayayım mı?", r)
        for x in ("gta6quick", "Kamyondan inen hayvan", "herkese açık", "Otoyolda işler", "YÜKLEME BAŞLAMADI"):
            self.assertIn(x, r)
        self.assertEqual((y.load(A)["state"], onay._pending["tool"], onay._pending["kanal"]), ("onay", "yt_yayin", A))
        shown = onay._pending["args"]["fp"]
        self.assertEqual(shown, y.fp(y.load(A)))
        # 'Beğendim' asamasinda model yanlis arac cagirsa bile yukleme YOK
        for t in ("Beğendim", " çok güzel olmuş tamam", " evet beğendim"):
            self.hear(t)
            self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", onay.confirm(True))
            self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", self.call("publish"))
            self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", self.call("private"))
        self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", self.call("like"))
        self.assertEqual((self.uploads(), [c for c in self.yt.calls if c[0] != "GET"]), (0, []))
        self.assertEqual(y.load(A)["state"], "onay")
        # acik onay
        self.hear(" Onaylıyorum, yayınla.")
        self.assertIn("Onayını aldım", self.call("publish"))
        y.wait()
        self.assertEqual(self.uploads(), 1)
        who, meta, url = self.yt.meta[0]
        self.assertEqual(who, A)
        self.assertEqual((meta["snippet"]["title"], meta["snippet"]["description"], meta["snippet"]["categoryId"], meta["snippet"]["defaultLanguage"]),
                         (self.p["title"], self.p["description"], "20", "tr"))
        self.assertEqual((meta["status"]["privacyStatus"], meta["status"]["selfDeclaredMadeForKids"], meta["status"]["containsSyntheticMedia"], meta["paidProductPlacementDetails"]),
                         ("private", False, False, {"hasPaidProductPlacement": False}))
        self.assertIn("paidProductPlacementDetails", url)
        vid, v = next(iter(self.yt.videos.items()))
        self.assertEqual((v["status"]["privacyStatus"], v["snippet"]["channelId"]), ("public", A))
        self.assertEqual(yk._read()["uploads"][f"{A}:{yk._file_hash(Path(self.p['file']))}"]["id"], vid)      # onay dogru kanal + dogru dosya
        u = proje.uploads(A)
        self.assertEqual([(x["id"], x["privacy"], x["url"], x["file"]) for x in u], [(vid, "public", f"https://youtube.com/shorts/{vid}", self.p["file"])])
        self.assertEqual(proje.uploads(B), [])
        self.assertTrue(any("Görünürlük doğrulandı: herkese açık" in s and vid in s for s in self.said), self.said)
        self.assertEqual(self.yt.covers[0][0], vid)                                                            # kapak isleme bitince
        self.assertEqual(y.load(A)["state"], "yayinda")
        self.assertIn("uygulandı", u[0]["cover"])

    def test_ozel_yukle(self):
        self.call("like")
        self.hear("Özel yükle")
        self.assertIn("özel olarak yükleniyor", self.call("publish"))                 # model yanlis eylem secse bile DUYULAN soz gecerli
        y.wait()
        self.assertEqual(next(iter(self.yt.videos.values()))["status"]["privacyStatus"], "private")
        self.assertEqual(self.yt.n("PUT", "videos?part=status"), 0)
        self.assertEqual((y.load(A)["state"], proje.uploads(A)[0]["privacy"]), ("ozel", "private"))

    def test_izledikten_sonra_soru_bir_kez(self):
        y.watched(A, self.p["file"])
        y.watched(A, self.p["file"])
        self.assertEqual(sum("yayınlayayım mı?" in s for s in self.said), 1)
        self.assertEqual((y.load(A)["state"], self.uploads()), ("onay", 0))
        self.pack_()
        y.watched(A, "baska.mp4")
        self.assertEqual(y.load(A)["state"], "onizleme")

    def test_videoyu_ac_sure_bitince_sorar(self):
        with mock.patch.object(y.threading, "Timer") as t:
            self.call("open")
        self.assertAlmostEqual(t.call_args[0][0], 12.9, 1)
        t.call_args[0][1](*t.call_args[0][2])
        self.assertTrue(any("yayınlayayım mı?" in s for s in self.said))

    def test_ekran_gosterilmeden_soylenen_onay_gecmez(self):
        self.hear("Onaylıyorum, yayınla")
        self.assertIn("Önce güncel bilgiler", self.call("publish"))
        self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", self.call("publish"))
        self.assertEqual(self.uploads(), 0)

    def test_model_onay_alanlarini_uyduramaz(self):
        self.call("like")
        r = araclar.run("yt_yayin", {"action": "publish", "confirmed": True, "decision": "public", "fp": y.load(A)["asked"]})
        self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", r)
        self.assertEqual(self.uploads(), 0)


class Soz(unittest.TestCase):
    def test_duyulan_karar(self):
        for t in ("Onaylıyorum, yayınla", "tamam beğendim. onaylıyorum yayınla", "Evet, onaylıyorum. Yayınla.", "ONAYLIYORUM YAYINLA", "hayır başlık öyle değildi ama neyse şimdi oldu, onaylıyorum yayınla",
                  "onayliyorum yayinla", "evet yayınla"):
            self.assertEqual(y.decision(t), "public", t)
        for t in ("Özel yükle", "özel olarak yükle", "bunu özel yükleyelim"):
            self.assertEqual(y.decision(t), "private", t)
        for t in ("", "Beğendim", "tamam", "evet", "olur güzel", "yayınla", "onaylıyorum", "yayınlama", "onaylıyorum yayınla dur bekle", "Onaylamıyorum, yayınlama", "özel yükleme",
                  "hayır onaylıyorum yayınla deme"):
            self.assertEqual(y.decision(t), "", t)
        self.assertEqual(y.decision("onaylıyorum yayınla. yok yok özel yükle"), "private")      # son acik soz


class Baglama(Yayin):
    def approve(self, words="Onaylıyorum, yayınla"):
        self.call("like")
        self.hear(words)

    def test_kanal_degisirse_yuklemez_yeni_hedefi_gosterir(self):
        self.approve()
        proje.switch(B)
        r = self.call("publish")
        for x in ("YÜKLEMEDİM", "aktif kanal artık Garage Reset", "gta6quick kanalı için hazırlandı", "Yeni hedef Garage Reset"):
            self.assertIn(x, r)
        self.assertEqual(self.uploads(), 0)
        self.assertIsNone(onay._pending)
        proje.switch(A)                                                  # geri donunce eski onay gecmez, ekran yeniden gosterilir
        self.hear("Onaylıyorum, yayınla")
        self.assertIn("Önce güncel bilgiler", self.call("publish"))
        self.assertEqual(self.uploads(), 0)

    def test_yukleme_surerken_kanal_degisse_de_hedef_sabit(self):
        gate = threading.Event()
        real = yk.upload_private

        def slow(*a, **k):
            gate.wait(5)
            return real(*a, **k)
        self.approve()
        with mock.patch.object(yk, "upload_private", slow):
            self.call("publish")
            proje.switch(B)
            gate.set()
            y.wait()
        self.assertEqual([m[0] for m in self.yt.meta], [A])
        self.assertEqual((len(proje.uploads(A)), len(proje.uploads(B))), (1, 0))

    def test_jeton_baska_kanala_aitse_yuklemez(self):
        self.approve()
        with mock.patch.object(yk, "_access_token", lambda: "at-" + B):
            self.call("publish")
            y.wait()
        self.assertEqual(self.uploads(), 0)
        self.assertIn("doğrulanamadı", self.said[-1])

    def test_dosya_degisirse_onay_duser(self):
        self.approve()
        Path(self.p["file"]).write_bytes(b"baska video" * 1000)
        r = self.call("publish")
        self.assertIn("değişmiş; yükleme YAPILMADI", r)
        self.assertIn("yayınlayayım mı?", r)                             # guncel ekran yeniden gosterildi
        self.assertEqual(self.uploads(), 0)

    def test_baslik_degisince_guncel_ekran_ve_yeni_onay(self):
        self.approve()
        old = y.load(A)["asked"]
        r = self.call("edit", title="Yeni başlık GTA 6")
        self.assertIn("Yeni başlık GTA 6", r)
        self.assertIn("yayınlayayım mı?", r)
        self.assertNotEqual(y.load(A)["asked"], old)
        self.assertIn("HİÇBİR ŞEY YÜKLENMEDİ", self.call("publish"))     # onceki onay sozu yeni baslik icin gecmez
        self.hear("Onaylıyorum, yayınla")
        self.call("publish")
        y.wait()
        self.assertEqual(self.yt.meta[0][1]["snippet"]["title"], "Yeni başlık GTA 6")

    def test_video_degisince_yeni_paket_eski_onayi_dusurur(self):
        self.approve()
        f = self.pack_()
        self.assertIsNone(onay._pending)
        self.assertIn("Önce güncel bilgiler", self.call("publish"))
        self.assertEqual((y.load(A)["file"], self.uploads()), (str(f), 0))

    def test_dugme_ekrandaki_pakete_bagli(self):
        self.call("like")
        shown = y.load(A)["asked"]
        self.call("edit", title="GTA 6 başka")
        y.click("publish", shown)                                         # ekran eskiydi
        self.assertEqual(self.uploads(), 0)
        y.click("private", y.load(A)["asked"])
        y.wait()
        self.assertEqual((self.uploads(), next(iter(self.yt.videos.values()))["status"]["privacyStatus"]), (1, "private"))

    def test_engelli_kaynak_yuklenmez(self):
        src = self.res["shorts"][0]["sources"][0]["path"]
        kaynak.set_block(src, "Fox News görüntüsü")
        y.prepare(A, self.res)
        self.assertIn("Fox News", self.call("like"))
        self.assertIsNone(onay._pending)

    def test_beyan_belirsizse_once_sorar(self):
        proje.update(A, topic="uzay haberleri")
        self.res["topic"]["label"] = "uzay haberleri"
        y.prepare(A, self.res)
        r = self.call("like")
        self.assertIn("çocuklara özel mi", r)
        self.assertIsNone(onay._pending)
        self.assertIn("yapay", self.call("edit", kids=False))
        r = self.call("edit", synthetic=False)
        self.assertIn("yayınlayayım mı?", r)
        self.assertEqual((proje.get(A)["kids"], proje.get(A)["synthetic"]), (False, False))
        self.assertEqual(y.prepare(A, self.res)["kids"], False)            # ikinci videoda tekrar sorulmaz


class Yukleme(Yayin):
    def go(self, words="Onaylıyorum, yayınla"):
        self.call("like")
        self.hear(words)
        r = self.call("publish")
        y.wait()
        return r

    def test_kesilen_yukleme_kaldigi_yerden_tek_video(self):
        self.yt.drop = 1
        self.go()
        self.assertEqual((self.uploads(), len(self.yt.videos)), (1, 1))
        self.assertTrue(any(h[0] == "PUT" and "upload_id=S" in h[2] for h in self.yt.calls))
        self.assertEqual(y.load(A)["state"], "yayinda")

    def test_tamamen_kopan_yukleme_sonra_durumu_sorup_surer(self):
        self.yt.drop = 99
        self.go()
        self.assertEqual(y.load(A)["state"], "sorun")
        self.assertEqual((self.uploads(), len(self.yt.videos)), (1, 0))
        self.yt.drop = 0
        with mock.patch.object(pipeline.STUDIO, "notifier", self.said.append):
            self.go()
        self.assertEqual((self.uploads(), len(self.yt.videos)), (1, 1))        # yeni oturum ACILMADI
        self.assertEqual(y.load(A)["state"], "yayinda")

    def test_ayni_video_iki_kez_yuklenmez(self):
        self.go()
        self.assertIn("herkese açık. https:", self.call("publish"))            # durum soylenir, yeniden yuklenmez
        y.prepare(A, self.res)                                                 # ayni dosya icin yeni paket
        self.go()
        self.assertEqual((self.uploads(), len(self.yt.videos), len(proje.uploads(A))), (1, 1, 1))
        self.assertTrue(any("ikinci kez yüklemedim" in s for s in self.said))

    def test_yeniden_acilista_yarim_yukleme_soylenir(self):
        self.call("like")
        p = y._save({**y.load(A), "state": "yukleniyor", "shown": "x"})
        with mock.patch.object(y, "_threads", []):
            self.assertIn("yarıda kalmış", self.call("status"))
            self.assertIn("yarıda kalmış", y.status_text(p))
            self.assertIn("ONAY EKRANI", self.call("like"))                    # yeniden onay alinabilir

    def test_gorunurluk_uygulanamazsa_gercek_durum(self):
        self.yt.refuse_public = True
        self.go()
        self.assertTrue(any("uygulanamadı. Gerçek durum: özel" in s for s in self.said), self.said)
        self.assertEqual((y.load(A)["state"], proje.uploads(A)[0]["privacy"], proje.uploads(A)[0]["wanted"]), ("sorun", "private", "public"))
        self.assertFalse(any("yayınlandı" in s for s in self.said))

    def test_isleniyor_denir_kapak_sonra(self):
        self.yt.processing, self.yt.upload_status = "processing", "uploaded"
        seen = threading.Event()
        real = y._finish

        def fin(*a, **k):
            r = real(*a, **k)
            seen.set()
            return r
        with mock.patch.object(y, "_finish", fin):
            self.call("like")
            self.hear("Onaylıyorum, yayınla")
            self.call("publish")
            seen.wait(5)
            time.sleep(0.05)
            self.assertTrue(any(s.startswith("YouTube'a yüklendi, işleniyor") for s in self.said), self.said)
            self.assertEqual(self.yt.covers, [])
            v = next(iter(self.yt.videos.values()))
            v["processingDetails"]["processingStatus"], v["status"]["uploadStatus"] = "succeeded", "processed"
            y.wait()
        self.assertEqual(len(self.yt.covers), 1)
        self.assertEqual(y.load(A)["state"], "yayinda")
        self.assertTrue(any("İşleme bitti" in s for s in self.said))

    def test_reddedilirse_soylenir(self):
        self.yt.upload_status = "rejected"
        self.go()
        self.assertEqual(y.load(A)["state"], "sorun")
        self.assertTrue(any("kabul etmedi" in s for s in self.said))

    def test_beklenmeyen_kanala_dusen_video_acilmaz(self):
        self.yt.misroute = B
        self.go()
        self.assertEqual(next(iter(self.yt.videos.values()))["status"]["privacyStatus"], "private")
        self.assertTrue(any("beklenmeyen bir kanala" in s for s in self.said))
        self.assertEqual(y.load(A)["state"], "sorun")

    def test_ucretli_tanitim_alani_kabul_edilmezse(self):
        self.yt.reject_paid = True
        self.go()
        self.assertEqual(len(self.yt.videos), 1)
        self.assertTrue(any("Ücretli tanıtım beyanı" in s for s in self.said))

    def test_yuklenirken_hazirlanan_yeni_paket_bozulmaz(self):
        gate = threading.Event()
        real = yk.upload_private

        def slow(*a, **k):
            gate.wait(5)
            return real(*a, **k)
        self.call("like")
        self.hear("Onaylıyorum, yayınla")
        with mock.patch.object(yk, "upload_private", slow):
            self.call("publish")
            f2 = self.pack_()
            gate.set()
            y.wait()
        self.assertEqual((y.load(A)["file"], y.load(A)["state"], y.load(A)["id"]), (str(f2), "onizleme", ""))
        self.assertEqual(len(proje.uploads(A)), 1)                              # yuklenen yine gecmiste


class Paket(Yayin):
    def test_metin_etiket_kredi(self):
        p = self.p
        self.assertEqual(p["hashtags"][:2], ["#Shorts", "#GTA6"])
        self.assertNotIn("#GTA5", p["hashtags"])                                # baska surum
        self.assertLessEqual(len(p["hashtags"]), 5)
        for x in ("nvRanger & Co.", "https://www.youtube.com/watch?v=WnDKdykVMNs", "Creative Commons", "kısaltıldı", "#GTA6"):
            self.assertIn(x, p["description"])
        self.assertEqual((p["lang"], p["category"], p["kids"], p["privacy"], p["channel"]), ("tr", "20", False, "public", "gta6quick"))
        q, err = y.edit(p, description="Kısa yeni açıklama")
        self.assertEqual(err, "")
        self.assertIn("nvRanger", q["description"])                             # kredi duzenlemede dusmez

    def test_kendi_kaydinda_kredi_yok_ingilizce_kanal(self):
        self.assertEqual(y.credit({"kind": "user"}, "tr"), "")
        self.assertIn("Source:", y.credit(self.res["shorts"][0]["sources"][0], "en"))

    def test_gemini_yoksa_da_hazirlanir(self):
        with mock.patch("studio.llm.ask_json", side_effect=RuntimeError):
            self.assertIn("GTA 6", y.prepare(A, self.res)["text"])

    def test_baglanirken_bekleyen_video_bilinir(self):
        self.assertIn("YAYINA HAZIR", proje.prompt_line())
        self.assertIn("Kamyondan inen", proje.prompt_line())
        y._save({**y.load(A), "state": "yayinda"})
        self.assertNotIn("YAYINA HAZIR", proje.prompt_line())
        self.assertEqual(y._hashtags({"name": "GTA 6", "words": ["gta"], "num": "6"}, ["keşfet", "FYP", "oyun"], "tr"), ["#Shorts", "#GTA6", "#oyun"])

    def test_yeniden_acilista_paket_gelir(self):
        self.call("like")
        onay._pending = None
        self.assertEqual(y.load(A)["title"], self.p["title"])
        self.hear("Onaylıyorum, yayınla")
        self.assertIn("Önce güncel bilgiler", self.call("publish"))             # bellekteki onay gitti: yeniden gosterilir

    def test_guvenlik_listeleri(self):
        import ajan
        self.assertIn("yt_yayin", onay.STRICT)
        self.assertNotIn("yt_yayin", ajan.SAFE_STEPS)
        import jarvis
        self.assertIn("yt_yayin like", jarvis.YAYIN_KURALI)


class Kapak(unittest.TestCase):
    def test_kapak_adaylari_zirveden_once(self):
        import subprocess
        from studio import common, kapak
        d = Path(tempfile.mkdtemp(dir=tp._TD))
        v = d / "v.mp4"
        subprocess.run([common.find_ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=8", "-vf",
                        "drawbox=c=red:t=fill:enable='gte(t,4)'", "-c:v", "libx264", "-preset", "ultrafast", str(v)], check=True)
        cs = kapak.candidates(v, d, 4.0, 3)
        self.assertEqual(len(cs), 3)
        from PIL import Image
        for c in cs:
            r, g, b = Image.open(c).convert("RGB").resize((1, 1)).getpixel((0, 0))
            self.assertFalse(r > 200 and g < 60 and b < 60, c)                  # zirveden (4. sn) sonraki kirmizi kareler yok


@unittest.skipIf(os.environ.get("JARVIS_TEST_GUI") == "0", "GUI kapali")
class Ekran(Yayin):
    def tearDown(self):
        """Tk degiskenleri ana is parcaciginda toplanir (baska iplikte toplanirsa Tcl cokertir; bkz. PanelTestBase.tearDown)."""
        import gc
        from studio import ui, ui_yayin
        y.wait(5)
        ui_yayin._open = ui._open = None
        gc.collect()
        super().tearDown()

    def test_izleyince_onay_ekrani_studio_penceresinden_acilir(self):
        """Studio penceresi donerken 'izlendi' -> onay ekrani acilir; kaynak defterindeki bozuk kayit (license yok) pencere dongusunu durdurmaz."""
        import tkinter as tk
        from studio import ui, ui_yayin
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("ekran yok")
        root.geometry("+6000+6000")
        ui_yayin._open = None
        asked = []
        try:
            with mock.patch.object(y, "UI_OPEN", lambda: asked.append(1)), mock.patch.object(ui.StudioWindow, "_bes_refresh_sources", side_effect=KeyError("license")):
                pipeline.STUDIO.restore_project()
                y.open_video(y.load(A))
                threading.Thread(target=lambda: (time.sleep(1.2), y.watched(A, self.p["file"])), daemon=True).start()
                end = time.time() + 12
                while time.time() < end and ui_yayin._open is None:
                    if asked:
                        asked.clear()
                        ui.open_window(root)
                        ui._open.win.geometry("+6000+6000")
                    root.update()
                    time.sleep(0.02)
            self.assertIsNotNone(ui_yayin._open)
            self.assertEqual((ui_yayin._open.pkg["state"], self.uploads()), ("onay", 0))
        finally:
            root.destroy()
            ui_yayin._open = ui._open = None

    def test_onay_ekrani_gosterir_ve_dugme_onayi(self):
        import tkinter as tk
        from studio import ui_yayin
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("ekran yok")
        root.geometry("+6000+6000")
        try:
            self.call("like")
            w = ui_yayin.YayinWindow(root)
            w.win.geometry("+6000+6000")
            w.bg = lambda fn: fn()
            texts = []

            def walk(x):
                for c in x.winfo_children():
                    if isinstance(c, tk.Label):
                        texts.append(str(c.cget("text")))
                    walk(c)
            walk(w.body)
            t = "\n".join(texts)
            for x in ("Hedef kanal: gta6quick", "herkese açık yayınlayayım mı?", "nvRanger", "Çocuklara özel: hayır", "ONAY BEKLİYOR"):
                self.assertIn(x, t)
            self.assertEqual(w.vars["title"].get(), self.p["title"])
            self.assertIn("publish", w.buttons)
            w.vars["title"].set("Ekranda değişen GTA 6 başlığı")                 # kaydedilmemis degisiklik: yuklemez, once gunceller
            w.buttons["publish"].invoke()                                         # ekran yeni acildi: kazara tiklama sayilmaz
            self.assertEqual((w.arm, y.load(A)["title"]), ("", self.p["title"]))
            w.t_shown = 0
            w.buttons["publish"].invoke()
            self.assertEqual((self.uploads(), y.load(A)["title"]), (0, "Ekranda değişen GTA 6 başlığı"))
            w.refresh()
            w.t_shown = 0
            w.buttons["publish"].invoke()                                         # 1. adim: secim, yukleme yok
            self.assertEqual((self.uploads(), w.arm), (0, "publish"))
            self.assertNotIn("publish", w.buttons)
            w.buttons["final"].invoke()                                           # hemen gelen ikinci tiklama (cift tik) sayilmaz
            self.assertEqual(self.uploads(), 0)
            w.t_shown = 0
            w.buttons["back"].invoke()
            self.assertEqual(w.arm, "")
            w.t_shown = 0
            w.buttons["publish"].invoke()
            texts.clear()
            walk(w.body)
            self.assertTrue(any("SON ONAY" in x and "gta6quick" in x and "HERKESE AÇIK" in x for x in texts), texts)
            self.assertFalse(any(b.cget("takefocus") not in (0, "0") for b in w.buttons.values()))
            self.assertEqual(self.uploads(), 0)
            w.t_shown = 0
            w.buttons["final"].invoke()
            y.wait()
            self.assertEqual((self.uploads(), self.yt.meta[0][1]["snippet"]["title"]), (1, "Ekranda değişen GTA 6 başlığı"))
            w.refresh()
            walk(w.body)
            self.assertTrue(any("https://youtube.com/shorts/vid" in x for x in texts))
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
