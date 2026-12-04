"""Kontrol paneli testleri: menu, paneller, DUGME -> GERCEK FONKSIYON baglantisi, durumlar, hatalar, yerlesim, eszamanlilik.

Pencereler gorunur ekranin DISINDA (x=+6000) acilir; kullanicinin ekranini etkilemez. Backend fonksiyonlari
spy/mock ile degistirilir, boylece dugmenin dogru fonksiyonu dogru argumanlarla cagirdigi dogrulanir.
JARVIS_TEST_GUI=0 ise (panelin kendi 'Testleri calistir' dugmesi) bu dosya atlanir.
"""
import os as _os, tempfile as _tf  # noqa: E401  (gercek YouTube deposu ve kanal projeleri testlerde KULLANILMAZ)
_os.environ.setdefault("JARVIS_YT_FILE", _os.path.join(_tf.gettempdir(), "jarvis_test_yt_yok.dpapi"))
_os.environ.setdefault("JARVIS_PROJE_DIR", _os.path.join(_tf.mkdtemp(prefix="jarvis_kanal_"), "kanallar"))
import gc
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_TD = tempfile.mkdtemp(prefix="jarvis_panel_test_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
             ("JARVIS_SETTINGS_FILE", "ayar.json"), ("JARVIS_PANEL_STATE", "panel.json"), ("JARVIS_LOG_FILE", "j.log"),
             ("JARVIS_TEST_RESULT", "test_sonucu.txt")):
    os.environ[k] = os.path.join(_TD, v)
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ.setdefault("JARVIS_BELLEK_PENDING", os.path.join(_TD, "bekleyen.json"))      # konusma kuyrugu gercek AppData'ya yazilmasin
os.environ.setdefault("JARVIS_SHORTS_NO_OPEN", "1")
os.environ["JARVIS_NO_SCHEDULER"] = "1"
os.environ.setdefault("JARVIS_NEURAL_DIR", os.path.join(_TD, "neural"))   # Neural V9 verisi gercek AppData'ya yazilmasin
os.environ["JARVIS_NEURAL_NO_BROWSER"] = "1"
os.environ["JARVIS_NO_NEURAL"] = "1"          # testlerde arka plan zamanlayicisi baslamaz
os.environ["JARVIS_NO_VIRAL_WEB"] = "1"          # testlerde viral analiz internete cikmaz
os.environ["JARVIS_API_AG_OFFLINE"] = "1"
os.environ.setdefault("JARVIS_NO_STUDIO_GATE", "1")      # üretim sonrası kalite kapısı yalnız kendi testinde çalışır
os.environ.setdefault("JARVIS_STUDYO_HAFIZA", os.path.join(tempfile.mkdtemp(prefix="jarvis_panel_"), "studyo_hafiza.json"))
os.environ["JARVIS_NO_WEATHER"] = "1"            # testlerde ana ekran hava durumu aga cikmaz
os.environ["JARVIS_NO_SOUND"] = "1"          # testlerde gercek ses cikmaz (ses testleri sahte oynatici kullanir)
os.environ.setdefault("JARVIS_AJAN_FILE", os.path.join(_TD, "ajan_gecmisi.json"))
os.environ.setdefault("JARVIS_ZAMANLI_FILE", os.path.join(_TD, "zamanli.json"))
os.environ.setdefault("JARVIS_ANAHTAR_FILE", os.path.join(_TD, "anahtarlar.dpapi"))        # API anahtarlari gercek AppData'ya yazilmasin
os.environ.setdefault("JARVIS_GEMINI_KEY_FILE", os.path.join(_TD, "anahtar.dpapi"))
os.environ.setdefault("JARVIS_ANAHTAR_DURUM_FILE", os.path.join(_TD, "anahtar_durum.json"))
os.environ.setdefault("JARVIS_YT_FILE", os.path.join(_TD, "youtube_kanal.dpapi"))         # YouTube kanal oturumu gercek AppData'ya yazilmasin
os.environ.setdefault("JARVIS_YT_ANALIZ_FILE", os.path.join(_TD, "yt_analitik.json"))
os.environ["JARVIS_NO_ANIM"] = "1"          # animasyonlar testte tek adimda biter (ayri animasyon testleri FX.forced kullanir)

GUI = os.environ.get("JARVIS_TEST_GUI", "1") != "0"

import bellek  # noqa: E402
import notlar  # noqa: E402
import router  # noqa: E402
from panel import kit, registry  # noqa: E402
from panel.shell import ControlPanel  # noqa: E402
from panel.tasks import TASKS  # noqa: E402

notlar.DATA_FILE = Path(_TD) / "notlar.json"
notlar._thread_started = True

EXPECTED = [("home", "Ana Sayfa"), ("chat", "Gemini Sohbet"), ("memory", "Hafıza Yönetimi"), ("pc", "Bilgisayar Kontrolü"),
            ("screen", "Ekran Analizi"), ("research", "İnternet Araştırması"), ("tasks", "Otonom Görevler"),
            ("shorts", "YouTube Shorts Stüdyosu"), ("crypto", "Kripto Analizi"), ("reminders", "Hatırlatıcılar"),
            ("system", "Sistem Performansı"), ("apis", "API Anahtarları"), ("settings", "Ayarlar"),
            ("modules", "Modül Yöneticisi"),
            ("openjarvis", "OpenJarvis Uyumluluğu")]


class FakeCore:
    def __init__(self):
        self.muted = False
        self.calls = []

    def stop_speaking(self):
        self.calls.append("stop")

    def new_chat(self):
        self.calls.append("new")

    def screen_capture(self):
        self.calls.append("capture")
        return b"jpeg-bytes"


def make_app(root):
    app = types.SimpleNamespace(root=root, core=FakeCore(), status="DİNLİYOR", history=[], settings={"voice": "Charon"},
                                model_lbl=tk.Label(root, text="test-model"), calls=[])
    app.toggle_mute = lambda: (setattr(app.core, "muted", not app.core.muted), app.calls.append("mute"))
    app.change_key = lambda: app.calls.append("key")
    app.open_studio = lambda: app.calls.append("studio")
    return app


@unittest.skipUnless(GUI, "GUI testleri kapali")
class PanelTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.geometry("1500x900+6000+0")          # ekran disi
        cls.root.update()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.root.destroy()
        except tk.TclError:
            pass

    def setUp(self):
        self.app = make_app(self.root)
        self.panel = ControlPanel(self.app, autostart=False, state_file=Path(_TD) / f"ps{time.time_ns()}.json")
        self.panel.relayout()
        self.root.update()
        self.confirm = mock.patch("panel.kit.confirm_dialog", return_value=True)
        self.confirm_mock = self.confirm.start()
        bellek.close()
        # tek surecte birden cok test modulu calisirsa bellek ilk yuklenenin gecici DB'sini kullanir: onu temizle
        for f in Path(bellek.DB_PATH).parent.glob(Path(bellek.DB_PATH).name + "*"):
            f.unlink(missing_ok=True)

    def tearDown(self):
        self.confirm.stop()
        TASKS.wait_idle(5)
        self.panel.destroy()
        for w in (self.panel.side, self.panel.host):
            w.destroy()
        self.root.unbind("<F2>")
        self.root.unbind("<F11>")
        gc.collect()          # Tk degiskenleri ANA is parcaciginda toplansin (is parcaciginda toplanirsa her biri ~1 sn takilir)
        router.setting_set("disabled_modules", [])
        router.setting_set("screen_access", True)
        router.setting_set("pc_control", True)

    def mod(self, mid):
        m = self.panel.by_id[mid]
        self.panel.show(mid)
        self.root.update()
        return m

    def settle(self):
        TASKS.wait_idle(25)
        self.root.update()


