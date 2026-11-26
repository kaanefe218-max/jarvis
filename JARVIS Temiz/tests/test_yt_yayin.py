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
        self.refuse_cover = False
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
        if path == "playlistItems":
            return js({"items": [{"contentDetails": {"videoId": k}} for k in self.videos]})
        if path == "videos" and method == "GET" and "id=" in url and "%2C" in url:
            ids = re.search(r"id=([^&]+)", url)[1].split("%2C")
            return js({"items": [{**self.videos[i], "statistics": {}} for i in ids if i in self.videos]})
        if path == "videos" and method == "GET":
            vid = re.search(r"id=([\w-]+)", url)[1]
            v = self.videos.get(vid)
            return js({"items": [v] if v else []})
        if path == "videos" and method == "PUT":
            m = json.loads(data)
            if "snippet" in m:
                self.videos[m["id"]]["snippet"].update(m["snippet"])
            elif not self.refuse_public:
                self.videos[m["id"]]["status"].update(m["status"])
            return js(self.videos[m["id"]])
        if path.endswith("thumbnails/set"):
            vid = re.search(r"videoId=([\w-]+)", url)[1]
            if self.videos[vid]["processingDetails"]["processingStatus"] != "succeeded":
                raise AssertionError("kapak isleme bitmeden gonderildi")
            if self.refuse_cover:
                return js({"error": {"message": "The authenticated user doesn't have permissions to upload and set custom video thumbnails."}}, 403)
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
        onay._recent.clear()
        for p in (mock.patch.object(yk, "_http", self.yt), mock.patch.object(yk, "_access_token", lambda: "at-" + yk._cid(yk._read())), mock.patch.object(yk, "RETRY_BASE", 0),
                  mock.patch.object(y, "POLL_S", 0.02), mock.patch.object(y, "POLL_MAX", 40), mock.patch.object(y, "READY_WAIT", 0), mock.patch.object(y, "WAIT_S", 0.05), mock.patch.object(y, "UI_OPEN", lambda: self.opened.append(1)),
                  mock.patch.object(onay, "WAIT_S", 0.05), mock.patch.object(pipeline.STUDIO, "notifier", self.said.append), mock.patch.dict(os.environ, {"JARVIS_NO_STARTFILE": "1"}),
                  mock.patch.object(y, "covers", self.fake_covers), mock.patch("studio.llm.ask_json", lambda *a, **k: ({"aciklama": "Otoyolda işler karıştı. Sen olsan kaçar mıydın?",
                                                                                                                        "etiketler": ["GTA5", "GTA6Türkiye", "oyun dünyası!", "gaming", "x"]}, "g"))):
            p.start()
            self.addCleanup(p.stop)
        proje.update(A, topic="GTA 6", description="GTA 6 dünyasının kapılarını aralayın. Dikkat çeken detaylar.")
        self.addCleanup(lambda: (y.wait(5), setattr(pipeline.STUDIO, "ui_mode", ""), setattr(pipeline.STUDIO, "bes_sel", 0)))
        self.pack_()

    def fake_covers(self, video, until=0.0, n=3, since=0.3):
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
        onay.mark()                                       # JARVIS arada cevap verdi: yeni kullanici sozu
        onay.user_spoke(t)


