"""Electric Blue OS / Fluid Genesis: durum eşlemesi, halka ilerlemesi, tanılama selamı, yerel sunucu güvenliği,
denetleyicinin App'e bağlanması (tarayıcısız). Gerçek Edge/WebGL görünümü elle/canlı doğrulanır."""
import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["JARVIS_GENESIS_NO_BROWSER"] = "1"
os.environ["JARVIS_NO_WEATHER"] = "1"

from genesis import durum, kopru, sunucu, tani  # noqa: E402

ACTIVE_ARGS = dict(speaking=False, mic=0.0, muted=False, camera=False, screen=False, tasks=[], sleeping=False,
                   connected_once=True)


class CekirdekDurumu(unittest.TestCase):
    def st(self, status, **kw):
        a = dict(ACTIVE_ARGS)
        a.update(kw)
        return durum.core_state(status, **a)

    def test_temel_durumlar(self):
        self.assertEqual(self.st("DİNLİYOR"), "bekleme")
        self.assertEqual(self.st("DİNLİYOR", mic=1.0), "dinleme")
        self.assertEqual(self.st("DİNLİYOR", mic=1.0, muted=True), "bekleme")
        self.assertEqual(self.st("KONUŞUYOR"), "konusma")
        self.assertEqual(self.st("DİNLİYOR", speaking=True), "konusma")
        self.assertEqual(self.st("DÜŞÜNÜYOR"), "dusunme")
        self.assertEqual(self.st("DİNLİYOR", camera=True), "kamera")
        self.assertEqual(self.st("DİNLİYOR", screen=True), "ekran")
        self.assertEqual(self.st("DİNLİYOR", sleeping=True), "uyku")

    def test_derin_dusunme_gercek_goreve_bagli(self):
        t = [{"id": "a", "state": "calisiyor", "v9": "DEEP"}]
        self.assertEqual(self.st("DÜŞÜNÜYOR", tasks=t), "derin")
        self.assertEqual(self.st("DÜŞÜNÜYOR", tasks=[{"id": "a", "state": "calisiyor", "v9": "FAST"}]), "dusunme")
        self.assertEqual(self.st("DİNLİYOR", tasks=t), "gorev")

    def test_hata_ve_onarim(self):
        for s in ("HATA", "KOTA DOLDU", "BAĞLANTI KOPTU", "MİKROFON YOK", "ANAHTAR GEÇERSİZ"):
            self.assertEqual(self.st(s), "hata")
        self.assertEqual(self.st("YENİDEN BAĞLANIYOR"), "onarim")
        self.assertEqual(self.st("BAĞLANIYOR"), "onarim")
        self.assertEqual(self.st("BAĞLANIYOR", connected_once=False), "bekleme")   # ilk bağlantı onarım değil


class HalkaIlerlemesi(unittest.TestCase):
    def test_gorev_yoksa_halka_yok(self):
        self.assertEqual(durum.Progress().update([]), (None, None))

    def test_ilerleme_bilinmiyorsa_belirsiz_sahte_yuzde_yok(self):
        p = durum.Progress()
        ring, ev = p.update([{"id": "a", "state": "calisiyor", "progress": 0.0}])
        self.assertTrue(ring["belirsiz"])
        self.assertIsNone(ring["deger"])
        self.assertIsNone(ev)

    def test_gercek_ilerleme_ve_tamamlanma(self):
        p = durum.Progress()
        ring, _ = p.update([{"id": "a", "state": "calisiyor", "progress": 0.5}])
        self.assertAlmostEqual(ring["deger"], 0.5)
        ring, ev = p.update([{"id": "a", "state": "tamamlandi", "progress": 1.0}])
        self.assertEqual(ev, "basari")
        self.assertEqual(ring["deger"], 1.0)
        self.assertEqual(p.update([]), (None, None))       # toplu iş bitti, halka boşaldı

    def test_biri_bitince_digerinin_ilerlemesi_sifirlanmaz(self):
        p = durum.Progress()
        p.update([{"id": "a", "state": "calisiyor", "progress": 0.8}, {"id": "b", "state": "calisiyor", "progress": 0.2}])
        ring, ev = p.update([{"id": "a", "state": "tamamlandi", "progress": 1.0},
                             {"id": "b", "state": "calisiyor", "progress": 0.3}])
        self.assertIsNone(ev)
        self.assertAlmostEqual(ring["deger"], (1.0 + 0.3) / 2)
        self.assertEqual(ring["aktif"], 1)

    def test_basarisiz_toplu_is_hata_olayi(self):
        p = durum.Progress()
        p.update([{"id": "a", "state": "calisiyor", "progress": 0.4}])
        _, ev = p.update([{"id": "a", "state": "basarisiz"}])
        self.assertEqual(ev, "hata")

    def test_duraklatilan_gorev_halkada_sayilmaz(self):
        ring, _ = durum.Progress().update([{"id": "a", "state": "duraklatildi", "progress": 0.4}])
        self.assertIsNone(ring)