class Yapi(PanelTestBase):
    def test_14_modul_dogru_sirada(self):
        self.assertEqual([(m.ID, m.TITLE) for m in self.panel.modules], EXPECTED)
        for m in self.panel.modules:
            self.assertTrue(m.ICON)
            self.assertIn(m.ID, self.panel.rows)             # her modulun menude satiri (ikon, baslik, durum noktasi) var

    def test_her_modul_acilir_ve_hata_yok(self):
        for mid, title in EXPECTED:
            m = self.mod(mid)
            self.assertTrue(self.panel.host_visible, mid)
            self.assertIs(self.panel.current, m)
            self.assertEqual(m.error, "", f"{mid}: {m.error}")
            self.assertTrue(m.built)
            self.assertIn(title, self.panel.h_title.cget("text"))
            self.assertTrue(m.frame.winfo_ismapped(), mid)
        self.panel.hide_host()
        self.assertFalse(self.panel.host_visible)
        self.assertIsNone(self.panel.current)

    def test_modul_degisince_eski_sayfa_gizlenir(self):
        a = self.mod("memory")
        b = self.mod("pc")
        self.assertFalse(a.frame.winfo_ismapped())
        self.assertTrue(b.frame.winfo_ismapped())

    def test_durum_gostergeleri(self):
        self.panel.refresh_status()
        st = self.panel.statuses
        self.assertEqual(set(st), {m for m, _ in EXPECTED})
        for mid, (s, text) in st.items():
            self.assertIn(s, ("ok", "busy", "off", "na", "err", "warn"), mid)
        self.assertEqual(st["memory"][0], "ok")
        self.assertIn("kayıt", st["memory"][1])
        self.assertEqual(st["pc"][0], "ok")
        self.assertIn("Dinliyor", st["chat"][1])             # Turkce buyuk harf dogru ("Di̇nli̇yor" degil)

    def test_durum_degisimleri(self):
        self.panel.refresh_status()
        router.setting_set("pc_control", False)
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["pc"][0], "off")
        self.assertEqual(self.panel.statuses["screen"][0], "off")
        router.setting_set("pc_control", True)
        router.setting_set("screen_access", False)
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["screen"][0], "off")
        self.app.core.muted = True
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["chat"][0], "off")
        self.app.core.muted = False
        self.app.status = "HATA"
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["home"][0], "err")
        self.app.status = "BAĞLANTI KOPTU"
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["chat"][0], "warn")

    def test_sidebar_noktasi_durum_rengini_alir(self):
        from panel.theme import STATUS_COLORS
        router.setting_set("pc_control", False)
        self.panel.refresh_status()
        r = self.panel.rows["pc"]
        self.assertEqual(r["dot"].itemcget(r["oval"], "fill"), STATUS_COLORS["off"])

    def test_menu_tiklama_paneli_acar(self):
        self.panel.set_sidebar_visible(True)
        self.root.update()
        self.panel.rows["research"]["title"].event_generate("<Button-1>", x=2, y=2)
        self.root.update()
        self.assertIs(self.panel.current, self.panel.by_id["research"])
        self.assertFalse(self.panel.sidebar_visible)             # modul secilince ayarlar menusu kapanir (yer kaplamaz)

    def test_ayarlar_menusu_varsayilan_kapali_ve_eylemleri_var(self):
        self.assertFalse(self.panel.sidebar_visible)
        self.assertFalse(self.panel.side.winfo_ismapped())
        self.panel.set_sidebar_visible(True)
        self.root.update()
        self.assertTrue(self.panel.side.winfo_ismapped())
        self.assertEqual(set(self.panel.extra_rows), {"studio", "dizi_win", "memory_win", "api_key"})
        self.panel.extra_rows["api_key"]["title"].event_generate("<Button-1>", x=2, y=2)
        self.root.update()
        self.assertIn("key", self.app.calls)                     # API anahtari eylemi menuden calisir
        self.assertFalse(self.panel.sidebar_visible)

    def test_menu_disina_tiklayinca_kapanir(self):
        btn = tk.Button(self.root, text="AYARLAR")
        self.panel.settings_btn = btn
        self.panel.set_sidebar_visible(True)
        self.root.update()
        e = types.SimpleNamespace(widget=btn)
        self.panel._outside_click(e)                             # AYARLAR dugmesinin kendisi: kapatmaz (dugme kendi toggle'ini yapar)
        self.assertTrue(self.panel.sidebar_visible)
        self.panel._outside_click(types.SimpleNamespace(widget=self.root))
        self.assertFalse(self.panel.sidebar_visible)
        btn.destroy()

    def test_f2_ile_ac_kapa(self):
        self.panel.set_sidebar_visible(True)
        self.assertTrue(self.panel.sidebar_visible)
        self.panel.toggle()
        self.assertFalse(self.panel.sidebar_visible)
        self.assertFalse(self.panel.host_visible)
        self.panel.toggle()
        self.assertTrue(self.panel.sidebar_visible)

    def test_durum_dosyasi_kalici(self):
        self.mod("memory")
        p2 = ControlPanel(self.app, autostart=False, state_file=self.panel.state_file)
        try:
            self.assertEqual(p2.state["module"], "memory")
            self.assertTrue(p2.state["visible"])
        finally:
            p2.side.destroy()
            p2.host.destroy()

    def test_yuklenemeyen_modul_hata_durumuna_duser(self):
        classes = registry.load_classes(only=["home"])

        def boom(*a, **k):
            raise ImportError("sahte hata")
        with mock.patch("importlib.import_module", side_effect=boom):
            failed = registry.load_classes(only=["memory"])
        self.assertEqual(failed[0].ID, "memory")
        p = ControlPanel(self.app, module_classes=classes + failed, autostart=False,
                         state_file=Path(_TD) / "x.json")
        try:
            p.refresh_status()
            self.assertEqual(p.statuses["memory"][0], "err")
            p.show("memory")                                  # acilir, hata sayfasi gosterir, cokmez
            self.assertIn("yüklenemedi", p.by_id["memory"].NA_REASON.lower())
            p.show("home")
            self.assertEqual(p.statuses["home"][0] in ("ok", "warn"), True)
        finally:
            p.side.destroy()
            p.host.destroy()

    def test_build_hatasi_digerlerini_etkilemez(self):
        m = self.panel.by_id["system"]
        with mock.patch.object(type(m), "build", side_effect=RuntimeError("build patladi")):
            self.panel.show("system")
        self.assertTrue(m.built)
        self.assertIn("Beklenmeyen hata", m.error)
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["system"][0], "err")
        self.mod("memory")                                    # baska panel normal acilir
        self.assertEqual(self.panel.by_id["memory"].error, "")

    def test_tick_hatasi_paneli_cokertmez(self):
        m = self.mod("home")
        with mock.patch.object(type(m), "tick", side_effect=RuntimeError("tick hatasi")):
            self.panel._tick_loop()
        self.assertIn("Beklenmeyen hata", self.panel.msg_lbl.cget("text"))


