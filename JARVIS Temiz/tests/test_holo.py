"""Holografik arayuz: efekt kalitesi, animasyonlar (acilis/kapanis/gecis), pencere denetimleri (kucult/geri al/kapat),
basari-hata isigi, mesgul gostergesi, gorsellestirme bilesenleri (dugum agi, gorev akisi, zaman cizelgesi), onay penceresi,
ana ekran yorungeleri/etiketleri. Gercek tkinter penceresi ekran disinda acilir."""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_panel  # noqa: E402  (gecici ortam degiskenlerini ve PanelTestBase'i hazirlar)
from test_panel import GUI, PanelTestBase  # noqa: E402

import tkinter as tk  # noqa: E402

from panel import hud, kit, viz  # noqa: E402


def pump(root, seconds=0.8, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        if until and until():
            return True
        time.sleep(0.01)
    return bool(until and until())


class FxBase(PanelTestBase):
    def setUp(self):
        super().setUp()
        self._forced = hud.FX.forced

    def tearDown(self):
        hud.FX.forced = self._forced
        super().tearDown()


class EfektKalitesi(FxBase):
    def test_dusuk_kalitede_animasyon_aninda_biter(self):
        hud.FX.forced = 0
        got = []
        hud.anim(self.root, 300, got.append, lambda: got.append("bitti"))
        self.assertEqual(got, [1.0, "bitti"])                     # tek adim, bekleme yok

    def test_yuksek_kalitede_adim_adim_ilerler(self):
        hud.FX.forced = 2
        got = []
        h = hud.anim(self.root, 200, got.append, lambda: got.append("bitti"))
        self.assertTrue(pump(self.root, 1.0, lambda: "bitti" in got))
        vals = [g for g in got if g != "bitti"]
        self.assertGreater(len(vals), 3)
        self.assertEqual(vals, sorted(vals))                      # ilerleme geri gitmez
        self.assertEqual(vals[-1], 1.0)
        self.assertIsNone(h.job)

    def test_iptal_ve_tamamla(self):
        hud.FX.forced = 2
        got = []
        h = hud.anim(self.root, 5000, got.append, lambda: got.append("bitti"))
        h.cancel(complete=True)
        self.assertEqual(got[-2:], [1.0, "bitti"])

    def test_ayardan_kalite_okunur(self):
        import router
        hud.FX.forced = None
        for name, lvl in (("düşük", 0), ("orta", 1), ("yüksek", 2)):
            router.setting_set("fx_quality", name)
            hud.FX._at = 0.0
            self.assertEqual(hud.FX.refresh(), lvl)
        router.setting_set("fx_quality", "yüksek")
        hud.FX._at = 0.0

    def test_ayarlar_panelinde_kalite_secilir(self):
        import router
        m = self.mod("settings")
        m.fx.set("düşük")
        m.invoke("apply_fx")
        hud.FX.forced = None
        hud.FX._at = 0.0
        self.assertEqual(router.setting_get("fx_quality", ""), "düşük")
        self.assertEqual(hud.FX.refresh(), 0)
        m.fx.set("yüksek")
        m.invoke("apply_fx")


class HoloPencere(FxBase):
    def test_acilis_animasyonu_parcalari_birlestirir(self):
        hud.FX.forced = 2
        self.panel.show("home")
        self.assertLess(self.panel.host.p, 1.0)                   # animasyon basladi (cerceve henuz tam degil)
        self.assertTrue(self.panel.host_visible)
        self.assertTrue(pump(self.root, 1.5, lambda: self.panel.host._idle_job is not None))
        self.assertEqual(self.panel.host.p, 1.0)
        self.assertTrue(self.panel.host.inner.winfo_ismapped())           # yuksek kalitede ara sira tarama cizgisi planli

    def test_dusuk_kalitede_bos_durum_hareketi_yok(self):
        hud.FX.forced = 0
        self.panel.show("home")
        self.root.update()
        self.assertEqual(self.panel.host.p, 1.0)
        self.assertIsNone(self.panel.host._idle_job)
        self.assertTrue(self.panel.host.inner.winfo_ismapped())

    def test_orta_kalitede_animasyon_var_tarama_yok(self):
        hud.FX.forced = 1
        self.panel.show("home")
        pump(self.root, 1.2, lambda: self.panel.host.p >= 1.0)
        self.assertIsNone(self.panel.host._idle_job)

    def test_kapanis_animasyonu_sonunda_gizlenir(self):
        hud.FX.forced = 0
        self.panel.show("home")
        self.root.update()
        hud.FX.forced = 2
        self.panel.hide_host()
        self.assertFalse(self.panel.host_visible)                 # mantiksal durum hemen kapali
        self.assertTrue(pump(self.root, 1.0, lambda: not self.panel.host.winfo_ismapped()))
        self.assertFalse(self.panel._closing)

    def test_hizli_ac_kapat_ac_tutarli_kalir(self):
        hud.FX.forced = 2
        self.panel.show("home")
        self.root.update()
        self.panel.hide_host()
        self.root.update()
        self.panel.show("memory")                                  # kapanis bitmeden yeniden ac
        self.assertTrue(pump(self.root, 1.5, lambda: self.panel.host.p >= 1.0))
        self.assertTrue(self.panel.host_visible)
        self.assertTrue(self.panel.host.winfo_ismapped())
        self.assertTrue(self.panel.host.inner.winfo_ismapped())
        self.assertIs(self.panel.current, self.panel.by_id["memory"])

    def test_modul_gecisi_icerigi_yukler(self):
        hud.FX.forced = 0
        self.panel.show("home")
        self.root.update()
        hud.FX.forced = 2
        self.panel.show("pc")
        self.assertTrue(pump(self.root, 1.0, lambda: self.panel.host._a_reveal.job is None))
        self.assertTrue(self.panel.host.inner.winfo_ismapped())
        self.assertGreater(self.panel.host.inner.winfo_height(), 200)

    def test_kucult_ve_geri_al(self):
        hud.FX.forced = 0
        m = self.mod("memory")
        full_h = self.panel.host.winfo_height()
        self.panel.toggle_minimize()
        self.root.update()
        self.assertTrue(self.panel.host.minimized)
        self.assertFalse(self.panel.host.inner.winfo_ismapped())
        self.assertEqual(self.panel.host.winfo_height(), hud.HEADER_H + 12)
        self.assertTrue(self.panel.host_visible)
        self.assertIs(self.panel.current, m)                       # modul durumu korunur
        self.assertTrue(m.built)
        self.panel.toggle_minimize()
        self.root.update()
        self.assertFalse(self.panel.host.minimized)
        self.assertTrue(self.panel.host.inner.winfo_ismapped())
        self.assertEqual(self.panel.host.winfo_height(), full_h)

    def test_baslik_denetimleri_gercek_islevlere_bagli(self):
        hud.FX.forced = 0
        m = self.mod("memory")
        self.root.update()
        h = self.panel.host
        h.redraw()
        self.assertEqual(set(h._ctl), {"min", "restore", "close"})

        def click(name):
            x0, y0, x1, y1 = h._ctl[name]
            h._click(types.SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
        click("min")
        self.assertTrue(h.minimized)
        h.redraw()
        click("restore")                                           # kucukken 'geri al' kutusu pencereyi buyutur
        self.assertFalse(h.minimized)
        h.redraw()
        click("close")
        self.root.update()
        self.assertFalse(self.panel.host_visible)
        self.assertFalse(h.winfo_ismapped())
        self.assertIsNone(self.panel.current)
        self.assertTrue(m.built)                                   # modul kapatilinca silinmez

    def test_hover_vurgusu(self):
        hud.FX.forced = 0
        self.mod("home")
        h = self.panel.host
        h.redraw()
        x0, y0, x1, y1 = h._ctl["close"]
        h._motion(types.SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2))
        self.assertEqual(h.hover, "close")
        h._motion(types.SimpleNamespace(x=5, y=500))
        self.assertIsNone(h.hover)

    def test_basari_ve_hata_isigi(self):
        hud.FX.forced = 2
        m = self.mod("home")
        pump(self.root, 1.2, lambda: self.panel.host.p >= 1.0)
        self.panel.message(m, "oldu", "ok")
        self.assertEqual(self.panel.host.flash_col, hud.GOOD)
        self.assertTrue(pump(self.root, 1.2, lambda: self.panel.host.flash_col is None))
        self.panel.message(m, "patladi", "err")
        self.assertEqual(self.panel.host.flash_col, hud.BAD)
        pump(self.root, 1.2, lambda: self.panel.host.flash_col is None)
        self.panel.message(m, "bilgi", "info")                    # bilgi mesajinda isik yok
        self.assertIsNone(self.panel.host.flash_col)

    def test_mesgul_gostergesi_gercek_duruma_bagli(self):
        hud.FX.forced = 0
        m = self.mod("research")
        with mock.patch.object(type(m), "is_busy", return_value=True):
            self.panel.refresh_status()
            self.assertIsNotNone(self.panel.host.busy_phase)
        self.panel.refresh_status()
        self.assertIsNone(self.panel.host.busy_phase)

    def test_yeniden_boyutlandirmada_cerceve_yeniden_cizilir(self):
        hud.FX.forced = 0
        self.mod("home")
        self.root.geometry("1300x800+6000+0")
        self.root.update()
        self.panel.relayout()
        self.root.update()
        w = self.panel.host.winfo_width()
        self.assertGreater(w, 300)
        self.assertGreater(len(self.panel.host.chrome.find_all()), 20)
        self.assertEqual(self.panel.host.title.winfo_x(), 18)

    def test_kucultme_durumu_kalici(self):
        hud.FX.forced = 0
        self.mod("home")
        self.panel.toggle_minimize()
        self.assertTrue(self.panel.state["minimized"])
        self.panel.toggle_minimize()
        self.assertFalse(self.panel.state["minimized"])


class Bilesenler(FxBase):
    def test_kart_kose_parantezli_ve_baslikli(self):
        c = kit.card(self.root, "deneme")
        self.assertEqual(len([w for w in c.winfo_children() if isinstance(w, tk.Canvas)]), 4)
        texts = [w.cget("text") for r in c.winfo_children() if isinstance(r, tk.Frame) for w in r.winfo_children()
                 if isinstance(w, tk.Label)]
        self.assertTrue(any("DENEME" in t for t in texts))
        c.destroy()

    def test_buton_fare_gecisi(self):
        hud.FX.forced = 0
        b = kit.btn(self.root, "x", lambda: None, "normal")
        b.pack()
        self.root.update()
        before = b.cget("bg")
        b.event_generate("<Enter>")
        self.root.update()
        self.assertNotEqual(b.cget("bg"), before)                 # hover'da renk degisir
        b.event_generate("<Leave>")
        self.root.update()
        self.assertEqual(b.cget("bg"), before)
        b.destroy()

    def test_pasif_buton_hover_yapmaz(self):
        hud.FX.forced = 0
        b = kit.btn(self.root, "x", lambda: None, enabled=False)
        before = b.cget("bg")
        b.event_generate("<Enter>")
        self.root.update()
        self.assertEqual(b.cget("bg"), before)
        b.destroy()

    def test_ilerleme_cubugu(self):
        b = kit.progress(self.root)
        b.pack(fill="x")
        self.root.update()
        self.assertEqual(b["value"], 0)
        b["value"] = 55
        self.assertEqual(b["value"], 55)
        b["value"] = 500
        self.assertEqual(b["value"], 100)
        self.assertGreater(len(b.find_all()), 5)
        b.destroy()

    def test_canli_cubuk_gecmis_sinirli(self):
        b = viz.LiveBar(self.root, keep=10)
        b.pack(fill="x")
        self.root.update()
        for i in range(25):
            b["value"] = i * 4
        self.assertEqual(len(b.hist), 10)
        self.assertEqual(b["value"], 96)
        b.destroy()

    def test_dugum_agi_gercek_kayitlardan(self):
        items = [{"id": i, "kind": k, "text": t, "importance": 3, "status": "active"} for i, (k, t) in enumerate((
            ("fact", "Kaan tkinter kullaniyor"), ("fact", "tkinter arayuz gelistiriyor"), ("task", "toplanti hazirligi"),
            ("preference", "kahveyi sutsuz sever"), ("project", "jarvis arayuz projesi")))]
        picked = []
        g = viz.NodeGraph(self.root, 220, {"fact": "bilgi"}, on_pick=picked.append)
        g.pack(fill="x")
        self.root.update()
        g.set_items(items)
        self.assertEqual(len(g.nodes), 5)
        self.assertEqual(set(g.hubs), {"fact", "task", "preference", "project"})
        self.assertTrue(any({i, j} == {0, 1} for i, j in g.links))  # ortak 'tkinter' kelimesi baglanti kurar
        nx, ny, _ = g.nodes[2]
        g._motion(types.SimpleNamespace(x=nx, y=ny))
        self.assertEqual(g.hover, 2)
        g._click(types.SimpleNamespace(x=nx, y=ny))
        self.assertEqual(picked[-1]["id"], g.nodes[2][2]["id"])      # dugumler tur sirasiyla dizilir
        g.select_id(4)
        self.assertEqual(g.nodes[g.selected][2]["id"], 4)
        g._motion(types.SimpleNamespace(x=2, y=2))
        self.assertIsNone(g.hover)
        g.destroy()

    def test_dugum_agi_bos_durum(self):
        g = viz.NodeGraph(self.root, 200)
        g.pack(fill="x")
        self.root.update()
        g.set_items([])
        texts = [g.itemcget(i, "text") for i in g.find_all() if g.type(i) == "text"]
        self.assertTrue(any("Henüz hafıza kaydı yok" in t for t in texts))
        g.destroy()

    def test_gorev_akisi(self):
        hud.FX.forced = 0
        f = viz.FlowChain(self.root)
        f.pack(fill="x")
        self.root.update()
        f.set_rows([])
        self.assertTrue(any("Çalışan ya da biten iş yok" in f.itemcget(i, "text") for i in f.find_all() if f.type(i) == "text"))
        f.set_rows([{"label": "A", "module": "research", "state": "running", "pct": 40, "elapsed": 3},
                    {"label": "B", "module": "screen", "state": "done", "pct": 100, "elapsed": 1},
                    {"label": "C", "module": "x", "state": "error", "pct": 0, "elapsed": 0}])
        arcs = [i for i in f.find_all() if f.type(i) == "arc"]
        self.assertEqual(len(arcs), 2)                             # calisan ve biten gorevin ilerleme yayi
        self.assertGreaterEqual(int(f.cget("height")), 110)
        f.stop()
        f.destroy()

    def test_gorev_akisi_animasyon_zamanlayicisi_yalniz_calisirken(self):
        hud.FX.forced = 2
        f = viz.FlowChain(self.root)
        f.pack(fill="x")
        self.root.update()
        f.set_rows([{"label": "A", "module": "m", "state": "done", "pct": 100, "elapsed": 1}])
        self.assertIsNone(f._job)                                  # bitmis isler: hareket yok
        f.set_rows([{"label": "A", "module": "m", "state": "running", "pct": 10, "elapsed": 1}])
        self.assertIsNotNone(f._job)
        p0 = f.phase
        pump(self.root, 0.5)
        self.assertGreater(f.phase, p0)
        f.set_rows([])
        pump(self.root, 0.3)
        self.assertIsNone(f._job)
        f.destroy()

    def test_zaman_cizelgesi(self):
        picked = []
        t = viz.Timeline(self.root, on_pick=picked.append)
        t.pack(fill="x")
        self.root.update()
        t.set_analysis(None)
        self.assertTrue(any("Henüz analiz yok" in t.itemcget(i, "text") for i in t.find_all() if t.type(i) == "text"))
        a = {"info": {"duration": 600.0}, "curve": [0.2, 0.5, 0.9] * 20,
             "moments": [{"id": 1, "s": 100, "e": 160, "score": 80, "title": "a"},
                         {"id": 2, "s": 400, "e": 450, "score": 70, "title": "b"}]}
        t.set_analysis(a, {2})
        w = max(t.winfo_width(), 300)
        x = (t._x(100, w) + t._x(160, w)) / 2
        self.assertEqual(t._at(x), 1)
        self.assertIsNone(t._at(t._x(300, w)))
        t._click(types.SimpleNamespace(x=x, y=40))
        self.assertEqual(picked, [1])
        self.assertGreater(len([i for i in t.find_all() if t.type(i) == "rectangle"]), 1)
        t.destroy()

    def test_modullerde_gorsellestirme_bagli(self):
        m = self.mod("memory")
        self.assertIsInstance(m.graph, viz.NodeGraph)
        m = self.mod("tasks")
        self.assertIsInstance(m.flow, viz.FlowChain)
        m = self.mod("shorts")
        self.assertIsInstance(m.tl, viz.Timeline)
        m = self.mod("system")
        self.assertIsInstance(m.bars["cpu"][0], viz.LiveBar)
        m = self.mod("pc")
        self.assertIn("cpu", m.res_bars)
        m.tick()
        self.assertTrue(m.res_bars["cpu"][1].cget("text").startswith("%"))


class OnayPenceresi(FxBase):
    def _click_later(self, text, delay=150):
        def go():
            for w in self.root.winfo_children():
                if isinstance(w, tk.Toplevel):
                    for b in _walk(w):
                        if isinstance(b, tk.Button) and b.cget("text") == text:
                            b.invoke()
                            return
            self.root.after(50, go)
        self.root.after(delay, go)

    def test_onayla_ve_vazgec(self):
        self.confirm.stop()                                        # gercek pencere
        try:
            hud.FX.forced = 0
            self._click_later("Onayla")
            self.assertTrue(kit.confirm_dialog(self.root, "Sil", "Emin misin?", True))
            self._click_later("Vazgeç")
            self.assertFalse(kit.confirm_dialog(self.root, "Sil", "Emin misin?", True))
            hud.FX.forced = 2                                      # animasyonlu acilista da calisir
            self._click_later("Onayla", 600)
            self.assertTrue(kit.confirm_dialog(self.root, "Kaydet", "Devam?", False, ok="Onayla"))
        finally:
            self.confirm_mock = self.confirm.start()


class AyriPencereler(FxBase):
    """Hafiza ve Studio'nun ayri pencereleri holografik cerceve alir; islevleri aynen calisir."""

    def _deco_count(self, win):
        canv = [w for w in win.winfo_children() if isinstance(w, tk.Canvas) and int(w.cget("width")) == 24]
        lines = [w for w in win.winfo_children() if isinstance(w, tk.Frame) and int(w.cget("height")) == 1 and w.place_info()]
        return len(canv), len(lines)

    def test_genel_cerceve_ve_belirme(self):
        win = tk.Toplevel(self.root)
        win.geometry("400x300+6000+0")
        hud.FX.forced = 0
        items = hud.decorate_window(win, "#05090d")
        self.root.update()
        self.assertEqual(self._deco_count(win), (4, 2))
        self.assertEqual(len(items), 6)
        win.destroy()
        hud.FX.forced = 2
        win = tk.Toplevel(self.root)
        win.geometry("400x300+6000+0")
        hud.decorate_window(win, "#05090d")
        self.assertLess(float(win.attributes("-alpha")), 1.0)             # belirme basladi
        self.assertTrue(pump(self.root, 1.0, lambda: float(win.attributes("-alpha")) >= 0.999))
        win.destroy()

    def test_hafiza_penceresi_cerceveli_ve_islevsel(self):
        import bellek
        import bellek_ui
        hud.FX.forced = 0
        bellek_ui._open = None
        bellek_ui.open_window(self.root)
        w = bellek_ui._open
        self.root.update()
        try:
            self.assertEqual(self._deco_count(w.win), (4, 2))
            self.assertTrue(w.win.winfo_exists())
            bellek.save("holografik cerceve testi kaydi", "note", 2, "user")
            w.refresh()
            self.assertTrue(any("holografik" in str(w.tv.item(i, "values")) for i in w.tv.get_children()))
        finally:
            w.win.destroy()
            bellek_ui._open = None

    def test_studio_penceresi_cerceveli(self):
        from studio import ui as sui
        hud.FX.forced = 0
        sui._open = None
        try:
            sui.open_window(self.root)
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"Studio penceresi bu ortamda acilamadi: {exc}")
        w = sui._open
        self.root.update()
        try:
            self.assertEqual(self._deco_count(w.win), (4, 2))
        finally:
            try:
                w.win.destroy()
            except tk.TclError:
                pass
            sui._open = None


