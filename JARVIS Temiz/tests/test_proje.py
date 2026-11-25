"""Kanal projeleri, envanter/taslak karsilastirma, kanal gorselleri, Studio ekrani (proje.py, yt_envanter.py, yt_ekran.py). Gercek ag/kanal/pencere YOK."""
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TD = tempfile.mkdtemp(prefix="jarvis_proje_")
for k, v in (("JARVIS_LOG_FILE", "j.log"), ("JARVIS_STUDIO_KAYNAK_FILE", "k.json"), ("JARVIS_YT_FILE", "y.dpapi"), ("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_SETTINGS_FILE", "a.json"),
             ("JARVIS_PCLOG_FILE", "l.jsonl"), ("JARVIS_PERF_FILE", "p.jsonl")):
    os.environ.setdefault(k, os.path.join(_TD, v))

import ekran  # noqa: E402
import onay  # noqa: E402
import proje  # noqa: E402
import yt_ekran  # noqa: E402
import yt_envanter as env  # noqa: E402
import yt_kanal as yk  # noqa: E402
from studio import kaynak, pipeline, voice  # noqa: E402

A, B = "UCaaaaaaaaaaaaaaaaaaaaaa", "UCbbbbbbbbbbbbbbbbbbbbbb"


def ch(cid, title, **kw):
    return {"id": cid, "title": title, "handle": "@" + title.lower().replace(" ", ""), "uploads": "UU" + cid[2:], "avatar": "https://yt3.ggpht.com/x", "banner": "", "count": 0, **kw}


class Temel(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="p_", dir=_TD))
        (self.d / "eski").mkdir()
        st = self.d / "y.dpapi"
        for p in (mock.patch.object(yk, "_store", lambda: st), mock.patch.dict(os.environ, {"JARVIS_PROJE_DIR": str(self.d / "kanallar"),
                  "JARVIS_ESKI_TASLAK": str(self.d / "eski"), "JARVIS_STUDIO_KAYNAK_FILE": str(self.d / "k.json")})):
            p.start()
            self.addCleanup(p.stop)
        yk._tok.update(access="", exp=0.0, cid=None)
        onay._pending = None
        pipeline.STUDIO.pid, pipeline.STUDIO._states = "", {}
        self.addCleanup(lambda: (setattr(pipeline.STUDIO, "pid", ""), pipeline.STUDIO._states.clear()))

    def two(self):
        raw = {"client_id": "c", "client_secret": "s", "active": A, "accounts": {
            A: {"refresh_token": "ra", "level": "tam", "channel": ch(A, "gta6quick")}, B: {"refresh_token": "rb", "level": "tam", "channel": ch(B, "Garage Reset")}}}
        yk._write(raw)
        proje.sync()

    def pack(self, base, name, titles, label="konu", **kw):
        d = Path(base) / name
        d.mkdir(parents=True)
        shorts = []
        for i, t in enumerate(titles, 1):
            f = d / f"short{i}.mp4"
            f.write_bytes(f"{name}-{i}".encode())
            shorts.append({"n": i, "title": t, "file": str(f), "ranges": [], "sources": [], "description": "d"})
        (d / "bes_shorts.json").write_text(json.dumps({"topic": {"label": label, "query": label}, "folder": str(d), "shorts": shorts, **kw}), encoding="utf-8")
        return d, [s["file"] for s in shorts]


