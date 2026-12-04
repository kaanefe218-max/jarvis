"""JARVIS CORE REBUILD (2026-11-27) testleri: baglam penceresi, is defteri + gercek dogrulama, arastirma bildirimi,
niyet kapisi (selamda is yok), dosya araci (yol cozme/okuma/son degisenler), rakip kanal (sahte yt-dlp), tekrar korumasi,
kaybolmayan bildirim. Gercek %APPDATA%, ses, ag KULLANILMAZ."""
import os as _os
import tempfile as _tf

_TMP = _tf.mkdtemp(prefix="jarvis_core_")
_os.environ["JARVIS_BELLEK_DB"] = _os.path.join(_TMP, "b.db")
_os.environ["JARVIS_BELLEK_PENDING"] = _os.path.join(_TMP, "p.json")
_os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
_os.environ.setdefault("JARVIS_LOG_FILE", _os.path.join(_TMP, "j.log"))
_os.environ.setdefault("JARVIS_PCLOG_FILE", _os.path.join(_TMP, "pc.jsonl"))
_os.environ.setdefault("JARVIS_PERF_FILE", _os.path.join(_TMP, "perf.jsonl"))
_os.environ.setdefault("JARVIS_SETTINGS_FILE", _os.path.join(_TMP, "a.json"))
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_TMP, "yt.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_TMP, "kanallar"))
_os.environ.setdefault("JARVIS_NO_SOUND", "1")

import json  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bellek  # noqa: E402
import isdefteri  # noqa: E402
import niyet  # noqa: E402


def _fresh_db():
    bellek.close()
    bellek.DB_PATH = Path(_TMP) / f"b{time.time_ns()}.db"
    isdefteri._ready = False


class IsDefteri(unittest.TestCase):
    def setUp(self):
        _fresh_db()
        self.d = Path(_tf.mkdtemp(prefix="isd_", dir=_TMP))

    def test_dogrulanmis_tamamlandi(self):
        f = self.d / "rapor.md"
        f.write_text("# Rapor\n" + "içerik " * 50, encoding="utf-8")
        jid = isdefteri.start("rapor", "asmr rakipleri")
        v = isdefteri.finish(jid, [str(f)], [{"title": "A", "url": "https://a.example/x"}, {"title": "kötü", "url": "javascript:1"}])
        self.assertTrue(v["ok"])
        r = isdefteri.get(jid)
        self.assertEqual(r["status"], "tamamlandi")
        self.assertEqual(r["verified"], 1)
        self.assertEqual(len(r["sources"]), 1)                       # yalniz gercek http(s) kaynak kaydedilir
        self.assertEqual([h["s"] for h in r["history"]], ["calisiyor", "dogrulaniyor", "tamamlandi"])

    def test_dosya_yoksa_tamamlandi_denmez(self):
        jid = isdefteri.start("rapor", "x")
        v = isdefteri.finish(jid, [str(self.d / "yok.md")])
        self.assertFalse(v["ok"])
        r = isdefteri.get(jid)
        self.assertEqual(r["status"], "basarisiz")
        self.assertIn("dosya/klasör yok", r["error"])
        jid2 = isdefteri.start("rapor", "y")
        self.assertFalse(isdefteri.finish(jid2, [])["ok"])            # cikti yoksa da tamamlanmis sayilmaz
        bos = self.d / "bos.md"
        bos.write_text("", encoding="utf-8")
        self.assertFalse(isdefteri.finish(isdefteri.start("rapor", "z"), [str(bos)])["ok"])

    def test_bozuk_video_dogrulanmaz(self):
        v = self.d / "video.mp4"
        v.write_bytes(b"\x00" * 20000)
        self.assertFalse(isdefteri.verify_artifact(str(v), 10_000)["ok"])
        v.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 20000)
        self.assertTrue(isdefteri.verify_artifact(str(v), 10_000)["ok"])

    def test_yeniden_baslatmada_yarida_kaldi_ve_tekrar_calismaz(self):
        jid = isdefteri.start("rakip", "car restoration")
        isdefteri._ready = False                                   # yeni surec benzetimi
        self.assertEqual(isdefteri.get(jid)["status"], "yarida_kaldi")
        self.assertIn("yarıda kaldı", isdefteri.job_history("last"))

    def test_profil_ve_arama_gercek_yolu_tasir(self):
        f = self.d / "2026-11-27_14-46 - restorasyon ve ASMR.md"
        f.write_text("# Başlık\nÖzet satırı " * 30, encoding="utf-8")
        jid = isdefteri.start("rapor", "restorasyon ve ASMR içerikleri")
        isdefteri.finish(jid, [str(f)])
        self.assertIn(str(f), isdefteri.prompt_text())
        self.assertIn("job_history", isdefteri.prompt_text())
        self.assertEqual(isdefteri.find("raporu")[0]["id"], jid)    # adinda 'rapor' gecmese de tur ile bulunur
        self.assertEqual(isdefteri.find("asmr raporu")[0]["id"], jid)
        out = isdefteri.job_history("read", query="rapor")
        self.assertIn("DOSYA İÇERİĞİ", out)
        self.assertIn("Özet satırı", out)

    def test_kayit_yoksa_durust(self):
        self.assertIn("Kayıtlı iş yok", isdefteri.job_history("list"))
        self.assertIn("uydurma", isdefteri.job_history("read", query="hiç olmayan konu"))


