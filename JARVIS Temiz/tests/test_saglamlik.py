"""Dayaniklilik: tek kopya, hata kancalari, donen kayit, bozuk dosya/veritabani kurtarma, koruyucu baslatici."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import json
import logging
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_saglamlik_test_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
             ("JARVIS_SETTINGS_FILE", "ayar.json"), ("JARVIS_LOG_FILE", "j.log")):
    os.environ.setdefault(k, os.path.join(_TD, v))
os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
os.environ["JARVIS_BASLATICI_LOG"] = os.path.join(_TD, "baslatici.log")

import saglamlik  # noqa: E402


def tmpdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="t_", dir=_TD))


class TekKopya(unittest.TestCase):
    def test_ikinci_kopya_reddedilir(self):
        ad = "Local\\JARVIS_test_" + uuid.uuid4().hex
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_COKLU", None)
            self.assertTrue(saglamlik.tek_kopya(ad))
            self.assertFalse(saglamlik.tek_kopya(ad))

    def test_coklu_izni_ile_hep_true(self):
        with mock.patch.dict(os.environ, {"JARVIS_COKLU": "1"}):
            ad = "Local\\JARVIS_test_" + uuid.uuid4().hex
            self.assertTrue(saglamlik.tek_kopya(ad))
            self.assertTrue(saglamlik.tek_kopya(ad))


class HataKancalari(unittest.TestCase):
    def setUp(self):
        saglamlik._last.clear()
        self._eski = (sys.excepthook, threading.excepthook)

    def tearDown(self):
        sys.excepthook, threading.excepthook = self._eski

    def test_is_parcacigi_hatasi_kayda_yazilir_ve_surec_yasar(self):
        saglamlik.kancalari_kur()
        with self.assertLogs("jarvis.saglamlik", level="ERROR") as cm:
            t = threading.Thread(target=lambda: 1 / 0, name="deneme-parcasi")
            t.start()
            t.join()
        self.assertIn("deneme-parcasi", cm.output[0])
        self.assertIn("ZeroDivisionError", "\n".join(cm.output))

    def test_ayni_hata_seli_bastirilir(self):
        saglamlik.kancalari_kur()
        onceki = saglamlik.istatistik()["bastirilan"]
        with self.assertLogs("jarvis.saglamlik", level="ERROR") as cm:
            for _ in range(20):
                saglamlik.rapor("tick", ValueError("ayni"))
        self.assertEqual(len(cm.records), 1)
        self.assertEqual(saglamlik.istatistik()["bastirilan"] - onceki, 19)

    def test_farkli_hatalar_ayri_kaydedilir(self):
        with self.assertLogs("jarvis.saglamlik", level="ERROR") as cm:
            saglamlik.rapor("tick", ValueError("a"))
            saglamlik.rapor("tick", KeyError("b"))
        self.assertEqual(len(cm.records), 2)

    def test_tk_geri_cagri_hatasi_yakalanir(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk yok")
        root.geometry("+6000+0")
        try:
            saglamlik.kancalari_kur(root)
            with self.assertLogs("jarvis.saglamlik", level="ERROR") as cm:
                root.after(1, lambda: 1 / 0)
                root.after(30, root.quit)
                root.mainloop()
            self.assertIn("tk", cm.output[0])
        finally:
            root.destroy()

    def test_keyboardinterrupt_kaydedilmez(self):
        with self.assertNoLogs("jarvis.saglamlik", level="ERROR"):
            saglamlik.rapor("ana", KeyboardInterrupt())


class KayitDosyasi(unittest.TestCase):
    def test_donen_kayit_sinirli_kalir(self):
        d = tmpdir()
        h = saglamlik.log_isleyici(d / "j.log", max_bytes=5_000, backups=2)
        lg = logging.getLogger("jarvis.test_donen")
        lg.setLevel(logging.INFO)
        lg.addHandler(h)
        try:
            for i in range(2000):
                lg.info("satir %d %s", i, "x" * 60)
        finally:
            lg.removeHandler(h)
            h.close()
        dosyalar = sorted(p.name for p in d.iterdir())
        self.assertEqual(dosyalar, ["j.log", "j.log.1", "j.log.2"])
        self.assertLessEqual(sum(p.stat().st_size for p in d.iterdir()), 3 * 5_200)


class BozukDosya(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir()
        self.yedek_koku = tmpdir()
        self.env = mock.patch.dict(os.environ, {"JARVIS_YEDEK_DIR": str(self.yedek_koku)})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_saglam_ve_eksik_dosya(self):
        p = self.d / "a.json"
        self.assertEqual(saglamlik.oku_json(p, {"v": 1}), {"v": 1})            # yok -> varsayilan
        saglamlik.yaz_json(p, {"x": [1, 2], "ş": "ğ"})
        self.assertEqual(saglamlik.oku_json(p, {}), {"x": [1, 2], "ş": "ğ"})
        self.assertEqual([f.name for f in self.d.iterdir()], ["a.json"])        # gecici dosya kalmadi

    def test_bozuk_json_karantinaya_alinir_varsayilan_doner(self):
        p = self.d / "ayarlar.json"
        p.write_text('{"voice": "Pu', encoding="utf-8")                          # yarim yazilmis
        self.assertEqual(saglamlik.oku_json(p, {"v": 0}), {"v": 0})
        self.assertFalse(p.exists())
        self.assertEqual(len(list(self.d.glob("ayarlar.json.bozuk-*"))), 1)     # veri silinmedi

    def test_bozuk_json_son_yedekten_geri_yuklenir(self):
        (self.yedek_koku / "2026-11-17").mkdir()
        (self.yedek_koku / "2026-11-17" / "ayarlar.json").write_text('{"voice": "Kore"}', encoding="utf-8")
        (self.yedek_koku / "2026-11-18").mkdir()
        (self.yedek_koku / "2026-11-18" / "ayarlar.json").write_text('{"voice": "Puck"}', encoding="utf-8")
        p = self.d / "ayarlar.json"
        p.write_bytes(b"\x00\x00\xff bozuk")
        self.assertEqual(saglamlik.oku_json(p, {}), {"voice": "Puck"})          # en yeni yedek
        self.assertTrue(p.exists())

    def test_gecici_okuma_hatasi_dosyayi_karantinaya_almaz(self):
        p = self.d / "n.json"
        saglamlik.yaz_json(p, {"a": 1})
        gercek = Path.read_text
        sayac = {"n": 0}

        def titrek(self_, *a, **k):
            sayac["n"] += 1
            if sayac["n"] == 1:
                raise PermissionError("baska surec kilitledi")
            return gercek(self_, *a, **k)
        with mock.patch.object(Path, "read_text", titrek):
            self.assertEqual(saglamlik.oku_json(p, {}), {"a": 1})
        self.assertEqual(list(self.d.glob("*.bozuk-*")), [])

    def test_kalici_okuma_hatasi_varsayilan_doner_dosya_yerinde_kalir(self):
        p = self.d / "k.json"
        saglamlik.yaz_json(p, {"a": 1})
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("kilit")):
            self.assertEqual(saglamlik.oku_json(p, {"v": 9}), {"v": 9})
        self.assertTrue(p.exists())

    def test_eski_karantina_dosyalari_sinirlanir(self):
        p = self.d / "q.json"
        for i in range(6):
            p.write_text("{bozuk", encoding="utf-8")
            saglamlik.karantina(p)
            time.sleep(1.05)                      # damga saniye cozunurlukludur
        self.assertLessEqual(len(list(self.d.glob("q.json.bozuk-*"))), saglamlik.KEEP_BAD)

    def test_ayar_yardimcilari_bozuk_dosyada_cokmez(self):
        import router
        eski = router.SETTINGS
        router.SETTINGS = self.d / "ayarlar.json"
        try:
            router.SETTINGS.write_text("{{{", encoding="utf-8")
            self.assertEqual(router.setting_get("voice", "Charon"), "Charon")
            router.setting_set("voice", "Puck")                                   # bozuk dosya kenara alindi, yenisi yazildi
            self.assertEqual(router.setting_get("voice"), "Puck")
        finally:
            router.SETTINGS = eski

    def test_notlar_ve_hafiza_bozuk_dosyada_cokmez(self):
        import hafiza
        import notlar
        eskiN, eskiH = notlar.DATA_FILE, hafiza.FILE
        notlar.DATA_FILE, hafiza.FILE = self.d / "notlar.json", self.d / "hafiza.json"
        try:
            notlar.DATA_FILE.write_text("]]]", encoding="utf-8")
            hafiza.FILE.write_text("not json", encoding="utf-8")
            self.assertEqual(notlar._load()["notes"], [])
            self.assertEqual(hafiza._load(), [])
        finally:
            notlar.DATA_FILE, hafiza.FILE = eskiN, eskiH


class BellekKurtarma(unittest.TestCase):
    def setUp(self):
        import bellek
        self.bellek = bellek
        self.d = tmpdir()
        self.yedek_koku = tmpdir()
        self.env = mock.patch.dict(os.environ, {"JARVIS_YEDEK_DIR": str(self.yedek_koku)})
        self.env.start()
        self.db = self.d / "bellek.db"
        self.patch = mock.patch.object(bellek, "DB_PATH", self.db)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.env.stop()

    def _iyi_db(self, path: Path, text: str):
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE mem (id INTEGER PRIMARY KEY, text TEXT)")
        c.execute("INSERT INTO mem (text) VALUES (?)", (text,))
        c.commit()
        c.close()

    def test_bozuk_veritabani_yedekten_geri_yuklenir(self):
        gun = self.yedek_koku / "2026-11-18"
        gun.mkdir()
        self._iyi_db(gun / "bellek.db", "mavi rengi sever")
        self.db.write_bytes(b"SQLite format 3\x00" + b"\xde\xad" * 400)
        c = self.bellek._open_checked()
        try:
            self.assertEqual(c.execute("SELECT text FROM mem").fetchone()[0], "mavi rengi sever")
        finally:
            c.close()
        self.assertEqual(len(list(self.d.glob("bellek.db.bozuk-*"))), 1)

    def test_yedek_yoksa_temiz_veritabani_ile_baslar(self):
        self.db.write_bytes(b"bu sqlite degil" * 100)
        c = self.bellek._open_checked()
        try:
            c.execute("CREATE TABLE x (a)")                  # yazilabilir, saglam
            c.execute("INSERT INTO x VALUES (1)")
            c.commit()
        finally:
            c.close()
        self.assertEqual(len(list(self.d.glob("bellek.db.bozuk-*"))), 1)

    def test_saglam_veritabani_dokunulmaz(self):
        self._iyi_db(self.db, "kayit")
        c = self.bellek._open_checked()
        try:
            self.assertEqual(c.execute("SELECT text FROM mem").fetchone()[0], "kayit")
        finally:
            c.close()
        self.assertEqual(list(self.d.glob("*.bozuk-*")), [])

    def test_hem_db_hem_yedek_bozuksa_yine_calisir(self):
        gun = self.yedek_koku / "2026-11-18"
        gun.mkdir()
        (gun / "bellek.db").write_bytes(b"yedek de bozuk" * 50)
        self.db.write_bytes(b"x" * 300)
        c = self.bellek._open_checked()
        try:
            c.execute("CREATE TABLE y (a)")
        finally:
            c.close()


class CekirdekDayaniklilik(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jarvis
        cls.jarvis = jarvis

    def test_mikrofon_yoksa_cokmez_durum_bildirir_ve_durdurulabilir(self):
        import asyncio
        import queue as q
        import pyaudio
        jarvis = self.jarvis

        core = jarvis.Core(q.Queue(), dict(jarvis.DEFAULTS))
        core.key = "sahte-anahtar"
        denemeler = []

        class YokPA:
            def open(self, **kw):
                denemeler.append(1)
                if len(denemeler) >= 3:               # 3. denemeden sonra kullanici kapatsin
                    core.stop_flag.set()
                raise OSError("Invalid input device (no default output device)")

            def terminate(self):
                pass

        gercek_uyku = asyncio.sleep

        async def hizli(_s, *a, **k):
            return await gercek_uyku(0.02)

        with mock.patch.object(pyaudio, "PyAudio", YokPA), mock.patch("asyncio.sleep", hizli):
            asyncio.run(asyncio.wait_for(core._main(), 20))             # istisna firlatmadan donmeli
        self.assertGreaterEqual(len(denemeler), 3)                     # birakmadi, tekrar denedi
        olaylar = []
        while not core.events.empty():
            olaylar.append(core.events.get_nowait())
        self.assertIn(("status", "MİKROFON YOK"), olaylar)
        self.assertTrue(any(k == "text" and "Mikrofon bulunamadı" in v[1] for k, v in olaylar if k == "text"))

    def _sahte_app(self, run_fn):
        import queue as q
        from types import SimpleNamespace
        core = SimpleNamespace(run=run_fn, stop_flag=threading.Event())
        return SimpleNamespace(core=core, events=q.Queue())

    def test_cekirdek_coker_ise_otomatik_yeniden_baslar(self):
        calls = []

        def run(key):
            calls.append(key)
            if len(calls) < 3:
                raise RuntimeError("beklenmedik kopma")
        app = self._sahte_app(run)
        with mock.patch("time.sleep", lambda s: None):
            self.jarvis.App._run_core(app, "k")
        self.assertEqual(calls, ["k", "k", "k"])
        olaylar = []
        while not app.events.empty():
            olaylar.append(app.events.get_nowait())
        self.assertEqual([o for o in olaylar if o[0] == "status"], [("status", "YENİDEN BAĞLANIYOR")] * 2)
        self.assertFalse([o for o in olaylar if o[0] == "fatal"])

    def test_anahtar_hatasinda_yeniden_denemez_fatal_bildirir(self):
        calls = []

        def run(key):
            calls.append(1)
            raise RuntimeError("API key not valid")
        app = self._sahte_app(run)
        with mock.patch("time.sleep", lambda s: None):
            self.jarvis.App._run_core(app, "k")
        self.assertEqual(len(calls), 1)
        self.assertEqual(app.events.get_nowait()[0], "fatal")

    def test_kapatma_istenmisse_yeniden_denemez(self):
        calls = []

        def run(key):
            calls.append(1)
            app.core.stop_flag.set()
            raise RuntimeError("kapanirken hata")
        app = self._sahte_app(run)
        with mock.patch("time.sleep", lambda s: None):
            self.jarvis.App._run_core(app, "k")
        self.assertEqual(len(calls), 1)

    def test_tick_hata_verse_de_dongu_devam_eder(self):
        import tkinter
        from types import SimpleNamespace
        zamanlanan = []
        app = SimpleNamespace(tk=tkinter, tick=lambda: None, root=SimpleNamespace(after=lambda ms, fn: zamanlanan.append(ms)))
        app._tick_body = mock.Mock(side_effect=RuntimeError("cizim patladi"))
        with self.assertLogs("jarvis.saglamlik", level="ERROR"):
            saglamlik._last.clear()
            self.jarvis.App.tick(app)
        self.assertEqual(zamanlanan, [100])                               # donmadi: bir sonraki kare planlandi
        for _ in range(60):                                                # surekli hata: yavasla ama DURMA
            self.jarvis.App.tick(app)
        self.assertEqual(zamanlanan[-1], 1000)
        app._tick_body = mock.Mock(return_value=33)                       # duzelince normale doner
        self.jarvis.App.tick(app)
        self.assertEqual(zamanlanan[-1], 33)
        self.assertEqual(app._tick_fails, 0)

    def test_tick_kapanista_planlamayi_atlar(self):
        from types import SimpleNamespace
        app = SimpleNamespace(tick=lambda: None, root=SimpleNamespace(after=mock.Mock()))
        app._tick_body = mock.Mock(return_value=None)                     # quit sonrasi None
        self.jarvis.App.tick(app)
        app.root.after.assert_not_called()


class KoruyucuBaslatici(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import baslat
        cls.baslat = baslat
        cls.d = tmpdir()

    def _betik(self, kodlar):
        """Her calistirmada siradaki cikis kodunu dondurur."""
        sayac = self.d / f"sayac_{uuid.uuid4().hex}.txt"
        betik = self.d / f"cocuk_{uuid.uuid4().hex}.py"
        betik.write_text(
            "import sys\nfrom pathlib import Path\n"
            f"p = Path(r'{sayac}')\nn = int(p.read_text()) if p.exists() else 0\np.write_text(str(n + 1))\n"
            f"kodlar = {list(kodlar)!r}\nsys.exit(kodlar[min(n, len(kodlar) - 1)])\n", encoding="utf-8")
        return betik, sayac

    def _calistir(self, kodlar, **kw):
        betik, sayac = self._betik(kodlar)
        beklemeler = []
        sonuc = self.baslat.denetle(komut_fn=lambda: [sys.executable, str(betik)], bekle=beklemeler.append, **kw)
        return sonuc, int(sayac.read_text()), beklemeler

    def test_normal_kapanista_yeniden_baslatmaz(self):
        sonuc, n, bekle = self._calistir([0])
        self.assertEqual((sonuc, n, bekle), ("normal", 1, []))

    def test_coktuktan_sonra_yeniden_baslatir_normal_kapaninca_durur(self):
        sonuc, n, bekle = self._calistir([1, 3221225477, 0])        # 0xC0000005 = erisim ihlali (yerel cokme)
        self.assertEqual(sonuc, "normal")
        self.assertEqual(n, 3)
        self.assertEqual(bekle, [2, 5])                              # artan bekleme

    def test_surekli_cokerse_birakir(self):
        sonuc, n, bekle = self._calistir([1])
        self.assertEqual(sonuc, "cokme-dongusu")
        self.assertEqual(n, self.baslat.MAX_CRASHES)
        self.assertEqual(len(bekle), self.baslat.MAX_CRASHES - 1)

    def test_seyrek_cokmeler_dongu_sayilmaz(self):
        saat = iter(range(0, 10_000, 1000))                          # her cokme 1000 sn arayla -> pencere disi
        betik, sayac = self._betik([1, 1, 1, 1, 1, 1, 0])
        sonuc = self.baslat.denetle(komut_fn=lambda: [sys.executable, str(betik)], bekle=lambda s: None,
                                    simdi=lambda: next(saat))
        self.assertEqual(sonuc, "normal")
        self.assertEqual(int(sayac.read_text()), 7)

    def test_bat_dosyasi_koruyucuyu_aciyor(self):
        bat = Path(ROOT, "JARVIS.bat").read_text(encoding="utf-8", errors="ignore")
        self.assertIn("baslat.py", bat)
        self.assertTrue(Path(ROOT, "baslat.py").is_file())


if __name__ == "__main__":
    unittest.main()