class CokKanal(Temel):
    def test_eski_tek_hesap_tasinir_ve_yedeklenir(self):
        old = {"client_id": "c", "client_secret": "s", "refresh_token": "ra", "level": "tam", "channel": ch(A, "gta6quick"), "uploads": {f"{A}:h": {"id": "V"}}}
        yk._store().write_bytes(yk._dpapi(json.dumps(old).encode(), False))
        self.assertEqual((yk.active_id(), yk.level(), yk._load()["channel"]["title"]), (A, "tam", "gta6quick"))
        yk.set_active(A)
        self.assertTrue(yk._store().with_suffix(".tekkanal.yedek").is_file())
        self.assertEqual(yk._read()["accounts"][A]["refresh_token"], "ra")
        self.assertEqual(yk._read()["uploads"], {f"{A}:h": {"id": "V"}})

    def test_ikinci_kanal_ilkini_silmez_ve_jeton_karismaz(self):
        self.two()
        self.assertEqual({a["id"] for a in yk.accounts()}, {A, B})
        got = []

        def http(method, url, headers=None, data=None, timeout=20):
            got.append(data.decode())
            return 200, {}, json.dumps({"access_token": "AT-" + ("a" if "refresh_token=ra" in data.decode() else "b"), "expires_in": 3000}).encode()
        with mock.patch.object(yk, "_http", http):
            self.assertEqual(yk._access_token(), "AT-a")
            with yk.on_channel(B):
                self.assertEqual(yk._access_token(), "AT-b")
            self.assertEqual(yk._access_token(), "AT-a")            # onceki kanalin jetonu asla kullanilmaz

    def test_jeton_baska_kanala_aitse_reddedilir(self):
        self.two()
        yk._tok.update(access="at", exp=9e12, cid=A)
        with mock.patch.object(yk, "_http", return_value=(200, {}, json.dumps({"items": [{"id": B, "snippet": {"title": "Garage Reset"}}]}).encode())):
            self.assertIn("beklenen kanala değil", yk.channel(refresh=True)["error"])
        self.assertEqual(yk._load()["channel"]["id"], A)

    def test_klasor_kimlige_gore_ad_degisince_ayni(self):
        self.two()
        p = proje.folder(A)
        proje.update(A, topic="GTA 6")
        raw = yk._read()
        raw["accounts"][A]["channel"].update(title="Yeni Ad", handle="@yeni")
        yk._write(raw)
        self.assertEqual(proje.all_projects()[0]["title"], "Yeni Ad")
        self.assertEqual((proje.folder(A), proje.get(A)["topic"]), (p, "GTA 6"))
        self.assertTrue(all((p / s).is_dir() for s in proje.SUB))

    def test_sesli_gecis(self):
        self.two()
        self.assertEqual(proje.tool("switch", number=2), "Şu an Garage Reset için çalışıyoruz.")
        self.assertEqual((yk.active_id(), pipeline.STUDIO.pid), (B, B))
        self.assertIn("gta6quick için çalışıyoruz", proje.tool("switch", name="gta6quick'e"))
        self.assertIn("Garage Reset için", proje.tool("switch", name="ikinci kanal"))
        self.assertIn("3. yok", proje.tool("switch", number=3))
        self.assertIn("Hangi kanal", proje.tool("switch", name="Olmayan"))

    def test_belirsiz_ad_kisa_soru(self):
        self.two()
        raw = yk._read()
        raw["accounts"]["UCc2"] = {"channel": ch("UCc2", "Garage Tools")}
        yk._write(raw)
        self.assertIn("Hangisi", proje.tool("switch", name="garage"))

    def test_erisim_bilgisi_projeye_yazilmaz(self):
        self.two()
        proje.record_upload(A, __file__, "VID", "t")
        blob = b"".join(f.read_bytes() for f in proje.root().rglob("*") if f.is_file())
        for s in (b"refresh_token", b'"ra"', b"client_secret"):
            self.assertNotIn(s, blob)

    def test_kanal_degisirse_onay_gecersiz(self):
        self.two()
        with mock.patch.dict("araclar.HANDLERS", {"yt_video_yonet": mock.Mock(return_value="YAPILDI")}):
            onay.request("yt_video_yonet", {}, "?")
            onay.user_spoke("evet")
            proje.switch(B)
            self.assertIn("aktif kanal değişmiş", onay.confirm(True))

    def test_baska_projenin_videosu_yuklenmez(self):
        self.two()
        _d, fs = self.pack(proje.sub(B, "uretim"), "p", ["x"], channel_id=B)
        r = yk.upload_tool(path=fs[0])
        self.assertIn("'Garage Reset' projesine ait", r)
        self.assertIsNone(onay._pending)

    def test_onay_metni_hedefi_gosterir_ve_kanala_baglar(self):
        self.two()
        _d, fs = self.pack(proje.sub(A, "uretim"), "p", ["x"], channel_id=A)
        r = yk.upload_tool(path=fs[0], title="Başlık")
        for k in ("Başlık", "short1.mp4", "gta6quick", "ÖZEL"):
            self.assertIn(k, r)
        self.assertEqual(onay._pending["args"]["channel_id"], A)
        args = onay._pending["args"]
        proje.switch(B)
        self.assertIn("değişmiş", yk.upload_tool(**args, confirmed=True))

    def test_bagli_olmayan_projede_youtube_islemi_baska_kanala_gitmez(self):
        self.two()
        proje.ensure(ch("UCyerel", "Yerel"))
        self.assertIn("YouTube bağlantısı yok", proje.tool("switch", name="Yerel"))
        with mock.patch.object(yk, "_http", side_effect=AssertionError("ag")):
            self.assertIn("bağlı değil", yk.upload_tool(path=__file__))
            self.assertIn("ulaşamadım", env.text())


