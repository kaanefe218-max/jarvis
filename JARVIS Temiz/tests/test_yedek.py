"""Gunluk otomatik yedek (yedek.py) ve Reels sesli bildirimi. Gercek kullanici verisine dokunmaz."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_yedek_test_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))
os.environ.setdefault("JARVIS_YEDEK_DIR", os.path.join(_TD, "yedek_koku"))

import yedek  # noqa: E402


def make_app_dir() -> Path:
    d = Path(tempfile.mkdtemp(prefix="app_", dir=_TD))
    con = sqlite3.connect(d / "bellek.db")
    con.execute("CREATE TABLE mem (id INTEGER PRIMARY KEY, text TEXT)")
    con.execute("INSERT INTO mem (text) VALUES ('mavi rengi sever')")
    con.commit()
    con.close()
    (d / "hafiza.json").write_text('{"x": 1}', encoding="utf-8")
    (d / "ayarlar.json").write_text('{"voice": "Puck"}', encoding="utf-8")
    (d / "notlar.json").write_text("[]", encoding="utf-8")
    (d / "anahtar.dpapi").write_bytes(b"GIZLI-ANAHTAR")           # asla yedeklenmemeli
    (d / "jarvis.log").write_text("log", encoding="utf-8")
    return d


class Yedek(unittest.TestCase):
    def setUp(self):
        self.app = make_app_dir()
        self.root = Path(tempfile.mkdtemp(prefix="kok_", dir=_TD))

    def test_yedek_icerigi_dogru_ve_anahtar_yok(self):
        hedef = yedek.backup(self.app, self.root, today=date(2026, 11, 18))
        self.assertEqual(hedef.name, "2026-11-18")
        adlar = {p.name for p in hedef.iterdir()}
        self.assertEqual(adlar, {"bellek.db", "hafiza.json", "ayarlar.json", "notlar.json", yedek.MARKER})
        self.assertNotIn("anahtar.dpapi", adlar)                 # API anahtari asla
        self.assertNotIn("jarvis.log", adlar)
        con = sqlite3.connect(hedef / "bellek.db")
        self.assertEqual(con.execute("SELECT text FROM mem").fetchone()[0], "mavi rengi sever")
        con.close()
        self.assertEqual((hedef / "ayarlar.json").read_text(encoding="utf-8"), '{"voice": "Puck"}')

    def test_ayni_gun_ikinci_kez_almaz_force_alir(self):
        gun = date(2026, 11, 18)
        self.assertIsNotNone(yedek.backup(self.app, self.root, today=gun))
        self.assertIsNone(yedek.backup(self.app, self.root, today=gun))
        (self.app / "ayarlar.json").write_text('{"voice": "Kore"}', encoding="utf-8")
        hedef = yedek.backup(self.app, self.root, today=gun, force=True)
        self.assertEqual((hedef / "ayarlar.json").read_text(encoding="utf-8"), '{"voice": "Kore"}')

    def test_yalniz_son_7_gun_saklanir_baska_klasorlere_dokunmaz(self):
        yabanci = self.root / "benim_klasorum"
        yabanci.mkdir()
        (yabanci / "dosya.txt").write_text("kalmali", encoding="utf-8")
        bas = date(2026, 11, 1)
        for i in range(10):
            yedek.backup(self.app, self.root, today=bas + timedelta(days=i))
        kalan = [p.name for p in yedek.list_backups(self.root)]
        self.assertEqual(len(kalan), 7)
        self.assertEqual(kalan[0], "2026-11-10")                  # en yeni basta
        self.assertNotIn("2026-11-01", kalan)
        self.assertTrue((yabanci / "dosya.txt").exists())

    def test_eksik_dosyalar_hata_vermez(self):
        bos = Path(tempfile.mkdtemp(prefix="bos_", dir=_TD))
        hedef = yedek.backup(bos, self.root, today=date(2026, 11, 18))
        self.assertTrue((hedef / yedek.MARKER).exists())

    def test_bozuk_veritabani_yedege_girmez_digerleri_girer(self):
        (self.app / "bellek.db").write_bytes(b"bu bir sqlite dosyasi degil" * 50)
        hedef = yedek.backup(self.app, self.root, today=date(2026, 11, 18))
        self.assertFalse((hedef / "bellek.db").exists())
        self.assertTrue((hedef / "hafiza.json").exists())

    def test_acik_veritabani_baglantisi_varken_tutarli_kopya(self):
        con = sqlite3.connect(self.app / "bellek.db")           # JARVIS acikken olacagi gibi
        con.execute("INSERT INTO mem (text) VALUES ('yazma ortasinda')")
        hedef = yedek.backup(self.app, self.root, today=date(2026, 11, 18))
        con.commit()
        con.close()
        kopya = sqlite3.connect(hedef / "bellek.db")
        self.assertEqual(kopya.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        kopya.close()

    def test_run_async_hata_firlatmaz(self):
        with mock.patch.object(yedek, "backup", side_effect=RuntimeError("patladi")):
            yedek.run_async()
            time.sleep(0.3)                                      # is parcacigi hatayi yutmali


class ReelsSesli(unittest.TestCase):
    def test_reels_bitince_ekrana_yazar_ve_sesli_soyler(self):
        os.environ.setdefault("JARVIS_BELLEK_NO_WORKER", "1")
        import jarvis
        core = jarvis.Core.__new__(jarvis.Core)
        olaylar, sesli = [], []
        core.emit = lambda kind, val: olaylar.append((kind, val))
        core.say_text = lambda m: sesli.append(m)
        jarvis.Core.reels_notify(core, "Reels videon hazır: Deneme.")
        self.assertEqual(olaylar, [("text", ("sys", "🎬 Reels videon hazır: Deneme."))])
        self.assertEqual(sesli, ["Reels videon hazır: Deneme."])

    def test_reels_modulu_bitis_mesajini_bildirime_gonderir(self):
        import reels
        gelen = []
        reels.configure("anahtar", notify=gelen.append)
        reels._notify("ornek mesaj")
        self.assertEqual(gelen, ["ornek mesaj"])


if __name__ == "__main__":
    unittest.main()