class Tanilama(unittest.TestCase):
    def test_hepsi_hazirsa_efendim(self):
        res = {k: {"ok": True, "not": ""} for k in tani.CHECKS}
        self.assertEqual(tani.greeting(res), ("Tüm sistemler aktif, efendim.", True))

    def test_hazir_olmayani_soyler_yanlis_basari_yok(self):
        res = {k: {"ok": True, "not": ""} for k in tani.CHECKS}
        res["gemini"] = {"ok": False, "not": "bağlanamadı"}
        text, ok = tani.greeting(res)
        self.assertFalse(ok)
        self.assertIn("Gemini bağlantısı", text)
        self.assertNotIn("Tüm sistemler aktif", text)

    def test_zaman_asimi_basari_sayilmaz_ama_engellemez(self):
        res = {k: {"ok": True, "not": ""} for k in tani.CHECKS}
        res["ajanlar"] = {"ok": None, "not": "zaman aşımı"}
        self.assertTrue(tani.greeting(res)[1])


def _req(url, body=None, headers=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=5) as f:
            return f.status, f.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class YerelSunucu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cmds = []
        cls.srv = sunucu.Server(lambda b: cls.cmds.append(b) or "tamam")
        cls.base = f"http://127.0.0.1:{cls.srv.port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def test_jetonsuz_sayfa_ve_komut_reddedilir(self):
        self.assertEqual(_req(self.base + "/")[0], 403)
        self.assertEqual(_req(self.base + "/api/cmd", {"action": "kapat"})[0], 403)
        self.assertEqual(_req(self.base + "/api/cmd?t=yanlis", {"action": "kapat"})[0], 403)
        self.assertEqual(self.cmds, [])

    def test_sayfa_csp_ile(self):
        r = urllib.request.urlopen(self.srv.url, timeout=5)
        self.assertEqual(r.status, 200)
        csp = r.headers.get("Content-Security-Policy")
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("unsafe-eval", csp)

    def test_yabanci_origin_reddedilir(self):
        st, _ = _req(self.base + f"/api/cmd?t={self.srv.token}", {"action": "mikrofon"}, {"Origin": "https://kotu.example"})
        self.assertEqual(st, 403)

    def test_yanlis_host_reddedilir(self):
        st, _ = _req(f"{self.base}/?t={self.srv.token}", headers={"Host": "kotu.example"})
        self.assertEqual(st, 403)

    def test_statik_klasor_disina_cikilamaz(self):
        self.assertEqual(_req(self.base + "/static/../kopru.py")[0], 404)
        self.assertEqual(_req(self.base + "/static/app.js")[0], 200)

    def test_sse_durum_ve_olay(self):
        got = queue.Queue()

        def reader():
            try:
                with urllib.request.urlopen(self.base + f"/api/events?t={self.srv.token}", timeout=20) as f:
                    for raw in f:
                        line = raw.decode().strip()
                        if line.startswith("event:") or line.startswith("data:"):
                            got.put(line)
            except OSError:
                pass
        threading.Thread(target=reader, daemon=True).start()
        time.sleep(0.3)
        self.srv.set_state({"cekirdek": "konusma", "ses": 0.5})
        self.srv.event("basari")
        lines = []
        end = time.time() + 3
        while time.time() < end and len(lines) < 4:
            try:
                lines.append(got.get(timeout=0.5))
            except queue.Empty:
                pass
        joined = "\n".join(lines)
        self.assertIn("event: durum", joined)
        self.assertIn('"konusma"', joined)
        self.assertIn("event: olay", joined)
        self.assertIn('"basari"', joined)