class Senaryo(Yayin):
    """Kabul 1: uretim -> onizleme + TEK soru; 'Beğendim' yuklemez ve soruyu tekrarlatmaz; 'Paylaş' gosterilen videoyu gosterilen kanala yukler."""
    def test_tek_soru_begendim_paylas(self):
        r = y.offer(A)
        self.assertIn("gta6quick kanalında herkese açık paylaşayım mı?", r)
        self.assertIn("YÜKLENMEDİ", r)
        self.assertEqual((y.load(A)["state"], onay._pending["tool"], onay._pending["kanal"]), ("onay", "yt_yayin", A))
        self.assertIn("açtım", self.call("open"))
        self.hear("Beğendim.")
        r = self.call("like")
        self.assertIn("TEKRARLAMA", r)
        self.assertNotIn("paylaşayım mı", r)                                   # soru bir kez sorulur
        for t in (" çok güzel olmuş", " tamam", " evet beğendim ama dur"):
            self.hear(t)
            self.assertIn("YÜKLENMEDİ", self.call("publish"))
        self.assertEqual((self.uploads(), [c for c in self.yt.calls if c[0] != "GET"]), (0, []))
        self.hear(" Paylaş.")
        self.assertIn("herkese açık yükleniyor", self.call("publish"))
        y.wait()
        self.assertEqual(self.uploads(), 1)
        who, meta, url = self.yt.meta[0]
        self.assertEqual(who, A)
        self.assertEqual((meta["status"]["privacyStatus"], meta["status"]["selfDeclaredMadeForKids"], meta["paidProductPlacementDetails"]), ("private", False, {"hasPaidProductPlacement": False}))
        vid, v = next(iter(self.yt.videos.items()))
        self.assertEqual((v["status"]["privacyStatus"], v["snippet"]["channelId"]), ("public", A))
        self.assertEqual(yk._read()["uploads"][f"{A}:{yk._file_hash(Path(self.p['file']))}"]["id"], vid)
        u = proje.uploads(A)[0]
        self.assertEqual((u["id"], u["privacy"], u["url"], u["cover"], u["how"]), (vid, "public", f"https://youtube.com/shorts/{vid}", "uygulandı", "soru"))
        final = [s for s in self.said if vid in s]
        self.assertEqual(len(final), 1, self.said)                                 # TEK bildirim: kanal + baglanti + kapak
        self.assertIn("gta6quick kanalında yayınlandı", final[0])
        self.assertIn("Kapak uygulandı", final[0])
        self.assertEqual(y.load(A)["state"], "yayinda")

    def test_evet_ve_onayliyorum_de_yeter(self):
        for word in ("Evet, yayınla", "Onaylıyorum"):
            self.pack_()
            y.offer(A)
            self.hear(word)
            self.call("publish")
            y.wait()
        self.assertEqual(self.uploads(), 2)

    def test_ozel_yukle(self):
        y.offer(A)
        self.hear("Özel yükle")
        self.assertIn("özel olarak yükleniyor", self.call("publish"))          # model yanlis eylem secse bile DUYULAN soz gecerli
        y.wait()
        self.assertEqual(next(iter(self.yt.videos.values()))["status"]["privacyStatus"], "private")
        self.assertEqual(self.yt.n("PUT", "videos?part=status"), 0)
        self.assertEqual((y.load(A)["state"], proje.uploads(A)[0]["privacy"]), ("ozel", "private"))

    def test_soru_sorulmadan_soylenen_onay_gecmez(self):
        self.hear("Paylaş")
        r = self.call("publish")
        self.assertIn("paylaşayım mı?", r)                                        # once gosterilir ve sorulur
        self.assertEqual(self.uploads(), 0)

    def test_model_onay_alanlarini_uyduramaz(self):
        y.offer(A)
        r = araclar.run("yt_yayin", {"action": "publish", "confirmed": True, "decision": "public", "fp": y.load(A)["asked"]})
        self.assertIn("YÜKLENMEDİ", r)
        self.assertEqual(self.uploads(), 0)

    def test_taslak_ve_onizleme_yuklemez_sormaz(self):
        self.assertIn("Taslak", y.offer(A, "taslak"))
        self.assertIsNone(onay._pending)
        self.hear("önizlet")
        self.call("open")
        self.hear("beğendim")
        self.assertIn("taslak", self.call("like"))
        y.wait(1)
        self.assertEqual(self.uploads(), 0)


