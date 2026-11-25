"""Kaynak tuketimi: uzun calismada bellek / is parcacigi / tuval ogesi / bekleyen zamanlayici SINIRSIZ BUYUMEMELI.
Kisa surumdur (birkac saniye); uzun sureli olcum icin tests/dayaniklilik_soak.py elle calistirilir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import gc
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402
from test_panel import GUI, PanelTestBase  # noqa: E402

import tkinter as tk  # noqa: E402

from panel import hud  # noqa: E402


def pending_after(root) -> int:
    return len(root.tk.splitlist(root.tk.call("after", "info")))


class PanelKaynak(PanelTestBase):
    def setUp(self):
        super().setUp()
        self._forced = hud.FX.forced
        hud.FX.forced = 0

    def tearDown(self):
        hud.FX.forced = self._forced
        super().tearDown()

    def test_ac_kapat_dongusu_zamanlayici_ve_widget_biriktirmez(self):
        ids = ["home", "memory", "pc", "system", "tasks", "settings"]
        for mid in ids:                                           # isinma: moduller bir kez kurulsun
            self.panel.show(mid)
            self.root.update()
        self.panel.hide_host()
        self.root.update()
        gc.collect()
        base_after = pending_after(self.root)
        base_children = len(self.root.winfo_children())
        for i in range(60):
            self.panel.show(ids[i % len(ids)])
            self.root.update()
            if i % 3 == 0:
                self.panel.toggle_minimize()
                self.panel.toggle_minimize()
            self.panel.hide_host()
            self.root.update()
        self.assertLessEqual(len(self.root.winfo_children()), base_children + 1)      # yeni Toplevel/pencere sizintisi yok
        self.assertLessEqual(pending_after(self.root), base_after + 4)                # bekleyen zamanlayicilar birikmiyor

    def test_animasyonlu_ac_kapat_zamanlayici_biriktirmez(self):
        hud.FX.forced = 2
        self.panel.show("home")
        end = time.monotonic() + 0.8
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)
        self.panel.hide_host()
        end = time.monotonic() + 0.6
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)
        base = pending_after(self.root)
        for i in range(25):                                       # hizli ac/kapat/ac: iptal edilen animasyonlar temizlenmeli
            self.panel.show("home" if i % 2 else "pc")
            self.root.update()
            self.panel.hide_host()
            self.root.update()
        end = time.monotonic() + 0.8
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)
        self.assertLessEqual(pending_after(self.root), base + 4)
        self.assertFalse(self.panel._closing)

    def test_mesaj_seli_bellegi_sisirmez(self):
        m = self.mod("home")
        for i in range(2000):
            self.panel.message(m, f"mesaj {i}", "info")
        self.assertLessEqual(len(self.panel.last_msg), len(self.panel.modules))     # modul basina tek mesaj tutulur


@unittest.skipUnless(GUI, "GUI testleri kapali")
class AnaEkranKaynak(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jarvis
        orig = tk.Wm.wm_geometry

        def geo(self, newGeometry=None):
            if newGeometry and newGeometry.endswith("+0+0"):
                newGeometry = newGeometry[:-4] + "+6000+0"
            return orig(self, newGeometry)
        cls._orig = orig
        tk.Wm.wm_geometry = tk.Wm.geometry = geo
        cls.app = jarvis.App()
        cls.app.root.update()

    @classmethod
    def tearDownClass(cls):
        tk.Wm.wm_geometry = tk.Wm.geometry = cls._orig
        hud.FX.forced = None
        try:
            cls.app.root.destroy()
        except tk.TclError:
            pass

    def test_cizim_dongusu_sinirsiz_buyumez(self):
        import psutil
        app = self.app
        hud.FX.forced = 2
        app._boot_done_at = time.monotonic() - 99
        for k in app._boot:
            app._boot[k] = True
        proc = psutil.Process()
        statuses = ["DİNLİYOR", "DÜŞÜNÜYOR", "KONUŞUYOR", "DİNLİYOR"]

        def run(n, start=0):
            for i in range(start, start + n):
                if i % 7 == 0:
                    app.events.put(("status", statuses[(i // 7) % 4]))
                if i % 11 == 0:
                    app.events.put(("text", ("user" if i % 2 else "jarvis", f"mesaj {i} " + "x" * 30)))
                if i % 50 == 0:
                    app.events.put(("turn_end", None))
                app.tick()
                app.root.update_idletasks()
        run(150)                                                  # isinma
        gc.collect()
        rss0, thr0 = proc.memory_info().rss / 1e6, threading.active_count()
        items0 = len(app.canvas.find_all())
        run(500, 150)
        gc.collect()
        rss1, thr1 = proc.memory_info().rss / 1e6, threading.active_count()
        items1 = len(app.canvas.find_all())
        self.assertLess(rss1 - rss0, 30, f"bellek {rss1 - rss0:.0f} MB artti")
        self.assertLessEqual(thr1, thr0 + 1)
        self.assertLess(items1, items0 * 1.6 + 30, f"tuval ogesi {items0} -> {items1}")
        self.assertLessEqual(len(app.lines), 6)
        self.assertLessEqual(len(app.history), 500)

    def test_tick_hatasi_donguyu_durdurmaz(self):
        from unittest import mock
        app = self.app
        calls = []
        with mock.patch.object(app, "_tick_body", side_effect=RuntimeError("deneme")):
            with mock.patch.object(app.root, "after", side_effect=lambda ms, fn=None, *a: calls.append(ms)):
                app.tick()
        self.assertEqual(calls, [100])                            # hata sonrasi bir sonraki kare yine planlanir


if __name__ == "__main__":
    unittest.main(verbosity=2)