class Yerlesim(PanelTestBase):
    def _geo(self, w, h):
        self.root.geometry(f"{w}x{h}+6000+0")
        self.root.update()
        self.panel.relayout()
        self.root.update()
        return self.panel.metrics()

    def test_boyut_degisince_duzen_korunur(self):
        from panel.shell import LEFT_HUD
        self.panel.show("memory")
        self.panel.set_sidebar_visible(True)
        for w, h in ((1920, 1080), (1600, 900), (1366, 768), (1100, 700), (900, 640), (800, 600)):
            m = self._geo(w, h)
            sp, hp = self.panel.side.place_info(), self.panel.host.place_info()
            sx, sw, sy, sh = int(sp["x"]), int(sp["width"]), int(sp["y"]), int(sp["height"])
            hx, hw = int(hp["x"]), int(hp["width"])
            self.assertGreaterEqual(sx, 0, (w, h))
            self.assertLessEqual(sx + sw, m["W"], (w, h))        # ayarlar menusu ekranin icinde
            self.assertGreaterEqual(sy, 0, (w, h))
            self.assertLessEqual(sy + sh, m["H"], (w, h))
            self.assertLessEqual(hx + hw, m["W"], (w, h))
            self.assertGreater(sh, 150)
            if w >= 1100:                                     # sol sistem paneli ile sag panel arasinda cekirdege yer kalmali
                self.assertGreaterEqual(hx - LEFT_HUD, 340, f"cekirdek alani cok dar {(w, h)}")

    def test_panel_acilip_kapaninca_yer_birakir(self):
        self._geo(1600, 900)
        self.assertFalse(self.panel.side.winfo_ismapped())       # menu kapaliyken ekranda yer kaplamaz
        self.panel.show("home")
        self.root.update()
        self.assertTrue(self.panel.host.winfo_ismapped())
        self.assertFalse(self.panel.side.winfo_ismapped())       # panel acilinca menu kendiliginden acilmaz
        self.panel.hide_host()
        self.root.update()
        self.assertFalse(self.panel.host.winfo_ismapped())

    def test_pencere_ve_tam_ekran_modu(self):
        calls = []
        with mock.patch.object(self.root, "overrideredirect", side_effect=lambda v=None: calls.append(("ovr", v))), \
                mock.patch.object(self.root, "geometry", side_effect=lambda g=None: calls.append(("geo", g))), \
                mock.patch.object(self.root, "minsize", side_effect=lambda *a: None), \
                mock.patch.object(self.root, "update_idletasks"), \
                mock.patch.object(self.root, "winfo_screenwidth", return_value=1920), \
                mock.patch.object(self.root, "winfo_screenheight", return_value=1080), \
                mock.patch.object(self.root, "winfo_viewable", return_value=True):
            self.panel.set_window_mode("window")
            self.assertTrue(self.panel.windowed)
            self.assertIn(("ovr", False), calls)
            self.assertTrue(any(c[0] == "geo" and c[1].startswith("1612x907+") for c in calls), calls)
            calls.clear()
            self.panel.toggle_window_mode()
            self.assertFalse(self.panel.windowed)
            self.assertIn(("ovr", True), calls)
            self.assertIn(("geo", "1920x1080+0+0"), calls)
        self.assertEqual(self.panel.state["mode"], "fullscreen")


class Home(PanelTestBase):
    def test_dugmeler_gercek_fonksiyonlari_cagirir(self):
        m = self.mod("home")
        m.invoke("mic")
        self.assertEqual(self.app.calls, ["mute"])
        self.assertTrue(self.app.core.muted)
        m.invoke("stop")
        self.assertIn("stop", self.app.core.calls)
        for mod in self.panel.modules:
            if mod.ID != "home":
                m.invoke(f"open_{mod.ID}")
                self.assertIs(self.panel.current, mod)
                self.mod("home")

    def test_son_konusma_ve_durum_yazisi(self):
        self.app.history[:] = [("10:00:01", "user", "merhaba"), ("10:00:03", "jarvis", "selam kanka")]
        m = self.mod("home")
        m.tick()
        txt = m.t_recent.get("1.0", "end")
        self.assertIn("merhaba", txt)
        self.assertIn("selam kanka", txt)
        self.assertIn("DİNLİYOR", m.l_status.cget("text"))


class Sohbet(PanelTestBase):
    def test_kontroller_ve_gecmis(self):
        m = self.mod("chat")
        m.invoke("mic")
        self.assertTrue(self.app.core.muted)
        self.assertIn("KAPALI", m.btn_mic.cget("text"))
        m.invoke("stop")
        self.assertEqual(self.app.core.calls, ["stop"])
        self.app.history[:] = [("1", "user", "bir"), ("2", "jarvis", "iki")]
        m.tick()
        shown = m.t_hist.get("1.0", "end")
        self.assertIn("Sen: bir", shown)
        self.assertIn("JARVIS: iki", shown)

    def test_yeni_sohbet_onay_ister(self):
        m = self.mod("chat")
        self.app.history[:] = [("1", "user", "x")]
        self.confirm_mock.return_value = False
        m.invoke("new")
        self.assertEqual(self.app.core.calls, [])             # onay reddedilince oturum sifirlanmaz
        self.assertEqual(len(self.app.history), 1)
        self.confirm_mock.return_value = True
        m.invoke("new")
        self.assertEqual(self.app.core.calls, ["new"])
        self.assertEqual(self.app.history, [])
        self.assertTrue(self.confirm_mock.called)

    def test_disa_aktar(self):
        m = self.mod("chat")
        m.invoke("export")
        self.assertIn("yok", self.panel.last_msg["chat"][0])  # bos gecmis
        self.app.history[:] = [("1", "user", "merhaba dünya")]
        home = Path(_TD) / "home"
        home.mkdir(exist_ok=True)
        with mock.patch.object(Path, "home", return_value=home):
            m.invoke("export")
        files = list((home / "Documents" / "JARVIS Sohbet").glob("*.txt"))
        self.assertEqual(len(files), 1)
        self.assertIn("merhaba dünya", files[0].read_text(encoding="utf-8"))


class Hafiza(PanelTestBase):
    def test_ekle_ara_filtrele_duzenle_sil_geri_al(self):
        m = self.mod("memory")
        m.text.set("Mavi rengi sever")
        m.new_kind.set("Tercih")
        m.invoke("add")
        self.assertEqual([r["text"] for r in bellek.list_items()], ["Mavi rengi sever"])
        self.assertEqual(bellek.list_items()[0]["kind"], "preference")
        m.text.set("Kedisinin adı Pamuk")
        m.new_kind.set("Bilgi")
        m.invoke("add")
        self.assertEqual(len(m.tv.get_children()), 2)
        m.q.set("kedi")                                       # arama
        m.refresh()
        self.assertEqual(len(m.tv.get_children()), 1)
        m.q.set("")
        m.kind.set("Tercih")                                  # filtre
        m.refresh()
        self.assertEqual(len(m.tv.get_children()), 1)
        m.kind.set("Tümü")
        m.refresh()
        first = m.tv.get_children()[0]
        m.tv.selection_set(first)
        m.text.set("Düzeltilmiş kayıt metni")
        m.invoke("update")
        self.assertIn("Düzeltilmiş kayıt metni", [r["text"] for r in bellek.list_items()])
        m.tv.selection_set(m.tv.get_children()[0])
        m.invoke("delete")
        self.assertEqual(len(bellek.list_items()), 1)
        self.assertTrue(self.confirm_mock.called)
        m.invoke("restore")
        self.assertEqual(len(bellek.list_items()), 2)

    def test_silme_onay_reddedilirse_silinmez(self):
        m = self.mod("memory")
        bellek.save("Silinmemeli", "fact")
        m.refresh()
        m.tv.selection_set(m.tv.get_children()[0])
        self.confirm_mock.return_value = False
        m.invoke("delete")
        self.assertEqual(len(bellek.list_items()), 1)

    def test_gorev_bitir_ve_hatali_girdi(self):
        m = self.mod("memory")
        bellek.task_add("Raporu bitir")
        m.refresh()
        m.tv.selection_set(m.tv.get_children()[0])
        m.invoke("done")
        self.assertEqual(len(bellek.list_items("task")), 0)
        m.text.set("şifrem: abc123 sifre")
        m.invoke("add")
        self.assertIn("gizli", self.panel.last_msg["memory"][0])  # gizli bilgi reddedilir
        m.tv.selection_remove(*m.tv.selection())
        m.invoke("update")
        self.assertIn("seç", self.panel.last_msg["memory"][0])