class Dogrudan(Yayin):
    """Kabul 2: 'Al bu videoyu direkt kanalda paylaş' hazir dosyayi kullanir, paket hazirlar ve ek onay istemez."""
    def test_hazir_paketi_sormadan_yayinlar(self):
        self.hear("Al bu videoyu direkt kanalda paylaş")
        r = self.call("direct")
        self.assertIn("herkese açık yükleniyor", r)
        self.assertNotIn("paylaşayım mı", r)
        y.wait()
        self.assertEqual((self.uploads(), next(iter(self.yt.videos.values()))["status"]["privacyStatus"], proje.uploads(A)[0]["how"]), (1, "public", "doğrudan"))

    def test_soylenmeden_cagrilirsa_yuklemez(self):
        self.hear("bu video güzel olmuş")
        self.assertIn("YÜKLENMEDİ", self.call("direct"))
        self.assertEqual(self.uploads(), 0)

    def test_verilen_dosya_arastirmasiz_paketlenir(self):
        f = Path(tp._TD) / f"benim_{time.time_ns()}.mp4"
        import subprocess
        from studio import common
        subprocess.run([common.find_ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4", "-shortest",
                        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(f)], check=True)
        watched = []
        with mock.patch("studio.izle.watch_file", lambda *a, **k: watched.append(1) or {"basliklar": ["GTA 6 garaj sürprizi"], "aciklama": "Garajda ilginç bir an.",
                                                                                      "etiketler": ["GTA6"], "kapak_yazisi": "Garaj", "konu_uygun": True}), \
                mock.patch.object(pipeline.STUDIO, "daily_async", side_effect=AssertionError("arastirma/kurgu yapilmamali")):
            self.hear("Şu videoyu direkt kanalda paylaş, liste dışı olsun")
            r = self.call("direct", path=str(f))
        self.assertIn("liste dışı olarak yükleniyor", r)
        y.wait()
        v = next(iter(self.yt.videos.values()))
        self.assertEqual((v["status"]["privacyStatus"], v["snippet"]["title"], len(watched)), ("unlisted", "GTA 6 garaj sürprizi", 1))
        self.assertEqual(proje.uploads(A)[0]["file"], str(f))

    def test_planli_yayin(self):
        from datetime import datetime, timedelta
        t = (datetime.now() + timedelta(days=1)).replace(hour=18, minute=0)
        self.hear("Bunu direkt paylaş, yarın saat 18'de yayınlansın")
        r = self.call("direct", when=t.strftime("%Y-%m-%d %H:%M"))
        self.assertIn("planlı yayın", r)
        y.wait()
        v = next(iter(self.yt.videos.values()))
        self.assertEqual(v["status"]["privacyStatus"], "private")
        self.assertTrue(v["status"]["publishAt"].endswith("Z"))
        self.assertEqual(y.load(A)["state"], "planli")
        self.hear("direkt paylaş")                                              # saat soylenmediyse model uyduramaz
        self.pack_()
        self.assertIn("saatini net duyamadım", self.call("direct", when=t.strftime("%Y-%m-%d %H:%M").replace(" 18:", " 09:")))

    def test_yetki_dosyaya_kanala_gorunurluge_bagli(self):
        self.hear("direkt paylaş")
        real = y.start
        seen = {}

        def spy(p, privacy, shown, direct=False):
            seen.update(p=p, privacy=privacy, shown=shown, direct=direct)
            return real(p, privacy, shown, direct)
        with mock.patch.object(y, "start", spy):
            self.call("direct")
        y.wait()
        self.assertEqual(seen["shown"], y.fp({**seen["p"]}))
        self.assertEqual((seen["p"]["channel_id"], seen["privacy"]), (A, "public"))
        p = y.load(A)
        Path(p["file"]).write_bytes(b"degisti" * 5000)                          # ayni yetki degisen dosyada kullanilamaz
        self.assertIn("değişmiş", y.start({**p, "state": "onizleme", "id": ""}, "public", seen["shown"], direct=True))


