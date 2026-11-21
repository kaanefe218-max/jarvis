"""API Anahtarlari: JARVIS'in ihtiyaci olan tum servisler tek yerde; eksikleri yapistir, kaydet (anahtarlar.py, DPAPI)."""
from __future__ import annotations

import tkinter as tk
import webbrowser

from . import kit
from .base import Module
from .m_home import tk_row
from .theme import BAD, CYAN, DIM, GOOD, WARN, PANEL2


class ApiModule(Module):
    ID, TITLE, ICON = "apis", "API Anahtarları", "🔑"
    SHORT = "API'ler"
    DESC = "JARVIS'in kullandığı servisler ve anahtarları. Eksik olanı yapıştırıp kaydet; anahtarlar şifreli saklanır."
    PY_MODULES = ("anahtarlar",)

    def status(self):
        try:
            import anahtarlar
        except Exception:  # noqa: BLE001
            return ("na", "anahtarlar modülü yok")
        s = anahtarlar.summary()
        if s["missing_required"]:
            return ("warn", "Gemini anahtarı yok")
        return ("ok", f"{s['have']}/{s['total']} anahtar kayıtlı")

    def build(self, f):
        import anahtarlar
        self.ak = anahtarlar
        self.vars: dict[str, tk.StringVar] = {}
        self.state_lbl: dict[str, tk.Label] = {}
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner

        c = kit.card(body, "Özet")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.sum_lbl = kit.lbl(c, "", 9, DIM, bg=PANEL2, wraplength=380, justify="left")
        self.sum_lbl.pack(anchor="w", padx=12, pady=(6, 4))
        r = tk_row(c)
        self.button(r, "copy_missing", "Eksikleri panoya kopyala", self.copy_missing)
        kit.lbl(c, "Kopyalanan liste yalnızca servis adı ve alınacak adresleri içerir; anahtar içermez. Anahtarlar bu "
                   "bilgisayarda Windows hesabınla şifrelenir, yedeklenmez, kayda yazılmaz.\n"
                   "Yalnızca ücretsiz katmanı olan servisler listelendi; koşullar servis tarafından değişebilir. Kayıtta "
                   "kart isteyen olursa vazgeçebilirsin. Başka yapay zekâ (LLM) anahtarı bilerek yok: JARVIS'in beyni yalnızca "
                   "Gemini.", 8, DIM, bg=PANEL2,
                wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))

        for group in self.ak.GROUPS:
            specs = [s for s in self.ak.services() if s["group"] == group]
            if not specs:
                continue
            kit.lbl(body, f"◢ {group.upper()}", 9, CYAN, True, bg=body.cget("bg")).pack(anchor="w", padx=14, pady=(12, 0))
            for spec in specs:
                self._service_card(body, spec)

        c = kit.card(body, "Anahtar gerektirmeyenler (zaten çalışıyor)")
        c.pack(fill="x", padx=12, pady=(6, 12))
        for what, who in self.ak.KEYLESS:
            rr = tk_row(c)
            kit.lbl(rr, "✔", 9, GOOD, bg=PANEL2).pack(side="left")
            kit.lbl(rr, f"{what}  ·  {who}", 9, DIM, bg=PANEL2).pack(side="left", padx=6)
        kit.lbl(c, "", 2, bg=PANEL2).pack()
        self._paint_all()

    # ---- kartlar
    def _service_card(self, body, spec: dict) -> None:
        sid = spec["id"]
        tag = "GEREKLİ" if spec["required"] else "isteğe bağlı"
        c = kit.card(body, f"{spec['name']}  ·  {tag}")
        c.pack(fill="x", padx=12, pady=6)
        self.state_lbl[sid] = kit.lbl(c, "", 9, DIM, True, bg=PANEL2)
        self.state_lbl[sid].pack(anchor="w", padx=12, pady=(6, 0))
        kit.lbl(c, spec["use"], 8, DIM, bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(2, 0))
        note = "Şu an kullanılıyor." if spec["used"] else "Henüz bu anahtarı kullanan özellik yok: şimdiden kaydedebilirsin."
        kit.lbl(c, f"{note}  {spec['free']}.", 8, DIM, bg=PANEL2, wraplength=380, justify="left").pack(
            anchor="w", padx=12, pady=(0, 4))
        r = tk_row(c)
        if sid == "gemini":
            self.button(r, "change_gemini", "Gemini anahtarını değiştir…", self.change_gemini, "primary")
        else:
            v = tk.StringVar()
            self.vars[sid] = v
            e = kit.entry(r, v, 26)
            e.configure(show="•")
            e.pack(side="left", ipady=4, padx=(0, 6))
            e.bind("<Return>", lambda _e, s=sid: self.save(s))
            self.button(r, f"save_{sid}", "Kaydet", lambda s=sid: self.save(s), "primary")
            self.button(r, f"del_{sid}", "Sil", lambda s=sid: self.remove(s), "danger")
        self.button(r, f"get_{sid}", "Anahtarı al ↗", lambda s=sid: self.open_site(s))
        kit.lbl(c, "", 2, bg=PANEL2).pack()

    def _paint(self, sid: str) -> None:
        lab = self.state_lbl.get(sid)
        if lab is None:
            return
        src = self.ak.source(sid)
        if src == "env":
            lab.configure(text="✔ Ortam değişkeninden okunuyor", fg=GOOD)
        elif src == "kayit":
            if sid == "gemini":
                lab.configure(text="✔ Kayıtlı (şifreli)", fg=GOOD)
            else:
                lab.configure(text="✔ Kayıtlı  " + self.ak.mask(self.ak.get(sid)), fg=GOOD)
        else:
            spec = next(s for s in self.ak.services() if s["id"] == sid)
            lab.configure(text="✘ EKSİK: JARVIS bunsuz çalışmaz" if spec["required"] else "○ Henüz eklenmedi",
                          fg=BAD if spec["required"] else WARN)

    def _paint_all(self) -> None:
        for sid in self.state_lbl:
            self._paint(sid)
        s = self.ak.summary()
        txt = f"{s['have']} / {s['total']} servis için anahtar kayıtlı."
        if s["missing_required"]:
            txt += " Zorunlu anahtar eksik!"
        elif s["optional_missing"]:
            txt += f" {s['optional_missing']} isteğe bağlı servis eklenmeyi bekliyor."
        self.sum_lbl.configure(text=txt, fg=BAD if s["missing_required"] else DIM)
        self.panel.refresh_status()

    # ---- eylemler
    def save(self, sid: str) -> None:
        try:
            self.ak.set_key(sid, self.vars[sid].get())
        except self.ak.KeyError_ as exc:
            self.say(str(exc), "warn")
            return
        except OSError as exc:
            self.say("Kaydedilemedi: " + kit.friendly_error(exc), "err")
            return
        self.vars[sid].set("")                                   # alan temizlenir: anahtar ekranda kalmaz
        self._paint_all()
        self.say(f"{self._name(sid)} anahtarı kaydedildi.", "ok")

    def remove(self, sid: str) -> None:
        if not self.ak.has(sid):
            self.say("Bu servis için kayıtlı anahtar yok.", "warn")
            return
        if self.ak.source(sid) == "env":
            self.say("Bu anahtar ortam değişkeninden geliyor; buradan silinmez.", "warn")
            return
        if not self.ask("Anahtarı sil", f"{self._name(sid)} anahtarı bu bilgisayardan silinecek."):
            return
        self.ak.delete_key(sid)
        self._paint_all()
        self.say(f"{self._name(sid)} anahtarı silindi.", "ok")

    def open_site(self, sid: str) -> None:
        spec = next(s for s in self.ak.services() if s["id"] == sid)
        webbrowser.open(spec["url"])
        self.say(f"{spec['name']} sayfası açıldı.", "info")

    def change_gemini(self) -> None:
        self.app.change_key()

    def copy_missing(self) -> None:
        lines = []
        for s in self.ak.services():
            if not self.ak.has(s["id"]):
                lines.append(f"- {s['name']} ({'GEREKLİ' if s['required'] else 'isteğe bağlı'}): {s['url']}")
        text = ("JARVIS için eksik API anahtarları:\n" + "\n".join(lines)) if lines else "Tüm anahtarlar tamam."
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.say(f"{len(lines)} eksik servis panoya kopyalandı." if lines else "Eksik yok.", "ok")

    def _name(self, sid: str) -> str:
        return next(s["name"] for s in self.ak.services() if s["id"] == sid).split(" (")[0]

    def on_show(self) -> None:
        if self.built and hasattr(self, "ak"):
            self._paint_all()