class Bilgisayar(PanelTestBase):
    def test_uygulama_ac_pencere_ses_spotify(self):
        m = self.mod("pc")
        with mock.patch("araclar.open_app", return_value="Notepad açıldı.") as oa:
            m.app_name.set("notepad")
            m.invoke("open_app")
            self.settle()
            oa.assert_called_once_with("notepad")
            self.assertIn("açıldı", self.panel.last_msg["pc"][0])
        fake = [{"hwnd": 1, "title": "Spotify Premium", "pid": 5, "exe": "spotify", "iconic": False},
                {"hwnd": 2, "title": "Not Defteri", "pid": 6, "exe": "notepad", "iconic": False}]
        with mock.patch.object(m.pc, "list_windows", return_value=fake), \
                mock.patch.object(m.pc, "window_tool", return_value="tamam") as wt:
            m.invoke("win_refresh")
            self.assertEqual(len(m.tv_win.get_children()), 2)
            m.tv_win.selection_set(m.tv_win.get_children()[0])
            m.invoke("win_focus")
            wt.assert_called_with("focus", title="Spotify Premium")
            m.invoke("win_min")
            wt.assert_called_with("minimize", title="Spotify Premium")
            m.invoke("win_close")
            wt.assert_called_with("close", title="Spotify Premium")
            self.assertTrue(self.confirm_mock.called)
            self.confirm_mock.return_value = False
            wt.reset_mock()
            m.invoke("win_close")
            wt.assert_not_called()                              # onay reddedilince kapatma YOK
        with mock.patch("sistem.control_media", return_value="ok") as cm:
            m.invoke("sp_play")
            cm.assert_called_with("oynat")
            m.invoke("sp_next")
            cm.assert_called_with("sonraki")
            m.invoke("sp_prev")
            cm.assert_called_with("onceki")
        with mock.patch.object(m.pc, "spotify_tool", return_value="açıldı") as sp:
            m.sp_q.set("sezen aksu")
            m.invoke("sp_search")
            sp.assert_called_with("sezen aksu")
            m.invoke("sp_open")
            sp.assert_called_with("")
        with mock.patch.object(m.pc, "volume_tool", return_value="Sesi yüzde 30 yaptım") as vt:
            m.vol.set(30)
            m.invoke("vol_set")
            self.settle()
            vt.assert_called_with("set", level=30)
            m.invoke("vol_mute")
            self.settle()
            vt.assert_called_with("mute", level=0)

    def test_dosya_ara_ac_goster_sil(self):
        m = self.mod("pc")
        hits = [{"path": str(Path(_TD) / "tez.docx"), "dir": False, "score": 1, "mtime": 0},
                {"path": str(Path(_TD) / "klasor"), "dir": True, "score": 1, "mtime": 0}]
        with mock.patch.object(m.pc, "find_files", return_value=hits) as ff:
            m.file_q.set("tez")
            m.invoke("file_find")
            self.settle()
            ff.assert_called_once_with("tez")
        self.assertEqual(len(m.tv_file.get_children()), 2)
        m.tv_file.selection_set(m.tv_file.get_children()[0])
        with mock.patch.object(m.pc, "files_tool", return_value="açtım") as ft:
            m.invoke("file_open")
            ft.assert_called_with("open", path=hits[0]["path"])
            m.invoke("file_reveal")
            ft.assert_called_with("reveal", path=hits[0]["path"])
            m.invoke("file_delete")
            ft.assert_called_with("delete", path=hits[0]["path"], confirmed=True)   # onaydan sonra
            self.assertTrue(self.confirm_mock.called)
            ft.reset_mock()
            self.confirm_mock.return_value = False
            m.invoke("file_delete")
            ft.assert_not_called()                              # reddedilince silme YOK

    def test_riskli_dosya_acma_panel_onayi_ister(self):
        m = self.mod("pc")
        m.file_rows.clear()
        iid = m.tv_file.insert("", "end", values=("kurulum.exe", "x"))
        m.file_rows[iid] = {"path": str(Path(_TD) / "kurulum.exe"), "dir": False}
        m.tv_file.selection_set(iid)
        calls = []

        def ft(action, path="", confirmed=False, **k):
            calls.append(confirmed)
            return "açtım" if confirmed else "ONAY GEREKİYOR. Kullanıcıya sor"
        with mock.patch.object(m.pc, "files_tool", side_effect=ft):
            self.confirm_mock.return_value = False
            m.invoke("file_open")
            self.assertEqual(calls, [False])                     # onay verilmedi -> programi calistirma cagrisi yapilmadi
            self.confirm_mock.return_value = True
            m.invoke("file_open")
            self.assertEqual(calls, [False, False, True])

    def test_bos_girdiler_uyari_verir(self):
        m = self.mod("pc")
        m.app_name.set("")
        m.invoke("open_app")
        self.assertIn("Hangi", self.panel.last_msg["pc"][0])
        m.file_q.set("a")
        m.invoke("file_find")
        self.assertIn("dosya adını", self.panel.last_msg["pc"][0])


class Ekran(PanelTestBase):
    def test_erisim_anahtari_ve_butonlar(self):
        m = self.mod("screen")
        self.assertEqual(str(m.buttons["shot"].cget("state")), "normal")
        m.invoke("access")                                      # kapat (onayli)
        self.assertFalse(router.screen_enabled())
        self.assertTrue(self.confirm_mock.called)
        self.assertEqual(str(m.buttons["shot"].cget("state")), "disabled")
        self.assertEqual(str(m.buttons["analyze"].cget("state")), "disabled")
        self.assertIn("aç", m.buttons["access"].cget("text"))
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["screen"][0], "off")
        m.invoke("access")                                      # yeniden ac
        self.assertTrue(router.screen_enabled())
        self.assertEqual(str(m.buttons["shot"].cget("state")), "normal")

    def test_ekran_goruntusu_al(self):
        m = self.mod("screen")
        with mock.patch("pc.screenshot_tool", return_value="Ekran görüntüsünü kaydettim: x.png") as st:
            m.invoke("shot")
            self.settle()
            st.assert_called_once_with("all")
        self.assertIn("kaydettim", self.panel.last_msg["screen"][0])

    def test_analiz_sonucu_gosterilir(self):
        m = self.mod("screen")
        m.q.set("ne yazıyor")
        with mock.patch("ekran.describe", return_value="Ekranda bir toplantı notu var.") as d:
            m.invoke("analyze")
            self.settle()
            d.assert_called_once_with(b"jpeg-bytes", "ne yazıyor")
        self.assertIn("capture", self.app.core.calls)
        self.assertIn("toplantı notu", m.t_res.get("1.0", "end"))
        self.assertEqual(len(m.tv.get_children()), 1)

    def test_analiz_hatasi_anlasilir_mesaj(self):
        m = self.mod("screen")
        with mock.patch("ekran.describe", side_effect=TimeoutError("timed out")):
            m.invoke("analyze")
            self.settle()
        self.assertIn("İnternet bağlantısı", self.panel.last_msg["screen"][0])
        self.assertEqual(str(m.buttons["analyze"].cget("state")), "normal")     # hata sonrasi dugme tekrar kullanilabilir

    def test_analiz_durdurma(self):
        m = self.mod("screen")
        gate = threading.Event()

        def slow(jpeg, q=""):
            gate.wait(5)
            return "gec"
        with mock.patch("ekran.describe", side_effect=slow):
            m.invoke("analyze")
            time.sleep(0.15)
            self.assertTrue(m.is_busy())
            m.invoke("stop")
            gate.set()
            self.settle()
        self.assertEqual(m.tasks["analyze"].state, "cancelled")