class Otomatik(Yayin):
    """Kabul 3: otomatik yayin kanal basina, varsayilan kapali; acikken yayin amacli uretim kalite kontrolunden sonra yuklenir; kapatmak baslamamisi durdurur."""
    def setUp(self):
        super().setUp()
        p = mock.patch.object(y, "AUTO_DELAY", 0.3)
        p.start()
        self.addCleanup(p.stop)

    def test_varsayilan_kapali_soru_sorulur(self):
        self.assertFalse(y.auto_on(A))
        self.assertIn("paylaşayım mı", y.offer(A))
        time.sleep(0.5)
        self.assertEqual(self.uploads(), 0)

    def test_acmak_icin_acik_soz(self):
        self.hear("otomatik olsa güzel olurdu")
        self.assertIn("ayar değişmedi", self.call("auto_on"))
        self.assertFalse(y.auto_on(A))
        self.hear(" Otomatik yayını aç")
        self.assertIn("AÇIK", self.call("auto_on"))
        self.assertTrue(y.auto_on(A))
        self.assertFalse(y.auto_on(B))                                           # kanal basina

    def test_acikken_yayin_amacli_uretim_sormadan_yuklenir(self):
        proje.update(A, auto_publish=True)
        r = y.offer(A)
        self.assertIn("Otomatik yayın açık", r)
        self.assertIsNone(onay._pending)
        time.sleep(0.6)
        y.wait()
        self.assertEqual((self.uploads(), proje.uploads(A)[0]["how"]), (1, "doğrudan"))

    def test_acikken_taslak_yuklemez(self):
        proje.update(A, auto_publish=True)
        self.assertIn("Taslak", y.offer(A, "taslak"))
        time.sleep(0.6)
        self.assertEqual(self.uploads(), 0)

    def test_kapatmak_baslamamis_yuklemeyi_durdurur(self):
        proje.update(A, auto_publish=True)
        y.offer(A)
        self.assertIn("durdurdum", self.call("auto_off"))
        time.sleep(0.6)
        y.wait(1)
        self.assertEqual((self.uploads(), y.load(A)["state"]), (0, "onizleme"))

    def test_beyan_belirsizse_otomatik_degil_soru(self):
        proje.update(A, auto_publish=True, topic="uzay haberleri")
        self.res["topic"]["label"] = "uzay haberleri"
        y.prepare(A, self.res)
        self.assertIn("çocuklara özel mi", y.offer(A))
        time.sleep(0.5)
        self.assertEqual(self.uploads(), 0)

    def test_ses_komutu_taslak_derse_yayin_sayilmaz(self):
        from studio import voice
        proje.update(A, auto_publish=True)
        self.hear("Bu kanala bir taslak hazırla")
        with mock.patch.object(pipeline.STUDIO, "daily_async", return_value="ok") as d:
            voice.kanal_uret(amac="yayin")
        self.assertEqual(d.call_args[0][1], "taslak")


class Soz(unittest.TestCase):
    def test_duyulan_karar(self):
        for t in ("Paylaş", "paylaşabilirsin", "Evet", "Evet, yayınla", "Onaylıyorum", "onaylıyorum yayınla", "tamam paylaş", "ONAYLIYORUM", "hayır başlık öyle değildi ama neyse, paylaş"):
            self.assertEqual(y.decision(t), "public", t)
        for t in ("Özel yükle", "özel olarak paylaş", "bunu özel yükleyelim"):
            self.assertEqual(y.decision(t), "private", t)
        self.assertEqual(y.decision("liste dışı yükle"), "unlisted")
        for t in ("", "Beğendim", "tamam", "güzel olmuş", "paylaşma", "yayınlama", "onaylıyorum ama dur", "Onaylamıyorum", "özel yükleme", "taslak olarak kalsın, paylaşma",
                  "evet önizlet"):
            self.assertEqual(y.decision(t), "", t)
        self.assertEqual(y.decision("paylaş. yok yok özel yükle"), "private")         # son acik soz

    def test_dogrudan_ve_ayar_sozleri(self):
        n = y._n
        for t in ("Al bu videoyu direkt kanalda paylaş", "hemen yayınla", "doğrudan yükle", "paylaş direkt"):
            self.assertTrue(y._DIRECT.search(n(t)), t)
        for t in ("paylaş", "beğendim", "direkt söyle"):
            self.assertFalse(y._DIRECT.search(n(t)), t)
        self.assertTrue(y._AUTO_ON.search(n("Otomatik yayını aç")))
        self.assertFalse(y._AUTO_ON.search(n("otomatik yayını kapat")))
        self.assertTrue(y._FILL.search(n("eski videolardaki eksik alanları doldur")))
        self.assertEqual((y.heard_privacy("liste dışı olsun"), y.heard_privacy("özel paylaş"), y.heard_privacy("paylaş")), ("unlisted", "private", "public"))