def _walk(w):
    for ch in w.winfo_children():
        yield ch
        yield from _walk(ch)


@unittest.skipUnless(GUI, "GUI testleri kapali")
class AnaEkran(unittest.TestCase):
    """jarvis.App cizimi: yorungeler ve gercek veri etiketleri, kaliteye gore."""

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
        cls._load_settings = jarvis.load_settings              # bu testler KLASIK arayuzun cizimini dener (atlas: test_atlas.py)
        jarvis.load_settings = lambda: {**cls._load_settings(), "ui_theme": "klasik"}
        cls.app = jarvis.App()
        cls.app.root.geometry("1900x1000+6000+0")
        cls.app.root.update()

    @classmethod
    def tearDownClass(cls):
        import jarvis
        jarvis.load_settings = cls._load_settings
        tk.Wm.wm_geometry = tk.Wm.geometry = cls._orig
        hud.FX.forced = None
        try:
            cls.app.root.destroy()
        except tk.TclError:
            pass

    def _texts(self):
        c = self.app.canvas
        return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]

    def test_yuksek_kalite_yorunge_ve_etiketler(self):
        hud.FX.forced = 2
        self.app.draw()
        t = self._texts()
        for label in ("MİKROFON", "MODEL", "KONUŞMA", "AÇIK KALMA"):
            self.assertIn(label, t)
        self.assertTrue(any(v.endswith("MESAJ") for v in t))
        ovals = [i for i in self.app.canvas.find_all() if self.app.canvas.type(i) == "oval"]
        self.assertGreaterEqual(len(ovals), 6)                      # yorunge dugumleri (3 x 2)

    def test_dusuk_kalitede_yorunge_ve_etiket_yok(self):
        hud.FX.forced = 0
        self.app.draw()
        t = self._texts()
        self.assertNotIn("AÇIK KALMA", t)
        self.assertIn("S İ S T E M", t)                             # sol panel (sistem gostergeleri) kalir
        hud.FX.forced = 2

    def test_etiketler_gercek_degerleri_gosterir(self):
        hud.FX.forced = 2
        self.app.history.extend([("00:00", "user", "a"), ("00:01", "jarvis", "b")])
        self.app.core.muted = True
        self.app.draw()
        t = self._texts()
        self.assertIn("KAPALI", t)
        self.assertIn(f"{len(self.app.history)} MESAJ", t)
        self.app.core.muted = False
        self.app.history.clear()

    def test_dar_pencerede_etiketler_yan_panellere_binmez(self):
        hud.FX.forced = 2
        self.app.root.geometry("1100x700+6000+0")
        self.app.root.update()
        try:
            self.app.draw()                                         # hata vermeden ciz; sigmayan etiketler atlanir
            for it in self.app.canvas.find_all():
                if self.app.canvas.type(it) == "text" and self.app.canvas.itemcget(it, "text") == "AÇIK KALMA":
                    x = self.app.canvas.coords(it)[0]
                    self.assertGreater(x, 331 - 120)
        finally:
            self.app.root.geometry("1900x1000+6000+0")
            self.app.root.update()


if __name__ == "__main__":
    unittest.main(verbosity=2)