class ArastirmaBildirimi(unittest.TestCase):
    def setUp(self):
        _fresh_db()
        import panel_arac
        import arastirma
        from studio.pipeline import STUDIO
        self.pa, self.ar, self.st = panel_arac, arastirma, STUDIO
        self.got, self.done = [], threading.Event()
        self.old = STUDIO.notifier
        STUDIO.notifier = lambda m: (self.got.append(m), self.done.set())

    def tearDown(self):
        self.st.notifier = self.old

    def test_rapor_mesaji_gercek_dosya_adini_tasir(self):
        f = Path(_tf.mkdtemp(dir=_TMP)) / "2026-11-27 - konu.md"
        f.write_text("# Konu\n" + "bulgu " * 100, encoding="utf-8")
        rep = {"markdown": "x", "path": str(f), "model": "m",
               "sources": [{"title": f"K{i}", "uri": f"https://k{i}.example"} for i in range(5)]}
        with mock.patch.object(self.ar, "report", return_value=rep):
            out = self.pa.research_start("konu", report=True)
            self.assertIn("BİTMEDİ", out)                            # baslatma cevabi 'bitti' sayilamaz
            self.assertTrue(self.done.wait(5))
        self.assertIn(f.name, self.got[0])
        self.assertIn("doğrulandı", self.got[0])
        self.assertIn("5 gerçek web kaynağı", self.got[0])
        j = isdefteri.recent(1)[0]
        self.assertEqual((j["status"], j["artifacts"]), ("tamamlandi", [str(f)]))

    def test_dosya_yazilmadiysa_kaydettim_denmez(self):
        rep = {"markdown": "x", "path": str(Path(_TMP) / "olmayan.md"), "model": "m", "sources": []}
        with mock.patch.object(self.ar, "report", return_value=rep):
            self.pa.research_start("konu iki", report=True)
            self.assertTrue(self.done.wait(5))
        self.assertIn("doğrulanamadı", self.got[0])
        self.assertNotIn("hazır ve diskte", self.got[0])
        self.assertEqual(isdefteri.recent(1)[0]["status"], "basarisiz")

    def test_hata_deftere_yazilir(self):
        with mock.patch.object(self.ar, "search", side_effect=RuntimeError("çöktü")):
            self.pa.research_start("hata konusu")
            self.assertTrue(self.done.wait(5))
        self.assertEqual(isdefteri.recent(1)[0]["status"], "basarisiz")


