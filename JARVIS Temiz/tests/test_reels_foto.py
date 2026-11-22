"""Reels gercek fotograflari (reels_foto.py + Renderer fotograf/gecis katmani). Ag YOK: istekler sahte, resimler bellekte uretilir."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_reels_foto_test_")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "j.log"))

import reels  # noqa: E402
import reels_foto  # noqa: E402


def jpeg_bytes(size=(1600, 1067), color=(200, 60, 40)) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    d.ellipse((size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4), fill=(20, 200, 90))
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def make_pages():
    def page(i, title, w, h, mime, lic, artist="Ali <b>Veli</b>"):
        return {"index": i, "title": title, "imageinfo": [{
            "thumburl": f"https://upload.wikimedia.org/x/{i}.jpg", "url": f"https://upload.wikimedia.org/o/{i}.jpg",
            "width": w, "height": h, "mime": mime,
            "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": artist}}}]}
    return {
        "1": page(1, "File:World map.png", 3000, 2000, "image/png", "CC BY 4.0"),            # baslik: map
        "2": page(2, "File:Sunset noncommercial.jpg", 3000, 2000, "image/jpeg", "CC BY-NC 4.0"),  # NC
        "3": page(3, "File:Tiny.jpg", 400, 300, "image/jpeg", "CC0"),                          # kucuk
        "4": page(4, "File:Logo.svg", 3000, 3000, "image/svg+xml", "CC0"),                     # svg
        "5": page(5, "File:Coffee beans SA.jpg", 3000, 2000, "image/jpeg", "CC BY-SA 4.0"),
        "6": page(6, "File:Coffee beans PD.jpg", 3000, 2000, "image/jpeg", "Public domain"),
        "7": page(7, "File:Coffee beans portrait.jpg", 2000, 3000, "image/jpeg", "CC BY 4.0"),
    }


class Lisans(unittest.TestCase):
    def test_lisans_sirasi(self):
        r = reels_foto.license_rank
        self.assertEqual(r("CC0"), 0)
        self.assertEqual(r("Public domain"), 0)
        self.assertEqual(r("CC BY 4.0"), 1)
        self.assertEqual(r("CC BY-SA 3.0"), 2)
        for bad in ("CC BY-NC 4.0", "CC BY-ND 2.0", "GFDL 1.2", "Fair use", "", "Telif hakki saklidir", "bilinmiyor"):
            self.assertIsNone(r(bad), bad)

    def test_commons_adaylari_filtrelenir_ve_siralanir(self):
        c = reels_foto.rank_commons(make_pages())
        titles = [x["credit"] for x in c]
        self.assertEqual(len(c), 3)                       # harita, NC, kucuk, svg elendi
        self.assertIn("Coffee beans PD.jpg", titles[0])   # kamu mali once (indeks 6 + 0 < 7 + 3 ...)
        self.assertTrue(all("Ali Veli" in x for x in titles))   # HTML temizlendi
        self.assertTrue(all("Wikimedia Commons" in x for x in titles))

    def test_html_temizleme(self):
        self.assertEqual(reels_foto.strip_html("<a href='x'>Ali&amp;Veli</a>  \n"), "Ali&Veli")


class Guvenlik(unittest.TestCase):
    def test_yalniz_https_ve_bilinen_sunucular(self):
        ok = reels_foto.host_ok
        self.assertTrue(ok("https://upload.wikimedia.org/a.jpg"))
        self.assertTrue(ok("https://images.pexels.com/a.jpg"))
        self.assertTrue(ok("https://cdn.pixabay.com/a.jpg"))
        for bad in ("http://upload.wikimedia.org/a.jpg", "https://evil.com/a.jpg", "https://wikimedia.org.evil.com/a.jpg",
                    "file:///C:/x.jpg", "ftp://upload.wikimedia.org/a", "", "https://notwikimedia.org/a"):
            self.assertFalse(ok(bad), bad)

    def test_resim_olmayan_bayt_reddedilir(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        self.assertFalse(reels_foto.save_image(b"MZ\x90\x00 bu bir exe", d / "a.jpg"))
        self.assertFalse(reels_foto.save_image(b"", d / "b.jpg"))
        self.assertFalse((d / "a.jpg").exists())

    def test_kucuk_resim_reddedilir_buyuk_kabul_ve_yeniden_kodlanir(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        self.assertFalse(reels_foto.save_image(jpeg_bytes((300, 200)), d / "k.jpg"))
        self.assertTrue(reels_foto.save_image(jpeg_bytes((3200, 2400)), d / "b.jpg"))
        from PIL import Image
        with Image.open(d / "b.jpg") as im:
            self.assertEqual(im.format, "JPEG")
            self.assertLessEqual(max(im.size), reels_foto.MAX_SIDE)

    def test_png_saydam_arka_plan_siyaha_oturur(self):
        from PIL import Image
        d = Path(tempfile.mkdtemp(dir=_TD))
        buf = io.BytesIO()
        Image.new("RGBA", (1200, 1200), (255, 255, 255, 0)).save(buf, "PNG")
        self.assertTrue(reels_foto.save_image(buf.getvalue(), d / "p.jpg"))
        self.assertEqual(Image.open(d / "p.jpg").getpixel((5, 5))[0], 0)


class Arama(unittest.TestCase):
    def fake_net(self, pages):
        def http_json(url, headers=None):
            return {"query": {"pages": pages}}

        def download(url):
            return jpeg_bytes()
        return mock.patch.multiple(reels_foto, http_json=http_json, download=download, _key=lambda sid: "")

    def test_anahtarsiz_commons_ile_foto_bulunur_ve_kaynak_yazilir(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        with self.fake_net(make_pages()):
            res = reels_foto.find_photos(["coffee beans", "coffee beans", ""], d)
        self.assertTrue(Path(res[0]["path"]).is_file())
        self.assertEqual(res[0]["source"], "commons")
        self.assertIsNotNone(res[1])
        self.assertNotEqual(res[0]["path"], res[1]["path"])
        self.assertIsNone(res[2])                                   # bos arama ifadesi
        self.assertNotEqual(res[0]["credit"], res[1]["credit"])     # ayni foto iki sahnede kullanilmaz
        txt = reels_foto.credits_text(res)
        self.assertIn("Sahne 1", txt)
        self.assertIn("Sahne 2", txt)
        self.assertNotIn("Sahne 3", txt)
        self.assertEqual(reels_foto.credits_text([None, None]), "")
        leftovers = [p.name for p in (d / "fotolar").iterdir() if p.name.startswith("_")]
        self.assertEqual(leftovers, [])                             # gecici adaylar silinir

    def test_ag_yoksa_hepsi_none_ve_hata_yok(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        with mock.patch.object(reels_foto, "http_json", side_effect=OSError("ag yok")), \
                mock.patch.object(reels_foto, "_key", lambda sid: ""):
            self.assertEqual(reels_foto.find_photos(["a dog", "b cat"], d), [None, None])

    def test_gemini_hicbiri_uygun_degil_derse_fotografsiz_kalir(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        with self.fake_net(make_pages()), mock.patch.object(reels_foto, "pick_best", return_value=-1):
            self.assertEqual(reels_foto.find_photos(["coffee beans"], d, key="k"), [None])

    def test_gemini_secimi_kullanilir(self):
        d = Path(tempfile.mkdtemp(dir=_TD))
        with self.fake_net(make_pages()), mock.patch.object(reels_foto, "pick_best", return_value=1):
            res = reels_foto.find_photos(["coffee beans"], d, key="k")
        self.assertIsNotNone(res[0])

    def test_anahtar_yoksa_secim_ilk_adaydir(self):
        self.assertEqual(reels_foto.pick_best("x", [Path("a")], ""), 0)

    def test_iptalde_arama_durur(self):
        import threading
        ev = threading.Event()
        ev.set()
        d = Path(tempfile.mkdtemp(dir=_TD))
        with self.fake_net(make_pages()):
            self.assertEqual(reels_foto.find_photos(["coffee beans"], d, cancel=ev), [None])

    def test_komut_isteminde_foto_alani_var_ve_normalize_tasir(self):
        self.assertIn('"foto"', reels.script_prompt("konu", "makara", 30))
        sc = reels.normalize_script({"sahneler": [{"metin": "Merhaba dünya", "foto": "  busy   street "}]}, "", "k")
        self.assertEqual(sc["scenes"][0]["photo_q"], "busy street")


class FotoRenderer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp(dir=_TD))
        cls.paths = []
        for i, size in enumerate(((1600, 1067), (1000, 1500), (1600, 1067))):
            p = cls.d / f"s{i}.jpg"
            p.write_bytes(jpeg_bytes(size, (40 * i + 30, 80, 150)))
            cls.paths.append(str(p))
        cls.scenes = [
            {"text": "Birinci sahne fotoğraflı.", "screen": "BİR", "emoji": "☕", "photo": cls.paths[0]},
            {"text": "İkinci sahne portre fotoğraf.", "screen": "İKİ", "emoji": "🍒", "photo": cls.paths[1]},
            {"text": "Üçüncü sahne fotoğrafsız emoji.", "screen": "ÜÇ", "emoji": "🚀", "photo": ""},
            {"text": "Dördüncü sahne yine fotoğraflı.", "screen": "DÖRT", "emoji": "💡", "photo": cls.paths[2]},
        ]
        cls.durs = [3.0, 3.0, 3.0, 3.0]
        chunks, cls.spans = reels.build_timeline(cls.scenes, cls.durs)
        cls.r = reels.Renderer("Deneme", chunks, cls.spans, sum(cls.durs), "bilgi")

    def test_foto_modu_acik(self):
        self.assertTrue(self.r.has_photos)
        self.assertTrue(self.r.transitions)

    def test_kare_boyutu_her_sahnede(self):
        for t in (0.0, 1.0, 2.9, 3.0, 4.5, 6.0, 7.5, 9.0, 11.9, 12.2):
            self.assertEqual(self.r.frame(t).size, (reels.W, reels.H), t)

    def test_foto_sahnesi_foto_renginde_emoji_sahnesi_degil(self):
        """Foto (kirmizi/mavi tonlu) sahnede merkez piksel yesil-isik arka plan tonundan farkli."""
        photo = self.r.frame(1.5).convert("RGB").getpixel((60, 900))
        emoji = self.r.frame(7.0).convert("RGB").getpixel((60, 900))
        self.assertNotEqual(photo, emoji)

    def test_ken_burns_zamanla_degisir(self):
        from PIL import ImageChops
        a, b = self.r._photo_frame(0, 0.5), self.r._photo_frame(0, 2.5)
        self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_gecis_turleri_dogru_boyutta(self):
        a, b = self.r._backdrop(2.9, 0), self.r._backdrop(3.1, 1)
        for kind in reels.TRANSITIONS:
            for p in (0.0, 0.3, 0.7, 1.0):
                self.assertEqual(self.r._mix(a, b, p, kind).size, (reels.W, reels.H), (kind, p))

    def test_bozuk_foto_dosyasi_ikonlu_sahneye_doner(self):
        bad = self.d / "bozuk.jpg"
        bad.write_bytes(b"resim degil")
        sc = [dict(s) for s in self.scenes]
        sc[0]["photo"] = str(bad)
        chunks, spans = reels.build_timeline(sc, self.durs)
        r = reels.Renderer("Deneme", chunks, spans, 12.0, "bilgi")
        self.assertEqual(r.frame(1.0).size, (reels.W, reels.H))
        self.assertEqual(r.photos[0], "")

    def test_kapak_fotografli(self):
        self.assertEqual(self.r.cover().size, (reels.W, reels.H))

    def test_bellek_en_fazla_uc_foto_tutar(self):
        for t in (1.0, 4.0, 10.0, 1.0, 4.0, 10.0):
            self.r.frame(t)
        self.assertLessEqual(len(self.r.src_cache), 3)

    def test_fotograf_yoksa_eski_davranis_yazili(self):
        with mock.patch.dict(os.environ, {"JARVIS_REELS_STATIC": "1"}):
            sc = [dict(s, photo="") for s in self.scenes]
            chunks, spans = reels.build_timeline(sc, self.durs)
            r = reels.Renderer("Deneme", chunks, spans, 12.0, "bilgi")
        self.assertFalse(r.transitions)
        self.assertEqual(r.frame(3.0).size, (reels.W, reels.H))


if __name__ == "__main__":
    unittest.main()
