"""Ekran Analizi: ekran goruntusu al, goruntuyu Gemini ile analiz et, sonuclari gor, ekran erisimini ac/kapat."""
from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path

from . import kit
from .base import Module
from .m_home import tk_row
from .theme import DIM, PANEL2


class ScreenModule(Module):
    ID, TITLE, ICON = "screen", "Ekran Analizi", "👁"
    DESC = "Ekran görüntüsü al ve Gemini'ye analiz ettir. Görüntü yalnızca sen isteyince gönderilir; diske yazılmaz."
    TOOLS = ("screen_look", "pc_screenshot")
    PY_MODULES = ("ekran", "pc")

    def status(self):
        try:
            import router
        except Exception:  # noqa: BLE001
            return ("na", "router yok")
        if not router.screen_enabled():
            return ("off", "Ekran erişimi kapalı")
        return ("ok", "Hazır")

    def build(self, f):
        import router
        self.router = router
        self.results: list[tuple[str, str, str]] = []     # (saat, soru, sonuc)
        self._photo = None
        c = kit.card(f, "Ekran erişimi")
        c.pack(fill="x", padx=12, pady=(10, 6))
        r = tk_row(c)
        self.l_access = kit.lbl(r, "", 10, DIM, bg=PANEL2)
        self.l_access.pack(side="left", padx=(0, 10))
        self.button(r, "access", "", self.toggle_access, "danger")

        c = kit.card(f, "Ekran görüntüsü")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.button(r, "shot", "Ekran görüntüsü al", self.take_shot, "primary")
        self.button(r, "open_folder", "Klasörü aç", self.open_folder)
        self.thumb = tk.Label(c, bg=PANEL2, text="Henüz görüntü yok", fg=DIM)
        self.thumb.pack(padx=10, pady=(0, 10))

        c = kit.card(f, "Analiz")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.q = tk.StringVar()
        kit.entry(r, self.q, 30).pack(side="left", ipady=4, padx=(0, 6), fill="x", expand=True)
        r2 = tk_row(c)
        self.button(r2, "analyze", "Görüntüyü analiz et", self.analyze, "primary")
        self.button(r2, "stop", "Durdur", self.stop)
        kit.lbl(c, "Soru boşsa ekranda ne olduğu genel olarak anlatılır.", 8, DIM, bg=PANEL2).pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(f, "Sonuçlar")
        c.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        fr, self.tv = kit.tree(c, [("t", "Saat", 60), ("q", "Soru", 160), ("r", "Sonuç", 220)], height=3)
        fr.pack(fill="x", padx=10)
        self.tv.bind("<<TreeviewSelect>>", lambda _e: self._on_pick())
        box, self.t_res = kit.text_box(c, 7)
        box.pack(fill="both", expand=True, padx=10, pady=(6, 10))
        self._update_access()

    # ---- erisim anahtari
    def _update_access(self):
        on = self.router.screen_enabled()
        self.l_access.configure(text="Ekran erişimi: AÇIK" if on else "Ekran erişimi: KAPALI")
        self.buttons["access"].configure(text="Ekran erişimini kapat" if on else "Ekran erişimini aç")
        kit.set_enabled(self.buttons["shot"], on)
        kit.set_enabled(self.buttons["analyze"], on)

    def toggle_access(self):
        on = self.router.screen_enabled()
        if on and not self.ask("Ekran erişimini kapat", "JARVIS ekrana bakamayacak (sesle ve panelden). "
                                                         "İstediğin an buradan yeniden açabilirsin.", danger=False):
            return
        self.router.setting_set("screen_access", not on)
        self._update_access()
        self.panel.touch()
        self.say("Ekran erişimi " + ("kapatıldı." if on else "açıldı."), "ok")

    # ---- eylemler
    def take_shot(self):
        import pc
        self.run("shot", "Ekran görüntüsü alınıyor", lambda t: pc.screenshot_tool("all"), on_ok=self._shot_done)

    def _shot_done(self, text):
        self.say(str(text), "ok" if "kaydettim" in str(text) else "err")
        d = Path.home() / "Pictures" / "JARVIS Ekran Görüntüleri"
        try:
            newest = max(d.glob("*.png"), key=lambda p: p.stat().st_mtime)
            from PIL import Image, ImageTk
            im = Image.open(newest)
            im.thumbnail((360, 200))
            self._photo = ImageTk.PhotoImage(im)
            self.thumb.configure(image=self._photo, text="")
        except Exception:  # noqa: BLE001
            pass

    def open_folder(self):
        import os
        d = Path.home() / "Pictures" / "JARVIS Ekran Görüntüleri"
        d.mkdir(parents=True, exist_ok=True)
        os.startfile(str(d))  # type: ignore[attr-defined]

    def analyze(self):
        if not self.router.screen_enabled():
            self.say("Ekran erişimi kapalı.", "warn")
            return
        question = self.q.get().strip()
        core = self.app.core

        def work(task):
            task.update(10, "ekran alınıyor")
            jpeg = core.screen_capture()
            if not jpeg:
                raise RuntimeError("Ekran görüntüsü alınamadı.")
            task.update(45, "analiz ediliyor")
            import ekran
            text = ekran.describe(jpeg, question)
            task.check()                       # kullanici durdurduysa sonucu gosterme
            return text

        self.run("analyze", "Ekran analiz ediliyor", work, cancelable=True, on_ok=lambda r: self._analyzed(question, r))

    def _analyzed(self, question, text):
        self.results.append((time.strftime("%H:%M:%S"), question or "(genel)", str(text)))
        self.tv.insert("", 0, values=(self.results[-1][0], self.results[-1][1][:40], str(text)[:60]))
        kit.set_text(self.t_res, str(text))
        self.say("Analiz tamam.", "ok")

    def _on_pick(self):
        s = self.tv.selection()
        if s:
            idx = len(self.results) - 1 - self.tv.index(s[0])
            if 0 <= idx < len(self.results):
                kit.set_text(self.t_res, self.results[idx][2])

    def stop(self):
        self.say("Analiz durduruldu." if self.cancel("analyze") else "Durdurulacak işlem yok.", "warn")

    def on_show(self):
        if self.built:
            self._update_access()