class NiyetKapisi(unittest.TestCase):
    def test_siniflama(self):
        c = niyet.classify
        self.assertEqual(c("Merhaba Jarvis, nasılsın?"), "selam")
        self.assertEqual(c("selam kanka naber"), "selam")
        self.assertEqual(c("Test ediyorum, sesimi duyuyor musun?"), "selam")
        self.assertNotEqual(c("merhaba, bana ASMR hakkında rapor hazırla"), "selam")
        self.assertEqual(c("raporu aç ve özetle"), "dosya")
        self.assertEqual(c("nerede kalmıştık, devam et"), "devam")
        self.assertEqual(c(""), "belirsiz")

    def test_selamda_is_araci_engellenir(self):
        with mock.patch.object(niyet, "last_user_text", return_value="Merhaba Jarvis"):
            self.assertIn("ÇALIŞTIRILMADI", niyet.gate("studio_yt", {}))
            self.assertIn("ÇALIŞTIRILMADI", niyet.gate("camera_on", {}))
            self.assertIsNone(niyet.gate("memory_search", {"query": "x"}))
        with mock.patch.object(niyet, "last_user_text", return_value=""):      # transkript yoksa engelleme (emin degil)
            self.assertIsNone(niyet.gate("studio_yt", {}))
        with mock.patch.object(niyet, "last_user_text", return_value="merhaba, YouTube için konu öner"):
            self.assertIsNone(niyet.gate("studio_yt", {}))

    def test_araclar_run_kapidan_gecer(self):
        import araclar
        with mock.patch.object(niyet, "last_user_text", return_value="selam"),                 mock.patch.object(araclar, "LIVE", True), mock.patch.dict(araclar.HANDLERS, {"research_start": lambda **k: "BASLADI"}):
            self.assertIn("ÇALIŞTIRILMADI", araclar.run("research_start", {"query": "x"}))
        with mock.patch.object(niyet, "last_user_text", return_value="selam"),                 mock.patch.dict(araclar.HANDLERS, {"research_start": lambda **k: "BASLADI"}):
            self.assertEqual(araclar.run("research_start", {"query": "x"}), "BASLADI")     # canli yol disinda (ajan/panel) kapi yok


class TekrarKorumasi(unittest.TestCase):
    def test_dongu_durur(self):
        import araclar
        araclar._calls.clear()
        cnt = iter(range(100))
        with mock.patch.object(araclar, "LIVE", True), mock.patch.object(niyet, "last_user_text", return_value=""),                 mock.patch.dict(araclar.HANDLERS, {"t_arac": lambda **k: "ok", "t_ilerleyen": lambda **k: f"durum {next(cnt)}"}):
            outs = [araclar.run("t_arac", {"a": 1}) for _ in range(5)]
            self.assertEqual(outs[:3], ["ok"] * 3)
            self.assertIn("ÇALIŞTIRILMADI", outs[3])
            self.assertEqual(araclar.run("t_arac", {"a": 2}), "ok")     # farkli arguman serbest
            prog = [araclar.run("t_ilerleyen", {}) for _ in range(6)]   # sonucu degisen (ilerleyen) is engellenmez
            self.assertFalse(any("ÇALIŞTIRILMADI" in x for x in prog))
        araclar._calls.clear()
        with mock.patch.dict(araclar.HANDLERS, {"t_arac": lambda **k: "ok"}):
            self.assertEqual([araclar.run("t_arac", {"a": 1}) for _ in range(6)], ["ok"] * 6)    # canli yol disi

    def test_hata_basarisiz_diye_doner(self):
        import router

        def boom(**_):
            raise RuntimeError("patladı")
        out = router.dispatch("x", {}, {"x": boom})
        self.assertTrue(out.startswith("BAŞARISIZ"))


