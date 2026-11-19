"""Otonom Gorevler: calisan/biten arka plan islerini izle ve iptal et. Gorev OLUSTURMA/baslatma/duraklatma henuz yok.

Otonom gorev motoru (hedefi alip adim adim araclari kendisi cagiran ajan) HENUZ gelistirilmedi; bu yuzden o dugmeler
devre disi ve 'Henüz kullanılamıyor' yazar. Burada gercek olan: panelden baslatilan tum arka plan islerinin
(arastirma, ekran analizi, vb.) ve Shorts Studio isinin ilerlemesi, iptali ve gecmisi.
"""
from __future__ import annotations

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .tasks import TASKS
from .theme import DIM, PANEL2

STATE_TR = {"running": "çalışıyor", "done": "tamamlandı", "error": "hata", "cancelled": "iptal edildi"}


class TasksModule(Module):
    ID, TITLE, ICON = "tasks", "Otonom Görevler", "⚙"
    DESC = ("Otonom görev motoru henüz yok. Şimdilik arka planda çalışan işleri (araştırma, ekran analizi, Shorts) "
            "izleyip iptal edebilirsin.")

    def status(self):
        n = len(TASKS.running()) + (1 if self._studio_busy() else 0)
        return ("busy", f"{n} iş çalışıyor") if n else ("ok", "Boşta")

    @staticmethod
    def _studio_busy() -> bool:
        try:
            from studio.pipeline import STUDIO
            return bool(STUDIO.busy)
        except Exception:  # noqa: BLE001
            return False

    def build(self, f):
        self.rows: dict[str, object] = {}
        c = kit.card(f, "Görev oluştur")
        c.pack(fill="x", padx=12, pady=(10, 6))
        for key, text in (("new", "Yeni görev oluştur"), ("start", "Başlat"), ("pause", "Duraklat")):
            self.disabled_button(tk_row(c), key, text)       # her pasif dugme kendi satirinda (metin kesilmesin)
        kit.lbl(c, "Otonom görev motoru geliştirilince burası açılacak.", 8, DIM, bg=PANEL2).pack(anchor="w", padx=12, pady=(0, 8))

        c = kit.card(f, "Görev akışı")
        c.pack(fill="x", padx=12, pady=6)
        self.flow = viz.FlowChain(c)
        self.flow.pack(fill="x", padx=10, pady=(0, 8))

        c = kit.card(f, "Arka plan işleri")
        c.pack(fill="both", expand=True, padx=12, pady=6)
        fr, self.tv = kit.tree(c, [("mod", "Modül", 80), ("label", "İş", 150), ("state", "Durum", 80),
                                   ("pct", "%", 40), ("sn", "Süre", 50)], height=10)
        fr.pack(fill="both", expand=True, padx=10)
        r = tk_row(c)
        self.button(r, "cancel", "Seçileni iptal et", self.cancel_sel, "danger")
        self.show_done = True
        self.button(r, "history", "Tamamlananları göster/gizle", self.toggle_history)
        self.refresh()

    def refresh(self):
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        items = list(TASKS.running()) + (TASKS.finished(30) if self.show_done else [])
        flow = [{"label": t.label, "module": t.module, "state": t.state, "pct": t.progress, "elapsed": t.elapsed}
                for t in items[:10]]
        for t in items:
            iid = self.tv.insert("", "end", values=(t.module, t.label, STATE_TR.get(t.state, t.state),
                                                    f"{t.progress:.0f}", f"{t.elapsed:.0f} sn"))
            self.rows[iid] = t
        try:
            from studio.pipeline import STUDIO
            if STUDIO.busy or STUDIO.message:
                iid = self.tv.insert("", 0, values=("shorts", f"Studio: {STUDIO.stage}", "çalışıyor" if STUDIO.busy else "bitti",
                                                    f"{STUDIO.pct:.0f}", ""))
                self.rows[iid] = "studio"
                flow.insert(0, {"label": f"Studio: {STUDIO.stage}", "module": "shorts",
                                "state": "running" if STUDIO.busy else "done", "pct": STUDIO.pct, "elapsed": 0})
        except Exception:  # noqa: BLE001
            pass
        self.flow.set_rows(flow)

    def cancel_sel(self):
        s = self.tv.selection()
        if not s:
            self.say("Önce bir iş seç.", "warn")
            return
        t = self.rows.get(s[0])
        if t == "studio":
            from studio.pipeline import STUDIO
            self.say(STUDIO.cancel(), "warn")
        elif t is not None and TASKS.cancel(t):
            self.say(f"'{t.label}' iptal ediliyor.", "warn")
        else:
            self.say("Bu iş iptal edilemez ya da zaten bitti.", "warn")
        self.refresh()

    def toggle_history(self):
        self.show_done = not self.show_done
        self.refresh()

    def tick(self):
        if self.built:
            self.refresh()

    def on_show(self):
        if self.built:
            self.refresh()