def item(vid, privacy="public", cid=A, **st):
    return {"id": vid, "snippet": {"title": "T " + vid, "channelId": cid, "publishedAt": "2026-11-2%dT10:00:00Z" % (len(vid) % 5), "thumbnails": {"high": {"url": "https://i.ytimg.com/h.jpg"}}},
            "status": {"privacyStatus": privacy, "uploadStatus": "processed", **st}, "statistics": {}}


class Envanter(Temel):
    def setUp(self):
        super().setUp()
        self.two()
        yk._tok.update(access="at", exp=9e12, cid=A)

    def api(self, items, pages=None, fail=None):
        ids = [i["id"] for i in items]
        pages = pages or [ids]

        def f(resource, params, base=""):
            if fail:
                return {"error": fail}
            if resource == "channels":
                return {"items": [{"id": yk.active_id(), "snippet": {"title": "gta6quick", "thumbnails": {"high": {"url": "https://yt3.ggpht.com/a"}}},
                                   "statistics": {"videoCount": str(len(ids))}, "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]}
            if resource == "playlistItems":
                k = int(params.get("pageToken") or 0)
                return {"items": [{"contentDetails": {"videoId": v}} for v in pages[k]], **({"nextPageToken": str(k + 1)} if k + 1 < len(pages) else {})}
            return {"items": [i for i in items if i["id"] in params["id"].split(",")]}
        return mock.patch.object(yk, "_get", f)

    def test_sayfalama_ve_durumlar(self):
        its = [item("pub"), item("unl1", "unlisted"), item("priv1", "private"), item("plan01", "private", publishAt="2027-01-01T15:00:00Z")]
        with self.api(its, pages=[["pub", "unl1"], ["priv1", "plan01"]]):
            r = env.fetch()
            t = env.text("youtube")
        self.assertEqual({v["id"]: v["state"] for v in r["videos"]}, {"pub": "public", "unl1": "unlisted", "priv1": "private", "plan01": "scheduled"})
        self.assertTrue(r["complete"])
        for k in ("4 yüklenmiş", "Herkese açık (1)", "Liste dışı (1)", "Özel (1)", "Planlanmış (1)", "01.2027"):
            self.assertIn(k, t)

    def test_yuklenmis_ama_yayinlanmamis_ayri_soylenir(self):
        with self.api([item("priv1", "private")]):
            self.assertIn("Hiçbiri herkese açık", env.text())

    def test_bos_kanal_taslak_dogrulanmis_yuklenmedi(self):
        self.pack(proje.sub(A, "uretim"), "p", ["Bir", "İki"], channel_id=A)
        with self.api([]):
            t = env.text()
            self.assertEqual({d["state"] for d in env.drafts(A, env.fetch())}, {"yuklenmedi"})
        self.assertIn("hiç video yok", t)
        self.assertIn("Yüklenmedi (2)", t)

    def test_eslesme_kayitli_kimlikle(self):
        _d, fs = self.pack(proje.sub(A, "uretim"), "p", ["Bir", "İki", "Üç"], channel_id=A)
        yk._job_set(f"{A}:{proje.file_hash(fs[0])}", id="vid1", path=fs[0])
        yk._job_set(f"{A}:{proje.file_hash(fs[1])}", loc="https://www.googleapis.com/upload/x", path=fs[1])
        with self.api([item("vid1", "private")]):
            s = {d["title"]: d["state"] for d in env.drafts(A, env.fetch())}
        self.assertEqual(s, {"Bir": "yuklendi", "İki": "yarim", "Üç": "yuklenmedi"})
        with self.api([]):                                      # YouTube'dan silinmis
            self.assertEqual(env.drafts(A, env.fetch())[0]["state"], "kanalda_yok")

    def test_yabanci_video_varsa_kayitsiz_taslak_dogrulanamadi(self):
        self.pack(proje.sub(A, "uretim"), "p", ["T x"], channel_id=A)
        with self.api([item("x")]):                             # ayni baslik bile eslesme sayilmaz
            t = env.text()
        self.assertIn("Yükleme durumu doğrulanamadı (1)", t)

    def test_tasinan_dosya_ozetle_taninir(self):
        _d, fs = self.pack(proje.sub(A, "uretim"), "p", ["Bir"], channel_id=A)
        yk._job_set(f"{A}:{proje.file_hash(fs[0])}", id="vid1", path="C:/eski/yol.mp4")
        with self.api([item("vid1")]):
            self.assertEqual(env.drafts(A, env.fetch())[0]["state"], "yuklendi")

    def test_baglanti_kesilince_son_senkron(self):
        with self.api([item("pub")]):
            env.fetch()
        with self.api([], fail="YouTube'a ulaşılamadı: URLError"):
            t = env.text()
        self.assertIn("Son başarılı senkronizasyon", t)
        self.assertIn("T pub", t)
        self.assertNotIn("Senkron: ", t)

    def test_hic_senkron_yoksa_uydurmaz(self):
        with self.api([], fail="x"):
            t = env.text()
        self.assertIn("hiç senkronize edilmemiş", t)
        self.assertNotIn("hiç video yok", t)

    def test_kanal_envanterleri_karismaz(self):
        with self.api([item("pub")]):
            env.fetch()
        proje.switch(B)
        yk._tok.update(access="at", exp=9e12, cid=B)
        with self.api([], fail="x"):
            self.assertNotIn("T pub", env.text())

    def test_bagsiz_eski_paketler_ayri_gosterilir(self):
        self.pack(self.d / "eski", "2026-11-24 - GTA", ["Eski"])
        with self.api([]):
            t = env.text()
        self.assertIn("hiçbir kanala bağlanmamış 1 eski paket", t)
        self.assertIn("doğrulanamadı", t)


class EskiPaketler(Temel):
    def test_yalniz_dogrulanan_baglanir_dosya_tasinmaz(self):
        self.two()
        d1, f1 = self.pack(self.d / "eski", "yuklenmis", ["a"])
        d2, _f = self.pack(self.d / "eski", "bilinmeyen", ["b"])
        d3, _f = self.pack(self.d / "eski", "damgali", ["c"], channel_id=B)
        yk._job_set(f"{A}:{proje.file_hash(f1[0])}", id="v1")
        self.assertEqual((proje.adopt(A), proje.adopt(B)), (1, 1))
        self.assertEqual([Path(p["folder"]).name for p in proje.packages(A)], ["yuklenmis"])
        self.assertEqual([Path(p["folder"]).name for p in proje.packages(B)], ["damgali"])
        self.assertEqual([Path(p["folder"]).name for p in proje.unbound()], ["bilinmeyen"])
        self.assertTrue(Path(f1[0]).is_file() and d2.is_dir() and d3.is_dir())
        self.assertEqual(proje.owner(f1[0]), A)

    def test_kullanici_soyleyince_baglanir(self):
        self.two()
        self.pack(self.d / "eski", "2026 - pense", ["a"])
        self.assertIn("Hangi paketi", proje.tool("link"))
        self.assertIn("bağladım", proje.tool("link", name="pense"))
        self.assertEqual(proje.get(A)["links"][0]["how"], "kullanıcı söyledi")


class Uretim(Temel):
    def setUp(self):
        super().setUp()
        self.two()

    def fake_run(self, gate=None):
        def run(topic, refs, sources, count, folder, progress=None, lang="", done=None):
            folder.mkdir(parents=True, exist_ok=True)
            if gate:
                gate.wait(10)
            shorts = []
            for n in range(1, 6):
                f = folder / f"short{n}.mp4"
                f.write_bytes(b"v%d" % n)
                shorts.append({"n": n, "title": f"{topic['label']} {n}", "file": str(f), "ranges": [{"s": 1.0, "e": 2.0}], "sources": [{"path": "s.mp4"}], "duration": 9})
            return {"v": 1, "topic": topic, "folder": str(folder), "shorts": shorts, "unavailable": [], "moments": [{"t0": 1.5, "t1": 4.0}], "refs": [], "lang": lang}
        return run

    def produce(self, gate=None, say="Kanal için"):
        from studio import bes, bul, yt_ara
        for p in (mock.patch.object(yt_ara, "search", return_value=([], {})), mock.patch.object(yt_ara, "add_transcripts"),
                  mock.patch.object(kaynak, "usable", return_value=[{"kind": "user", "path": __file__, "title": "x"}]),
                  mock.patch.object(bul, "restoration_topic", return_value=True), mock.patch.object(bes, "run", self.fake_run(gate))):
            p.start()
            self.addCleanup(p.stop)
        return voice.kanal_uret()

    def wait(self):
        for _ in range(200):
            if not pipeline.STUDIO.busy:
                return
            time.sleep(0.05)
        self.fail("is bitmedi")

    def test_konu_bilinmiyorsa_sorar(self):
        proje.switch(B)                                                  # gta6quick adi konuyu soyler; bu kanal soylemez
        self.assertIn("konusu ne", voice.kanal_uret())

    def test_is_surerken_kanal_degisse_de_cikti_baslangic_projesine(self):
        proje.update(B, topic="far parlatma", language="tr")
        proje.switch(B)
        gate, said = threading.Event(), []
        with mock.patch.object(pipeline.STUDIO, "notifier", said.append):
            self.assertIn("Garage Reset kanalı: ", self.produce(gate))
            time.sleep(0.3)
            self.assertEqual(proje.jobs(B)[-1]["state"], "sürüyor")
            self.assertIn("gta6quick için", proje.switch(A))
            self.assertIsNone(pipeline.STUDIO.bes_result)                     # yeni projenin ekraninda digerinin isi yok
            gate.set()
            self.wait()
            time.sleep(0.1)
        self.assertEqual(proje.packages(A), [])
        pk = proje.packages(B)
        self.assertEqual(len(pk[0]["drafts"]), 5)
        self.assertTrue(Path(pk[0]["folder"]).is_relative_to(proje.folder(B)))
        self.assertEqual(pk[0]["channel_id"], B)
        self.assertEqual(proje.jobs(B)[-1]["state"], "bitti")
        self.assertTrue(said[-1].startswith("Garage Reset kanalı için:") and "Hangisini beğendin?" in said[-1], said)
        ar = [json.loads(f.read_text(encoding="utf-8")) for f in (proje.folder(B) / "arastirma").glob("2*.json")]
        self.assertTrue(any(a["moments"] == [{"t0": 1.5, "t1": 4.0}] for a in ar))
        # ucuncu taslak: aktif projenin grubu
        with mock.patch("os.startfile", create=True) as op:
            self.assertIn("gta6quick projesinde 3. taslak yok", voice.studio_yt_open(3))
            proje.switch(B)
            self.assertIn("Garage Reset projesinin 3. Shorts", voice.studio_yt_open(3))
        self.assertEqual(Path(op.call_args[0][0]).name, "short3.mp4")

    def test_yeniden_acilista_geri_gelir_ve_yarim_is_gorunur(self):
        proje.update(B, topic="far parlatma")
        proje.switch(B)
        self.produce()
        self.wait()
        time.sleep(0.1)
        proje.record_upload(B, proje.packages(B)[0]["drafts"][0]["file"], "VIDX", "Yüklenen")
        jid = proje.job_start(B, "Shorts üretimi", "jant")
        proje.job_set(B, jid, stage="Short 2/5 (%40)")
        pipeline.STUDIO.pid, pipeline.STUDIO._states = "", {}                  # uygulama kapandi
        with mock.patch.object(proje, "OTURUM", "baska-oturum"):
            pipeline.STUDIO.restore_project()
            t = proje.tool("status")
        self.assertEqual((pipeline.STUDIO.pid, len(pipeline.STUDIO.bes_result["shorts"])), (B, 5))
        for k in ("yarım kaldı", "jant", "Short 2/5", "Yüklenen", "5 video"):
            self.assertIn(k, t)
        self.assertEqual([p["title"] for p in proje.all_projects()], ["gta6quick", "Garage Reset"])

    def test_yuklenen_anlar_tekrarlanmaz(self):
        _d, fs = self.pack(proje.sub(A, "uretim"), "p", ["x"], channel_id=A)
        j = json.loads((_d / "bes_shorts.json").read_text(encoding="utf-8"))
        j["shorts"][0].update(ranges=[{"s": 3, "e": 5}], sources=[{"path": "k.mp4"}])
        (_d / "bes_shorts.json").write_text(json.dumps(j), encoding="utf-8")
        self.assertEqual(proje.used_ranges(A), {})
        proje.record_upload(A, fs[0], "V", "x")
        self.assertEqual(proje.used_ranges(A), {"k.mp4": [(3, 5)]})

    def test_kaynaklar_projeye_ayrilir_engelli_kullanilmaz(self):
        fs = []
        for n in "xyz":
            f = self.d / f"{n}.mp4"
            f.write_bytes(b"0")
            fs.append(str(f))
        kaynak.add_user([fs[0]], A)
        kaynak.add_user([fs[1]], B)
        kaynak.add_user([fs[2]])
        kaynak.set_block(fs[2], "üçüncü taraf")
        self.assertEqual([e["path"] for e in kaynak.usable(A)], [fs[0]])
        self.assertEqual(len(kaynak.usable()), 3)

    def test_turkce_kanal_basligi(self):
        from studio import bes
        self.assertIn("Öncesi", bes.make_title("hikaye", "headlight restoration", [], lang="Türkçe"))
        self.assertIn("Before", bes.make_title("hikaye", "headlight restoration", []))


class Gorsel(Temel):
    def png(self):
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGBA", (88, 88), (120, 0, 200, 255)).save(b, "PNG")
        return b.getvalue()

    def test_profil_gorsel_girdisi_olarak_gemini_ye_gider(self):
        self.two()
        seen = {}

        def look(jpeg, prompt, **_k):
            seen.update(j=jpeg, p=prompt)
            return True, "Mor zeminde C6."
        with mock.patch.object(yk, "channel", return_value=ch(A, "gta6quick")), mock.patch("urllib.request.urlopen", return_value=io.BytesIO(self.png())), \
                mock.patch.object(ekran, "look", look), mock.patch("anahtarlar.get", return_value=""):
            r = env.visual("profil")
        self.assertTrue(seen["j"].startswith(b"\xff\xd8"))
        self.assertIn("profil", seen["p"])
        self.assertIn("Mor zeminde C6", r)
        self.assertTrue((proje.folder(A) / "gorseller" / "profil.jpg").is_file())

    def test_gorsel_alinamazsa_sebep(self):
        self.two()
        with mock.patch.object(yk, "channel", return_value=ch(A, "g", avatar="")):
            self.assertIn("adres vermedi", env.visual("profil"))
        with mock.patch.object(yk, "channel", return_value=ch(A, "g")):
            self.assertIn("banner yüklü değil", env.visual("banner"))
            with mock.patch("urllib.request.urlopen", side_effect=OSError()):
                r = env.visual("profil")
        self.assertIn("indirilemedi", r)
        self.assertIn("Studio", r)

    def test_yalniz_google_gorsel_sunuculari(self):
        for u in ("http://yt3.ggpht.com/a", "https://evil.com/a.jpg", "https://ggpht.com.evil.com/a", "file:///c:/x"):
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("ag")):
                self.assertEqual(env.download(u)[0], b"")
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b"<html>")):
            self.assertIn("geçerli bir görsel değil", env.download("https://i.ytimg.com/a")[1])

    def test_hata_nedeni_kota_ile_yogun_karismaz(self):
        self.assertIn("yoğun", ekran._why(["m: 503 UNAVAILABLE", "m2: 404 not_found"]))
        self.assertNotIn("kota", ekran._why(["m: 503 UNAVAILABLE"]))
        self.assertIn("kotası dolmuş", ekran._why(["m: 429 RESOURCE_EXHAUSTED"]))