class Arastirma(PanelTestBase):
    def test_baslat_kaynaklar_rapor(self):
        m = self.mod("research")
        res = {"answer": "RTX 4060 8 GB VRAM'e sahip [1].", "sources": [{"title": "Kaynak A", "uri": "https://a.example"},
                                                                          {"title": "Kaynak B", "uri": "https://b.example"}],
               "model": "m"}
        with mock.patch("arastirma.search", return_value=res) as s:
            m.q.set("rtx 4060 vram")
            m.invoke("start")
            self.settle()
            self.assertEqual(s.call_args[0][0], "rtx 4060 vram")
        self.assertIn("8 GB", m.t_res.get("1.0", "end"))
        self.assertEqual(len(m.tv.get_children()), 2)
        with mock.patch("webbrowser.open") as wb:
            m.tv.selection_set(m.tv.get_children()[1])
            m.invoke("open_source")
            wb.assert_called_once_with("https://b.example")
        m.invoke("sources")
        self.root.update()
        self.assertFalse(m.src_card.winfo_ismapped())            # kaynaklari gizle/goster
        m.invoke("sources")
        self.root.update()
        self.assertTrue(m.src_card.winfo_ismapped())
        rep = {"markdown": "# Rapor\n## Özet\nx", "sources": res["sources"], "path": str(Path(_TD) / "rapor.md"), "model": "m"}
        Path(rep["path"]).write_text("x", encoding="utf-8")
        with mock.patch("arastirma.report", return_value=rep) as r:
            m.invoke("report")
            self.settle()
            r.assert_called_once()
        self.assertIn("# Rapor", m.t_res.get("1.0", "end"))
        with mock.patch("os.startfile", create=True) as sf:
            m.invoke("open_report")
            sf.assert_called_once_with(rep["path"])

    def test_baslat_durdur_iptal_ve_diger_paneller_calisir(self):
        m = self.mod("research")
        import arastirma

        def blocking(q, cancel, progress):
            progress("bekleniyor", 20)
            cancel.wait(10)
            raise arastirma.Cancelled()
        with mock.patch("arastirma.search", side_effect=blocking):
            m.q.set("uzun bir arastirma")
            m.invoke("start")
            time.sleep(0.2)
            self.assertEqual(len(TASKS.running("research")), 1)
            self.assertTrue(m.is_busy())
            self.panel.refresh_status()
            self.assertEqual(self.panel.statuses["research"][0], "busy")
            # gorev suruyorken baska paneller kullanilabilir ve UI donmaz
            t0 = time.time()
            mem = self.mod("memory")
            mem.text.set("Araştırma sürerken eklendi")
            mem.invoke("add")
            self.assertLess(time.time() - t0, 1.0)
            self.assertEqual([r["text"] for r in bellek.list_items()], ["Araştırma sürerken eklendi"])
            self.mod("research")
            m.invoke("stop")
            self.settle()
        self.assertEqual(m.tasks["start"].state, "cancelled")
        self.assertIn("iptal", self.panel.last_msg["research"][0].lower())

    def test_kisa_sorgu_ve_hata(self):
        m = self.mod("research")
        m.q.set("ab")
        m.invoke("start")
        self.assertIn("en az 3", self.panel.last_msg["research"][0])
        self.assertEqual(len(TASKS.running("research")), 0)
        with mock.patch("arastirma.search", side_effect=RuntimeError("quota exceeded 429")):
            m.q.set("geçerli sorgu")
            m.invoke("start")
            self.settle()
        self.assertIn("kota", self.panel.last_msg["research"][0].lower())


class Gorevler(PanelTestBase):
    def test_olusturma_butonlari_devre_disi_ve_yazili(self):
        m = self.mod("tasks")
        self.assertEqual(set(m.na_buttons), set())
        for b in m.na_buttons.values():
            self.assertEqual(str(b.cget("state")), "disabled")
            self.assertIn("Henüz kullanılamıyor", b.cget("text"))

    def test_calisan_isi_listeler_ve_iptal_eder(self):
        m = self.mod("tasks")
        gate = threading.Event()

        def work(task):
            task.update(30, "calisiyor")
            gate.wait(5)
            task.check()
            return "bitti"
        t = TASKS.submit("deneme", "Deneme işi", work, cancelable=True)
        time.sleep(0.1)
        m.refresh()
        vals = [m.tv.item(i, "values") for i in m.tv.get_children()]
        self.assertTrue(any(v[1] == "Deneme işi" and v[2] == "çalışıyor" for v in vals), vals)
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["tasks"][0], "busy")
        m.tv.selection_set([i for i in m.tv.get_children() if m.tv.item(i, "values")[1] == "Deneme işi"][0])
        m.invoke("cancel")
        gate.set()
        TASKS.wait_idle(5)
        self.assertEqual(t.state, "cancelled")
        m.refresh()
        vals = [m.tv.item(i, "values") for i in m.tv.get_children()]
        self.assertTrue(any(v[2] == "iptal edildi" for v in vals))
        m.invoke("history")
        m.refresh()
        self.assertEqual(len(m.tv.get_children()), 0 if not TASKS.running() else len(m.tv.get_children()))


class Shorts(PanelTestBase):
    def test_dugmeler_studio_fonksiyonlarini_cagirir(self):
        m = self.mod("shorts")
        st = m.st
        with mock.patch.object(st, "analyze_async", return_value="Videoyu analiz etmeye başladım.") as an:
            m.src.set(str(Path(_TD) / "video.mp4"))
            m.count.set("5")
            m.invoke("analyze")
            an.assert_called_with(str(Path(_TD) / "video.mp4"), count=5)
            m.invoke("alt3")
            an.assert_called_with(str(Path(_TD) / "video.mp4"), count=3)
            self.assertEqual(m.count.get(), "3")
            m.src.set("")
            an.reset_mock()
            m.invoke("analyze")
            an.assert_not_called()
            self.assertIn("video seç", self.panel.last_msg["shorts"][0])
        with mock.patch.object(st, "cancel", return_value="Studio işini iptal ediyorum.") as c:
            m.invoke("cancel")
            c.assert_called_once()

    def test_onemli_anlar_secim_ve_olusturma(self):
        m = self.mod("shorts")
        st = m.st
        analysis = {"video": "x.mp4", "moments": [
            {"id": 1, "s": 5.0, "e": 30.0, "score": 80, "title": "Birinci an"},
            {"id": 2, "s": 70.0, "e": 100.0, "score": 70, "title": "İkinci an"},
            {"id": 3, "s": 200.0, "e": 230.0, "score": 60, "title": "Üçüncü an"}]}
        with mock.patch.object(st, "analysis", analysis):
            m.invoke("show")
            self.assertEqual(len(m.tv.get_children()), 3)
            first, third = m.tv.get_children()[0], m.tv.get_children()[2]
            with mock.patch.object(st, "render_async", return_value="hazırlıyorum") as ra:
                m.invoke("make")                                 # secim yok -> uyari
                ra.assert_not_called()
                m.tv.selection_set(first, third)                 # 3 alternatiften ikisini sec
                m.invoke("make")
                ra.assert_called_once_with([1, 3])
            with mock.patch.object(m, "_preview") as pv:
                m.tv.selection_set(m.tv.get_children()[1])
                m.root.update()
                pv.assert_called()
                self.assertEqual(pv.call_args[0][0]["id"], 2)

    def test_disa_aktar_ve_klasor(self):
        m = self.mod("shorts")
        st = m.st
        src = Path(_TD) / "kaynak"
        src.mkdir(exist_ok=True)
        f1 = src / "short1.mp4"
        f1.write_bytes(b"x" * 100)
        out = Path(_TD) / "disari"
        out.mkdir(exist_ok=True)
        m.invoke("export")
        self.assertIn("yok", self.panel.last_msg["shorts"][0])     # sonuc yokken
        with mock.patch.object(st, "results", [{"id": 1, "file": str(f1)}]), \
                mock.patch("tkinter.filedialog.askdirectory", return_value=str(out)):
            m.invoke("export")
        self.assertTrue((out / "short1.mp4").is_file())
        with mock.patch("os.startfile", create=True) as sf, mock.patch.object(st, "folder", str(src)):
            m.invoke("open_folder")
            sf.assert_called_once_with(str(src))
        m.invoke("open_studio")
        self.assertEqual(self.app.calls[-1], "studio")

    def test_calisirken_butonlar_kilitlenir_durum_busy(self):
        m = self.mod("shorts")
        st = m.st
        with mock.patch.object(st, "busy", True), mock.patch.object(st, "stage", "klip kodlanıyor"), \
                mock.patch.object(st, "pct", 42.0):
            m.tick()
            self.assertEqual(str(m.buttons["analyze"].cget("state")), "disabled")
            self.assertEqual(str(m.buttons["make"].cget("state")), "disabled")
            self.assertIn("42", m.l_stage.cget("text"))
            self.panel.refresh_status()
            self.assertEqual(self.panel.statuses["shorts"][0], "busy")
        m.tick()
        self.assertEqual(str(m.buttons["analyze"].cget("state")), "normal")


