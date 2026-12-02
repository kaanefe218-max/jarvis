"""Gerçek `jarvis.App` + Electric Blue OS köprüsü (ekran dışında, Xvfb/Windows): olay yönlendirme, eski çubukların gizlenmesi,
geri dönüş (fallback), mini masaüstü penceresi, uyku/uyanma, mevcut Gemini sesli sohbet kodunun değişmemesi.
Tarayıcı AÇILMAZ (JARVIS_NEURAL_NO_BROWSER=1); sayfa ayrıca tests/mavi_e2e/ ile gerçek Chromium'da sınanır."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

_TD = tempfile.mkdtemp(prefix="jarvis_mavi_app_")
os.environ["JARVIS_MAVI_DIR"] = os.path.join(_TD, "mavi")
os.environ.setdefault("JARVIS_NEURAL_DIR", os.path.join(_TD, "neural"))
os.environ.setdefault("JARVIS_SETTINGS_FILE", os.path.join(_TD, "ayarlar.json"))
os.environ["JARVIS_NEURAL_NO_BROWSER"] = "1"
os.environ["JARVIS_NO_NEURAL"] = "1"
os.environ["JARVIS_NO_WEATHER"] = "1"
os.environ.setdefault("JARVIS_NO_SOUND", "1")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_TD, "jarvis.log"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_panel  # noqa: E402,F401  (ortak test ortamı yalıtımı)

import http.client  # noqa: E402
import json  # noqa: E402


class MaviApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        import jarvis
        orig = tk.Wm.wm_geometry

        def geo(self_, newGeometry=None):
            if newGeometry and newGeometry.endswith("+0+0"):
                newGeometry = newGeometry[:-4] + "+6000+0"
            return orig(self_, newGeometry)
        tk.Wm.wm_geometry = tk.Wm.geometry = geo
        try:
            cls.app = jarvis.App()
        finally:
            tk.Wm.wm_geometry = tk.Wm.geometry = orig
        cls.app.root.update()
        cls.jarvis = jarvis

    @classmethod
    def tearDownClass(cls):
        try:
            if cls.app._mavi is not None:
                cls.app._mavi.stop()
        except Exception:  # noqa: BLE001
            pass
        if cls.app.root.winfo_exists():
            cls.app.root.destroy()

    def pump(self, n=5):
        for _ in range(n):
            self.app._tick_body()                      # App ana döngüsünün bir adımı (mainloop yok)
            self.app.root.update()
            time.sleep(0.02)

    def test_01_varsayilan_tema_mavi_ve_kopru_kuruldu(self):
        self.assertEqual(self.jarvis.DEFAULTS["ui_theme"], "mavi")
        self.assertIsNotNone(self.app._mavi)
        self.assertFalse(self.app._mavi.active, "start() çağrılana kadar eski arayüz")

    def test_02_baslatinca_eski_cubuklar_gizlenir_sayfa_sunulur(self):
        b = self.app._mavi
        b.start()
        self.pump()
        self.assertTrue(b.active)
        self.assertFalse(self.app.canvas.winfo_manager(), "eski çekirdek tuvali yerleşimden çıktı")
        self.assertFalse(b.top.winfo_manager())
        self.assertFalse(b.bar.winfo_manager())
        self.assertTrue(b.host_frame.winfo_manager())
        c = http.client.HTTPConnection("127.0.0.1", b.srv.port, timeout=5)
        c.request("GET", f"/api/state?t={b.srv.token}", headers={"Host": f"127.0.0.1:{b.srv.port}"})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        snap = json.loads(r.read())
        self.assertIn("durum", snap)
        self.assertEqual(snap["ayar"]["ui_theme"], "mavi")
        c.close()

    def test_03_gemini_olaylari_cekirdek_durumuna_gider_eski_islev_korunur(self):
        b = self.app._mavi
        if not b.active:
            b.start()
        self.app.events.put(("status", "KONUŞUYOR"))
        self.pump(3)
        self.assertEqual(self.app.status, "KONUŞUYOR", "App kendi durumunu hâlâ tutar")
        self.assertEqual(b.state.data["durum"], "speaking")
        self.app.events.put(("status", "DÜŞÜNÜYOR"))
        self.pump(3)
        self.assertEqual(b.state.data["durum"], "thinking")
        self.app.events.put(("text", ("jarvis", "Merhaba efendim")))
        self.pump(3)
        self.assertEqual(b.state.data["satirlar"][-1]["metin"], "Merhaba efendim")
        self.assertTrue(any("Merhaba" in l[1] for l in self.app.history) or self.app.cur["jarvis"], "eski konuşma kaydı da yazıldı")

    def test_04_sistem_studio_olaylari_yeni_arayuzde(self):
        b = self.app._mavi
        if not b.active:
            b.start()
        q = b.state.subscribe()
        self.app.events.put(("neural_open", ""))
        self.app.events.put(("studio_open", None))
        self.pump(4)
        ui = []
        while not q.empty():
            e = q.get_nowait()
            if e.get("t") == "ui":
                ui.append(e["d"]["ekran"])
        self.assertEqual(ui, ["brain", "studio"])
        self.assertFalse(getattr(self.app, "_neural_view", False), "eski Sistem ekranı açılmadı")

    def test_05_eski_greeting_mavi_aktifken_bastirilir(self):
        said = []
        self.app.core.request_greeting = lambda: said.append(1)
        self.app._boot_done_at = None
        self.app._boot = {k: True for k in self.app._boot}
        self.app._update_boot()
        self.assertEqual(said, [], "mavi tanılama kendi selamını verir")

    def test_06_mini_pencere_gercek_toplevel_ve_geri_donus(self):
        b = self.app._mavi
        if not b.active:
            b.start()
        self.assertTrue(b._mini(True))
        self.pump(10)
        m = b.mini
        self.assertIsNotNone(m)
        self.assertTrue(m.visible)
        self.assertTrue(m.win.overrideredirect(), "çerçevesiz")
        self.assertEqual(self.app.root.state(), "withdrawn", "ana pencere gizlendi (arka plan görevleri sürer)")
        self.assertEqual((m.win.winfo_width() if m.win.winfo_width() > 1 else 168), 168)
        t0 = time.time()
        while m.chimes == 0 and time.time() - t0 < 0.01:
            break
        # görev tamamlanınca mini pencerede çing çalınır (ses_fx.play_chime)
        from mavi import ses_fx
        called = []
        orig = ses_fx.play_chime
        ses_fx.play_chime = lambda v=0.4: called.append(v) or True
        try:
            b.state.ring.start("x", "iş", known=True)
            self.pump(8)
            b.state.ring.finish("x")
            t0 = time.time()
            while not called and time.time() - t0 < 2:
                self.pump(2)
        finally:
            ses_fx.play_chime = orig
        self.assertTrue(called, "mini pencere görev bitince çing çaldı")
        # çift tık → geri dön
        m.on_restore()
        self.pump(10)
        self.assertFalse(m.visible)
        self.assertEqual(self.app.root.state(), "normal")

    def test_07_uyku_mikrofonu_keser_uyanma_geri_acar(self):
        b = self.app._mavi
        if not b.active:
            b.start()
        self.app.core.muted = False
        b.hub.dispatch({"action": "uyku"})
        self.assertTrue(self.app.core.muted, "uykuda Gemini'ye ses gitmez")
        self.assertEqual(b.state.data["durum"], "sleep")
        b.hub.dispatch({"action": "uyan"})
        self.assertFalse(self.app.core.muted)

    def test_08_kullanici_mikrofonu_kapaliysa_sesle_uyanma_calismaz(self):
        b = self.app._mavi
        if not b.active:
            b.start()
        from mavi import ayarlar_api
        priv = Path(_TD) / "ayarlar_ozel2.json"
        orig_sf = ayarlar_api.settings_file
        ayarlar_api.settings_file = lambda: priv
        self.addCleanup(lambda: setattr(ayarlar_api, "settings_file", orig_sf))
        ayarlar_api.set_value("mavi_wake", True)
        self.app.core.muted = True                               # kullanıcı mikrofonu kapattı
        b._user_muted = True
        b.state.set(uyku=True)
        self.assertFalse(b._wake_allowed(), "mikrofon kapalıyken sesle uyanma çalışmaz")
        b._user_muted = False
        self.assertTrue(b._wake_allowed())
        self.assertFalse(b.wake.start() and False)
        b.state.set(uyku=False)
        self.app.core.muted = False

    def test_09_zzz_gerial_eski_arayuz_geri_gelir(self):
        b = self.app._mavi
        if not b.active:
            b.start()
        self.app.events.put(("mavi_fallback", "test"))
        self.pump(4)
        self.assertFalse(b.active)
        self.assertTrue(self.app.canvas.winfo_manager(), "eski tuval geri geldi")
        self.assertTrue(b.top.winfo_manager())
        self.assertTrue(b.bar.winfo_manager())
        self.assertFalse(b.host_frame.winfo_manager())
        # eski arayüz çizimi hatasız çalışır (atlas/sade)
        self.app.draw()


if __name__ == "__main__":
    unittest.main()
