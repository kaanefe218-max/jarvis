"""Ana Sayfa: genel durum, hizli eylemler, modul kisayollari, son konusma."""
from __future__ import annotations

import time

from . import kit
from .base import Module
from .theme import CYAN, DIM, GOOD, PANEL, PANEL2, STATUS_COLORS, WARN, WHITE


class HomeModule(Module):
    ID, TITLE, ICON = "home", "Ana Sayfa", "⌂"
    DESC = "JARVIS'in genel durumu, hızlı eylemler ve tüm modüllere kısayollar."

    def status(self):
        s = getattr(self.app, "status", "")
        if s in ("HATA", "ANAHTAR GEÇERSİZ"):
            return ("err", kit.tr_cap(s))
        if s in ("BAĞLANTI KOPTU", "KOTA DOLDU", "BAŞLIYOR"):
            return ("warn", kit.tr_cap(s))
        return ("ok", kit.tr_cap(s) or "Hazır")

    def build(self, f):
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        f = sc.inner
        top = kit.card(f, "Durum")
        top.pack(fill="x", padx=12, pady=(10, 6))
        self.l_status = kit.lbl(top, "", 11, WHITE, True, bg=PANEL2)
        self.l_status.pack(anchor="w", padx=10)
        self.l_info = kit.lbl(top, "", 9, DIM, bg=PANEL2, justify="left")
        self.l_info.pack(anchor="w", padx=10, pady=(2, 10))

        qa = kit.card(f, "Hızlı eylemler")
        qa.pack(fill="x", padx=12, pady=6)
        row = tk_row(qa)
        self.button(row, "mic", "Mikrofon aç/kapat", self.toggle_mic)
        self.button(row, "stop", "Konuşmayı durdur", self.stop_speaking)
        row2 = tk_row(qa)
        self.button(row2, "shot", "Ekran görüntüsü al", lambda: self.panel.show("screen"))
        self.button(row2, "studio", "Shorts Stüdyosu", lambda: self.panel.show("shorts"))

        mods = kit.card(f, "Modüller")
        mods.pack(fill="x", padx=12, pady=6)
        self.mod_rows: dict[str, tuple] = {}
        for m in self.panel.modules:
            if m.ID == "home":
                continue
            r = tk_row(mods)
            dot = kit.lbl(r, "●", 10, DIM, bg=PANEL2)
            dot.pack(side="left", padx=(0, 6))
            kit.lbl(r, f"{m.ICON}  {m.TITLE}", 9, WHITE, bg=PANEL2, width=26, anchor="w").pack(side="left")
            st = kit.lbl(r, "", 8, DIM, bg=PANEL2)
            st.pack(side="left", padx=6)
            self.button(r, f"open_{m.ID}", "Aç", lambda mid=m.ID: self.panel.show(mid), pack=False).pack(side="right")
            self.mod_rows[m.ID] = (dot, st)

        rc = kit.card(f, "Son konuşma")
        rc.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        box, self.t_recent = kit.text_box(rc, 6)
        box.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    # ---- eylemler (gercek JARVIS fonksiyonlari)
    def toggle_mic(self):
        self.app.toggle_mute()
        self.say("Mikrofon " + ("kapatıldı." if self.app.core.muted else "açıldı."), "ok")

    def stop_speaking(self):
        self.app.core.stop_speaking()
        self.say("Konuşma durduruldu.", "ok")

    def on_show(self):
        self.tick()

    def tick(self):
        if not self.built:
            return
        core = self.app.core
        self.l_status.configure(text=("SESSİZ" if core.muted else self.app.status))
        model = getattr(self.app, "model_lbl", None)
        self.l_info.configure(text=f"Mikrofon: {'kapalı' if core.muted else 'açık'}   ·   "
                                   f"Model: {model.cget('text') if model else '-'}   ·   {time.strftime('%d.%m.%Y %H:%M')}")
        for mid, (dot, st) in self.mod_rows.items():
            state, text = self.panel.statuses.get(mid, ("off", ""))
            dot.configure(fg=STATUS_COLORS.get(state, DIM))
            st.configure(text=text)
        hist = getattr(self.app, "history", [])[-5:]
        kit.set_text(self.t_recent, "\n".join(f"[{t}] {('Sen' if w == 'user' else 'JARVIS' if w == 'jarvis' else '⚙')}: {x}"
                                              for t, w, x in hist) or "Henüz konuşma yok.")


def tk_row(parent):
    import tkinter as tk
    r = tk.Frame(parent, bg=PANEL2)
    r.pack(fill="x", padx=10, pady=3)
    return r