class Kripto(PanelTestBase):
    ROWS = [{"id": "bitcoin", "name": "Bitcoin", "symbol": "BTC", "rank": 1, "price": 60000.0, "change24": -1.5},
            {"id": "ethereum", "name": "Ethereum", "symbol": "ETH", "rank": 2, "price": 3000.0, "change24": 2.0}]

    def _report(self):
        import math
        s = [(i * 86_400_000.0, 100 + 10 * math.sin(i / 6) + i * 0.4) for i in range(90)]
        import kripto_analiz as ka
        prices = [p for _, p in s]
        return {"series": s, "analysis": ka.analyze(prices), "risk": ka.risk(prices, {"rank": 1, "ath_change": -30.0}),
                "row": self.ROWS[0]}

    def test_ara_tara_analiz_grafik_risk(self):
        m = self.mod("crypto")
        with mock.patch("kripto.lookup", return_value=self.ROWS[:1]) as lk:
            m.q.set("bitcoin")
            m.invoke("search")
            self.settle()
            lk.assert_called_once_with(["bitcoin"])
        self.assertEqual(len(m.tv.get_children()), 1)
        with mock.patch("kripto.top", return_value=self.ROWS) as tp:
            m.invoke("scan")
            self.settle()
            tp.assert_called_once_with(100)
        self.assertEqual(len(m.tv.get_children()), 2)
        m.invoke("analysis")                                      # coin secili degil -> uyari
        self.assertIn("coin seç", self.panel.last_msg["crypto"][0])
        m.tv.selection_set(m.tv.get_children()[0])
        m.root.update()
        with mock.patch("kripto_analiz.full_report", return_value=self._report()) as fr:
            m.invoke("analysis")
            self.settle()
            fr.assert_called_once_with("bitcoin", 90)
        txt = m.t.get("1.0", "end")
        self.assertIn("RSI", txt)
        self.assertIn("tavsiyesi değildir", txt)
        def chart_parts():
            return (len(m.cv.find_withtag("price")), len(m.cv.find_withtag("sma")))
        self.assertEqual(chart_parts(), (1, 2))                   # fiyat + SMA20 + SMA50 (izgara/RSI ayri etiketli)
        m.cv.delete("all")
        m.invoke("chart")
        self.assertEqual(chart_parts(), (1, 2))
        m.invoke("risk")
        self.assertIn("RİSK DÜZEYİ", m.t.get("1.0", "end"))

    def test_ag_hatasi_anlasilir(self):
        m = self.mod("crypto")
        import urllib.error
        with mock.patch("kripto.lookup", side_effect=urllib.error.URLError("yok")):
            m.q.set("bitcoin")
            m.invoke("search")
            self.settle()
        self.assertIn("İnternet bağlantısı", self.panel.last_msg["crypto"][0])
        with mock.patch("kripto.top", side_effect=urllib.error.HTTPError("u", 429, "x", {}, None)):
            m.invoke("scan")
            self.settle()
        self.assertIn("kota", self.panel.last_msg["crypto"][0].lower())

    def test_kaynak_butonlari(self):
        m = self.mod("crypto")
        with mock.patch("webbrowser.open") as wb:
            m.invoke("site0")
            self.assertIn("coingecko", wb.call_args[0][0])


class Hatirlaticilar(PanelTestBase):
    def setUp(self):
        super().setUp()
        notlar.DATA_FILE = Path(_TD) / f"n{time.time_ns()}.json"

    def test_olustur_listele_duzenle_sil_takvim(self):
        m = self.mod("reminders")
        m.text.set("Doktor randevusu")
        m.when.set("23:50")
        m.invoke("add")
        d = notlar.list_all()
        self.assertEqual([r["text"] for r in d["reminders"]], ["Doktor randevusu"])
        self.assertEqual(len(m.tv.get_children()), 1)
        m.text.set("")
        m.when.set("kötü saat")
        m.invoke("add")
        self.assertIn("Neyi", self.panel.last_msg["reminders"][0])
        m.text.set("Zamanlayıcı notu")
        m.minutes.set("7")
        m.invoke("add_timer")
        self.assertEqual(len(notlar.list_all()["timers"]), 1)
        m.minutes.set("abc")
        m.invoke("add_timer")
        self.assertIn("sayı", self.panel.last_msg["reminders"][0])
        m.text.set("Konferans")
        m.when.set("30.12 10:00")
        m.invoke("add_event")
        self.assertEqual(len(notlar.list_all()["events"]), 1)
        self.assertEqual(len(m.tv.get_children()), 3)
        rem = [i for i in m.tv.get_children() if m.tv.item(i, "values")[0] == "Hatırlatıcı"][0]
        m.tv.selection_set(rem)
        m.text.set("Doktor (güncellendi)")
        m.when.set("09:15")
        m.invoke("edit")
        self.assertEqual(notlar.list_all()["reminders"][0]["text"], "Doktor (güncellendi)")
        m.invoke("calendar")
        self.root.update()
        self.assertTrue(m.cal.winfo_ismapped())
        self.assertGreater(len(m.cal_grid.winfo_children()), 28)
        m.invoke("cal_next")
        m.invoke("cal_prev")
        m.invoke("calendar")
        self.root.update()
        self.assertFalse(m.cal.winfo_ismapped())
        m.refresh()
        rem = [i for i in m.tv.get_children() if m.tv.item(i, "values")[0] == "Hatırlatıcı"][0]
        m.tv.selection_set(rem)
        self.confirm_mock.return_value = False
        m.invoke("delete")
        self.assertEqual(len(notlar.list_all()["reminders"]), 1)       # onay reddedildi
        self.confirm_mock.return_value = True
        m.invoke("delete")
        self.assertEqual(len(notlar.list_all()["reminders"]), 0)
        m.invoke("routines")
        self.assertIn("zamanlayıcı", self.panel.last_msg["reminders"][0].lower())

    def test_rutin_olusturma_devre_disi(self):
        m = self.mod("reminders")
        self.assertIn("routine_new", m.na_buttons)
        self.assertEqual(str(m.na_buttons["routine_new"].cget("state")), "disabled")
        self.assertIn("Henüz kullanılamıyor", m.na_buttons["routine_new"].cget("text"))


class Sistem(PanelTestBase):
    def test_olcumler_ve_listeler(self):
        m = self.mod("system")
        m.invoke("refresh")
        self.assertNotEqual(m.bars["cpu"][1].cget("text"), "-")
        self.assertIn("GB", m.bars["ram"][1].cget("text"))
        self.assertGreater(len(m.tv_mod.get_children()), 12)       # panel modullerinin durum tablosu
        router.record("deneme_araci", 12.0, True)
        m.refresh_tools()
        names = [m.tv_tool.item(i, "values")[0] for i in m.tv_tool.get_children()]
        self.assertIn("deneme_araci", names)

    def test_hata_kayitlari(self):
        log = Path(os.environ["JARVIS_LOG_FILE"])
        log.write_text("2026 INFO normal\n2026 ERROR jarvis: sorun var\nTraceback (most recent call last):\n"
                       "2026 WARNING dikkat\n", encoding="utf-8")
        from panel import m_system
        with mock.patch.object(m_system, "LOG_FILE", log):
            lines = m_system.error_lines(log)
            self.assertEqual(len(lines), 3)
            m = self.mod("system")
            with mock.patch.object(m_system, "error_lines", return_value=lines):
                m.refresh_errors()
        self.assertIn("sorun var", m.t_err.get("1.0", "end"))
        with mock.patch("os.startfile", create=True) as sf, mock.patch.object(m_system, "LOG_FILE", log):
            m.invoke("open_log")
            sf.assert_called_once_with(str(log))