class DosyaAraci(unittest.TestCase):
    def setUp(self):
        import pc
        self.pc = pc
        self.d = Path(_tf.mkdtemp(prefix="dosya_", dir=_TMP))
        (self.d / "JARVIS Araştırma").mkdir()
        self.rep = self.d / "JARVIS Araştırma" / "2026-11-27 - konu.md"
        self.rep.write_text("# Rapor\nGerçek içerik.", encoding="utf-8")
        (self.d / "not.txt").write_text("not içeriği", encoding="utf-8")
        self.g = mock.patch.object(pc, "_guard", return_value=None)
        self.g.start()

    def tearDown(self):
        self.g.stop()

    def test_listele_sonra_bosluksuz_adla_ac(self):
        out = self.pc.files_tool("list_dir", path=str(self.d))
        self.assertIn("JARVIS Araştırma/", out)
        self.assertEqual(Path(self.pc._resolve_target("JarvisAraştırma")), self.d / "JARVIS Araştırma")
        out = self.pc.files_tool("list_dir", path="JarvisAraştırma")
        self.assertIn("konu.md", out)
        out = self.pc.files_tool("read", index=1)
        self.assertIn("Gerçek içerik.", out)
        self.assertIn(str(self.rep), out)

    def test_ada_gore_oku_ve_yok_ise_basarisiz(self):
        self.pc.files_tool("list_dir", path=str(self.d))
        self.assertIn("not içeriği", self.pc.files_tool("read", name="not.txt"))
        self.assertIn("BAŞARISIZ", self.pc.files_tool("list_dir", path=str(self.d / "YokBoyle")))
        self.assertIn("BAŞARISIZ", self.pc.files_tool("read", path=str(self.d / "yok.md")))

    def test_klasor_yolu_ve_dosya_adi_ayri_verilince_okur(self):
        """Gercek sesli testte bulundu: 'O dosyada ne yaziyor?' -> model read(path=<klasor>, name='deneme.txt')
        gonderdi, arac 'bir klasor; list_dir kullan' deyip 3 kez reddetti."""
        out = self.pc.files_tool("read", path=str(self.d / "JARVIS Araştırma"), name="2026-11-27 - konu.md")
        self.assertIn("Gerçek içerik.", out)
        out = self.pc.files_tool("read", path=str(self.d), name="not")            # uzantisiz bulanik ad
        self.assertIn("not içeriği", out)
        self.assertIn("BAŞARISIZ", self.pc.files_tool("read", path=str(self.d), name="yok.md"))

    def test_son_degisenler(self):
        out = self.pc.files_tool("recent", path=str(self.d), minutes=5)
        self.assertIn(str(self.rep), out)
        self.assertEqual(self.pc.LAST_FIND[0] in (str(self.rep), str(self.d / "not.txt")), True)


class DosyaOlusturmaTamYol(unittest.TestCase):
    """Canli testte bulunan hata: model create_file adina TAM YOL koydu -> masaustune 'CUsers...txt' acildi, yol uyduruldu."""

    def setUp(self):
        import shutil
        import pc
        self.pc, self.sh = pc, shutil
        self.home = Path(_tf.mkdtemp(prefix="jarvis_core_pc_", dir=str(Path.home())))
        self.desk = self.home / "Masaustu"
        self.desk.mkdir()
        self._c = pc._csidl_path
        pc._csidl_path = lambda c: self.desk if c == 0x10 else None
        self.g = mock.patch.object(pc, "_guard", return_value=None)
        self.g.start()

    def tearDown(self):
        self.g.stop()
        self.pc._csidl_path = self._c
        self.sh.rmtree(self.home, ignore_errors=True)

    def test_tam_yollu_ad_dogru_klasore_yazilir(self):
        out = self.pc.files_tool("create_folder", name="Jarvis test")
        self.assertIn(str(self.desk / "Jarvis test"), out)                  # cevap GERCEK tam yolu tasir
        full = str(self.desk / "JarvisTest" / "deneme.txt")                   # model boslugu yutmus
        out = self.pc.files_tool("create_file", name=full, text="merhaba dünya")
        f = self.desk / "Jarvis test" / "deneme.txt"
        self.assertTrue(f.is_file(), out)
        self.assertIn(str(f), out)
        self.assertIn("doğruladım", out)
        self.assertEqual([x.name for x in self.desk.iterdir()], ["Jarvis test"])      # masaustune cop dosya yok

    def test_yer_adi_ve_alt_klasor(self):
        self.pc.files_tool("create_folder", name="Rapor Klasörü")
        out = self.pc.files_tool("create_file", name="not.txt", path="masaüstü/rapor klasoru", text="x")
        self.assertTrue((self.desk / "Rapor Klasörü" / "not.txt").is_file(), out)
        out = self.pc.files_tool("create_file", name="Yok Klasör/a.txt", text="x")
        self.assertIn("BAŞARISIZ", out)