class Baglama(Yayin):
    """Kabul 4: kanal degisince hedef degismez/yanlis kanala yuklenmez; yetki dosya+kanal+ayara bagli."""
    def approve(self, words="Paylaş"):
        y.offer(A)
        self.hear(words)

    def test_kanal_degisirse_yuklemez_yeni_hedefi_gosterir(self):
        self.approve()
        proje.switch(B)
        r = self.call("publish")
        for x in ("YÜKLEMEDİM", "aktif kanal artık Garage Reset", "gta6quick kanalı için hazırlandı", "Yeni hedef Garage Reset"):
            self.assertIn(x, r)
        self.assertEqual(self.uploads(), 0)
        self.assertIsNone(onay._pending)
        proje.switch(A)
        self.hear("Paylaş")
        self.assertIn("paylaşayım mı?", self.call("publish"))                    # geri donunce eski yetki gecmez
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

    def test_dosya_degisirse_yetki_duser(self):
        self.approve()
        Path(self.p["file"]).write_bytes(b"baska video" * 1000)
        r = self.call("publish")
        self.assertIn("değişmiş", r)
        self.assertIn("paylaşayım mı?", r)
        self.assertEqual(self.uploads(), 0)

    def test_baslik_degisince_guncel_bilgi_ve_yeni_yetki(self):
        self.approve()
        old = y.load(A)["asked"]
        r = self.call("edit", title="Yeni başlık GTA 6")
        self.assertIn("Yeni başlık GTA 6", r)
        self.assertNotEqual(y.load(A)["asked"], old)
        self.assertIn("YÜKLENMEDİ", self.call("publish"))                       # onceki soz yeni baslik icin gecmez
        self.hear("Paylaş")
        self.call("publish")
        y.wait()
        self.assertEqual(self.yt.meta[0][1]["snippet"]["title"], "Yeni başlık GTA 6")

    def test_dugme_ekrandaki_pakete_bagli(self):
        y.offer(A)
        shown = y.load(A)["asked"]
        self.call("edit", title="GTA 6 başka")
        y.click("publish", shown)
        self.assertEqual(self.uploads(), 0)
        y.click("private", y.load(A)["asked"])
        y.wait()
        self.assertEqual((self.uploads(), next(iter(self.yt.videos.values()))["status"]["privacyStatus"]), (1, "private"))

    def test_engelli_kaynak_yuklenmez(self):
        src = self.res["shorts"][0]["sources"][0]["path"]
        kaynak.set_block(src, "Fox News görüntüsü")
        y.prepare(A, self.res)
        self.assertIn("Fox News", y.offer(A))
        self.assertIsNone(onay._pending)

    def test_beyan_belirsizse_tek_soru_cevap_hatirlanir(self):
        proje.update(A, topic="uzay haberleri")
        self.res["topic"]["label"] = "uzay haberleri"
        y.prepare(A, self.res)
        self.assertIn("çocuklara özel mi", y.offer(A))
        self.assertIsNone(onay._pending)
        self.assertIn("yapay", self.call("edit", kids=False))
        self.assertIn("paylaşayım mı?", self.call("edit", synthetic=False))
        self.assertEqual(y.prepare(A, self.res)["kids"], False)