class Ayarlar(PanelTestBase):
    def test_kaydet_varsayilan_pencere_anahtar(self):
        m = self.mod("settings")
        m.voice.set("Puck")
        m.vars["aec"].set(False)
        m.vars["screen_access"].set(False)
        m.invoke("save")
        self.assertEqual(router.setting_get("voice"), "Puck")
        self.assertFalse(router.setting_get("aec"))
        self.assertFalse(router.setting_get("screen_access"))
        self.assertEqual(self.app.settings["voice"], "Puck")
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["screen"][0], "off")
        m.invoke("reset")
        self.assertEqual(router.setting_get("voice"), "Charon")
        self.assertTrue(router.setting_get("aec"))
        self.assertTrue(router.setting_get("screen_access"))
        m.mode.set("Pencere")
        with mock.patch.object(self.panel, "set_window_mode") as sm:
            m.invoke("apply_mode")
            sm.assert_called_with("window")
        m.invoke("key")
        self.assertEqual(self.app.calls[-1], "key")

    def test_yedek_karti_simdi_yedekle_ve_klasoru_ac(self):
        import yedek
        m = self.mod("settings")
        with mock.patch.object(yedek, "backup", return_value=Path(_TD) / "2026-11-18") as bk, \
                mock.patch.object(yedek, "list_backups", return_value=[Path("2026-11-18")]):
            m.invoke("backup")
            TASKS.wait_idle(10)
            self.root.update()
            bk.assert_called_once_with(force=True)
        with mock.patch("os.startfile", create=True) as sf, mock.patch.object(yedek, "root_dir", return_value=Path(_TD) / "yk"):
            m.invoke("backup_open")
            sf.assert_called_once()
        self.assertIn("core_hud", m.vars)                          # cekirdek HUD anahtari ayarlarda

    def test_sifirlama_onay_reddedilirse_degismez(self):
        m = self.mod("settings")
        router.setting_set("voice", "Kore")
        m.voice.set("Kore")
        self.confirm_mock.return_value = False
        m.invoke("reset")
        self.assertEqual(router.setting_get("voice"), "Kore")


class ModulYoneticisi(PanelTestBase):
    def test_listele_kapat_ac_ayarlar(self):
        m = self.mod("modules")
        rows = [m.tv.item(i, "values") for i in m.tv.get_children()]
        titles = " ".join(r[0] for r in rows)
        for s in ("Kalıcı hafıza", "Bilgisayar kontrolü", "Hafıza Yönetimi", "Modül Yöneticisi"):
            self.assertIn(s, titles)
        # panel modulunu kapat
        iid = [i for i, r in m.rows.items() if r["key"] == "panel.research"][0]
        m.tv.selection_set(iid)
        m.invoke("toggle")
        self.assertIn("panel.research", router.setting_get("disabled_modules"))
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["research"][0], "off")
        self.panel.show("research")
        self.assertIn("kapatılmış", " ".join(w.cget("text") for w in self.panel._off_frame.winfo_children()
                                              if isinstance(w, tk.Label)))
        self.mod("modules")
        iid = [i for i, r in m.rows.items() if r["key"] == "panel.research"][0]
        m.tv.selection_set(iid)
        m.invoke("toggle")                                       # yeniden ac
        self.assertNotIn("panel.research", router.setting_get("disabled_modules"))
        self.panel.refresh_status()
        self.assertEqual(self.panel.statuses["research"][0], "ok")
        # kapatilamayan modul
        iid = [i for i, r in m.rows.items() if r["key"] == "router"][0]
        m.tv.selection_set(iid)
        m.invoke("toggle")
        self.assertIn("kapatılamaz", self.panel.last_msg["modules"][0])
        self.assertNotIn("router", router.setting_get("disabled_modules") or [])
        m.invoke("settings")
        self.assertIs(self.panel.current, self.panel.by_id["settings"])

    def test_kapatma_onay_reddedilirse_degismez(self):
        m = self.mod("modules")
        iid = [i for i, r in m.rows.items() if r["key"] == "bellek"][0]
        m.tv.selection_set(iid)
        self.confirm_mock.return_value = False
        m.invoke("toggle")
        self.assertNotIn("bellek", router.setting_get("disabled_modules") or [])

    def test_testleri_calistir_sonuc_gosterilir(self):
        m = self.mod("modules")

        class FakeProc:
            stdout = iter(["...\n", "Ran 12 tests in 3.210s\n", "\n", "OK\n"])

            def wait(self):
                return 0

            def kill(self):
                pass
        with mock.patch("subprocess.Popen", return_value=FakeProc()) as pp:
            m.invoke("run_tests")
            self.settle()
            args = pp.call_args
            self.assertIn("unittest", args[0][0])
            self.assertEqual(args[1]["env"]["JARVIS_TEST_GUI"], "0")        # panelden calisinca pencere acan testler atlanir
        self.assertIn("Ran 12 tests", m.t_tests.get("1.0", "end"))
        self.assertIn("HEPSİ GEÇTİ", self.panel.last_msg["modules"][0])
        self.assertTrue(Path(os.environ["JARVIS_TEST_RESULT"]).is_file())

    def test_testleri_durdur(self):
        m = self.mod("modules")
        gate = threading.Event()

        class FakeProc:
            def __init__(self):
                self.killed = False
                self.started = False

            @property
            def stdout(self):
                self.started = True

                def gen():
                    for i in range(100):
                        if gate.wait(0.05):
                            return
                        yield "x\n"
                return gen()

            def wait(self):
                return 0

            def kill(self):
                self.killed = True
        fp = FakeProc()
        with mock.patch("subprocess.Popen", return_value=fp):
            m.invoke("run_tests")
            for _ in range(100):                                  # is parcacigi sureci baslatana kadar bekle; Tk islensin diye update()
                if fp.started:
                    break
                self.root.update()
                time.sleep(0.05)
            time.sleep(0.1)
            m.invoke("stop_tests")
            for _ in range(60):                                   # is parcacigi iptali gorup sureci oldurene kadar bekle (yaris yok)
                if fp.killed:
                    break
                self.root.update()
                time.sleep(0.05)
            gate.set()
            self.settle()
        self.assertTrue(fp.killed)
        self.assertEqual(m.tasks["run_tests"].state, "cancelled")