class RakipKanal(unittest.TestCase):
    def setUp(self):
        _fresh_db()
        import rakip
        import arastirma
        self.r = rakip
        self.out = Path(_tf.mkdtemp(dir=_TMP))
        self.p = mock.patch.object(arastirma, "report_dir", return_value=self.out)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_gercek_veri_ve_erisilemeyen_acikca(self):
        chans = [{"name": f"Kanal{i}", "id": f"UC{i}", "url": f"https://www.youtube.com/channel/UC{i}", "from_video": ""}
                 for i in range(4)]

        def latest(ch):
            if ch["id"] == "UC1":
                return {**ch, "ok": False, "why": "HTTP 429"}
            return {**ch, "ok": True, "video_title": "Rusty pliers", "video_url": "https://www.youtube.com/watch?v=" + ch["id"],
                    "views": 12345, "date": "2026-11-20", "subs": 50000}
        with mock.patch.object(self.r, "search_channels", return_value=chans), mock.patch.object(self.r, "channel_latest", side_effect=latest):
            jid = isdefteri.start("rakip", "car restoration")
            msg = self.r.run_job("car restoration", 3, jid)
        self.assertIn("12.345 izlenme", msg)
        self.assertIn("Erişilemeyen: Kanal1", msg)
        j = isdefteri.get(jid)
        self.assertEqual(j["status"], "tamamlandi")
        md = Path(j["artifacts"][0]).read_text(encoding="utf-8")
        self.assertIn("HTTP 429", md)
        self.assertEqual(md.count("| 12.345 |"), 3)

    def test_hic_veri_yoksa_rakam_yok(self):
        with mock.patch.object(self.r, "search_channels", return_value=[]):
            jid = isdefteri.start("rakip", "x y z")
            msg = self.r.run_job("x y z", 3, jid)
        self.assertIn("alınamadı", msg)
        self.assertEqual(isdefteri.get(jid)["status"], "basarisiz")


class BaglamPenceresi(unittest.TestCase):
    def test_esik_sabit_onekten_cok_buyuk(self):
        """Sistem talimati + arac tanimlari (sabit onek) sikistirma hedefinin cok altinda kalmali; yoksa konusma unutulur."""
        import araclar
        import jarvis
        import kamera
        chars = len(json.dumps(araclar.DECLARATIONS + kamera.DECLARATIONS + [araclar.WEB_DECLARATION], ensure_ascii=False))
        prefix_tok = (chars + len(jarvis.SYSTEM_PROMPT) + 2500) / 3.0           # olculen oran ~3,2 karakter/token
        trig = jarvis.DEFAULTS["context_trigger_tokens"]
        target = jarvis.DEFAULTS["context_target_tokens"]
        self.assertGreater(target - prefix_tok, 12000, f"onek ~{prefix_tok:.0f} token; konusmaya yer kalmiyor")
        self.assertGreater(trig, target)

    def test_kurallar_sirasi(self):
        import jarvis
        self.assertIn("job_history", jarvis.SYSTEM_PROMPT)
        self.assertTrue(jarvis.SYSTEM_PROMPT.rstrip().endswith(jarvis.REELS_RULE.strip()))

    def test_profil_is_defterini_icerir(self):
        import jarvis
        _fresh_db()
        f = Path(_tf.mkdtemp(dir=_TMP)) / "r.md"
        f.write_text("x" * 300, encoding="utf-8")
        isdefteri.finish(isdefteri.start("rapor", "deneme"), [str(f)])
        bellek.save("Kaan kahveyi sade içer", "preference")
        self.assertIn(str(f), jarvis.memory_prompt())


class KaybolmayanBildirim(unittest.TestCase):
    def test_oturum_yokken_bekletilir_sonra_soylenir(self):
        import queue
        import jarvis
        c = jarvis.Core(queue.Queue(), dict(jarvis.DEFAULTS))
        c.session, c._loop = None, None
        sent = []
        with mock.patch("asyncio.run_coroutine_threadsafe", side_effect=lambda coro, loop: (sent.append(coro), coro.close())):
            c.say_text("Rapor hazır: a.md")
            c.say_text("İkinci mesaj")
            self.assertEqual(sent, [])
            c.session = mock.MagicMock()
            c._loop = object()
            t0 = time.time()
            while len(sent) < 2 and time.time() - t0 < 6:
                time.sleep(0.1)
        self.assertEqual(len(sent), 2)
        txt = c.session.send_client_content.call_args_list[0].kwargs["turns"].parts[0].text
        self.assertIn("SİSTEM BİLDİRİMİ", txt)
        self.assertIn("a.md", txt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