class _Var:
    def __init__(self):
        self.on = False


class FakeCore:
    def __init__(self):
        self.muted = False
        self.mic_level = 0.0
        self.speaker = None
        self.camera = _Var()
        self.session = None
        self.stop_flag = threading.Event()
        self.greetings = []
        self.sent = []

    def request_greeting(self, text=None):
        self.greetings.append(text)

    def send_user_text(self, text, source=""):
        self.sent.append(text)
        return None


class FakeApp:
    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.root.withdraw()
        top = tk.Frame(self.root)
        top.pack()
        self.status_lbl = tk.Label(top)
        self.canvas = tk.Canvas(self.root)
        self.canvas.pack()
        bar = tk.Frame(self.root)
        bar.pack()
        self.mute_btn = tk.Button(bar)
        self.settings = {"ui_theme": "genesis"}
        self.events = queue.Queue()
        self.core = FakeCore()
        self.status = "DİNLİYOR"
        self._boot = {"ses": True, "gemini": True, "harita": True}
        self._boot_done_at = None
        self._boot_t0 = time.monotonic()
        self._loc = None
        self.panel = None
        self.calls = []

    def toggle_mute(self):
        self.calls.append("mute")

    def toggle_camera(self):
        self.calls.append("cam")

    def quit(self):
        self.calls.append("quit")

    def open_studio(self):
        self.calls.append("studio")

    def open_neural(self):
        self.calls.append("neural")

    def _on_escape(self):
        self.calls.append("esc")