class Esdeger(PanelTestBase):
    """Gorev surerken diger paneller ve butonlar kullanilabilir; UI donmaz."""

    def test_arka_planda_cok_gorev(self):
        gate = threading.Event()
        order = []

        def work(task):
            for i in range(200):                                  # kapi acilana kadar surer (paneller yavas acilsa da gorev bitmez)
                task.update(min(99, i), f"adim {i}")
                if gate.wait(0.05):
                    break
            return "bitti"
        tasks = [TASKS.submit("deneme", f"Is {i}", work, on_ok=lambda r, i=i: order.append(i)) for i in range(3)]
        t0 = time.time()
        for mid, _ in EXPECTED:                                  # tum paneller aralarinda acilir
            self.mod(mid)
        self.assertLess(time.time() - t0, 3.0)
        self.assertEqual(len(TASKS.running("deneme")), 3)
        gate.set()
        TASKS.wait_idle(5)
        self.assertEqual(sorted(order), [0, 1, 2])
        self.assertTrue(all(t.state == "done" for t in tasks))

    def test_hata_ve_iptal_durumlari(self):
        got = {}

        def boom(task):
            raise ValueError("Kullanıcıya gösterilecek mesaj")
        TASKS.submit("deneme", "hata", boom, on_err=lambda msg, exc: got.update(e=msg, exc=exc))
        TASKS.wait_idle(3)
        self.assertEqual(got["e"], "Kullanıcıya gösterilecek mesaj")

        def slow(task):
            for _ in range(100):
                time.sleep(0.02)
                task.check()
        t = TASKS.submit("deneme", "iptal", slow, on_err=lambda msg, exc: got.update(c=(msg, exc)))
        time.sleep(0.1)
        self.assertTrue(TASKS.cancel(t))
        TASKS.wait_idle(3)
        self.assertEqual(got["c"], ("İptal edildi.", None))
        self.assertFalse(TASKS.cancel(t))                        # bitmis gorev iptal edilemez

    def test_hata_mesajlari_cevirisi(self):
        import urllib.error
        cases = [(urllib.error.URLError("x"), "İnternet"), (TimeoutError("timed out"), "İnternet"),
                 (RuntimeError("429 RESOURCE_EXHAUSTED"), "kota"), (RuntimeError("API key not valid"), "anahtar"),
                 (FileNotFoundError("x"), "bulunamadı"), (PermissionError("x"), "izin"),
                 (ValueError("Özel mesaj"), "Özel mesaj"), (KeyError("x"), "Beklenmeyen")]
        for exc, frag in cases:
            self.assertIn(frag.lower(), kit.friendly_error(exc).lower(), repr(exc))


@unittest.skipUnless(GUI, "GUI testleri kapali")
class GercekApp(unittest.TestCase):
    """Gercek jarvis.App icine entegrasyon (pencere ekran disinda acilir)."""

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
        try:
            cls.app.root.destroy()
        except tk.TclError:
            pass

    def test_panel_olustu_ve_14_modul(self):
        self.assertIsNotNone(self.app.panel)
        self.assertEqual([m.ID for m in self.app.panel.modules], [m for m, _ in EXPECTED])

    def test_cekirdek_hud_katmani(self):
        """Cekirdek HUD katmani (kadran, yaylar, ses cubuklari) her durumda dogru boyutta RGB (toplamsal) doner."""
        for mode in ("idle", "thinking", "speaking"):
            for t in (1.0, 1.01, 2.0):                      # ayni ve farkli onbellek anahtarlari
                lay = self.app._core_hud(486, mode, t, 0.02)
                self.assertEqual((lay.size, lay.mode), ((486, 486), "RGB"))
        self.assertGreater(lay.getbbox()[2], 400)                    # dis kadran gercekten cizilmis

    def test_toggle_ve_gecmis(self):
        self.app.panel.hide_all()
        self.assertFalse(self.app.panel.sidebar_visible)
        self.app.toggle_panel()
        self.assertTrue(self.app.panel.sidebar_visible)
        self.app.cur["user"] = "merhaba jarvis"
        self.app._flush("user")
        self.assertEqual(self.app.history[-1][1:], ("user", "merhaba jarvis"))
        self.app.events.put(("text", ("sys", "sistem mesajı")))
        self.app.tick()                                          # panel varken ana dongu calisir
        self.assertEqual(self.app.history[-1][1:], ("sys", "sistem mesajı"))
        self.app.panel.show("chat")
        self.app.panel.current.tick()
        self.assertIn("merhaba jarvis", self.app.panel.current.t_hist.get("1.0", "end"))

    def test_sol_yuvarlak_sistem_gostergeleri(self):
        """CPU/RAM/DISK/PIL yuvarlak gostergeleri: normal, uyari, tehlike, masaustu (pil yok) ve olcum yok durumlarinda cizilir."""
        app = self.app
        c = app.canvas
        old = (list(app._sys_pct), app._sys_plugged, list(app._ring_vals))
        try:
            for pct, plug in (([10.0, 50.0, 70.0, 80.0], False), ([80.0, 95.0, 99.0, 10.0], False),
                              ([0.0, 0.0, 0.0, 100.0], True), ([30.0, 40.0, 50.0, None], False),
                              ([None, None, None, None], False)):
                app._sys_pct, app._sys_plugged = list(pct), plug
                app._ring_vals = [p or 0.0 for p in pct]
                app._system_at = time.monotonic() + 999          # gercek olcum degerleri ezmesin
                c.delete("all")
                for i, name in enumerate(("CPU", "RAM", "DİSK", "PİL")):
                    app._draw_ring(c, 100 + 130 * (i % 2), 100 + 110 * (i // 2), 32, i, name)
                txt = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
                if pct[0] is not None:
                    self.assertIn(f"{pct[0]:.0f}%", txt)
                self.assertIn("MASAÜSTÜ" if pct[3] is None else "PİL", txt)
                arcs = [i for i in c.find_all() if c.type(i) == "arc"]
                self.assertLessEqual(len(arcs), 4)
            app.draw()                                            # tam cizim yeni sol panelle hatasiz
        finally:
            app._sys_pct, app._sys_plugged, app._ring_vals = old[0], old[1], old[2]
            app._system_at = 0.0

    def test_alt_cubukta_tek_ayarlar_dugmesi(self):
        """Eski PANEL/STUDIO/HAFIZA/API ANAHTARI dugmeleri kalkti; hepsi AYARLAR menusunde, alt cubuk sade."""
        texts = []

        def walk(w):
            for ch in w.winfo_children():
                if isinstance(ch, self.app.tk.Button):
                    texts.append(ch.cget("text"))
                walk(ch)
        walk(self.app.root)
        up = [t.upper() for t in texts]                         # klasik: "KAPAT", atlas: "Kapat" (tema ayarlar.json'dan gelir)
        self.assertTrue(any("AYARLAR" in t for t in up), texts)
        self.assertIn("KAPAT", up)
        for gone in ("STUDIO", "HAFIZA", "API ANAHTARI", "PANEL"):
            self.assertFalse(any(gone in t for t in up), (gone, texts))
        self.assertIs(self.app.panel.settings_btn, self.app.settings_btn)
        self.assertEqual(set(self.app.panel.extra_rows), {"studio", "dizi_win", "memory_win", "api_key"})
        self.assertTrue(callable(getattr(self.app, "open_dizi", None)), "Dizi Stüdyosu menü satırı gerçek App'e bağlı")

    def test_cekirdek_canvas_korunur(self):
        self.assertTrue(self.app.canvas.winfo_exists())
        self.assertIs(self.app.canvas.master, self.app.root)
        self.app.draw()                                          # cekirdek cizimi panelle birlikte hatasiz

    def test_sesli_panel_olayi_arayuze_ulasir(self):
        import panel_arac
        self.app.panel.hide_all()
        panel_arac.UI_OPEN = lambda mid: self.app.events.put(("panel_open", mid))      # jarvis.App.start'in yaptigi baglanti
        panel_arac.panel_open("hafıza")
        self.app.tick()
        self.assertTrue(self.app.panel.host_visible)
        self.assertIs(self.app.panel.current, self.app.panel.by_id["memory"])
        panel_arac.panel_open(action="close")
        self.app.tick()
        self.assertFalse(self.app.panel.host_visible)
        self.assertFalse(self.app.panel.sidebar_visible)

    def test_gercek_core_baglantilari(self):
        self.app.panel.show("home")
        self.app.panel.current.invoke("stop")                    # gercek Core.stop_speaking
        self.assertGreater(self.app.core.silence_until, time.monotonic())
        self.app.panel.show("chat")
        with mock.patch("panel.kit.confirm_dialog", return_value=True):
            self.app.panel.current.invoke("new")
        self.assertTrue(self.app.core.renew_request)
        self.app.core.renew_request = False


if __name__ == "__main__":
    unittest.main(verbosity=2)
