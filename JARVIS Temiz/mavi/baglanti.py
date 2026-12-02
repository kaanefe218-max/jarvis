"""`jarvis.App` ↔ Electric Blue OS köprüsü (adaptör). Mevcut Gemini sesli sohbet, ajanlar, hafıza, araçlar DEĞİŞMEZ.

Bu sınıf yalnız: (1) App olay kuyruğunu dinler (`feed`), (2) Neural motorunun görev/ajan olaylarını halkaya ve çekirdek durumuna çevirir,
(3) arayüz komutlarını mevcut işlevlere iletir (`host` geri çağrıları), (4) sayfayı JARVIS penceresine gömer, (5) mini masaüstü çekirdeğini
yönetir, (6) uyku/uyandırma ve açılış tanılamasını çalıştırır. Gömme/WebGL başarısız olursa `fallback()` eski arayüze (sade/atlas) döner.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from . import ayarlar_api, durum, komutlar, mini, pencere, proaktif, sistem, sunucu, uyku, yol

log = logging.getLogger("jarvis.mavi.baglanti")
DEEP_MODES = ("DEEP", "EVOLUTION", "MULTI")
STAGE_KEYS = (("Araştırma", ("araştır", "kaynak", "trend", "viral", "web")), ("Konu seçimi", ("konu",)),
              ("Senaryo", ("senaryo", "metin", "hikâye", "hikaye", "yaz")), ("Seslendirme", ("ses", "seslendir", "anlatım")),
              ("Görsel ve animasyon üretimi", ("görsel", "foto", "animasyon", "çizim", "sahne", "render", "video üret")),
              ("Montaj", ("montaj", "kurgu", "kodla", "birleştir")), ("Altyazı", ("altyazı", "altyazi")),
              ("Kalite kontrolü", ("kalite", "doğrula", "dogrula", "denetim", "plan_denetimi")), ("Yayın paketi", ("yayın", "yayin", "paket")))
STEP_TR = {"bekliyor": "bekliyor", "hazir": "bekliyor", "calisiyor": "calisiyor", "bitti": "bitti", "hata": "hata", "iptal": "hata",
           "atlandi": "atlandi", "reddedildi": "hata", "onay": "calisiyor", "kota": "calisiyor"}
OUT_ROOTS = (("Desktop", "JARVIS Reels"), ("Desktop", "shorts"), ("Videos", "JARVIS Kanallar"), ("Videos", "JARVIS Diziler"))


def theme(settings: dict) -> str:
    return str((settings or {}).get("ui_theme", "mavi")).lower()


def wanted(settings: dict) -> bool:
    return theme(settings) == "mavi" and not os.environ.get("JARVIS_NO_MAVI")


def gecis(settings: dict, write) -> dict:
    """Bir kerelik geçiş: kayıtlı eski tema (sade/atlas) yeni varsayılanı ezmesin → mavi. 'klasik' bilinçli tercih sayılır, dokunulmaz.
    Eski seçim `ui_theme_onceki`de saklanır (Ayarlar › Önceki arayüz ile geri dönülür). `write(anahtar, değer)` ayar dosyasına yazar."""
    if settings.get("mavi_gecis") or os.environ.get("JARVIS_NO_MAVI"):
        return settings
    old = str(settings.get("ui_theme", "")).lower()
    if old in ("sade", "atlas"):
        write("ui_theme_onceki", old)
        write("ui_theme", "mavi")
        settings["ui_theme"] = "mavi"
    write("mavi_gecis", True)
    settings["mavi_gecis"] = True
    return settings


def attach(app, top, bar) -> Optional["Bridge"]:
    try:
        b = Bridge(app, top, bar)
        return b
    except Exception:  # noqa: BLE001
        log.exception("mavi arayüz köprüsü kurulamadı; önceki arayüz kullanılıyor")
        return None


class Bridge:
    def __init__(self, app, top, bar) -> None:
        self.app, self.top, self.bar = app, top, bar
        self.state = durum.State()
        durum._STATE = self.state                                  # tek ortak durum (modül kısayolu)
        self.hub = komutlar.Hub(self.state, self._host())
        komutlar._HUB = self.hub
        self.srv = None
        self.active = False                                        # arayüz gömülüp çalışıyorsa True (eski çizim durur)
        self.host_frame = None
        self.mini: Optional[mini.MiniCore] = None
        self.in_mini = False
        self.t_start = time.monotonic()
        self._engine = None
        self._tasks_known: set = set()
        self._user_muted = False
        self._lv = (0.0, 0.0)
        self.watch = proaktif.Watcher()
        self.sampler = sistem.Ornekleyici(self._sampled)
        self.wake = uyku.Wake(self._woke, uyku.gemini_check, self._wake_allowed)
        self.fell_back = False
        self._seen_error_at = 0.0
        self._error_panel = False

    # ------------------------------------------------------------------ yaşam döngüsü
    def start(self) -> None:
        """App.start() içinde, mainloop'tan ÖNCE: eski çubukları gizler, sunucuyu ve gömülü sayfayı başlatır."""
        app = self.app
        tk = app.tk
        self.state.set(ayar=ayarlar_api.get_all(), mik_sessiz=bool(app.core.muted), acilis="bekliyor")
        self.top.pack_forget()
        self.bar.pack_forget()
        app.canvas.pack_forget()
        self.host_frame = tk.Frame(app.root, bg="#000000", highlightthickness=0, bd=0)
        self.host_frame.pack(fill="both", expand=True)
        self.host_frame.bind("<Configure>", self._resized)
        self.srv = sunucu.ensure(self.state, self.hub)
        self.hub.engine_fn = self._neural
        self.active = True
        self.sampler.start()
        try:                                                        # araç çağrıları: ekran analizi durumu + geçici paneller
            import router
            router.OBSERVERS.append(self._router_obs)
        except Exception:  # noqa: BLE001
            log.debug("router gözlemcisi", exc_info=True)
        self.hub.tanilama_baslat(self._diag_ctx())
        threading.Thread(target=self._neural_attach, daemon=True, name="mavi-neural").start()
        if os.environ.get("JARVIS_NEURAL_NO_BROWSER"):
            return                                                  # test: tarayıcı açılmaz, sayfa elle denenir
        app.root.update_idletasks()
        parent, w, h = self.host_frame.winfo_id(), max(self.host_frame.winfo_width(), 800), max(self.host_frame.winfo_height(), 500)
        threading.Thread(target=self._embed, args=(parent, w, h), daemon=True, name="mavi-gom").start()

    def _embed(self, parent: int, w: int, h: int) -> None:
        ok = None
        try:
            ok = pencere.embed(parent, self.srv.url, w, h)
        except Exception:  # noqa: BLE001
            log.exception("mavi gömme")
        if not ok:
            log.warning("mavi arayüz gömülemedi (tarayıcı yok ya da Windows reddetti) → önceki arayüze dönülüyor")
            self.app.events.put(("mavi_fallback", "gömme başarısız"))

    def _resized(self, e) -> None:
        if self.active and not self.in_mini:
            try:
                pencere.place(e.width, e.height)
            except Exception:  # noqa: BLE001
                pass

    def fallback(self, why: str = "") -> None:
        """Tarayıcı/WebGL/gömme çalışmazsa eski arayüz (sade/atlas) AYNEN geri gelir; hiçbir özellik kaybolmaz."""
        if self.fell_back:
            return
        self.fell_back = True
        self.active = False
        log.warning("mavi arayüz devre dışı: %s", why)
        try:
            pencere.close()
            if self.host_frame is not None:
                self.host_frame.pack_forget()
            self.top.pack(fill="x", padx=44, pady=(18, 0))
            self.app.canvas.pack(fill="both", expand=True)
            self.bar.pack(fill="x", padx=44, pady=(0, 18))
            self.app.events.put(("text", ("sys", "Yeni arayüz açılamadı; önceki arayüze döndüm.")))
        except Exception:  # noqa: BLE001
            log.exception("mavi geri dönüş")

    def stop(self) -> None:
        for fn in (self.sampler.stop, self.wake.stop, pencere.close, sunucu.stop):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass
        if self.mini is not None:
            self.mini.destroy()

    def _sampled(self, d: dict) -> None:
        self.state.set(**d)
        if "sistem" in d:                                           # proaktif: yalnız kritik ve nadir uyarı
            quiet = bool(self.state.data["uyku"] or self.state.data["odak"])
            for a in self.watch.check(d["sistem"], quiet):
                self.state.panel("uyari_" + a.kod, a.baslik, [["", a.metin]], "liste", 30)
                if a.sesli:
                    self._say(a.metin)

    # ------------------------------------------------------------------ App olay kuyruğu
    def yonlendir(self, kind: str, val) -> bool:
        """True dönerse App bu olayı kendi eski arayüzünde işlemez (ör. Sistem/Stüdyo ekranı artık bu arayüzün içinde)."""
        if not self.active:
            return False
        try:
            self.state.feed(kind, val)
        except Exception:  # noqa: BLE001
            log.debug("durum beslemesi", exc_info=True)
        if kind == "neural_open":
            self.state.ui({"ekran": "brain"})
            return True
        if kind in ("studio_open", "dizi_open"):
            self.state.ui({"ekran": "studio"})
            return True
        if kind == "neural_home":
            self.state.ui({"ekran": "home"})
            return True
        if kind == "crypto_open":
            self._crypto_panel(val)
            return True                                             # tkinter kripto paneli bu arayüzde gösterilmez
        if kind == "mavi_fallback":
            self.fallback(str(val))
            return True
        if kind == "panel_open":                                    # "paneli aç": eski tkinter panel yerine yeni ekran/geçici panel
            mid = str(val or "")
            if not mid:
                for pid in list(self.state.data["paneller"]):
                    self.state.close_panel(pid)
            elif mid in ("settings", "modules", "api", "system"):
                self.state.ui({"ekran": "settings"})
            elif mid in ("shorts", "studio"):
                self.state.ui({"ekran": "studio"})
            else:
                st = self.app.panel.statuses.get(mid) if self.app.panel is not None else None
                self.state.panel(mid, mid.capitalize(), [["Durum", st[1] if st else "veri yok"]], "liste", 20)
            return True
        return False

    def tick(self) -> None:
        """App ana döngüsü (~10 Hz): gerçek ses genliği + zamana bağlı geçişler + mini mod."""
        if not self.active:
            return
        core = self.app.core
        mic = 0.0 if core.muted else min(1.0, core.mic_level / 3000.0)
        speaker = core.speaker
        voice = min(1.0, (speaker.level / 2600.0)) if speaker is not None and self.app.status == "KONUŞUYOR" else 0.0
        self.state.levels(mic, voice)
        self.state.set(model=self.app._model_name or "", kamera=bool(core.camera.on))
        self._problem_panel()
        if self.mini is not None and self.in_mini:
            pass

    def _router_obs(self, stage: str, name: str, ms: float, ok: bool) -> None:
        if not self.active:
            return
        if stage == "start":
            self.state.tool_event(name, "start")
        else:
            self.state.tool_event(name, "end" if ok else "error")
            self.tool_panel(name, ok)

    # ------------------------------------------------------------------ Neural → halka / derin düşünme
    def _neural(self):
        if self._engine is None:
            try:
                import neural
                self._engine = neural.engine()
            except Exception:  # noqa: BLE001
                log.exception("neural motoru")
        return self._engine

    def _neural_attach(self) -> None:
        time.sleep(0.5)
        if os.environ.get("JARVIS_NO_NEURAL"):
            return
        eng = self._neural()
        if eng is None:
            return
        try:
            eng.bus.subscribe(self._on_event)
            for t in list(eng.tasks.values()):                         # yarım kalan/çalışan görevler halkada görünür
                if t.state in ("calisiyor", "bekliyor", "duraklatildi", "kuyrukta"):
                    self._task_start(t)
                    if t.state == "duraklatildi":
                        self.state.ring.pause(t.id, True)
        except Exception:  # noqa: BLE001
            log.exception("neural abonelik")

    def _task_start(self, t) -> None:
        if t.id in self._tasks_known:
            return
        self._tasks_known.add(t.id)
        self.state.ring.start(t.id, t.title, source=getattr(t, "origin", ""), known=False)
        if getattr(t, "v9", "") in DEEP_MODES:
            self.state.set_deep(t.id, True)

    def _on_event(self, ev: dict) -> None:
        typ = str(ev.get("event_type", ""))
        tid = ev.get("task_id") or ""
        if not typ.startswith(("task.", "approval.")) or not tid and typ.startswith("task."):
            return
        eng, R = self._engine, self.state.ring
        try:
            if typ in ("task.created", "task.started"):
                t = eng.tasks.get(tid) if eng else None
                if t is not None:
                    self._task_start(t)
            elif typ == "task.progress":
                p = ev.get("progress")
                if p is not None:
                    R.progress(tid, p)                                  # yalnız GERÇEK ilerleme; yoksa belirsiz ışık
            elif typ in ("task.completed", "task.failed", "task.cancelled"):
                R.finish(tid, ok=typ == "task.completed") if typ != "task.cancelled" else R.cancel(tid)
                self.state.set_deep(tid, False)
                self._tasks_known.discard(tid)
            elif typ == "task.paused":
                R.pause(tid, True)
            elif typ == "task.resumed":
                R.pause(tid, False)
            elif typ == "approval.requested":
                self._approval_panel()
            elif typ in ("approval.granted", "approval.denied"):
                self.state.close_panel("onay")
        except Exception:  # noqa: BLE001
            log.debug("neural olayı işlenemedi", exc_info=True)

    # ------------------------------------------------------------------ geçici holografik paneller (gerçek veriyle)
    def _approval_panel(self) -> None:
        eng = self._neural()
        if eng is None:
            return
        for a in eng.approvals.pending()[:1]:
            self.state.panel("onay", "İşlem onayı", {"id": a.get("id"), "metin": f"{a.get('title') or a.get('action') or 'İşlem'} — onayını bekliyor."},
                             "onay")

    def _crypto_panel(self, rows) -> None:
        try:
            import kripto
            lines = [[r["name"], f"{kripto.fmt_usd(r['price'])} · 24s {(r.get('change24') or 0):+.1f}%"] for r in (rows or [])[:8]]
        except Exception:  # noqa: BLE001
            lines = [[str(r.get("name")), str(r.get("price"))] for r in (rows or [])[:8]]
        self.state.panel("kripto", "Kripto verisi", lines + [["Not", "Yalnız veri; yatırım tavsiyesi değildir."]], "liste", 45)

    def _problem_panel(self) -> None:
        """Kalıcı sistem sorununda (5 sn'den uzun hata) geçici panel; düzelince kendiliğinden kapanır."""
        d = self.state.data
        if d["durum"] == "error":
            now = time.monotonic()
            self._seen_error_at = self._seen_error_at or now
            if now - self._seen_error_at > 5 and not self._error_panel:
                self._error_panel = True
                self.state.panel("sorun", "Sistem sorunu", [["Durum", d.get("hata") or "hata"], ["Ayrıntı", "jarvis.log dosyasına bak"]], "liste")
        else:
            self._seen_error_at = 0.0
            if self._error_panel:
                self._error_panel = False
                self.state.close_panel("sorun")

    def tool_panel(self, name: str, ok: bool) -> None:
        """Gemini araç çağrısı bitince ilgili gerçek veriyi geçici panelde gösterir (kalıcı sayfa yok)."""
        if not ok:
            return
        try:
            if name == "get_weather" and self.state.data.get("hava"):
                w = self.state.data["hava"]
                self.state.panel("hava", "Hava durumu", [["Şehir", w.get("sehir") or "—"], ["Sıcaklık", f"{w['derece']}°"], ["Durum", w["tur"]]], "liste", 20)
            elif name in ("sys_info", "pc_status"):
                s = sistem.olc()
                self.state.panel("sistem", "Sistem", [[k.upper(), "veri yok" if v is None else str(round(v))] for k, v in s.items() if k != "sarj"], "liste", 20)
            elif name in ("list_reminders", "set_reminder"):
                import notlar
                items = notlar.list_all()["reminders"][:6]
                self.state.panel("hatirlatici", "Hatırlatıcılar", [[time.strftime("%d.%m %H:%M", time.localtime(x.get("due", 0))), str(x.get("text", ""))[:60]] for x in items]
                                 or [["", "Kayıtlı hatırlatıcı yok"]], "liste", 25)
        except Exception:  # noqa: BLE001
            log.debug("araç paneli", exc_info=True)

    # ------------------------------------------------------------------ tanılama bağlamı
    def _diag_ctx(self) -> dict:
        app = self.app

        def gemini():
            t0 = time.monotonic()
            while time.monotonic() - t0 < 4.5:
                if app.core.session is not None:
                    return True, "Gemini Live oturumu açık"
                time.sleep(0.1)
            return False, "Gemini Live oturumu henüz açılmadı"

        def ses():
            t0 = time.monotonic()
            while time.monotonic() - t0 < 3.0:
                if app.core.speaker is not None:
                    return True, "hoparlör açık"
                time.sleep(0.1)
            return False, "hoparlör açılamadı"

        def mik():
            if app.status == "MİKROFON YOK":
                return "uyari", "mikrofon bulunamadı"
            return "ok", "mikrofon kapalı (sessiz)" if app.core.muted else "mikrofon açık"
        return {"gemini": gemini, "ses": ses, "mikrofon": mik, "engine": self._neural, "log_file": str(getattr(__import__("jarvis"), "LOG_FILE", "")) or None,
                "onar_gemini": lambda: time.sleep(2.0)}

    # ------------------------------------------------------------------ host geri çağrıları (Hub → mevcut işlevler)
    def _host(self) -> dict:
        return {"say": self._say, "send_text": self._send_text, "set_mic": self._set_mic, "set_camera": self._set_camera,
                "sleep": self._sleep, "quit_later": self._quit_later, "mini": self._mini, "fullscreen": self._fullscreen,
                "change_key": self._change_key, "frame": pencere.set_frame, "gl_hata": self._gl_hata, "ayar_degisti": self._ayar,
                "studio_info": self._studio_info, "open_backup_dir": self._open_backup, "open_studio_native": self._studio_native}

    def _session_ready(self, wait: float = 0.0):
        t0 = time.monotonic()
        while True:
            core = self.app.core
            if core.session is not None and core._loop is not None:
                return core
            if time.monotonic() - t0 >= wait:
                return None
            time.sleep(0.1)

    def _say(self, text: str) -> None:
        def run():
            core = self._session_ready(25.0)
            if core is not None:
                core.say_text(text)
            else:
                log.warning("oturum yok; sesli mesaj söylenemedi")
        threading.Thread(target=run, daemon=True, name="mavi-soyle").start()

    def _send_text(self, text: str) -> bool:
        core = self._session_ready(0.0)
        if core is None:
            return False
        import asyncio
        from google.genai import types
        content = types.Content(role="user", parts=[types.Part(text=text)])
        asyncio.run_coroutine_threadsafe(core.session.send_client_content(turns=content, turn_complete=True), core._loop)
        return True

    def _set_mic(self, muted) -> bool:
        core = self.app.core
        core.muted = (not core.muted) if muted is None else bool(muted)
        self._user_muted = core.muted
        self.app.root.after(0, lambda: self.app.mute_btn.config(text=self.app.mic_text()))
        return core.muted

    def _set_camera(self, on) -> bool:
        cam = self.app.core.camera
        want = (not cam.on) if on is None else bool(on)
        if want != cam.on:
            self.app.root.after(0, self.app.toggle_camera)
        return want

    def _wake_allowed(self) -> bool:
        s = self.app.settings
        try:
            wake_on = bool(ayarlar_api.get_all().get("mavi_wake"))
        except Exception:  # noqa: BLE001
            wake_on = bool(s.get("mavi_wake"))
        return bool(self.state.data["uyku"]) and wake_on and not self._user_muted and self.app.status != "MİKROFON YOK"

    def _sleep(self, on: bool) -> None:
        core = self.app.core
        if on:
            self._user_muted = bool(core.muted)
            core.muted = True                                         # Gemini'ye ses gitmez
            self.sampler.yavas(True)
            self.wake.start()                                          # yalnız izin varsa mikrofonu açar
        else:
            self.wake.stop()
            self.sampler.yavas(False)
            core.muted = self._user_muted
        self.state.set(mik_sessiz=bool(core.muted))

    def _woke(self) -> None:
        log.info("uyandırma sözü algılandı")
        self.hub.dispatch({"action": "uyan"})

    def _quit_later(self, sec: float) -> None:
        self.app.root.after(int(sec * 1000), self.app.quit)

    def _fullscreen(self, on: bool) -> None:
        if self.app.panel is not None:
            self.app.root.after(0, lambda: self.app.panel.set_window_mode("fullscreen" if on else "window"))

    def _change_key(self) -> bool:
        self.app.root.after(0, self.app.change_key)
        return True

    def _gl_hata(self, why: str) -> None:
        self.app.events.put(("mavi_fallback", "WebGL: " + why))

    def _ayar(self, key, value) -> None:
        self.app.settings[key] = value
        if key == "mavi_wake" and self.state.data["uyku"]:
            (self.wake.start if value else self.wake.stop)()
        if key == "local_barge":
            self.app.settings["local_barge"] = bool(value)

    def _open_backup(self) -> bool:
        try:
            import yedek
            os.startfile(str(yedek.root_dir()))                      # type: ignore[attr-defined]
            return True
        except Exception:  # noqa: BLE001
            return False

    def _studio_native(self) -> bool:
        self.app.root.after(0, self.app.open_studio)
        return True

    # ------------------------------------------------------------------ mini masaüstü çekirdeği
    def _mini(self, on: bool):
        app = self.app
        if on:
            if self.mini is None:
                self.mini = mini.MiniCore(app.root, self.state.snapshot, lambda: self.hub.dispatch({"action": "mini", "on": False}),
                                          lambda: {**app.settings, **ayarlar_api.get_all()})
            self.in_mini = True

            def go():
                pencere.show(False)
                app.root.withdraw()
                self.mini.show()
            app.root.after(0, go)
            return True
        self.in_mini = False

        def back():
            if self.mini is not None:
                self.mini.hide()
            app.root.deiconify()
            app.root.lift()
            pencere.show(True)
        app.root.after(0, back)
        return True

    # ------------------------------------------------------------------ video stüdyosu verisi (yalnız gerçek iş/dosya)
    def _studio_info(self) -> dict:
        eng = self._neural()
        info: dict = {"is": None, "asamalar": [], "sahneler": [], "ajanlar": [], "kanallar": [], "paket": None, "zaman": None, "medya": None}
        try:
            import yt_kanal
            cid = yt_kanal.active_id()
            if cid:
                info["kanallar"] = [{"ad": str(getattr(yt_kanal, "channel_title", lambda: cid)() if callable(getattr(yt_kanal, "channel_title", None)) else cid), "aktif": True}]
        except Exception:  # noqa: BLE001
            pass
        jobs = [t for t in (eng.tasks.values() if eng else []) if getattr(t, "origin", "") == "jarvis"]
        if jobs:
            t = max(jobs, key=lambda x: x.created)
            b = t.brief()
            info["is"] = {"id": t.id, "baslik": t.title, "durum": {"tamamlandi": "bitti", "basarisiz": "hata", "iptal": "iptal"}.get(t.state, "calisiyor")}
            stages = []
            for name, keys in STAGE_KEYS:
                ss = [s for s in b["steps"] if any(k in (s["title"] or "").lower() for k in keys)]
                if not ss:
                    stages.append({"ad": name, "durum": "bekliyor"})
                    continue
                sts = [STEP_TR.get(s["state"], "bekliyor") for s in ss]
                st = "hata" if "hata" in sts else "calisiyor" if "calisiyor" in sts else "bitti" if all(x in ("bitti", "atlandi") for x in sts) else "bekliyor"
                stages.append({"ad": name, "durum": st, "detay": next((s["ozet"] for s in ss if s.get("ozet")), "")})
            info["asamalar"] = stages
            info["sahneler"] = [{"no": i + 1, "baslik": s["title"], "metin": s.get("ozet") or ""} for i, s in enumerate(b["steps"])][:30]
            from neural import kayit
            info["ajanlar"] = [{"ad": kayit.AGENTS[s["agent"]].ad, "is": s["title"]} for s in b["steps"] if s["state"] == "calisiyor" and s["agent"] in kayit.AGENTS]
        out = self._latest_output()
        if out:
            info["medya"] = self.hub.media_id(out)
            info["paket"] = {"baslik": Path(out).parent.name, "aciklama": "", "etiketler": []}
        return info

    @staticmethod
    def _latest_output() -> Optional[str]:
        """Son 3 gün içinde üretilmiş en yeni GERÇEK mp4 (önizleme yalnız bundan; temsili/boş video gösterilmez)."""
        home = Path.home()
        best, best_t = None, time.time() - 3 * 86400
        for a, b in OUT_ROOTS:
            root = home / a / b
            if not root.is_dir():
                continue
            try:
                for p in root.rglob("*.mp4"):
                    st = p.stat()
                    if st.st_size > 20_000 and st.st_mtime > best_t:
                        best, best_t = str(p), st.st_mtime
            except OSError:
                continue
        return best
