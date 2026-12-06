"""App ↔ WebGL ana ekran denetleyicisi (Fluid Genesis).

jarvis.App yalnız birkaç kanca çağırır (setup/start/tick/command/on_text/shutdown/hide/show); bu modül:
* tk üst/alt çubuklarını gizler, kök pencereyi kaplayan siyah çerçeveye Edge sayfasını gömer,
* her karede gerçek durumu (durum.Builder) sunucuya yazar, tek seferlik olayları iletir,
* açılış tanılamasını (tani.run) çalıştırır ve halka tamamlanınca dürüst selamı söyletir,
* sayfa komutlarını App'in kendi fonksiyonlarına bağlar (mikrofon, kamera, mesaj, menü, görev denetimi, kapatma).
Gömme olmazsa `fallback()` her şeyi eski haline getirir (tkinter ana ekran + eski açılış).
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from . import durum, pencere, tani

log = logging.getLogger("jarvis.genesis")
TITLE = "JARVIS GENESIS"
THEMES = ("genesis",)
ACTIONS = {"mesaj", "mikrofon", "kamera", "kapat", "menu", "beyin", "gorev", "genesis_bitti", "esc", "uyku", "uyan",
           "odak", "cerceve", "hazir", "kapanis_bitti", "gpu", "ayar_al", "ayar", "ayar_eylem", "studyo_al",
           "studyo_baslat", "mini", "gorunum"}
SETTING_ACTIONS = {"yedek", "tam_ekran", "api", "moduller", "gelismis", "studyo_eski", "dizi_eski"}
WAKE = re.compile(r"\b(j|c|ç|dj|ж)[aeâ]+r+v[iıe]+[sz]+\b", re.I)       # "JARVIS" (Türkçe döküm: Carvis/Cervis da)
ACTIVE: Optional["Controller"] = None


def wanted(settings: dict) -> bool:
    if os.environ.get("JARVIS_NO_GENESIS") or sys.platform != "win32":
        return False
    # Yalnız gerçek uygulamada (jarvis.py) ya da açıkça istenince: birim testleri App kurar, tarayıcı açmamalı.
    if os.path.basename(sys.argv[0] or "").lower() != "jarvis.py" and not os.environ.get("JARVIS_GENESIS"):
        return False
    return str((settings or {}).get("ui_theme", "genesis")).lower() in THEMES


def setup(app) -> Optional["Controller"]:
    if not wanted(app.settings):
        return None
    if not os.environ.get("JARVIS_GENESIS_NO_BROWSER") and pencere.browser() is None:
        log.warning("Edge/Chrome bulunamadi; genesis ana ekrani yerine tkinter ekran")
        return None
    global ACTIVE
    try:
        c = Controller(app)
        c.prepare()
        ACTIVE = c
        return c
    except Exception:  # noqa: BLE001
        log.exception("genesis ana ekrani hazirlanamadi; eski ekran")
        return None


class Controller:
    def __init__(self, app) -> None:
        self.app = app
        self.builder = durum.Builder()
        self.metrics = durum.Metrics(self._loc)
        self.server = None
        prof = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "genesis_tarayici"
        self.win = pencere.Gomulu(TITLE, Path(os.environ.get("JARVIS_GENESIS_PROFILE") or prof))
        self.active = False          # sayfa gömülü ve ana ekran o
        self.failed = False
        self.phase = "bekle"         # bekle → genesis → hazir → (uyku | kapanis)
        self.hidden = False
        self.ring_done = False
        self.tani: Optional[dict] = None
        self.greeted = False
        self.soz = {"kim": "", "metin": "", "n": 0}
        self._bars = []
        self.host = None
        self._close_t0 = None
        self._close_cb = None
        self._spoke = False
        self.last_state: dict = {}
        self.mini = None
        self._panel_hidden = False
        self._sleep_req = None       # sesle uyku: JARVIS'in cevabı bitince sessizlik başlar
        self._wake_at = None         # "JARVIS" duyuldu: o turun (uykudaki) cevabı bitince uyan
        self._heard = ""

    # ------------------------------------------------------------------ hazırlık (App.__init__ sonu)
    def prepare(self) -> None:
        app = self.app
        tk = app.tk
        self._bars = [w for w in (app.status_lbl.master, app.mute_btn.master) if w is not None]
        for b in self._bars:
            b.pack_forget()
        app.canvas.configure(bg="#000000")
        app.root.configure(bg="#000000")
        self.host = tk.Frame(app.root, bg="#000000", highlightthickness=0, bd=0)
        self.host.place(x=0, y=0, relwidth=1, relheight=1)
        self.host.lift()
        self.host.bind("<Configure>", self._resize)
        app._boot_done_at = time.monotonic()        # eski açılış selamı çalışmasın: selamı genesis tanılaması verir

    def _loc(self):
        app = self.app
        try:
            if app._loc is None:
                import konum
                app._loc = konum.get_location()
            return app._loc
        except Exception:  # noqa: BLE001
            return None

    def _resize(self, ev) -> None:
        if self.active and not self.hidden:
            self.win.place(ev.width, ev.height)

    # ------------------------------------------------------------------ başlat (App.start)
    def start(self) -> None:
        from . import sunucu
        self.server = sunucu.Server(self._on_cmd)
        self.metrics.start()
        threading.Thread(target=self._run_tani, daemon=True, name="genesis-tani").start()
        self.app.root.update_idletasks()
        parent = self.host.winfo_id()
        w, h = max(self.host.winfo_width(), 400), max(self.host.winfo_height(), 300)
        url = self.server.url

        def go():
            ok = self.win.embed(parent, url, w, h) is not None
            self.app.events.put(("genesis", {"action": "_gomuldu" if ok else "_basarisiz"}))
        if os.environ.get("JARVIS_GENESIS_NO_BROWSER"):
            self.app.events.put(("genesis", {"action": "_gomuldu"}))      # testler: sayfasız, mantık sınanır
        else:
            threading.Thread(target=go, daemon=True, name="genesis-gom").start()

    def _run_tani(self) -> None:
        try:
            self.tani = tani.run(self.app)
        except Exception:  # noqa: BLE001
            log.exception("acilis tanilamasi")
            self.tani = {"tanilama": {"ok": False, "not": "çalışmadı"}}

    def fallback(self) -> None:
        """Gömme olmadı: eski (tkinter) ana ekran + eski açılış sesi/selamı."""
        log.warning("genesis ana ekrani acilamadi; tkinter ana ekrana donuluyor")
        self.failed, self.active = True, False
        app = self.app
        try:
            if self.host is not None:
                self.host.place_forget()
            if len(self._bars) == 2:
                self._bars[0].pack(fill="x", padx=44, pady=(18, 0), before=app.canvas)
                self._bars[1].pack(fill="x", padx=44, pady=(0, 18), after=app.canvas)
        except Exception:  # noqa: BLE001
            log.exception("genesis geri donus")
        self.win.close()
        app._boot_t0 = time.monotonic()
        app._boot_done_at = None                    # eski açılış ekranı + selamı devralır
        try:
            import sesler
            sesler.play("boot")
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ her kare (App._tick_body)
    def tick(self) -> None:
        if self.server is None or self.failed:
            return
        try:
            import neural
            eng = neural.started()
        except Exception:  # noqa: BLE001
            eng = None
        d, events = self.builder.build(self.app, eng)
        d.update(faz=self.phase, sys=self.metrics.sys, hava=self.metrics.hava, soz=self.soz,
                 ses_duzeyi=self._volume(), kalite=str(self.app.settings.get("fx_quality", "yuksek")))
        self.last_state = d
        self.server.set_state(d)
        self._sleep_tick()
        self._mini_tick()
        if self._panel_hidden and getattr(self.app.panel, "current", None) is None:
            self._panel_hidden = False
            self.show()
        for ev in events:
            self.server.event(ev.pop("tur"), ev)
        self._maybe_greet()
        self._maybe_close()

    def _volume(self) -> float:
        if not self.app.settings.get("ui_sound", True):
            return 0.0
        try:
            return max(0.0, min(1.0, float(self.app.settings.get("genesis_volume", 40)) / 100.0))
        except (TypeError, ValueError):
            return 0.4

    def frame_delay(self) -> int:
        sp = self.app.core.speaker
        return 16 if (sp is not None and sp.busy()) or self.phase == "genesis" else 33

    # ------------------------------------------------------------------ selam (gerçek tanılamaya göre)
    def _maybe_greet(self) -> None:
        if self.greeted or not self.ring_done or self.tani is None:
            return
        self.greeted = True
        self.phase = "hazir"
        text, ok = tani.greeting(self.tani)
        self.server.event("tani", {"sonuc": self.tani, "hazir": ok})
        if not ok:
            self.server.event("bilgi", {"metin": text, "seviye": "uyari"})
        core = self.app.core
        if core.session is not None:
            self.app.core.request_greeting(text)
        else:
            log.warning("selam soylenemedi (Gemini oturumu yok): %s", text)

    # ------------------------------------------------------------------ olaylar
    def on_text(self, who: str, txt: str) -> None:
        if self.server is None:
            return
        if who == "sys":
            self.server.event("bilgi", {"metin": str(txt)[:400]})
            return
        if who == "user" and self.builder.sleeping and self._wake_at is None:
            self._heard = (self._heard + " " + str(txt))[-120:]
            if self.app.settings.get("genesis_wake", True) and WAKE.search(self._heard):
                log.info("uyandirma kelimesi duyuldu")
                self._wake_at = time.monotonic()
            return                                      # uykudaki sözler ekrana yazılmaz
        if self.builder.sleeping:
            return
        if who != self.soz["kim"]:
            self.soz = {"kim": who, "metin": "", "n": self.soz["n"] + 1}
        self.soz = {"kim": who, "metin": (self.soz["metin"] + txt)[-220:], "n": self.soz["n"]}

    def on_turn_end(self) -> None:
        self.soz = dict(self.soz, son=True)
        if self.builder.sleeping:
            self._heard = ""
            if self._wake_at is not None:
                self._finish_wake()

    def screen_alpha(self, value: float) -> None:
        if value < 1.0:
            self.builder.screen_until = time.monotonic() + 8.0
        else:
            self.builder.screen_until = time.monotonic() + 0.8

    # ------------------------------------------------------------------ sayfa komutları
    def _on_cmd(self, body: dict) -> str:
        """Sunucu iş parçacığı: yalnız beyaz listedeki eylemler App kuyruğuna gider."""
        a = str(body.get("action") or "")
        if a not in ACTIONS:
            return "bilinmeyen"
        if a == "gpu":                                           # tanı: WebGL hangi grafik birimiyle çiziyor
            log.info("genesis webgl: %s", str(body.get("metin") or "")[:200])
            return "tamam"
        if a == "cerceve":
            try:
                self.win.set_frame(int(body.get("ust") or 0), int(body.get("yan") or 0))
            except (TypeError, ValueError):
                return "gecersiz"
            return "tamam"
        clean = {"action": a}
        for k in ("metin", "item", "islem", "id", "acik", "anahtar", "deger", "tur", "dk"):
            if k in body:
                v = body[k]
                if k == "metin":
                    clean[k] = str(v)[:2000]
                elif k in ("acik", "deger") and isinstance(v, (bool, int, float)):
                    clean[k] = v
                else:
                    clean[k] = str(v)[:80]
        self.app.events.put(("genesis", clean))
        return "tamam"

    def command(self, body: dict) -> None:
        """tk iş parçacığında."""
        app = self.app
        a = body.get("action")
        if a == "_gomuldu":
            self.active, self.phase = True, "genesis"
            return
        if a == "_basarisiz":
            self.fallback()
            return
        if a == "mesaj":
            text = (body.get("metin") or "").strip()
            if text:
                def send():
                    err = app.core.send_user_text(text, source="ana_ekran")
                    if err:
                        self.server.event("bilgi", {"metin": f"Gönderilemedi: {err}", "seviye": "hata"})
                threading.Thread(target=send, daemon=True, name="genesis-mesaj").start()
        elif a == "mikrofon":
            app.toggle_mute()
        elif a == "kamera":
            app.toggle_camera()
        elif a == "kapat":
            app.quit()
        elif a == "menu":
            item = body.get("item")
            if item == "studyo":
                app.open_studio()
            elif item == "beyin":
                app.open_neural()
            elif item == "ayarlar":
                self._send_settings()
        elif a == "beyin":
            app.open_neural()
        elif a == "gorev":
            self._task(body.get("islem"), body.get("id"))
        elif a == "genesis_bitti":
            self.ring_done = True
        elif a == "esc":
            app._on_escape()
        elif a == "uyku":
            self.sleep(True)
        elif a == "uyan":
            self.sleep(False)
        elif a == "uyku_ses":
            self.sleep(True, voice=True)
        elif a == "odak":
            self.builder.focus = bool(body.get("acik"))
        elif a == "kapanis_bitti":
            self._close_anim_done = True
        elif a == "ayar_al":
            self._send_settings()
        elif a == "ayar":
            self._set_setting(body.get("anahtar"), body.get("deger"))
        elif a == "ayar_eylem":
            self._setting_action(body.get("item"))
        elif a == "studyo_al":
            self._send_studio()
        elif a == "studyo_baslat":
            self._studio_start(body.get("tur"), body.get("metin"), body.get("dk"))
        elif a == "mini":
            self.open_mini(iconify=True)
        elif a == "ana_ekran":
            self.go_home()
        elif a == "gorunum":
            self.open_view(body.get("item"))

    def _task(self, islem, tid) -> None:
        try:
            import neural
            eng = neural.started()
            if eng is None or not tid:
                return
            fn = {"duraklat": eng.pause, "devam": eng.resume, "iptal": eng.cancel}.get(islem)
            if fn is not None:
                res = fn(tid)
                self.server.event("bilgi", {"metin": str(res)[:200]})
        except Exception:  # noqa: BLE001
            log.exception("gorev denetimi")

    def sleep(self, on: bool, voice: bool = False) -> None:
        """Uyku: parçacıklar dağılır, yalnız çember kalır; JARVIS'in sesi yerelde susturulur ve modele 'sessiz kal' notu
        gider (ses çekirdeğine dokunmadan). Uyanma: tıklama/tuş ya da (mikrofon açıksa) "JARVIS" sözü."""
        if on == self.builder.sleeping:
            return
        core = self.app.core
        self.builder.sleeping = on
        self.phase = "uyku" if on else "hazir"
        self._heard, self._wake_at = "", None
        self.server.event("uyku" if on else "uyan", {"mikrofon": not core.muted,
                                                   "kelime": bool(self.app.settings.get("genesis_wake", True))})
        if on:
            self._sleep_req = (time.monotonic(), voice)
            self._note("Uyku modu başladı. Kullanıcı 'JARVIS' diyene kadar HİÇBİR şey söyleme ve araç çağırma; duyduğun "
                       "sözlere cevap verme. 'JARVIS' denince yalnız 'Dinliyorum, efendim.' de.")
            return
        self._sleep_req = None
        core.silence_until = 0.0
        self._note("Uyku modu bitti; normal konuşmaya dön.")
        if core.session is not None:
            core.request_greeting("Dinliyorum, efendim.")

    def _note(self, text: str) -> None:
        """Modele cevap istemeyen sistem notu (turn_complete=False): bağlama girer, konuşma başlatmaz."""
        core = self.app.core
        sess, loop = getattr(core, "session", None), getattr(core, "_loop", None)
        if sess is None or loop is None:
            return
        try:
            import asyncio

            from google.genai import types
            content = types.Content(role="user", parts=[types.Part(text="SİSTEM BİLDİRİMİ (kullanıcı söylemedi): " + text)])
            asyncio.run_coroutine_threadsafe(sess.send_client_content(turns=content, turn_complete=False), loop)
        except Exception:  # noqa: BLE001
            log.debug("sistem notu gonderilemedi", exc_info=True)

    def _sleep_tick(self) -> None:
        core = self.app.core
        if self._sleep_req is not None:
            t0, voice = self._sleep_req
            sp = core.speaker
            busy = sp is not None and sp.busy()
            el = time.monotonic() - t0
            # sesle istendiyse JARVIS "uyku moduna geçiyorum" desin; sonra sus. Tıklamayla istendiyse hemen.
            if not voice or (el > 1.2 and not busy) or el > 12:
                core.silence_until = time.monotonic() + 10 ** 7
                self._sleep_req = None
                try:
                    if sp is not None:
                        sp.clear()
                except Exception:  # noqa: BLE001
                    pass
        if self._wake_at is not None and time.monotonic() - self._wake_at > 3.0:
            self._finish_wake()

    def _finish_wake(self) -> None:
        self._wake_at = None
        if self.builder.sleeping:
            self.sleep(False)

    # ------------------------------------------------------------------ mini masaüstü çekirdeği
    def open_mini(self, iconify: bool = False) -> None:
        try:
            from . import mini
            if self.mini is None:
                self.mini = mini.Mini(self.app, lambda: self.last_state, self.restore_from_mini, on_quit=self.app.quit)
            self.mini.open(topmost=bool(self.app.settings.get("genesis_mini_topmost", True)))
            if self.active and not self.hidden:
                self.win.show(False)          # görünmeyen sayfa çizmesin (mini kipte Edge ~%27 → ~0)
            if iconify:                       # çerçevesiz pencere simge durumuna alınamaz: gizlenir, mini çekirdek geri getirir
                self.app.root.withdraw()
                self._mini_hid_root = True
        except Exception:  # noqa: BLE001
            log.exception("mini cekirdek acilamadi")

    def restore_from_mini(self) -> None:
        self._mini_hid_root = False
        if self.mini is not None:
            self.mini.close()
        if self.active and not self.hidden:
            self.win.show(True)
        try:
            self.app.root.deiconify()
            self.app.root.lift()
            self.app.root.focus_force()
        except Exception:  # noqa: BLE001
            pass

    def go_home(self) -> None:
        """Sesle 'ana sayfaya dön': mini çekirdekten, Sistem ekranından ya da açık görünümden ana çekirdeğe."""
        try:
            if getattr(self.app, "_neural_view", False):
                self.app.close_neural()
        except Exception:  # noqa: BLE001
            log.exception("sistem ekranindan donulemedi")
        try:
            self.server.event("ana", {})
        except Exception:  # noqa: BLE001
            pass
        self.restore_from_mini()

    def _mini_tick(self) -> None:
        try:
            st = self.app.root.state()
        except Exception:  # noqa: BLE001
            return
        # mini'nin gizlediği ana pencere, mini dışarıdan yok edilince (Alt+F4) geri gelir: görünmez JARVIS kalmaz
        if st == "withdrawn" and getattr(self, "_mini_hid_root", False) and self.phase != "kapanis" \
                and (self.mini is None or not self.mini.is_open()):
            log.info("mini cekirdek kapandi; ana pencere geri getiriliyor")
            self.restore_from_mini()
            return
        # simge durumu (pencere kipinde) → mini çekirdek kendiliğinden; gizli (withdrawn) = menüden açılan mini
        if st == "iconic" and (self.mini is None or not self.mini.is_open()) and self.phase != "kapanis" \
                and self.app.settings.get("genesis_mini_auto", True):
            self.open_mini()
        elif st == "normal" and self.mini is not None and self.mini.is_open():
            self.mini.close()
            if self.active and not self.hidden:
                self.win.show(True)

    # ------------------------------------------------------------------ Ayarlar sayfası
    def _send_settings(self) -> None:
        settings = dict(self.app.settings)

        def run():
            try:
                from . import ayarlar
                self.server.event("ayarlar", ayarlar.snapshot(settings))
            except Exception:  # noqa: BLE001
                log.exception("ayarlar okunamadi")
        threading.Thread(target=run, daemon=True, name="genesis-ayar").start()

    def _set_setting(self, key, value) -> None:
        from . import ayarlar
        try:
            restart, msg = ayarlar.apply(self.app, str(key), value)
        except ValueError as exc:
            self.server.event("bilgi", {"metin": f"Ayar kaydedilemedi: {exc}", "seviye": "hata"})
            return
        if key == "genesis_mini_topmost" and self.mini is not None:
            self.mini.set_topmost(bool(self.app.settings.get(key)))
        self.server.event("ayar_sonuc", {"anahtar": key, "metin": msg, "yeniden": restart})

    def _setting_action(self, item) -> None:
        app = self.app
        if item not in SETTING_ACTIONS:
            return
        if item == "yedek":
            def run():
                try:
                    import yedek
                    res = yedek.backup(force=True)
                    ok = bool(res)
                except Exception:  # noqa: BLE001
                    log.exception("yedek")
                    ok = False
                self.server.event("bilgi", {"metin": "Yedek alındı." if ok else "Yedek alınamadı (ayrıntı günlükte).",
                                            "seviye": "bilgi" if ok else "hata"})
            threading.Thread(target=run, daemon=True, name="genesis-yedek").start()
        elif item == "tam_ekran" and app.panel is not None:
            app.panel.toggle_window_mode()
        elif item == "studyo_eski":
            app.open_studio()
        elif item == "dizi_eski":
            app.open_dizi()
        elif item in ("api", "moduller", "gelismis") and app.panel is not None:
            self.hide()
            self._panel_hidden = True
            app.panel.show({"api": "api", "moduller": "modules", "gelismis": "settings"}[item])

    def open_view(self, name) -> None:
        """Ayarlar / Video Stüdyosu sayfasını açar (ses ya da sayfa dışı komutla)."""
        if name == "ayarlar":
            self._send_settings()
        elif name == "studyo":
            self.server.event("gorunum", {"ad": "studyo"})

    # ------------------------------------------------------------------ Video Stüdyosu
    def _send_studio(self) -> None:
        def run():
            try:
                import neural

                from . import studyo
                self.server.event("studyo", studyo.snapshot(neural.started(), self.server.media))
            except Exception:  # noqa: BLE001
                log.exception("studyo durumu")
        threading.Thread(target=run, daemon=True, name="genesis-studyo-al").start()

    def _studio_start(self, kind, topic, minutes) -> None:
        from . import studyo
        if kind not in ("uzun", "shorts"):
            return
        self.server.event("bilgi", {"metin": "Üretim başlatılıyor…"})
        studyo.start_async(kind, topic or "", minutes or studyo.DEFAULT_MIN,
                           lambda msg: self.server.event("bilgi", {"metin": msg}))

    # ------------------------------------------------------------------ Sistem ekranı (organik beyin) geçişi
    def hide(self) -> None:
        if self.active and not self.hidden:
            self.hidden = True
            self.win.show(False)
            self.host.place_forget()

    def show(self) -> None:
        if self.active and self.hidden:
            self.hidden = False
            self.host.place(x=0, y=0, relwidth=1, relheight=1)
            self.host.lift()
            self.app.root.update_idletasks()
            self.win.place(self.host.winfo_width(), self.host.winfo_height())
            self.win.show(True)
            self.server.event("geri")

    # ------------------------------------------------------------------ kapanış
    def shutdown(self, done) -> bool:
        """Sinematik kapanış başlatır; bitince done() çağrılır. False = genesis etkin değil (eski kapanış)."""
        if not self.active or self.failed or self._close_cb is not None:
            return False
        self._close_cb = done
        self._close_t0 = time.monotonic()
        self._close_anim_done = False
        self.phase = "kapanis"
        if self.hidden:
            self.show()
        self.server.event("kapanis")
        core = self.app.core
        if core.session is not None:
            try:
                core.request_greeting("İyi geceler, efendim.")
            except Exception:  # noqa: BLE001
                pass
        return True

    def _maybe_close(self) -> None:
        if self._close_cb is None:
            return
        el = time.monotonic() - self._close_t0
        sp = self.app.core.speaker
        busy = sp is not None and sp.busy()
        if busy:
            self._spoke = True
        speech_done = (self._spoke and not busy) or (el > 2.5 and not self._spoke) or self.app.core.session is None
        anim_done = getattr(self, "_close_anim_done", False) or el > 3.6
        if (speech_done and anim_done) or el > 6.0:
            cb, self._close_cb = self._close_cb, None
            self.metrics.stop()
            cb()

    def stop(self) -> None:
        if self.mini is not None:
            self.mini.close()
        self.win.close()
        if self.server is not None:
            self.server.stop()