@unittest.skipUnless(os.environ.get("JARVIS_TEST_GUI", "1") != "0", "GUI testleri kapalı")
class Denetleyici(unittest.TestCase):
    def setUp(self):
        self.app = FakeApp()

    def tearDown(self):
        c = getattr(self, "c", None)
        if c is not None:
            c.stop()
            c.metrics.stop()
        self.app.root.destroy()

    def pump(self):
        while True:
            try:
                kind, val = self.app.events.get_nowait()
            except queue.Empty:
                break
            if kind == "genesis":
                self.c.command(val)

    def test_birim_testinde_kendiliginden_acilmaz(self):
        self.assertFalse(kopru.wanted({"ui_theme": "genesis"}))      # argv jarvis.py değil
        os.environ["JARVIS_GENESIS"] = "1"
        try:
            self.assertTrue(kopru.wanted({"ui_theme": "genesis"}))
            self.assertFalse(kopru.wanted({"ui_theme": "sade"}))
        finally:
            del os.environ["JARVIS_GENESIS"]

    def test_acilis_komutlar_selam_kapanis(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.assertIsNotNone(self.app._boot_done_at)          # eski selam devre dışı
        self.c.start()
        self.pump()
        self.assertTrue(self.c.active)
        self.assertEqual(self.c.phase, "genesis")
        # sayfa komutları yalnız beyaz listeden
        self.assertEqual(self.c._on_cmd({"action": "rm -rf"}), "bilinmeyen")
        for a in ("mikrofon", "kamera", "esc"):
            self.c._on_cmd({"action": a})
        self.c._on_cmd({"action": "menu", "item": "studyo"})
        self.c._on_cmd({"action": "mesaj", "metin": "merhaba"})
        self.pump()
        time.sleep(0.2)
        self.assertEqual(self.app.calls, ["mute", "cam", "esc", "studio"])
        self.assertEqual(self.app.core.sent, ["merhaba"])
        # selam: halka tamamlanmadan söylenmez; tanılama + halka bitince gerçek sonuca göre söylenir
        self.c.tani = {k: {"ok": True, "not": ""} for k in tani.CHECKS}
        self.app.core.session = object()
        self.c.tick()
        self.assertEqual(self.app.core.greetings, [])
        self.c._on_cmd({"action": "genesis_bitti"})
        self.pump()
        self.c.tick()
        self.assertEqual(self.app.core.greetings, ["Tüm sistemler aktif, efendim."])
        self.assertEqual(self.c.phase, "hazir")
        # kapanış: "İyi geceler, efendim." + animasyon bitince kapanır
        done = []
        self.assertTrue(self.c.shutdown(lambda: done.append(1)))
        self.assertEqual(self.app.core.greetings[-1], "İyi geceler, efendim.")
        self.c._on_cmd({"action": "kapanis_bitti"})
        self.pump()
        self.app.core.session = None
        self.c.tick()
        self.assertEqual(done, [1])

    def test_uyku_ve_uyanma(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        self.app.core.session = object()
        self.c.sleep(True)
        self.assertEqual(self.c.phase, "uyku")
        d, _ = self.c.builder.build(self.app)
        self.assertEqual(d["cekirdek"], "uyku")
        self.c.sleep(False)
        self.assertEqual(self.app.core.greetings[-1], "Dinliyorum, efendim.")

    def test_uykuda_sus_ve_jarvis_kelimesiyle_uyan(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        self.app.core.session = object()
        self.app.core.silence_until = 0.0
        self.c.sleep(True)                                     # tıklamayla: hemen susar
        self.c.tick()
        self.assertGreater(self.app.core.silence_until, time.monotonic() + 1000)
        self.c.on_text("user", "bugün hava nasıl")             # uykudaki söz: uyandırmaz, ekrana yazılmaz
        self.c.on_turn_end()
        self.assertTrue(self.c.builder.sleeping)
        self.assertEqual(self.c.soz["metin"], "")
        self.c.on_text("user", "Cervis")                      # Türkçe döküm de tanınır
        self.assertTrue(self.c.builder.sleeping)               # o turun cevabı bitene dek bekler
        self.c.on_turn_end()
        self.assertFalse(self.c.builder.sleeping)
        self.assertEqual(self.app.core.silence_until, 0.0)
        self.assertEqual(self.app.core.greetings[-1], "Dinliyorum, efendim.")

    def test_uyandirma_kelimesi_kapaliysa_uyanmaz(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        self.app.settings["genesis_wake"] = False
        self.c.sleep(True)
        self.c.on_text("user", "JARVIS")
        self.c.on_turn_end()
        self.assertTrue(self.c.builder.sleeping)

    def test_sesle_ana_ekrana_don(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        kopru.ACTIVE = self.c
        calls = []
        self.c.open_mini = lambda iconify=False: calls.append(("mini", iconify))
        self.c.restore_from_mini = lambda: calls.append(("ana",))
        self.app._neural_view = True
        self.app.close_neural = lambda: (calls.append(("neural_kapat",)), setattr(self.app, "_neural_view", False))
        from genesis import ses
        self.assertIn("ekran_gecis", ses.HANDLERS)
        ses.ekran_gecis(hedef="mini")
        self.pump()
        self.assertEqual(calls[-1], ("mini", True))
        ses.ekran_gecis(hedef="ana")
        self.pump()
        self.assertEqual(calls[-2:], [("neural_kapat",), ("ana",)])

    def test_sesle_kapat_gecikmeli_kapatir(self):
        """'JARVIS kapan' (mini ekranda da): arac veda icin ~3 sn sonra kapat eylemini kuyruga koyar; kapanis app.quit'e gider."""
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        kopru.ACTIVE = self.c
        quits = []
        self.app.quit = lambda: quits.append(1)
        from genesis import ses
        self.assertIn("jarvis_kapat", ses.HANDLERS)
        self.assertIn("jarvis_kapat", [d["name"] for d in ses.DECLARATIONS])
        import threading
        timers = []
        orig = threading.Timer
        threading.Timer = lambda t, fn: (timers.append(t), type("T", (), {"start": lambda self_: fn()})())[1]
        try:
            self.assertIn("Kapan", ses.jarvis_kapat())
        finally:
            threading.Timer = orig
        self.assertEqual(timers, [3.0])
        self.pump()
        self.assertEqual(quits, [1])

    def test_sesle_uyku_cevap_bitince_susar(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        self.app.core.silence_until = 0.0

        class Sp:
            b = True
            level = 0

            def busy(self):
                return self.b

            def clear(self):
                pass
        sp = Sp()
        self.app.core.speaker = sp
        kopru.ACTIVE = self.c
        from genesis import ses
        ses.uyku_modu()
        self.pump()
        self.assertTrue(self.c.builder.sleeping)
        self.c._sleep_req = (time.monotonic() - 2, True)
        self.c._sleep_tick()
        self.assertEqual(self.app.core.silence_until, 0.0)   # JARVIS hâlâ "uyku moduna geçiyorum" diyor
        sp.b = False
        self.c._sleep_tick()
        self.assertGreater(self.app.core.silence_until, time.monotonic() + 1000)

    def test_mini_cekirdek_ac_ciz_kapat(self):
        from genesis import mini
        m = mini.Mini(self.app, lambda: {"cekirdek": "konusma", "ses": 0.6, "halka": {"aktif": True, "deger": 0.5}},
                      lambda: None)
        m.open(topmost=False)
        self.app.root.update()
        m.draw()
        self.assertTrue(m.is_open())
        self.assertEqual(len(m.dots), mini.N)
        m.state_fn = lambda: {"cekirdek": "uyku"}
        m.draw()
        m.close()
        self.assertFalse(m.is_open())

    def test_mini_kapatma_yollari_sag_tik_esc_altf4(self):
        """Mini çekirdekte JARVIS kapatılabilmeli (2026-12-03: yalnız çift tık vardı, Kaan kapatamadı)."""
        from genesis import mini
        calls = []
        m = mini.Mini(self.app, lambda: {"cekirdek": "bekleme"}, lambda: calls.append("ana"),
                      on_quit=lambda: calls.append("kapat"))
        m.open(topmost=False)
        self.app.root.update()
        labels = [m.menu.entrycget(i, "label") for i in range(m.menu.index("end") + 1)
                  if m.menu.type(i) == "command"]
        self.assertEqual(labels, ["Ana ekran", "Kapat"])
        m.menu.invoke(1)
        self.assertEqual(calls[-1], "kapat")
        m.menu.invoke(0)
        self.assertEqual(calls[-1], "ana")
        m.win.focus_force()
        self.app.root.update()
        m.win.event_generate("<Escape>")
        self.app.root.update()
        self.assertEqual(calls[-1], "kapat")
        self.assertEqual(m.win.protocol("WM_DELETE_WINDOW") != "", True)      # Alt+F4 yalnız mini'yi yok etmez
        m.close()

    def test_mini_kapanirsa_jarvis_gorunmez_kalmaz(self):
        """Mini pencere dışarıdan yok edilirse (Alt+F4 vb.) ana pencere geri gelir: görünmez JARVIS mikrofonu dinlemesin."""
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        self.app.root.deiconify()
        self.c.open_mini(iconify=True)
        self.app.root.update()
        self.assertEqual(self.app.root.state(), "withdrawn")
        self.c.mini.win.destroy()
        self.c._mini_tick()
        self.assertEqual(self.app.root.state(), "normal")
        self.assertFalse(self.c.mini.is_open())
        self.app.root.withdraw()

    def test_mini_kapat_jarvisi_kapatir(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        self.c.open_mini(iconify=True)
        self.c.mini.on_quit()
        self.assertIn("quit", self.app.calls)

    def test_ayar_ve_eylem_komutlari_beyaz_liste(self):
        from unittest import mock
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.start()
        self.pump()
        with mock.patch("router.setting_set") as ss:
            self.c._on_cmd({"action": "ayar", "anahtar": "fx_quality", "deger": "orta"})
            self.c._on_cmd({"action": "ayar", "anahtar": "gemini_api_key", "deger": "x"})
            self.c._on_cmd({"action": "ayar_eylem", "item": "sil_her_seyi"})
            self.pump()
        ss.assert_called_once_with("fx_quality", "orta")
        self.assertEqual(self.app.settings["fx_quality"], "orta")

    def test_gomme_basarisizsa_eski_ekran(self):
        self.c = kopru.Controller(self.app)
        self.c.prepare()
        self.c.command({"action": "_basarisiz"})
        self.assertTrue(self.c.failed)
        self.assertIsNone(self.app._boot_done_at)             # eski açılış/selam devralır
        self.assertFalse(self.c.shutdown(lambda: None))


class AyarlarSayfasi(unittest.TestCase):
    def test_dogrulama(self):
        from genesis import ayarlar
        self.assertEqual(ayarlar.validate("genesis_volume", "250"), 100)
        self.assertIs(ayarlar.validate("ui_sound", "false"), False)
        with self.assertRaises(ValueError):
            ayarlar.validate("fx_quality", "ultra")
        with self.assertRaises(ValueError):
            ayarlar.validate("disabled_modules", [])            # beyaz liste dışı

    def test_api_anahtari_degeri_sayfaya_gitmez(self):
        import types
        from unittest import mock

        from genesis import ayarlar
        key = "AIzaSyGERCEKANAHTAR1234abcd"
        fake = types.SimpleNamespace(
            services=lambda: [{"id": "gemini", "name": "Gemini", "group": "Zorunlu", "required": True},
                              {"id": "pexels", "name": "Pexels", "group": "x"}],
            source=lambda sid: "kayit" if sid == "gemini" else "yok", get=lambda sid: key if sid == "gemini" else "",
            mask=lambda v: "•" * 8 + v[-4:], status=lambda sid: {"state": "gecerli"}, STATE_TEXT={"gecerli": "Doğrulandı"})
        with mock.patch.dict(sys.modules, {"anahtarlar": fake}):
            out = ayarlar.api_status()
        blob = json.dumps(out, ensure_ascii=False)
        self.assertNotIn(key, blob)
        self.assertNotIn(key[:12], blob)
        self.assertEqual(out[0]["maske"], "••••••••abcd")
        self.assertFalse(out[1]["kayitli"])


class MedyaYolu(unittest.TestCase):
    def test_yalniz_kayitli_dosya_ve_aralik(self):
        import tempfile
        srv = sunucu.Server(lambda b: "tamam")
        try:
            d = tempfile.mkdtemp()
            f = os.path.join(d, "v.mp4")
            with open(f, "wb") as fh:
                fh.write(bytes(range(256)) * 4)
            url = srv.media(f)
            base = f"http://127.0.0.1:{srv.port}"
            code, body = _req(base + url, headers={"Range": "bytes=10-19"})
            self.assertEqual(code, 206)
            self.assertEqual(body, bytes(range(10, 20)))
            code, _ = _req(base + url.split("?")[0] + "?t=yanlis")
            self.assertEqual(code, 403)
            code, _ = _req(base + f"/media/uydurma?t={srv.token}")
            self.assertEqual(code, 404)
            self.assertEqual(srv.media(f), url)                 # aynı dosya aynı anahtar
        finally:
            srv.stop()


class UyandirmaKelimesi(unittest.TestCase):
    def test_kelime(self):
        for t in ("JARVIS", "jarvis", "Carvis", "cervis", "Jarviz", "hey jarvis nasılsın"):
            self.assertTrue(kopru.WAKE.search(t), t)
        for t in ("çarşı", "jar", "service", "garvisit"):
            self.assertFalse(kopru.WAKE.search(t), t)


class Studyo(unittest.TestCase):
    def test_uzun_video_varsayilan_8dk_ingilizce_dizi_motoru(self):
        import types
        from unittest import mock

        from genesis import studyo
        calls = []
        dv = types.SimpleNamespace(dizi_olustur=lambda **k: calls.append(k) or "başladı")
        pkg = types.ModuleType("dizi")
        pkg.voice = dv
        with mock.patch.dict(sys.modules, {"dizi": pkg, "dizi.voice": dv}):
            self.assertEqual(studyo.start("uzun", "space mysteries"), "başladı")
        self.assertEqual(calls[0], {"istek": "space mysteries", "bolum_sayisi": 1, "sure_sn": 480, "format": "uzun"})
        self.assertEqual(studyo.start("bilinmeyen", "x"), "Bilinmeyen video türü.")

    def test_snapshot_sahte_sahne_uydurmaz(self):
        from genesis import studyo
        snap = studyo.snapshot(None, lambda p: "/media/x")
        self.assertEqual(snap["isler"], [])
        self.assertEqual(snap["sahneler"], [])
        self.assertEqual(snap["varsayilan_dk"], 8)


class Butunluk(unittest.TestCase):
    def test_gorev_yuzdesi_metni_yok(self):
        """Pure Ring Progress: sayfada yüzde yazısı/ilerleme çubuğu üreten kod yok (sistem ölçümleri hariç)."""
        web = os.path.join(ROOT, "genesis", "web")
        app = open(os.path.join(web, "app.js"), encoding="utf-8").read()
        html = open(os.path.join(web, "index.html"), encoding="utf-8").read()
        self.assertNotIn("<progress", html)
        pct = [ln.strip() for ln in app.splitlines() if "'%'" in ln]
        self.assertEqual(len(pct), 1)                      # tek yer: CPU/RAM/disk/pil göstergesi
        self.assertIn("v + '%'", pct[0])

    def test_sayfada_dis_kaynak_yok(self):
        html = open(os.path.join(ROOT, "genesis", "web", "index.html"), encoding="utf-8").read()
        self.assertNotIn("http://", html.replace("http://www.w3.org", ""))
        self.assertNotIn("https://", html)


class YanipSonmeKorumasi(unittest.TestCase):
    """Gömülü (SetParent) Edge'de çizilmeyen yenilemede tuval boş görünür (ölçüldü 2026-12-06: 30 kare/sn'de karelerin
    %35-68'inde çekirdek yoktu). Çizim döngüleri kare atlamamalı ve kare hızı seyreltmemeli."""

    def _src(self, *parca):
        with open(os.path.join(ROOT, *parca), encoding="utf-8") as f:
            return f.read()

    def test_ana_ekran_kare_atlamaz(self):
        js = self._src("genesis", "web", "app.js")
        govde = js[js.index("function frame(nowMs)"):js.index("document.addEventListener('visibilitychange'")]
        self.assertNotIn("loop.last <", govde)
        self.assertNotIn("setTimeout", govde)

    def test_sistem_ekrani_kare_atlamaz(self):
        js = self._src("neural", "web", "app.js")
        govde = js[js.index("function frame(now)"):js.index("function update(now, dt)")]
        self.assertNotIn("now - last <", govde)
        self.assertNotIn("setTimeout", govde)


if __name__ == "__main__":
    unittest.main()
