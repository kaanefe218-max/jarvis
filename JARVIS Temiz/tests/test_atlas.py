"""Atlas arayuzu: tema anahtari (geri donus), cekirdek cizimi, kutucuk tiklama, durum eslemesi, panel yerlesimi."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import math
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402,F401  (ortam degiskenleri: gecici veri yollari)

import atlas_cekirdek as ac  # noqa: E402
import atlas_ui  # noqa: E402

IDS = ["home", "chat", "memory", "pc", "screen", "research", "tasks", "shorts", "crypto", "reminders", "system", "apis",
       "settings", "modules"]


class FakeApp:
    def __init__(self, status="DİNLİYOR", muted=False):
        self.status = status
        self.smooth = 0.0
        self.core = SimpleNamespace(muted=muted, mic_level=0, camera=SimpleNamespace(on=False))
        self.panel = SimpleNamespace(modules=[SimpleNamespace(ID=i, TITLE=i.title()) for i in IDS], host_visible=False,
                                     current=None, by_id={}, shown=[], hidden=[])
        self.panel.show = lambda mid: self.panel.shown.append(mid)
        self.panel.hide_host = lambda: self.panel.hidden.append(1)
        self.panel.set_sidebar_visible = lambda on: None


class TemaAnahtari(unittest.TestCase):
    def test_uc_tema_ve_klasige_geri_donus(self):
        self.assertTrue(atlas_ui.enabled({}))
        self.assertTrue(atlas_ui.enabled({"ui_theme": "atlas"}))
        self.assertTrue(atlas_ui.enabled({"ui_theme": "sade"}))
        self.assertFalse(atlas_ui.enabled({"ui_theme": "klasik"}))
        self.assertTrue(atlas_ui.minimal({}))
        self.assertTrue(atlas_ui.minimal({"ui_theme": "sade"}))
        self.assertFalse(atlas_ui.minimal({"ui_theme": "atlas"}))
        self.assertFalse(atlas_ui.minimal({"ui_theme": "klasik"}))

    def test_jarvis_varsayilanlarinda_tema_var(self):
        import jarvis
        # Fluid Genesis (2026-12-03) varsayılan; yüklenemezse sade atlas'a düşer
        self.assertEqual(jarvis.DEFAULTS["ui_theme"], "genesis")
        self.assertTrue(atlas_ui.enabled({"ui_theme": "genesis"}))

    def test_klasik_ciziminin_kodu_duruyor(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jarvis.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        for marker in ("_draw_film_core", "_draw_ring", "S İ S T E M", "B A Ğ L A N T I"):
            self.assertIn(marker, src, "klasik arayuz kodu silinmemeli (geri donus)")


class Cekirdek(unittest.TestCase):
    def test_tum_ikonlar_cizilir(self):
        from PIL import Image, ImageDraw
        names = set(ac.ICON_OF.values())
        self.assertEqual(len(names), 14)
        for name in names:
            img = Image.new("RGB", (80, 80), (0, 0, 0))
            ac._icon(ImageDraw.Draw(img), name, 40, 40, 26, (93, 221, 239), 3)
            self.assertIsNotNone(img.getbbox(), f"ikon bos: {name}")

    def test_kare_boyutu_ve_durumlar(self):
        r = ac.CoreRenderer()
        r.set_icons([ac.ICON_OF[i] for i in IDS])
        for mode in ("idle", "listening", "speaking", "thinking"):
            img = r.render(300, 14, mode, 1.7, 0.5, 0.4)
            self.assertEqual(img.size, (300, 300))
            self.assertEqual(img.mode, "RGB")
        c = img.getpixel((150, 150))
        self.assertGreater(sum(c), 30, "kure merkezi bos olmamali")
        self.assertLess(sum(img.getpixel((2, 2))), 40, "kose koyu kalmali")

    def test_hareket_kareler_arasinda_degisir(self):
        r = ac.CoreRenderer()
        r.set_icons([ac.ICON_OF[i] for i in IDS])
        a = r.render(260, 14, "thinking", 1.0, 0.0, 0.0).tobytes()
        b = r.render(260, 14, "thinking", 2.3, 0.0, 0.0).tobytes()
        self.assertNotEqual(a, b)


class FotografCekirdek(unittest.TestCase):
    """Kullanicinin tasarimi korunur: halka/kutucuk/ikon taban gorseldir, yalniz kure canli ve sese gore hareket eder."""

    def setUp(self):
        import atlas_foto
        self.pc = atlas_foto.PhotoCore()
        self.assertTrue(self.pc.available(), "gorseller/cekirdek_taban.png eksik")
        self.R = 260
        self.size = int(2 * self.R * self.pc.k)

    def _outside_mask(self):
        import numpy as np
        yy, xx = np.mgrid[0:self.size, 0:self.size]
        return np.hypot(xx - self.size / 2, yy - self.size / 2) > 0.56 * self.R

    def test_boyut(self):
        img = self.pc.render(self.size, 14, "idle", 1.0, 0.0, 0.0)
        self.assertEqual(img.size, (self.size, self.size))
        self.assertEqual(img.mode, "RGB")

    def test_yapi_degismez_yalniz_kure_hareket_eder(self):
        import numpy as np
        a = np.asarray(self.pc.render(self.size, 14, "idle", 1.0, 0.0, 0.0)).astype(int)
        b = np.asarray(self.pc.render(self.size, 14, "speaking", 7.3, 1.0, 0.0)).astype(int)
        c = np.asarray(self.pc.render(self.size, 14, "thinking", 3.1, 0.0, 0.0)).astype(int)
        out = self._outside_mask()
        self.assertEqual(int(np.abs(a - b)[out].max()), 0, "kure disindaki tasarim degismemeli")
        self.assertEqual(int(np.abs(a - c)[out].max()), 0)
        self.assertGreater(float(np.abs(a - b)[~out].mean()), 3.0, "kure hareket etmeli")

    def test_kure_sese_gore_parlar_ve_dalgalanir(self):
        import numpy as np
        quiet = np.asarray(self.pc.render(self.size, 14, "speaking", 4.0, 0.0, 0.0)).astype(float)
        loud = np.asarray(self.pc.render(self.size, 14, "speaking", 4.0, 1.0, 0.0)).astype(float)
        mid = ~self._outside_mask()
        self.assertGreater(loud[mid].mean(), quiet[mid].mean() * 1.05, "yuksek ses kureyi daha parlak yapmali")
        a = np.asarray(self.pc.render(self.size, 14, "speaking", 4.0, 0.8, 0.0)).astype(int)
        b = np.asarray(self.pc.render(self.size, 14, "speaking", 4.05, 0.8, 0.0)).astype(int)
        self.assertGreater(float(np.abs(a - b)[mid].mean()), 0.2, "ardisik karelerde parcaciklar hareket etmeli")

    def test_hover_kutucugu_buyutur_baska_yeri_degistirmez(self):
        import numpy as np
        a = np.asarray(self.pc.render(self.size, 14, "idle", 1.0, 0.0, 0.0)).astype(int)
        b = np.asarray(self.pc.render(self.size, 14, "idle", 1.0, 0.0, 0.0, {0: 1.0})).astype(int)    # 0 = tepedeki (Ana Sayfa)
        d = np.abs(a - b)
        self.assertGreater(int(d.max()), 40, "hover kutucugu gorunur sekilde degismeli")
        yy, xx = np.mgrid[0:self.size, 0:self.size]
        far = (np.hypot(xx - self.size / 2, yy - self.size / 2) > 0.45 * self.R) & (yy > self.size / 2)       # alt yarisi
        self.assertEqual(int(d[far].max()), 0, "uzaktaki kutucuklar degismemeli")
        none = np.asarray(self.pc.render(self.size, 14, "idle", 1.0, 0.0, 0.0, {0: 0.0})).astype(int)
        self.assertEqual(int(np.abs(a - none).max()), 0, "miktar 0 ise taban ayni kalmali")

    def test_hata_tonu_cekirdegi_kirmizi_uyari_kehribar_yapar(self):
        import numpy as np
        base = self.pc.base_image(self.size, 14)
        red = np.asarray(self.pc.base_image(self.size, 14, None, ("red", 1.0))).astype(int)
        amber = np.asarray(self.pc.base_image(self.size, 14, None, ("amber", 1.0))).astype(int)
        norm = np.asarray(base).astype(int)
        ring = (np.hypot(*np.mgrid[0:self.size, 0:self.size].astype(float) - self.size / 2) > 0.5 * self.R)
        bright = ring & (norm.sum(2) > 300)
        self.assertGreater(red[bright][:, 0].mean(), red[bright][:, 2].mean() * 1.6, "hatada kirmizi baskin olmali")
        self.assertGreater(amber[bright][:, 0].mean(), amber[bright][:, 2].mean() * 1.6)
        self.assertGreater(amber[bright][:, 1].mean(), red[bright][:, 1].mean() * 1.5, "kehribar kirmizidan daha sari")
        self.assertGreater(norm[bright][:, 2].mean(), norm[bright][:, 0].mean(), "normalde mavi/camgobegi")
        half = np.asarray(self.pc.base_image(self.size, 14, None, ("red", 0.5))).astype(int)
        self.assertTrue(norm[bright][:, 0].mean() < half[bright][:, 0].mean() < red[bright][:, 0].mean() + 1, "yari ton ara deger")
        self.assertEqual(int(np.abs(np.asarray(self.pc.base_image(self.size, 14, None, ("red", 0.0))).astype(int) - norm).max()), 0)

    def test_kure_katmani_dairesel_alfa(self):
        rgba, P = self.pc.sphere_rgba(self.size, "idle", 1.0, 0.0)
        self.assertEqual(rgba.mode, "RGBA")
        self.assertEqual(rgba.size, (2 * P, 2 * P))
        self.assertEqual(rgba.getpixel((P, P))[3], 255, "kure ortasi opak")
        self.assertEqual(rgba.getpixel((1, 1))[3], 0, "kose seffaf (halka ustune binmez)")
        red, _ = self.pc.sphere_rgba(self.size, "speaking", 2.0, 0.8, ("red", 1.0))
        px = red.getpixel((P, P - int(0.40 * self.R)))
        self.assertGreaterEqual(px[0], px[2], "hata tonunda kure de kirmizi")

    def test_ton_mantigi_gecis_ve_geri_donus(self):
        app = FakeApp("HATA")
        app.settings = {}
        at = atlas_ui.Atlas(app)
        self.assertEqual(at.tone_target(), "red")
        for _ in range(40):
            at._animate_tone()
            at._tone_t -= 0.05
        self.assertEqual(at._tone_kind, "red")
        self.assertGreater(at._tone_amt, 0.95)
        self.assertFalse(at.animating() and at._tone_amt >= 0.98)
        app.status = "DİNLİYOR"
        self.assertTrue(at.animating(), "ton geri donerken kare hizi yukselmeli")
        for _ in range(80):
            at._animate_tone()
            at._tone_t -= 0.05
        self.assertIsNone(at._tone_kind)
        self.assertEqual(at._tone_amt, 0.0)
        self.assertFalse(at.animating())
        app.status = "BAĞLANIYOR"
        self.assertEqual(at.tone_target(), "amber")
        app.core.muted = True
        app.status = "DİNLİYOR"
        self.assertEqual(at.tone_target(), "amber", "mikrofon sessiz = uyari")
        app.core.muted = False
        self.assertIsNone(at.tone_target())

    def test_hover_animasyonu_yumusak_ve_geri_doner(self):
        app = FakeApp()
        app.settings = {}
        at = atlas_ui.Atlas(app)
        at._ids = list(IDS)
        at.hover = 3
        vals = []
        for _ in range(40):
            vals.append(at._animate_hover().get(3, 0.0))
            at._hov_t -= 0.03                                      # kare suresi ~30 ms
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(vals, vals[1:])), "buyume tek yonlu artmali")
        self.assertGreater(vals[-1], 0.9)
        at.hover = None
        for _ in range(60):
            at._animate_hover()
            at._hov_t -= 0.03
        self.assertEqual(at._animate_hover(), {}, "fare gidince animasyon biter, kayit silinir")

    def test_atlas_varsayilan_foto_ayar_kapatinca_kodla_cizim(self):
        import atlas_foto
        app = FakeApp()
        app.settings = {}
        self.assertIsInstance(atlas_ui.Atlas(app).renderer, atlas_foto.PhotoCore)
        app.settings = {"core_photo": False}
        self.assertIsInstance(atlas_ui.Atlas(app).renderer, ac.CoreRenderer)


class Hava(unittest.TestCase):
    def test_hava_kodu_simge_turu(self):
        import hava
        cases = {113: "clear", 116: "partly", 119: "cloud", 122: "cloud", 143: "fog", 176: "rain", 302: "rain", 179: "snow",
                 338: "snow", 200: "storm", 389: "storm", "x": "cloud", None: "cloud", 999: "cloud"}
        for code, kind in cases.items():
            self.assertEqual(hava.kind_of(code), kind, code)

    def test_simgeler_cizilir(self):
        for kind in ("clear", "partly", "cloud", "fog", "rain", "snow", "storm", "?"):
            img = ac.weather_icon(kind, 38)
            self.assertEqual(img.size, (38, 38))
            bright = sum(img.convert("L").histogram()[60:])
            self.assertGreater(bright, 20, f"simge bos: {kind}")

    def test_current_agsiz_ayristirma(self):
        import hava
        from unittest import mock
        payload = {"current_condition": [{"temp_C": "12", "weatherCode": "116"}]}
        with mock.patch.object(hava, "_fetch", return_value=payload):
            self.assertEqual(hava.current(41.4, 27.3), (12, "partly"))
        with mock.patch.object(hava, "_fetch", side_effect=OSError("ag yok")):
            self.assertIsNone(hava.current(41.4, 27.3))
        with mock.patch.object(hava, "_fetch", return_value={}):
            self.assertIsNone(hava.current(41.4, 27.3))


class Etkilesim(unittest.TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.a = atlas_ui.Atlas(self.app)
        self.a._ids = list(IDS)
        self.a._geo = (500.0, 400.0, 300.0, 14)

    def _tile_xy(self, k):
        ang = ac.tile_angle(k, 14)
        return 500 + 300 * ac.TILE_R * math.cos(ang), 400 + 300 * ac.TILE_R * math.sin(ang)

    def test_her_kutucuk_kendi_modulunu_acar(self):
        for k, mid in enumerate(IDS):
            self.app.panel.shown.clear()
            x, y = self._tile_xy(k)
            self.assertEqual(self.a.hit(x, y), k)
            self.assertTrue(self.a.click(SimpleNamespace(x=x, y=y)))
            self.assertEqual(self.app.panel.shown, [mid])

    def test_acik_modula_tekrar_tiklamak_kapatir(self):
        self.app.panel.host_visible = True
        self.app.panel.current = SimpleNamespace(ID="pc")
        x, y = self._tile_xy(3)
        self.a.click(SimpleNamespace(x=x, y=y))
        self.assertEqual(self.app.panel.hidden, [1])
        self.assertEqual(self.app.panel.shown, [])

    def test_bosluga_ve_cekirdek_ortasina_tiklamak_etkisiz(self):
        self.assertIsNone(self.a.hit(500, 400))
        self.assertIsNone(self.a.hit(5, 5))
        self.assertFalse(self.a.click(SimpleNamespace(x=500, y=400)))
        self.assertEqual(self.app.panel.shown, [])


class Durum(unittest.TestCase):
    def test_durum_eslemesi(self):
        cases = {"ANAHTAR GEÇERSİZ": ("Anahtar geçersiz", atlas_ui.BAD), "HATA": ("Hata", atlas_ui.BAD),
                 "BAĞLANIYOR": ("Yeniden bağlanıyor", atlas_ui.WARN), "BAĞLANTI KOPTU": ("Yeniden bağlanıyor", atlas_ui.WARN),
                 "KONUŞUYOR": ("Konuşuyor", atlas_ui.WHITE), "DÜŞÜNÜYOR": ("Düşünüyor", atlas_ui.WHITE),
                 "DİNLİYOR": ("Hazır", atlas_ui.WHITE)}
        for st, want in cases.items():
            self.assertEqual(atlas_ui.Atlas(FakeApp(st)).state(), want, st)

    def test_mikrofon_sessiz_ve_dinliyor(self):
        self.assertEqual(atlas_ui.Atlas(FakeApp("DİNLİYOR", muted=True)).state(), ("Mikrofon sessiz", atlas_ui.WARN))
        app = FakeApp("DİNLİYOR")
        app.smooth = 0.5                                            # kullanici konusuyor
        self.assertEqual(atlas_ui.Atlas(app).state()[0], "Dinliyor")

    def test_ust_cubuk_renkleri(self):
        self.assertEqual(atlas_ui.Atlas(FakeApp("DİNLİYOR")).top_status(), ("● Hazır", atlas_ui.GOOD))
        self.assertEqual(atlas_ui.Atlas(FakeApp("KONUŞUYOR")).top_status()[1], atlas_ui.CYAN)
        self.assertEqual(atlas_ui.Atlas(FakeApp("HATA")).top_status()[1], atlas_ui.BAD)

    def test_cekirdek_modu(self):
        self.assertEqual(atlas_ui.Atlas(FakeApp("KONUŞUYOR")).mode(), "speaking")
        self.assertEqual(atlas_ui.Atlas(FakeApp("DÜŞÜNÜYOR")).mode(), "thinking")
        self.assertEqual(atlas_ui.Atlas(FakeApp("DİNLİYOR")).mode(), "idle")

    def test_yardimcilar(self):
        self.assertEqual(atlas_ui.short_model("gemini-2.5-flash-native-audio-latest"), "2.5-flash-native-audio")
        self.assertEqual(atlas_ui.short_model(""), "—")
        t = __import__("time").struct_time((2026, 11, 23, 18, 24, 0, 0, 327, 0))
        self.assertEqual(atlas_ui.date_text(t), "23 Kasım 2026 · Pazartesi")


class GercekEkran(unittest.TestCase):
    """Gercek jarvis.App (ekran disinda): uc tema da cizilir, sade ekranda yalniz CPU/RAM/hava/cekirdek metinleri var."""

    def _app(self, theme):
        import jarvis
        import tkinter as tk
        orig = tk.Wm.wm_geometry

        def geo(self_, newGeometry=None):
            if newGeometry and newGeometry.endswith("+0+0"):
                newGeometry = newGeometry[:-4] + "+6000+0"
            return orig(self_, newGeometry)
        self.addCleanup(setattr, tk.Wm, "wm_geometry", orig)
        self.addCleanup(setattr, tk.Wm, "geometry", orig)
        tk.Wm.wm_geometry = tk.Wm.geometry = geo
        real = jarvis.load_settings
        self.addCleanup(setattr, jarvis, "load_settings", real)
        jarvis.load_settings = lambda: {**real(), "ui_theme": theme}
        app = jarvis.App()
        self.addCleanup(lambda: app.root.winfo_exists() and app.root.destroy())
        app.root.geometry("1600x900+6000+0")
        app.root.update()
        app._boot = {"ses": True, "gemini": True, "harita": True}
        app._boot_t0 -= 60
        app._boot_done_at = __import__("time").monotonic() - 60
        app._boot_all_ready = True
        app._sys_pct = [18.0, 42.0, 61.0, 82.0]
        app._ring_vals = [18.0, 42.0, 61.0, 82.0]
        app._system_at = __import__("time").monotonic() + 3600
        app.status = "DİNLİYOR"
        return app

    def _texts(self, app):
        c = app.canvas
        return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]

    def test_sade_ekran(self):
        app = self._app("sade")
        self.assertIsNotNone(app._atlas)
        self.assertTrue(app._atlas.minimal)
        app._atlas._weather = (12, "partly", "Lüleburgaz")
        app.draw(); app.root.update(); app.draw()
        self.assertIsNotNone(app._atlas, "cizim hatasi klasige dusurmemeli")
        t = self._texts(app)
        for want in ("CPU", "RAM", "18%", "42%"):
            self.assertIn(want, t)
        self.assertTrue(any("Lüleburgaz" in x and "12°" in x for x in t), t)
        for absent in ("Sistem", "Bağlantı", "Mikrofon", "Kamera", "ÇEKİRDEK DURUMU", "Disk", "Pil"):
            self.assertNotIn(absent, t, "sade ekranda kart yazisi olmamali")

    def test_sade_ekranda_hava_yokken_hicbir_sey_uydurulmaz(self):
        app = self._app("sade")
        app.draw()
        self.assertFalse(any("°" in x for x in self._texts(app)))

    def test_atlas_ekrani_kartlari_var(self):
        app = self._app("atlas")
        self.assertFalse(app._atlas.minimal)
        app.draw(); app.root.update(); app.draw()
        t = self._texts(app)
        for want in ("Sistem", "Bağlantı", "Mikrofon", "Kamera", "ÇEKİRDEK DURUMU"):
            self.assertIn(want, t)

    def test_klasik_ekran(self):
        app = self._app("klasik")
        self.assertIsNone(app._atlas)
        app.draw()
        self.assertIn("S İ S T E M", self._texts(app))

    def test_sade_ekranda_modul_tiklama_ve_panel_dar_sutun(self):
        app = self._app("sade")
        app.draw(); app.root.update()
        cx, cy, R, n = app._atlas._geo
        k = 5
        ang = ac.tile_angle(k, n)
        e = SimpleNamespace(x=cx + R * ac.TILE_R * math.cos(ang), y=cy + R * ac.TILE_R * math.sin(ang))
        self.assertTrue(app._atlas.click(e))
        app.root.update()
        self.assertEqual(app.panel.current.ID, "research")
        app.draw(); app.root.update()
        self.assertTrue(app._atlas.compact())


class PanelYerlesimi(unittest.TestCase):
    def test_atlasta_panel_solda_dar_sutun_birakir(self):
        import tkinter as tk
        from panel.shell import ATLAS_LEFT, ControlPanel
        self.assertEqual(ATLAS_LEFT, atlas_ui.COMPACT_W)
        root = tk.Tk()
        root.geometry("1500x900+6000+0")
        root.update()
        try:
            from test_panel import make_app
            app = make_app(root)
            app._atlas = object()
            p = ControlPanel(app, autostart=False, state_file=os.path.join(os.environ.get("TEMP", "."), "atlas_ps.json"))
            m = p.metrics()
            self.assertEqual(m["host_w"], m["W"] - ATLAS_LEFT - 14)
            app._atlas = None
            self.assertLess(p.metrics()["host_w"], m["host_w"])        # klasik: dar panel
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
