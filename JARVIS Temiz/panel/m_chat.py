"""Gemini Sohbet: mikrofon, konusmayi durdur, sohbet gecmisi, yeni sohbet, disa aktar."""
from __future__ import annotations

import datetime as dt
import tkinter as tk
from pathlib import Path

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .theme import DIM, PANEL2, WHITE


class ChatModule(Module):
    ID, TITLE, ICON = "chat", "Gemini Sohbet", "💬"
    DESC = "Sesli sohbeti yönet: mikrofon, konuşmayı kes, geçmişi gör, yeni sohbet başlat."
    TOOLS = ()

    def status(self):
        core = self.app.core
        if core.muted:
            return ("off", "Mikrofon kapalı")
        s = getattr(self.app, "status", "")
        if s in ("HATA", "ANAHTAR GEÇERSİZ"):
            return ("err", kit.tr_cap(s))
        if s in ("BAĞLANTI KOPTU", "KOTA DOLDU", "BAŞLIYOR"):
            return ("warn", kit.tr_cap(s))
        return ("ok", kit.tr_cap(s))

    def build(self, f):
        self._shown = -1
        c = kit.card(f, "Kontroller")
        c.pack(fill="x", padx=12, pady=(10, 6))
        r = tk_row(c)
        self.btn_mic = self.button(r, "mic", "● Mikrofon", self.toggle_mic)
        self.button(r, "stop", "Konuşmayı durdur", self.stop_speaking)
        r2 = tk_row(c)
        self.button(r2, "new", "Yeni sohbet", self.new_chat, "danger")
        self.button(r2, "export", "Geçmişi dışa aktar", self.export_history)
        self.l_state = kit.lbl(c, "", 9, DIM, bg=PANEL2)
        self.l_state.pack(anchor="w", padx=12, pady=(2, 4))
        kit.lbl(c, "MİKROFON SEVİYESİ", 7, "#456572", True, bg=PANEL2).pack(anchor="w", padx=12)
        self.mic_bar = viz.LiveBar(c)
        self.mic_bar.pack(fill="x", padx=10, pady=(0, 10))

        h = kit.card(f, "Sohbet geçmişi")
        h.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        w = tk.Frame(h, bg=PANEL2)                       # yazili mesaj: sesli sohbetle ayni Gemini oturumu (ortak baglam)
        w.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.v_msg = tk.StringVar(master=f)
        self.e_msg = kit.entry(w, self.v_msg, 40)
        self.e_msg.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.e_msg.bind("<Return>", lambda _e: self.send_text())
        self.button(w, "send", "Gönder", self.send_text)
        box, self.t_hist = kit.text_box(h, 14)
        box.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.t_hist.tag_configure("user", foreground="#9bdce8")
        self.t_hist.tag_configure("jarvis", foreground=WHITE)
        self.t_hist.tag_configure("sys", foreground=DIM)

    # ---- eylemler
    def send_text(self):
        """Yazili mesaji JARVIS'e gonderir (cevap sesli + sohbet gecmisinde yazili). Yazi 'duyulan soz' sayilmaz (onay vermez)."""
        text = self.v_msg.get().strip()
        if not text:
            return
        err = self.app.core.send_user_text(text, source="yazi")
        if err:
            self.say("Mesaj gönderilemedi: " + err, "err")
            return
        self.v_msg.set("")

    def toggle_mic(self):
        self.app.toggle_mute()
        self.say("Mikrofon " + ("kapatıldı." if self.app.core.muted else "açıldı."), "ok")
        self.tick()

    def stop_speaking(self):
        self.app.core.stop_speaking()
        self.say("Konuşma durduruldu.", "ok")

    def new_chat(self):
        if not self.ask("Yeni sohbet", "Mevcut konuşma bağlamı sıfırlanacak; JARVIS önceki konuşmayı hatırlamayacak "
                                       "(kalıcı hafızadakiler durur). Devam edilsin mi?", danger=False):
            return
        self.app.core.new_chat()
        self.app.history.clear()
        self._shown = -1
        self.say("Yeni sohbet başlatılıyor: oturum birkaç saniye içinde temiz açılacak.", "ok")
        self.tick()

    def export_history(self):
        hist = list(getattr(self.app, "history", []))
        if not hist:
            self.say("Dışa aktarılacak sohbet yok.", "warn")
            return
        try:
            d = Path.home() / "Documents" / "JARVIS Sohbet"
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"sohbet_{dt.datetime.now():%Y-%m-%d_%H-%M-%S}.txt"
            p.write_text("\n".join(f"[{t}] {('Sen' if w == 'user' else 'JARVIS' if w == 'jarvis' else 'Sistem')}: {x}"
                                   for t, w, x in hist), encoding="utf-8")
            self.say(f"Kaydedildi: {p}", "ok")
        except OSError as exc:
            self.say(kit.friendly_error(exc), "err")

    def tick(self):
        if not self.built:
            return
        core = self.app.core
        self.btn_mic.configure(text="○ Mikrofon KAPALI" if core.muted else "● Mikrofon AÇIK")
        self.l_state.configure(text=f"Durum: {'SESSİZ' if core.muted else self.app.status}")
        try:
            self.mic_bar["value"] = 0 if core.muted else min(100.0, float(getattr(core, "mic_level", 0)) / 3000 * 100)
        except (TypeError, ValueError):
            pass
        hist = self.app.history
        if len(hist) != self._shown:
            self._shown = len(hist)
            t = self.t_hist
            t.configure(state="normal")
            t.delete("1.0", "end")
            for ts, who, txt in hist:
                name = {"user": "Sen", "jarvis": "JARVIS"}.get(who, "⚙")
                t.insert("end", f"[{ts}] {name}: ", who if who in ("user", "jarvis") else "sys")
                t.insert("end", txt + "\n", who if who in ("user", "jarvis") else "sys")
            t.configure(state="disabled")
            t.see("end")