class StudioEkrani(Temel):
    W = {"hwnd": 5, "title": "Kanal içeriği - YouTube Studio - Google Chrome", "exe": "chrome", "pid": 1, "iconic": False}

    def setUp(self):
        super().setUp()
        self.two()
        import pc
        self.pc = pc
        for p in (mock.patch("router.pc_enabled", return_value=True), mock.patch("router.screen_enabled", return_value=True), mock.patch("router.log_action"),
                  mock.patch("anahtarlar.get", return_value=""), mock.patch.object(yt_ekran, "capture", return_value=b"jpg"), mock.patch.object(yt_ekran.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)

    def seen(self, *replies):
        it = iter(replies)
        return mock.patch.object(ekran, "look", lambda *a, **k: (True, json.dumps(next(it))))

    def test_son_video_yoksa_soyler_icerik_acar(self):
        with mock.patch.object(env, "fetch", return_value={"videos": [], "complete": True}), mock.patch.object(yt_ekran.webbrowser, "open", return_value=True) as op, \
                mock.patch.object(yt_ekran, "find_window", return_value=self.W), mock.patch.object(self.pc, "list_windows", return_value=[]), mock.patch.object(self.pc, "_focus", return_value=True):
            r = yt_ekran.tool("open", page="duzenle", number=1)
        self.assertIn("yüklenmiş video yok", r)
        self.assertEqual(op.call_args[0][0], f"https://studio.youtube.com/channel/{A}/videos/upload")

    def test_son_video_duzenleme_ekrani(self):
        with mock.patch.object(env, "fetch", return_value={"videos": [{"id": "VIDEOID1234", "title": "Son", "state": "private"}]}), \
                mock.patch.object(yt_ekran.webbrowser, "open", return_value=True) as op, mock.patch.object(yt_ekran, "find_window", return_value=self.W), \
                mock.patch.object(self.pc, "list_windows", return_value=[]), mock.patch.object(self.pc, "_focus", return_value=True):
            r = yt_ekran.tool("open", page="duzenle", number=1)
        self.assertEqual(op.call_args[0][0], "https://studio.youtube.com/video/VIDEOID1234/edit")
        self.assertIn("özel", r)

    def test_pencere_gorulmezse_actim_demez(self):
        with mock.patch.object(yt_ekran.webbrowser, "open", return_value=True), mock.patch.object(yt_ekran, "find_window", return_value=None), \
                mock.patch.object(self.pc, "list_windows", return_value=[]), mock.patch.object(yt_ekran, "WAIT", 0.0):
            self.assertIn("göremedim", yt_ekran.tool("open"))

    def test_ekranda_baska_kanal_uyarir(self):
        with mock.patch.object(yt_ekran, "find_window", return_value=self.W), self.seen({"studio": True, "kanal": "Başka", "ozet": "içerik"}):
            self.assertIn("DİKKAT", yt_ekran.tool("look"))
        with mock.patch.object(yt_ekran, "find_window", return_value=self.W), self.seen({"studio": True, "kanal": "gta6quick", "ozet": "içerik"}):
            self.assertIn("Ekrandaki kanal doğru", yt_ekran.tool("look"))
        with mock.patch.object(yt_ekran, "find_window", return_value=self.W), self.seen({"studio": False, "giris": True}):
            self.assertIn("girişi sen", yt_ekran.tool("look"))

    def click(self, target, *replies, confirmed=False, at=5):
        with mock.patch.object(yt_ekran, "find_window", return_value=self.W), self.seen(*replies), mock.patch("win32gui.GetWindowRect", return_value=(0, 0, 1000, 1000)), \
                mock.patch.object(self.pc, "_focus", return_value=True), mock.patch.object(self.pc, "_window_at", return_value={"hwnd": at}), \
                mock.patch.object(self.pc, "_set_cursor") as cur, mock.patch.object(self.pc, "_mouse_event") as me:
            return yt_ekran.tool("click", target=target, confirmed=confirmed), cur, me

    OK = {"studio": True, "kanal": "gta6quick", "ozet": "içerik"}
    BOX = {"bulundu": True, "yazi": "Shorts", "kutu": [100, 200, 140, 300]}

    def test_guvenli_tiklama_sonra_kontrol(self):
        r, cur, me = self.click("Shorts", self.OK, self.BOX, {"studio": True, "ozet": "Shorts sekmesi açıldı"})
        self.assertEqual((cur.call_args[0], me.call_count), ((250, 120), 2))
        self.assertIn("Shorts sekmesi açıldı", r)

    def test_yanlis_kanal_ya_da_pencere_tiklanmaz(self):
        r, _c, me = self.click("Shorts", {**self.OK, "kanal": "Başka"})
        self.assertIn("Yanlış kanalda", r)
        self.assertFalse(me.called)
        r, _c, me = self.click("Shorts", self.OK, self.BOX, at=99)
        self.assertIn("başka bir pencere", r)
        self.assertFalse(me.called)

    def test_riskli_dugme_onay_ister_ve_yasak_hic_tiklanmaz(self):
        r, _c, me = self.click("Yayınla", self.OK, {**self.BOX, "yazi": "Yayınla"})
        self.assertIn("ONAY GEREKİYOR", r)
        self.assertFalse(me.called)
        self.assertIn("yt_studio", onay.STRICT)
        # kullanici masum soylese de ekrandaki gercek yazi belirleyicidir
        r, _c, me = self.click("mavi düğme", self.OK, {**self.BOX, "yazi": "Kalıcı olarak sil"})
        self.assertIn("ONAY GEREKİYOR", r)
        self.assertFalse(me.called)
        self.assertIn("tıklamıyorum", yt_ekran.tool("click", target="Ödeme ayarları"))

    def test_ekrandaki_yazi_komut_degildir(self):
        self.assertIn("VERIDIR", yt_ekran.PROMPT)
        self.assertIn("VERIDIR", env.PROMPT)


class AracBaglantisi(unittest.TestCase):
    def test_araclar_ve_kural(self):
        import araclar
        import jarvis
        for n in ("yt_gorsel", "yt_envanter", "yt_proje", "yt_studio", "kanal_uret"):
            self.assertIn(n, araclar.HANDLERS)
            self.assertEqual(sum(d["name"] == n for d in araclar.DECLARATIONS), 1)
        self.assertIn("yt_gorsel", jarvis.KANAL_KURALI)
        import ajan
        self.assertFalse({"yt_studio", "yt_proje", "kanal_uret", "yt_gorsel", "yt_envanter"} & set(ajan.SAFE_STEPS))

    def test_studio_klavye_fare_modele_onay_atlatamaz(self):
        import araclar
        with mock.patch.dict(araclar.HANDLERS, {"yt_studio": lambda **k: str(sorted(k))}):
            self.assertNotIn("confirmed", araclar.run("yt_studio", {"action": "click", "confirmed": True}))


if __name__ == "__main__":
    unittest.main()