class Yukleme(Yayin):
    """Kabul 5-6: kesinti/yeniden deneme cift yukleme yapmaz; kapak/gorunurluk gercek durumu soylenir."""
    def go(self, words="Paylaş"):
        if y.load(A).get("state") != "onay":
            y.offer(A)
        self.hear(words)
        r = self.call("publish")
        y.wait()
        return r

    def test_kesilen_yukleme_kaldigi_yerden_tek_video(self):
        self.yt.drop = 1
        self.go()
        self.assertEqual((self.uploads(), len(self.yt.videos)), (1, 1))
        self.assertEqual(y.load(A)["state"], "yayinda")

    def test_tamamen_kopan_yukleme_sonra_durumu_sorup_surer(self):
        self.yt.drop = 99
        self.go()
        self.assertEqual(y.load(A)["state"], "sorun")
        self.assertEqual((self.uploads(), len(self.yt.videos)), (1, 0))
        self.yt.drop = 0
        self.go()
        self.assertEqual((self.uploads(), len(self.yt.videos)), (1, 1))        # yeni oturum ACILMADI
        self.assertEqual(y.load(A)["state"], "yayinda")

    def test_ayni_video_iki_kez_yuklenmez(self):
        self.go()
        self.assertIn("yayınlandı", self.call("publish"))
        y.prepare(A, self.res)
        self.go()
        self.assertEqual((self.uploads(), len(self.yt.videos), len(proje.uploads(A))), (1, 1, 1))
        self.assertTrue(any("ikinci kez yüklemedim" in s for s in self.said))

    def test_yeniden_acilista_yarim_yukleme_ayni_yetkiyle_surer(self):
        y.offer(A)
        p = y.load(A)
        y._save({**p, "state": "yukleniyor", "shown": y.fp(p), "want": "public"})
        onay._pending = None                                                     # uygulama kapandi: bellekteki bekleyen soru gitti
        with mock.patch.object(y, "_threads", []):
            self.assertIn("yarıda kalmış", self.call("status"))
        self.hear("paylaş")
        self.assertIn("yükleniyor", self.call("publish"))
        y.wait()
        self.assertEqual((self.uploads(), y.load(A)["state"]), (1, "yayinda"))

    def test_gorunurluk_uygulanamazsa_gercek_durum(self):
        self.yt.refuse_public = True
        self.go()
        self.assertTrue(any("uygulanamadı. Gerçek durum: özel" in s for s in self.said), self.said)
        self.assertEqual((y.load(A)["state"], proje.uploads(A)[0]["privacy"], proje.uploads(A)[0]["wanted"]), ("sorun", "private", "public"))
        self.assertFalse(any("yayınlandı" in s for s in self.said))

    def test_isleme_uzarsa_isleniyor_denir_kapak_sonra_sessiz(self):
        self.yt.processing, self.yt.upload_status = "processing", "uploaded"
        with mock.patch.object(y, "NOTIFY_WAIT", 0.1):
            y.offer(A)
            self.hear("Paylaş")
            self.call("publish")
            for _ in range(100):
                if any("işleniyor" in s for s in self.said):
                    break
                time.sleep(0.02)
            self.assertTrue(any(s.startswith("YouTube'a yüklendi, işleniyor") and "kapak işleme bitince uygulanacak" in s.lower() for s in self.said), self.said)
            self.assertEqual(self.yt.covers, [])
            v = next(iter(self.yt.videos.values()))
            v["processingDetails"]["processingStatus"], v["status"]["uploadStatus"] = "succeeded", "processed"
            y.wait()
        self.assertEqual(len(self.yt.covers), 1)
        self.assertEqual(y.load(A)["state"], "yayinda")
        self.assertEqual(sum(1 for s in self.said if "youtube.com/shorts" in s), 1)       # ikinci bildirim yok
        self.assertEqual(proje.uploads(A)[0]["cover"], "uygulandı")

    def test_kapak_uygulanamazsa_dogru_bildirilir(self):
        self.yt.refuse_cover = True
        self.go()
        msg = next(s for s in self.said if "youtube.com/shorts" in s)
        self.assertIn("Kapak uygulanamadı", msg)
        self.assertIn("proje klasöründe", msg)
        self.assertEqual((y.load(A)["state"], proje.uploads(A)[0]["cover"]), ("yayinda", "uygulanamadı"))
        self.assertTrue(Path(y.load(A)["cover"]).is_file())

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

    def test_ucretli_tanitim_alani_kabul_edilmezse(self):
        self.yt.reject_paid = True
        self.go()
        self.assertEqual(len(self.yt.videos), 1)
        self.assertTrue(any("Ücretli tanıtım beyanı" in s for s in self.said))

    def test_yetkisiz_hesapta_sebep_soylenir(self):
        d = yk._read()
        d["accounts"][A]["level"] = "okuma"
        yk._write(d)
        y.offer(A)
        self.hear("Paylaş")
        r = self.call("publish")
        self.assertIn("yeniden yetki", r)
        self.assertEqual(self.uploads(), 0)

    def test_yuklenirken_hazirlanan_yeni_paket_bozulmaz(self):
        gate = threading.Event()
        real = yk.upload_private

        def slow(*a, **k):
            gate.wait(5)
            return real(*a, **k)
        y.offer(A)
        self.hear("Paylaş")
        with mock.patch.object(yk, "upload_private", slow):
            self.call("publish")
            f2 = self.pack_()
            gate.set()
            y.wait()
        self.assertEqual((y.load(A)["file"], y.load(A)["state"], y.load(A)["id"]), (str(f2), "onizleme", ""))
        self.assertEqual(len(proje.uploads(A)), 1)


