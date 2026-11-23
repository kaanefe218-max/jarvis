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
    PY_MODULES = ("anahtarlar", "anahtar_dogrula")
    AUTO_VERIFY = True          # sekme ilk acilinca henuz dogrulanmamis kayitli anahtarlari arka planda dogrula

    def status(self):
        try:
            import anahtarlar
        except Exception:  # noqa: BLE001
            return ("na", "anahtarlar modülü yok")
        s = anahtarlar.summary()
        if s["missing_required"]:
            return ("warn", "Gemini anahtarı yok")
        bad = [c["id"] for c in anahtarlar.CATALOG if (anahtarlar.status(c["id"]) or {}).get("state") == "gecersiz"]
        if "gemini" in bad:
            return ("warn", "Gemini anahtarı geçersiz")
        if bad:
            return ("warn", f"{len(bad)} anahtar geçersiz")
        return ("ok", f"{s['have']}/{s['total']} anahtar kayıtlı")

    def build(self, f):
        import anahtarlar
        self.ak = anahtarlar
        self.vars: dict[str, tk.StringVar] = {}
        self.state_lbl: dict[str, tk.Label] = {}
        self.pending: set[str] = set()            # su an dogrulanan servisler
        self._auto_done = False
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner

        c = kit.card(body, "Özet")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.sum_lbl = kit.lbl(c, "", 9, DIM, bg=PANEL2, wraplength=380, justify="left")
        self.sum_lbl.pack(anchor="w", padx=12, pady=(6, 4))
        r = tk_row(c)
        self.button(r, "verify_all", "Tüm anahtarları doğrula", self.verify_all, "primary")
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
        self.state_lbl[sid] = kit.lbl(c, "", 9, DIM, True, bg=PANEL2, justify="left", wraplength=380)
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
        self.button(r, f"verify_{sid}", "Doğrula", lambda s=sid: self.verify(s))
        self.button(r, f"get_{sid}", "Anahtarı al ↗", lambda s=sid: self.open_site(s))
        kit.lbl(c, "", 2, bg=PANEL2).pack()

    def _paint(self, sid: str) -> None:
        lab = self.state_lbl.get(sid)
        if lab is None:
            return
        src = self.ak.source(sid)
        if src == "yok":
            spec = next(s for s in self.ak.services() if s["id"] == sid)
            lab.configure(text="✘ EKSİK: JARVIS bunsuz çalışmaz" if spec["required"] else "○ Henüz eklenmedi",
                          fg=BAD if spec["required"] else WARN)
            return
        # Kayitli anahtar: DOGRULAMA sonucu gosterilir; dogrulanmamis/gecersiz anahtar asla yesil 'tamam' olmaz
        if src == "env":
            head = "Ortam değişkeninden okunuyor"
        elif sid == "gemini":
            head = "Kayıtlı (şifreli)"
        else:
            head = "Kayıtlı  " + self.ak.mask(self.ak.get(sid))
        st = self.ak.status(sid)
        if sid in self.pending:
            lab.configure(text=f"{head}\n⏳ Doğrulanıyor…", fg=WARN)
        elif st is None:
            lab.configure(text=f"{head}\n○ Henüz doğrulanmadı (Doğrula'ya bas)", fg=WARN)
        elif st["state"] == "gecerli":
            extra = f"  ·  {st['detail']}" if st.get("detail") else ""
            lab.configure(text=f"{head}\n✔ Doğrulandı ({st.get('t', '')}){extra}", fg=GOOD)
        elif st["state"] == "gecersiz":
            lab.configure(text=f"{head}\n✘ GEÇERSİZ: {st.get('detail') or 'servis anahtarı reddetti'}", fg=BAD)
        else:
            lab.configure(text=f"{head}\n? Doğrulanamadı: {st.get('detail') or 'karar verilemedi'}", fg=WARN)

    def _paint_all(self) -> None:
        for sid in self.state_lbl:
            self._paint(sid)
        s = self.ak.summary()
        txt = f"{s['have']} / {s['total']} servis için anahtar kayıtlı."
        states = [(self.ak.status(c["id"]) or {}).get("state") for c in self.ak.services() if self.ak.has(c["id"])]
        ok_n, bad_n = states.count("gecerli"), states.count("gecersiz")
        unk_n, new_n = states.count("dogrulanamadi"), states.count(None)
        if states:
            txt += f" Doğrulanan: {ok_n}"
            if bad_n:
                txt += f", GEÇERSİZ: {bad_n}"
            if unk_n:
                txt += f", doğrulanamayan: {unk_n}"
            if new_n:
                txt += f", henüz doğrulanmamış: {new_n}"
            txt += "."
        if s["missing_required"]:
            txt += " Zorunlu anahtar eksik!"
        elif s["optional_missing"]:
            txt += f" {s['optional_missing']} isteğe bağlı servis eklenmeyi bekliyor."
        self.sum_lbl.configure(text=txt, fg=BAD if (s["missing_required"] or bad_n) else DIM)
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
        self.say(f"{self._name(sid)} anahtarı kaydedildi; geçerli olup olmadığı servise sorularak doğrulanıyor…", "info")
        self.verify(sid)

    def verify(self, sid: str) -> None:
        """Anahtari servise sorup dogrular (arka planda); sonuc karta ve mesaja yazilir. ONAYLAMAZ: gecersizse GEÇERSİZ der."""
        if not self.ak.has(sid):
            self.say("Bu servis için kayıtlı anahtar yok.", "warn")
            return
        self.pending.add(sid)
        self._paint(sid)
        name = self._name(sid)

        def work(_task):
            return self.ak.verify(sid)

        def done(res):
            self.pending.discard(sid)
            self._paint_all()
            detail = f" {res['detail']}" if res.get("detail") else ""
            if res["state"] == "gecerli":
                self.say(f"{name}: anahtar doğrulandı.{detail}", "ok")
            elif res["state"] == "gecersiz":
                self.say(f"{name}: anahtar GEÇERSİZ.{detail} Doğru anahtarı yapıştırıp tekrar kaydet.", "err")
            else:
                self.say(f"{name}: anahtar doğrulanamadı.{detail}", "warn")

        def fail(_msg, _exc):
            self.pending.discard(sid)
            self._paint_all()

        if self.run(f"verify_{sid}", f"{name} anahtarı doğrulanıyor", work, done, fail, say_start=False) is None:
            self.pending.discard(sid)
            self._paint(sid)

    def verify_all(self, only_missing: bool = False) -> None:
        ids = [c["id"] for c in self.ak.services() if self.ak.has(c["id"]) and
               not (only_missing and self.ak.status(c["id"]))]
        if not ids:
            if not only_missing:
                self.say("Doğrulanacak kayıtlı anahtar yok.", "warn")
            return
        self.pending.update(ids)
        for sid in ids:
            self._paint(sid)

        def work(_task):
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as ex:
                return dict(zip(ids, ex.map(self.ak.verify, ids)))

        def done(res):
            self.pending.difference_update(ids)
            self._paint_all()
            states = [r["state"] for r in res.values()]
            bad = [self._name(k) for k, r in res.items() if r["state"] == "gecersiz"]
            msg = (f"{states.count('gecerli')} anahtar doğrulandı, {len(bad)} geçersiz, "
                   f"{states.count('dogrulanamadi')} doğrulanamadı.")
            if bad:
                msg += " Geçersiz: " + ", ".join(bad) + "."
            self.say(msg, "err" if bad else ("ok" if states.count("gecerli") == len(states) else "warn"))

        def fail(_msg, _exc):
            self.pending.difference_update(ids)
            self._paint_all()

        if self.run("verify_all", "Anahtarlar doğrulanıyor", work, done, fail, say_start=not only_missing) is None:
            self.pending.difference_update(ids)
            self._paint_all()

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
            if self.AUTO_VERIFY and not self._auto_done:      # ilk acilista bir kez: hic dogrulanmamis anahtarlari kontrol et
                self._auto_done = True
                self.verify_all(only_missing=True)
