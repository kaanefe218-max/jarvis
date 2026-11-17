"""Hatirlaticilar: yeni hatirlatici/zamanlayici/etkinlik, takvim, duzenle, sil, aktif zamanlayicilar (notlar.py)."""
from __future__ import annotations

import calendar
import datetime as dt
import tkinter as tk

from . import kit
from .base import Module
from .m_home import tk_row
from .theme import CYAN, DIM, PANEL, PANEL2, WARN, WHITE

TR_MONTHS = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
             "Aralık"]
KIND_TR = {"reminder": "Hatırlatıcı", "timer": "Zamanlayıcı", "event": "Etkinlik"}


class RemindersModule(Module):
    ID, TITLE, ICON = "reminders", "Hatırlatıcılar", "⏰"
    DESC = "Hatırlatıcı, zamanlayıcı ve takvim etkinlikleri (yalnızca bu bilgisayarda). Vakti gelince JARVIS sesli söyler."
    TOOLS = ("set_reminder", "list_reminders", "set_timer", "list_timers", "add_event", "list_events")
    PY_MODULES = ("notlar",)

    def status(self):
        try:
            import notlar
            d = notlar.list_all()
        except Exception:  # noqa: BLE001
            return ("na", "Modül yok")
        n = len(d["reminders"]) + len(d["timers"])
        return ("ok", f"{n} aktif") if n else ("ok", "Aktif yok")

    def build(self, f):
        import notlar
        self.notlar = notlar
        self.items: dict[str, tuple[str, dict]] = {}
        self.cal_month = dt.date.today().replace(day=1)
        self.day_filter: dt.date | None = None
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner

        c = kit.card(body, "Yeni")
        c.pack(fill="x", padx=12, pady=(10, 6))
        r = tk_row(c)
        kit.lbl(r, "Ne için:", 9, DIM, bg=PANEL2, width=9, anchor="w").pack(side="left")
        self.text = tk.StringVar()
        kit.entry(r, self.text, 28).pack(side="left", ipady=3)
        r = tk_row(c)
        kit.lbl(r, "Ne zaman:", 9, DIM, bg=PANEL2, width=9, anchor="w").pack(side="left")
        self.when = tk.StringVar(value=(dt.datetime.now() + dt.timedelta(minutes=30)).strftime("%H:%M"))
        kit.entry(r, self.when, 14).pack(side="left", ipady=3)
        kit.lbl(r, "SS:DD ya da GG.AA SS:DD", 8, DIM, bg=PANEL2).pack(side="left", padx=6)
        r = tk_row(c)
        self.button(r, "add", "Hatırlatıcı oluştur", self.add_reminder, "primary")
        self.button(r, "add_event", "Takvime etkinlik ekle", self.add_event)
        r = tk_row(c)
        kit.lbl(r, "Zamanlayıcı (dk):", 9, DIM, bg=PANEL2).pack(side="left")
        self.minutes = tk.StringVar(value="10")
        kit.entry(r, self.minutes, 6).pack(side="left", padx=6, ipady=3)
        self.button(r, "add_timer", "Zamanlayıcı kur", self.add_timer)
        kit.lbl(c, "", 2, bg=PANEL2).pack()

        c = kit.card(body, "Kayıtlar")
        c.pack(fill="x", padx=12, pady=6)
        fr, self.tv = kit.tree(c, [("tur", "Tür", 80), ("zaman", "Zaman", 100), ("metin", "Ne", 190)], height=7)
        fr.pack(fill="x", padx=10)
        r = tk_row(c)
        self.button(r, "edit", "Düzenle", self.edit)
        self.button(r, "delete", "Sil", self.delete, "danger")
        self.button(r, "calendar", "Takvim göster/gizle", self.toggle_calendar)
        self.button(r, "routines", "Aktif zamanlayıcılar", self.show_timers)
        r = tk_row(c)
        self.disabled_button(r, "routine_new", "Rutin oluştur")
        self.cal = kit.card(body, "Takvim")
        nav = tk_row(self.cal)
        self.button(nav, "cal_prev", "◀", lambda: self.shift_month(-1))
        self.cal_head = kit.lbl(nav, "", 10, WHITE, True, bg=PANEL2, width=16)
        self.cal_head.pack(side="left", padx=6)
        self.button(nav, "cal_next", "▶", lambda: self.shift_month(1))
        self.button(nav, "cal_all", "Tümü", self.clear_day)
        self.cal_grid = tk.Frame(self.cal, bg=PANEL2)
        self.cal_grid.pack(padx=10, pady=(4, 10))
        self.cal_visible = False
        tk.Frame(body, bg=PANEL, height=10).pack()
        self.refresh()

    # ---- veri
    def refresh(self, announce: bool = True):
        try:
            d = self.notlar.list_all()
        except Exception as exc:  # noqa: BLE001
            self.say("Kayıtlar okunamadı: " + kit.friendly_error(exc), "err")
            return
        self.tv.delete(*self.tv.get_children())
        self.items.clear()
        rows = ([("reminder", r, r["due"], r["text"]) for r in d["reminders"]]
                + [("timer", t, t["due"], t.get("label") or "zamanlayıcı") for t in d["timers"]]
                + [("event", e, e["start"], e["title"]) for e in d["events"]])
        rows.sort(key=lambda x: x[2])
        for kind, rec, ts, txt in rows:
            when = dt.datetime.fromtimestamp(ts)
            if self.day_filter and when.date() != self.day_filter:
                continue
            iid = self.tv.insert("", "end", values=(KIND_TR[kind], when.strftime("%d.%m %H:%M"), txt))
            self.items[iid] = (kind, rec)
        self._all = rows
        if self.cal_visible:
            self.draw_calendar()
        if announce:
            self.say(f"{len(self.items)} kayıt listelendi.", "info")

    def _sel(self):
        s = self.tv.selection()
        return self.items.get(s[0]) if s else None

    # ---- eylemler
    def add_reminder(self):
        text = self.text.get().strip()
        if len(text) < 2:
            self.say("Neyi hatırlatayım?", "warn")
            return
        out = self.notlar.set_reminder(text, self.when.get())
        self.say(out, "ok" if "kuruldu" in out else "err")
        if "kuruldu" in out:
            self.text.set("")
        self.refresh(False)

    def add_timer(self):
        try:
            m = float(self.minutes.get().replace(",", "."))
        except ValueError:
            self.say("Dakikayı sayı olarak yaz.", "warn")
            return
        out = self.notlar.set_timer(minutes=m, label=self.text.get().strip())
        self.say(out, "ok" if "kuruldu" in out else "err")
        self.refresh(False)

    def add_event(self):
        title = self.text.get().strip()
        if len(title) < 2:
            self.say("Etkinlik adını yaz.", "warn")
            return
        w = self.when.get().strip()
        if " " not in w:                                   # 'SS:DD' ise bugun
            w = dt.date.today().strftime("%d.%m") + " " + w
        out = self.notlar.add_event(title, w)
        self.say(out, "ok" if "ekledim" in out else "err")
        self.refresh(False)

    def edit(self):
        sel = self._sel()
        if not sel or sel[0] != "reminder":
            self.say("Düzenlemek için bir hatırlatıcı seç (zamanlayıcı/etkinlik düzenlenmez, silip yeniden kur).", "warn")
            return
        rec = sel[1]
        new_text = self.text.get().strip()
        new_when = self.when.get().strip()
        out = self.notlar.update_reminder(rec["id"], new_text or None, new_when or None)
        self.say(out, "ok" if "güncelledim" in out else "err")
        self.refresh(False)

    def delete(self):
        sel = self._sel()
        if not sel:
            self.say("Önce bir kayıt seç.", "warn")
            return
        kind, rec = sel
        label = rec.get("text") or rec.get("label") or rec.get("title") or "kayıt"
        if not self.ask("Kaydı sil", f"{KIND_TR[kind]} “{label[:60]}” silinecek."):
            return
        self.say(self.notlar.delete_item(kind, rec["id"]), "ok")
        self.refresh(False)

    def show_timers(self):
        d = self.notlar.list_all()
        import time as _t
        if not d["timers"]:
            self.say("Aktif zamanlayıcı yok.", "info")
            return
        self.say("Aktif zamanlayıcılar: " + "; ".join(
            f"{max(0, int((t['due'] - _t.time()) // 60))} dk kaldı" + (f" ({t['label']})" if t.get('label') else "")
            for t in d["timers"]), "ok")

    # ---- takvim
    def toggle_calendar(self):
        self.cal_visible = not self.cal_visible
        if self.cal_visible:
            self.cal.pack(fill="x", padx=12, pady=(0, 10))
            self.draw_calendar()
        else:
            self.cal.pack_forget()

    def shift_month(self, delta: int):
        m = self.cal_month.month - 1 + delta
        self.cal_month = self.cal_month.replace(year=self.cal_month.year + m // 12, month=m % 12 + 1)
        self.draw_calendar()

    def clear_day(self):
        self.day_filter = None
        self.refresh()

    def pick_day(self, day: dt.date):
        self.day_filter = day
        self.refresh(False)
        self.say(f"{day:%d.%m.%Y} günü kayıtları gösteriliyor.", "info")

    def draw_calendar(self):
        for w in self.cal_grid.winfo_children():
            w.destroy()
        self.cal_head.configure(text=f"{TR_MONTHS[self.cal_month.month]} {self.cal_month.year}")
        days_with = {dt.datetime.fromtimestamp(ts).date() for _, _, ts, _ in getattr(self, "_all", [])}
        for i, n in enumerate(["Pt", "Sa", "Ça", "Pe", "Cu", "Ct", "Pz"]):
            kit.lbl(self.cal_grid, n, 8, DIM, bg=PANEL2, width=4).grid(row=0, column=i)
        today = dt.date.today()
        for r, week in enumerate(calendar.Calendar(0).monthdayscalendar(self.cal_month.year, self.cal_month.month), 1):
            for c, day in enumerate(week):
                if not day:
                    continue
                d = dt.date(self.cal_month.year, self.cal_month.month, day)
                has = d in days_with
                b = tk.Button(self.cal_grid, text=str(day), width=3, relief="flat", bd=0, cursor="hand2",
                              bg="#12384a" if d == today else PANEL2, fg=CYAN if has else WHITE,
                              font=("Segoe UI", 9, "bold" if has else "normal"),
                              command=lambda dd=d: self.pick_day(dd))
                b.grid(row=r, column=c, padx=1, pady=1)

    def on_show(self):
        if self.built:
            self.refresh()
