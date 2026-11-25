"""PC: klasor/dosya olusturma, kopyalama, tasima, yeniden adlandirma (pc.py). Gercek masaustune DOKUNMAZ:
yer adlari gecici bir klasore yonlendirilir; hicbir sey ezilmez/silinmez; korunan yerler reddedilir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402,F401  (ortam yalitimi: bellek/gunluk dosyalari gecici; diger test modulleriyle ayni sira)
import test_pc  # noqa: E402,F401
from test_pc import Base  # noqa: E402

import araclar  # noqa: E402
import pc  # noqa: E402


class Olustur(Base):
    def setUp(self):
        super().setUp()
        self.home = Path(tempfile.mkdtemp(prefix="jarvis_pc_olustur_", dir=str(Path.home())))
        self.desk = self.home / "Masaustu"
        self.desk.mkdir()
        self._csidl = pc._csidl_path
        pc._csidl_path = lambda c: self.desk if c == 0x10 else None       # masaustu -> gecici klasor

    def tearDown(self):
        pc._csidl_path = self._csidl
        shutil.rmtree(self.home, ignore_errors=True)
        super().tearDown()

    # ---- yer adlari
    def test_yer_adlari_ekli_halleriyle(self):
        for w in ("masaüstü", "Masaüstüne", "masaustunde", "Desktop"):
            self.assertEqual(pc.place_dir(w), self.desk, w)
        self.assertIsNone(pc.place_dir("bilinmeyen yer"))
        self.assertIsNone(pc.place_dir(""))

    def test_gercek_masaustu_bulunur(self):
        pc._csidl_path = self._csidl
        p = pc.place_dir("masaüstü")
        self.assertTrue(p is None or p.is_dir())

    # ---- klasor
    def test_masaustune_klasor(self):
        out = pc.files_tool("create_folder", name="Projeler")
        self.assertIn("oluşturdum", out)
        self.assertTrue((self.desk / "Projeler").is_dir())

    def test_klasor_zaten_varsa_ezmez(self):
        (self.desk / "Okul").mkdir()
        (self.desk / "Okul" / "not.txt").write_text("x")
        self.assertIn("zaten var", pc.files_tool("create_folder", name="Okul"))
        self.assertTrue((self.desk / "Okul" / "not.txt").exists())

    def test_ic_ice_klasor_ve_yol(self):
        pc.files_tool("create_folder", name="A/B/C", path=str(self.home))
        self.assertTrue((self.home / "A" / "B" / "C").is_dir())
        pc.files_tool("create_folder", name="Alt", path="masaüstü/Ust")
        self.assertTrue((self.desk / "Ust" / "Alt").is_dir())

    def test_gecersiz_adlar(self):
        self.assertIn("ad söyle", pc.files_tool("create_folder", name='<>:"|?*', path=str(self.home)))
        self.assertIn("ayrılmış", pc.files_tool("create_folder", name="CON", path=str(self.home)))
        pc.files_tool("create_folder", name="a:b*c", path=str(self.home))
        self.assertTrue((self.home / "abc").is_dir())                       # yasak karakterler temizlenir
        long = pc.files_tool("create_folder", name="x" * 300, path=str(self.home))
        self.assertIn("oluşturdum", long)
        self.assertLessEqual(max(len(p.name) for p in self.home.iterdir()), 100)

    def test_korunan_yerlere_olusturmaz(self):
        for where in (os.environ.get("WINDIR", "C:\\Windows"), os.environ.get("APPDATA", ""), str(pc.ROOT), "C:\\",
                      str(Path.home().parent), os.environ.get("ProgramFiles", "C:\\Program Files")):
            if not where:
                continue
            out = pc.files_tool("create_folder", name="deneme_zararsiz", path=where)
            self.assertNotIn("oluşturdum", out, where)
            self.assertFalse((Path(where) / "deneme_zararsiz").exists(), where)

    def test_bilinmeyen_yer(self):
        self.assertIn("tanımıyorum", pc.files_tool("create_folder", name="x", path="aydede"))

    # ---- dosya
    def test_metin_dosyasi_icerikle(self):
        out = pc.files_tool("create_file", name="notlar", text="merhaba dünya ğüşiöç")
        self.assertIn("notlar.txt", out)
        self.assertEqual((self.desk / "notlar.txt").read_text(encoding="utf-8"), "merhaba dünya ğüşiöç")

    def test_dosya_ezilmez_numaralanir(self):
        pc.files_tool("create_file", name="a.txt", text="bir")
        pc.files_tool("create_file", name="a.txt", text="iki")
        self.assertEqual((self.desk / "a.txt").read_text(), "bir")
        self.assertEqual((self.desk / "a (2).txt").read_text(), "iki")

    def test_calistirilabilir_uzanti_ve_uzun_metin_reddedilir(self):
        for n in ("x.bat", "x.ps1", "x.exe", "x.py", "x.lnk", "x.js", "x.html"):
            self.assertIn("yalnızca metin", pc.files_tool("create_file", name=n, text="echo"), n)
            self.assertFalse((self.desk / n).exists(), n)
        self.assertIn("çok uzun", pc.files_tool("create_file", name="u.txt", text="x" * (pc.MAX_TEXT + 1)))

    # ---- kopya / tasi / adlandir
    def test_kopyala_ve_tasi(self):
        src = self.home / "kaynak.txt"
        src.write_text("icerik")
        hedef = self.home / "Hedef"
        hedef.mkdir()
        self.assertIn("kopyalandı", pc.files_tool("copy", path=str(src), dest=str(hedef)))
        self.assertTrue(src.exists() and (hedef / "kaynak.txt").exists())
        self.assertIn("taşındı", pc.files_tool("move", path=str(src), dest=str(hedef)))
        self.assertFalse(src.exists())
        self.assertTrue((hedef / "kaynak (2).txt").exists())                  # ayni ad vardi: ezmedi
        self.assertEqual((hedef / "kaynak.txt").read_text(), "icerik")

    def test_klasoru_kendi_icine_koymaz(self):
        d = self.home / "D"
        (d / "alt").mkdir(parents=True)
        self.assertIn("kendi içine", pc.files_tool("copy", path=str(d), dest=str(d / "alt")))
        self.assertIn("kendi içine", pc.files_tool("move", path=str(d), dest=str(d / "alt")))
        self.assertTrue(d.exists())

    def test_korunan_kaynak_tasinmaz_ve_korunan_hedefe_kopyalanmaz(self):
        f = self.home / "k.txt"
        f.write_text("x")
        self.assertNotIn("kopyalandı", pc.files_tool("copy", path=str(f), dest=os.environ.get("WINDIR", "C:\\Windows")))
        self.assertNotIn("taşındı", pc.files_tool("move", path=str(pc.ROOT / "jarvis.py"), dest=str(self.desk)))
        self.assertTrue((pc.ROOT / "jarvis.py").exists())

    def test_yeniden_adlandir(self):
        f = self.home / "eski.docx"
        f.write_text("x")
        self.assertIn("artık", pc.files_tool("rename", path=str(f), name="yeni"))
        self.assertTrue((self.home / "yeni.docx").exists())                 # uzanti korunur
        (self.home / "var.txt").write_text("x")
        g = self.home / "g.txt"
        g.write_text("x")
        self.assertIn("zaten var", pc.files_tool("rename", path=str(g), name="var.txt"))
        self.assertIn("Çalıştırılabilir", pc.files_tool("rename", path=str(g), name="g.bat"))
        self.assertTrue(g.exists())

    def test_olmayan_kaynak(self):
        self.assertIn("Hangi dosya", pc.files_tool("move", path=str(self.home / "yok.txt"), dest=str(self.desk)))

    def test_arac_katmani_onaysiz_calisir_silme_yine_onayli(self):
        out = araclar.run("pc_files", {"action": "create_folder", "name": "ArackatmaniKlasor"})
        self.assertIn("oluşturdum", out)
        self.assertTrue((self.desk / "ArackatmaniKlasor").is_dir())
        out = araclar.run("pc_files", {"action": "delete", "path": str(self.desk / "ArackatmaniKlasor")})
        self.assertIn("ONAY GEREKİYOR", out)

    def test_pc_kontrol_kapaliyken_olusturmaz(self):
        import router
        old = router.pc_enabled
        router.pc_enabled = lambda: False
        try:
            self.assertIn("kapatılmış", pc.files_tool("create_folder", name="yasak"))
        finally:
            router.pc_enabled = old
        self.assertFalse((self.desk / "yasak").exists())


class Cumleler(unittest.TestCase):
    CASES = [
        ("Masaüstüne yeni bir klasör oluştur", {"action": "create_folder", "name": "Yeni klasör", "path": "masaustune"}),
        ("masaüstüne Projeler adında klasör oluştur", {"action": "create_folder", "name": "Projeler", "path": "masaustune"}),
        ("Okul adında bir klasör yap", {"action": "create_folder", "name": "Okul"}),
        ("Jarvis, Okul JARVIS adında klasör oluştur", {"action": "create_folder", "name": "Okul JARVIS"}),
        ("Belgelerime Fatura klasörü oluştur", {"action": "create_folder", "name": "Fatura", "path": "belgelerime"}),
        ('masaüstünde "Tatil Fotoları" klasörü oluştur', {"action": "create_folder", "name": "Tatil Fotoları", "path": "masaustunde"}),
        ("klasör oluştur adı Ders Notları", {"action": "create_folder", "name": "Ders Notları"}),
        ("masaüstüne notlar.txt dosyası oluştur", {"action": "create_file", "name": "notlar.txt", "path": "masaustune"}),
        ("yeni bir metin dosyası oluştur", {"action": "create_file", "name": "metin"}),
    ]

    def test_cumle_ayristirma(self):
        for text, want in self.CASES:
            r = pc.route(text)
            self.assertIsNotNone(r, text)
            self.assertEqual(r[0], "pc_files", text)
            for k, v in want.items():
                self.assertEqual(r[1].get(k), v, (text, r[1]))

    def test_eski_komutlar_bozulmadi(self):
        self.assertEqual(pc.route("sesi 40 yap")[0], "pc_volume")
        self.assertEqual(pc.route("tez dosyasını bul")[0], "pc_files")
        self.assertEqual(pc.route("tez dosyasını bul")[1]["action"], "find")
        self.assertEqual(pc.route("ekran görüntüsü al")[0], "pc_screenshot")
        self.assertEqual(pc.route("klasörü aç"), None)
        self.assertIsNone(pc.route("bugün hava nasıl"))

    def test_pc_do_masaustune_klasor_olusturur(self):
        tmp = Path(tempfile.mkdtemp(prefix="jarvis_pc_do_", dir=str(Path.home())))
        old = pc._csidl_path
        pc._csidl_path = lambda c: tmp if c == 0x10 else None
        try:
            out = pc.do_tool("Masaüstüne yeni bir klasör oluştur")
            self.assertIn("oluşturdum", out)
            self.assertTrue((tmp / "Yeni klasör").is_dir())
        finally:
            pc._csidl_path = old
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
