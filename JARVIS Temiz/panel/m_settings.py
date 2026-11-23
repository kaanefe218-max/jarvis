"""Ayarlar: ses, yanki, arama, gizlilik anahtarlari, tam ekran/pencere, API anahtari (ayarlar.json)."""
from __future__ import annotations

import tkinter as tk

from . import kit
from .base import Module
from .m_home import tk_row
from .theme import DIM, PANEL, PANEL2

VOICES = ["Charon", "Puck", "Kore", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr", "Callirrhoe", "Autonoe",
          "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome", "Gacrux", "Sulafat"]
FPS_LABEL = {15: "15 kare/sn (en az CPU)", 20: "20 kare/sn", 30: "30 kare/sn (varsayılan)", 60: "60 kare/sn (akıcı)"}
BOOLS = [("search", "Google araması kullan (güncel bilgi)", True),
         ("aec", "Yankı engelleme (hoparlörde kendi sesini duymasın)", True),
         ("local_barge", "Konuşurken söz kesme (kulaklık önerilir)", False),
         ("pc_control", "Bilgisayar kontrolü açık", True),
         ("screen_access", "Ekran erişimi açık", True),
         ("core_hud", "Çekirdekte film JARVIS HUD katmanı (kadran, yaylar)", True)]


class SettingsModule(Module):
    ID, TITLE, ICON = "settings", "Ayarlar", "🛠"
    DESC = "JARVIS ayarları. Ses ve yankı ayarları yeni sohbette ya da yeniden açılışta geçerli olur."
    PY_MODULES = ("router",)

    def status(self):
        return ("ok", "Hazır")

    def build(self, f):
        import router
        self.router = router
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner

        c = kit.card(body, "Ses")
        c.pack(fill="x", padx=12, pady=(10, 6))
        r = tk_row(c)
        kit.lbl(r, "Gemini sesi:", 9, DIM, bg=PANEL2).pack(side="left")
        self.voice = tk.StringVar(value=self.app.settings.get("voice", "Charon"))
        kit.combo(r, self.voice, VOICES, 14).pack(side="left", padx=8)

        c = kit.card(body, "Performans")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        kit.lbl(r, "Boştayken animasyon:", 9, DIM, bg=PANEL2).pack(side="left")
        self.fps = tk.StringVar(value=FPS_LABEL.get(int(self.app.settings.get("idle_fps", 30)), "30 kare/sn (varsayılan)"))
        kit.combo(r, self.fps, list(FPS_LABEL.values()), 22).pack(side="left", padx=8)
        kit.lbl(c, "Düşük değer işlemciyi daha az yorar; JARVIS konuşurken animasyon her zaman akıcıdır.", 8, DIM,
                bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Özellikler ve gizlilik")
        c.pack(fill="x", padx=12, pady=6)
        self.vars: dict[str, tk.BooleanVar] = {}
        for key, text, default in BOOLS:
            v = tk.BooleanVar(value=bool(self._get(key, default)))
            self.vars[key] = v
            tk.Checkbutton(c, text=text, variable=v, bg=PANEL2, fg="#e9f6f9", selectcolor="#071218",
                           activebackground=PANEL2, activeforeground="#5dddef", font=("Segoe UI", 9), anchor="w",
                           wraplength=380, justify="left").pack(fill="x", padx=12, pady=1)
        kit.lbl(c, "", 2, bg=PANEL2).pack()

        c = kit.card(body, "Pencere")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.mode = tk.StringVar(value="Pencere" if self.panel.windowed else "Tam ekran")
        kit.combo(r, self.mode, ["Tam ekran", "Pencere"], 12).pack(side="left", padx=(0, 8))
        self.button(r, "apply_mode", "Uygula", self.apply_mode)
        kit.lbl(c, "Kısayollar: F11 tam ekran/pencere · F2 paneli aç/kapat", 8, DIM, bg=PANEL2).pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Arayüz sesleri")
        c.pack(fill="x", padx=12, pady=6)
        self.snd_on = tk.BooleanVar(value=bool(self._get("ui_sound", True)))
        tk.Checkbutton(c, text="Panel, buton ve sistem sesleri açık", variable=self.snd_on, bg=PANEL2, fg="#e9f6f9",
                       selectcolor="#071218", activebackground=PANEL2, activeforeground="#5dddef", font=("Segoe UI", 9),
                       anchor="w").pack(fill="x", padx=12, pady=(2, 0))
        r = tk_row(c)
        kit.lbl(r, "Ses seviyesi", 9, DIM, bg=PANEL2).pack(side="left", padx=(0, 8))
        self.snd_vol = tk.IntVar(value=int(self._get("ui_sound_volume", 35)))
        tk.Scale(r, from_=0, to=100, orient="horizontal", variable=self.snd_vol, length=170, bg=PANEL2, fg="#e9f6f9",
                 troughcolor=PANEL, highlightthickness=0, bd=0, activebackground="#5dddef").pack(side="left")
        r = tk_row(c)
        self.button(r, "apply_sound", "Uygula", self.apply_sound)
        self.button(r, "test_sound", "Sesi dene", self.test_sound)
        kit.lbl(c, "Kısa, zarif efektler. JARVIS konuşurken çalmaz ve konuşmayı etkilemez. Kulaklıksız laptopta mikrofon duyarsa kapat.",
                8, DIM, bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Görsel efektler")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.fx = tk.StringVar(value=str(self._get("fx_quality", "yüksek")))
        kit.combo(r, self.fx, ["yüksek", "orta", "düşük"], 10).pack(side="left", padx=(0, 8))
        self.button(r, "apply_fx", "Uygula", self.apply_fx)
        kit.lbl(c, "Yüksek: tüm animasyonlar. Orta: yalnız etkileşim animasyonları. Düşük: animasyon yok (zayıf bilgisayar / pil tasarrufu).",
                8, DIM, bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Arayüz teması")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.theme = tk.StringVar(value=str(self._get("ui_theme", "sade")))
        kit.combo(r, self.theme, ["sade", "atlas", "klasik"], 10).pack(side="left", padx=(0, 8))
        self.button(r, "apply_theme", "Uygula", self.apply_theme)
        kit.lbl(c, "Sade: yalnız çekirdek, CPU/RAM ve hava. Atlas: kartlı ana ekran. Klasik: önceki arayüz. Modüller çekirdekteki ikonlardan açılır. Değişiklik JARVIS yeniden açılınca geçerli olur.",
                8, DIM, bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(body, "Yedek")
        c.pack(fill="x", padx=12, pady=6)
        self.backup_info = kit.lbl(c, "", 8, DIM, bg=PANEL2, wraplength=380, justify="left")
        self.backup_info.pack(anchor="w", padx=12, pady=(6, 2))
        r = tk_row(c)
        self.button(r, "backup", "Şimdi yedek al", self.backup_now)
        self.button(r, "backup_open", "Yedek klasörünü aç", self.backup_open)
        kit.lbl(c, "Hafıza, notlar ve ayarlar her gün otomatik yedeklenir (son 7 gün). API anahtarı yedeklenmez.", 8, DIM,
                bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))
        self._refresh_backup_info()

        c = kit.card(body, "Hesap")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.button(r, "key", "API anahtarını değiştir…", self.change_key)

        r = tk_row(body)
        r.configure(bg=body.cget("bg"))
        self.button(r, "save", "Kaydet", self.save, "primary")
        self.button(r, "reset", "Varsayılana dön", self.reset, "danger")
        kit.lbl(body, "", 4, bg=body.cget("bg")).pack(pady=6)

    def _get(self, key, default):
        v = self.router.setting_get(key, None)
        if v is None:
            v = self.app.settings.get(key, default)
        return default if v is None else v

    # ---- eylemler
    def save(self):
        try:
            self.router.setting_set("voice", self.voice.get())
            self.app.settings["voice"] = self.voice.get()
            fps = next((k for k, v in FPS_LABEL.items() if v == self.fps.get()), 30)
            self.router.setting_set("idle_fps", fps)
            self.app.settings["idle_fps"] = fps
            for key, v in self.vars.items():
                self.router.setting_set(key, bool(v.get()))
                self.app.settings[key] = bool(v.get())
        except OSError as exc:
            self.say("Kaydedilemedi: " + kit.friendly_error(exc), "err")
            return
        self.panel.touch()
        self.say("Kaydedildi. Ses ve yankı ayarları yeni sohbette / yeniden açılışta geçerli olur.", "ok")

    def reset(self):
        if not self.ask("Varsayılana dön", "Ses, yankı ve gizlilik ayarları varsayılana dönecek. Devam edilsin mi?"):
            return
        self.voice.set("Charon")
        self.fps.set(FPS_LABEL[30])
        self.fx.set("yüksek")
        self.apply_fx()
        self.snd_on.set(True)
        self.snd_vol.set(35)
        self.apply_sound()
        for key, _t, default in BOOLS:
            self.vars[key].set(default)
        self.save()
        self.say("Varsayılan ayarlar yüklendi ve kaydedildi.", "ok")

    def apply_sound(self):
        import sesler
        self.router.setting_set("ui_sound", bool(self.snd_on.get()))
        self.router.setting_set("ui_sound_volume", max(0, min(100, int(self.snd_vol.get()))))
        self.app.settings["ui_sound"] = bool(self.snd_on.get())
        self.app.settings["ui_sound_volume"] = int(self.snd_vol.get())
        sesler.ENGINE.invalidate()
        self.say("Arayüz sesi " + (f"açık, seviye %{int(self.snd_vol.get())}." if self.snd_on.get() else "kapalı."), "info")

    def test_sound(self):
        import sesler
        sesler.ENGINE.invalidate()
        sesler.ENGINE._last.clear()
        if not sesler.ENGINE.play("ok"):
            self.say("Ses çalınamadı (kapalı, sessiz ya da JARVIS konuşuyor).", "warn")

    def apply_fx(self):
        from . import hud
        v = self.fx.get() if self.fx.get() in hud.FX.NAMES else "yüksek"
        self.router.setting_set("fx_quality", v)
        self.app.settings["fx_quality"] = v
        hud.FX._at = 0.0                                     # hemen uygula
        self.say(f"Efekt kalitesi: {v}.", "ok")

    def apply_theme(self):
        v = self.theme.get() if self.theme.get() in ("sade", "atlas", "klasik") else "sade"
        self.router.setting_set("ui_theme", v)
        self.app.settings["ui_theme"] = v
        self.say(f"Arayüz teması: {v}. JARVIS'i yeniden açınca geçerli olur.", "ok")

    def apply_mode(self):
        self.panel.set_window_mode("window" if self.mode.get() == "Pencere" else "fullscreen")
        self.say("Pencere modu: " + self.mode.get(), "ok")

    def _refresh_backup_info(self):
        try:
            import yedek
            last = yedek.list_backups()
            txt = f"Son yedek: {last[0].name} ({len(last)} yedek saklanıyor)" if last else "Henüz yedek alınmadı."
        except Exception:  # noqa: BLE001
            txt = "Yedek modülü kullanılamıyor."
        self.backup_info.configure(text=txt)

    def backup_now(self):
        import yedek
        self.run("backup", "Yedek alınıyor", lambda task: yedek.backup(force=True),
                 on_ok=lambda res: (self._refresh_backup_info(), self.say(f"Yedek alındı: {res}", "ok")))

    def backup_open(self):
        import os
        import yedek
        d = yedek.root_dir()
        d.mkdir(parents=True, exist_ok=True)
        os.startfile(str(d))  # type: ignore[attr-defined]
        self.say("Yedek klasörü açıldı.", "ok")

    def change_key(self):
        self.app.change_key()

    def on_show(self):
        if self.built:
            self.mode.set("Pencere" if self.panel.windowed else "Tam ekran")