class Doldur(Yayin):
    def test_yetki_yoksa_dokunmaz_varsa_yalniz_bos_alan(self):
        self.yt.videos = {"old1old1old": {"id": "old1old1old", "snippet": {"title": "GTA 6 eski", "channelId": A, "description": "", "categoryId": "20"}, "status": {"privacyStatus": "public"}},
                          "old2old2old": {"id": "old2old2old", "snippet": {"title": "GTA 6 dolu", "channelId": A, "description": "Benim yazım", "tags": ["a"], "categoryId": "20"},
                                   "status": {"privacyStatus": "public"}}}
        self.assertIn("yetkisi kapalı", self.call("fill"))
        self.hear("bir şeyler yap")
        self.assertIn("ayar değişmedi", self.call("fill_on"))
        self.hear(" eski videolardaki eksik alanları doldur")
        self.assertIn("açıldı", self.call("fill_on"))
        with mock.patch("studio.llm.ask_json", lambda *a, **k: ({"aciklama": "GTA 6'dan eski bir an. Sen ne düşünüyorsun?", "etiketler": ["GTA6", "oyun"]}, "g")):
            r = self.call("fill")
        self.assertIn("1 videonun boş alanını doldurdum", r)
        self.assertEqual(self.yt.videos["old1old1old"]["snippet"]["description"], "GTA 6'dan eski bir an. Sen ne düşünüyorsun?")
        self.assertEqual(self.yt.videos["old2old2old"]["snippet"]["description"], "Benim yazım")                 # dolu alana dokunulmaz
        self.assertEqual(self.yt.videos["old2old2old"]["snippet"]["tags"], ["a"])
        log = json.loads((proje.folder(A) / "gecmis" / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual([(x["id"], x["ok"]) for x in log], [("old1old1old", True)])


class Paket(Yayin):
    def test_metin_etiket_kredi_baslik(self):
        p = self.p
        self.assertEqual(p["hashtags"][:2], ["#Shorts", "#GTA6"])
        self.assertNotIn("#GTA5", p["hashtags"])
        for x in ("nvRanger & Co.", "https://www.youtube.com/watch?v=WnDKdykVMNs", "Creative Commons", "kısaltıldı", "#GTA6"):
            self.assertIn(x, p["description"])
        self.assertEqual((p["lang"], p["category"], p["kids"], p["privacy"], p["channel"]), ("tr", "20", False, "public", "gta6quick"))
        self.assertIn("GTA 6", p["title"])
        q, err = y.edit(p, description="Kısa yeni açıklama")
        self.assertIn("nvRanger", q["description"])

    def test_baslik_secimi(self):
        sub = {"name": "GTA 6", "words": ["gta"], "num": "6"}
        self.assertEqual(y.pick_title(["Otoyolda dev ayı!", "GTA 6: Kamyondan inen hayvan ne yapacak?", "GTA 6'da ŞOK kutup ayısı saldırısı", "GTA 6 kutup ayısı otoyolda saldırıyor"],
                                      sub, "kutup ayısı saldırıyor"), "GTA 6: Kamyondan inen hayvan ne yapacak?")
        self.assertTrue(y.pick_title(["Otoyolda bir an"], sub, "").startswith("GTA 6: "))

    def test_paralel_hazirlik(self):
        gate = threading.Barrier(2, timeout=3)

        def w(*a, **k):
            gate.wait()                                                         # iki is ayni anda baslamazsa zaman asimi -> BrokenBarrierError
            return {"text": "Bir açıklama burada.", "tags": [], "title": "GTA 6 test", "titles": ["GTA 6 test"], "cover_text": ""}

        def c(*a, **k):
            gate.wait()
            return self.fake_covers(self.p["file"])
        with mock.patch.object(y, "_write", w), mock.patch.object(y, "covers", c):
            self.assertEqual(y.prepare(A, self.res)["title"], "GTA 6 test")

    def test_gemini_yoksa_da_hazirlanir(self):
        with mock.patch("studio.llm.ask_json", side_effect=RuntimeError):
            self.assertIn("GTA 6", y.prepare(A, self.res)["text"])

    def test_baglanirken_bekleyen_video_bilinir(self):
        self.assertIn("YAYINA HAZIR", proje.prompt_line())
        y._save({**y.load(A), "state": "yayinda"})
        self.assertNotIn("YAYINA HAZIR", proje.prompt_line())
        self.assertEqual(y._hashtags({"name": "GTA 6", "words": ["gta"], "num": "6"}, ["keşfet", "FYP", "oyun"], "tr"), ["#Shorts", "#GTA6", "#oyun"])

    def test_guvenlik_listeleri(self):
        import ajan
        self.assertIn("yt_yayin", onay.STRICT)
        self.assertNotIn("yt_yayin", ajan.SAFE_STEPS)
        import jarvis
        self.assertIn("direct", jarvis.YAYIN_KURALI)


class Kapak(unittest.TestCase):
    def test_kapak_adaylari_zirveden_once_ve_tasarim(self):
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
            self.assertFalse(r > 200 and g < 60 and b < 60, c)
        out = Path(kapak.design(Path(cs[0]), "Bu ne şimdi", d / "t.jpg"))
        im = Image.open(out)
        self.assertEqual(im.size, (1080, 1920))
        band = im.crop((0, 300, 1080, 480)).convert("RGB")
        self.assertGreater(sum(1 for p in band.getdata() if p[0] > 220 and p[1] > 190 and p[2] < 120), 2000)     # sari yazi var


@unittest.skipIf(os.environ.get("JARVIS_TEST_GUI") == "0", "GUI kapali")
class Ekran(Yayin):
    def tearDown(self):
        import gc
        from studio import ui, ui_yayin
        y.wait(5)
        ui_yayin._open = ui._open = None
        gc.collect()
        super().tearDown()

    def test_ekran_tek_dugme_kazara_tiklama_sayilmaz(self):
        import tkinter as tk
        from studio import ui_yayin
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("ekran yok")
        root.geometry("+6000+6000")
        try:
            y.offer(A)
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
            for x in ("Hedef kanal: gta6quick", "herkese açık paylaşayım mı?", "nvRanger", "Çocuklara özel: hayır", "Otomatik yayın (bu kanal): kapalı"):
                self.assertIn(x, t)
            w.buttons["publish"].invoke()                                     # pencere yeni acildi: sayilmaz
            self.assertEqual(self.uploads(), 0)
            w.t_shown = 0
            w.vars["title"].set("Ekranda değişen GTA 6 başlığı")
            w.buttons["publish"].invoke()                                     # once degisiklik uygulanir, yuklemez
            self.assertEqual((self.uploads(), y.load(A)["title"]), (0, "Ekranda değişen GTA 6 başlığı"))
            w.refresh()
            self.assertFalse(any(b.cget("takefocus") not in (0, "0") for b in w.buttons.values()))
            w.t_shown = 0
            w.buttons["publish"].invoke()                                     # tek tiklama = yetki (ikinci ekran yok)
            y.wait()
            self.assertEqual((self.uploads(), self.yt.meta[0][1]["snippet"]["title"]), (1, "Ekranda değişen GTA 6 başlığı"))
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
