"""Otonom Gorevler: hedef yaz -> Gemini plani -> izinli (guvenli) arac adimlari -> rapor (ajan.py); calisan/biten arka plan islerini izle ve iptal et.

Guvenlik: yalnizca ajan.SAFE_STEPS beyaz listesindeki araclar calisir (arama, hafiza okuma, hava, sistem bilgisi, listeler, not ekleme).
Dosya silme, uygulama kapatma, klavye/fare, komut calistirma, mesaj, odeme planlanamaz. Her adim arasinda iptal/duraklatma kontrol edilir.
Planli otomasyon (zamanli.py): "her gun / hafta ici / hafta sonu SS:DD'de bu hedefi yap" - ayni guvenli beyaz liste, gunde en fazla bir kez.
"""
from __future__ import annotations

import tkinter as tk

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .tasks import TASKS
from .theme import DIM, GOOD, PANEL2, WARN

STATE_TR = {"running": "çalışıyor", "done": "tamamlandı", "error": "hata", "cancelled": "iptal edildi"}


class TasksModule(Module):
    ID, TITLE, ICON = "tasks", "Otonom Görevler", "⚙"
    DESC = ("Bir hedef yaz; JARVIS Gemini ile plan yapıp güvenli araçlarla adım adım çalıştırır ve rapor verir. "
            "Arka planda çalışan işleri de buradan izleyip iptal edebilirsin.")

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
        from ajan import AJAN
        self.ajan = AJAN
        self._agent_ver = -1
        c = kit.card(f, "Otonom görev")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.goal = tk.StringVar()
        e = kit.entry(c, self.goal, 40)
        e.pack(fill="x", padx=10, pady=(0, 6), ipady=5)
        e.bind("<Return>", lambda _e: self.agent_run())
        r = tk_row(c)
        self.button(r, "agent_run", "Planla ve çalıştır", self.agent_run, "primary")
        self.button(r, "agent_pause", "Duraklat", self.agent_pause)
        self.button(r, "agent_cancel", "İptal", self.agent_cancel, "danger")
        self.l_agent = kit.lbl(c, "Örnek: “Bugün Ankara'da hava nasıl ve sistemim sağlıklı mı?”", 8, DIM, bg=PANEL2,
                               wraplength=380, justify="left")
        self.l_agent.pack(anchor="w", padx=12, pady=(2, 4))
        fr, self.tv_steps = kit.tree(c, [("n", "#", 26), ("arac", "Araç", 100), ("durum", "Durum", 76), ("ms", "ms", 46),
                                         ("neden", "Gerekçe", 170)], height=4)
        fr.pack(fill="x", padx=10)
        box, self.t_report = kit.text_box(c, 7)
        box.pack(fill="x", padx=10, pady=(6, 8))
        kit.set_text(self.t_report, "Henüz görev çalıştırılmadı. Rapor burada görünür.")

        c = kit.card(f, "Planlı otomasyon")
        c.pack(fill="x", padx=12, pady=6)
        import zamanli
        self.zamanli = zamanli
        self.s_goal = tk.StringVar()
        kit.entry(c, self.s_goal, 40).pack(fill="x", padx=10, pady=(0, 6), ipady=4)
        r = tk_row(c)
        self.s_time = tk.StringVar(value="08:30")
        kit.entry(r, self.s_time, 6).pack(side="left", ipady=4, padx=(0, 6))
        self.s_days = tk.StringVar(value="her gün")
        kit.combo(r, self.s_days, list(zamanli.DAYS), 11).pack(side="left", padx=(0, 6))
        self.button(r, "sched_add", "Ekle", self.sched_add, "primary")
        fr, self.tv_sched = kit.tree(c, [("saat", "Saat", 50), ("gun", "Gün", 70), ("hedef", "Hedef", 200), ("durum", "Son", 70)], height=3)
        fr.pack(fill="x", padx=10)
        r = tk_row(c)
        self.button(r, "sched_now", "Şimdi çalıştır", self.sched_now)
        self.button(r, "sched_toggle", "Aç / kapat", self.sched_toggle)
        self.button(r, "sched_del", "Sil", self.sched_del, "danger")
        kit.lbl(c, "Yalnızca güvenli araçlar çalışır (arama, hava, sistem, listeler, not). Günde en fazla bir kez; sonuç bildirim olarak gelir. "
                   "JARVIS açıkken çalışır.", 8, DIM, bg=PANEL2, wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(0, 8))
        self._sched_rows: dict[str, dict] = {}
        self.refresh_sched()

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

    # ---- otonom gorev
    def agent_run(self):
        goal = self.goal.get().strip()
        if len(goal) < 4:
            self.say("Önce hedefi yaz (örn. “İstanbul'da hava nasıl?”).", "warn")
            return

        def work(task):
            def upd(run):
                done = sum(1 for s in run.steps if s.state in ("done", "error", "skipped"))
                pct = 5 + 85 * done / max(1, len(run.steps)) if run.steps else 5
                task.progress, task.message = pct, {"planning": "plan yapılıyor", "running": "adımlar çalışıyor",
                                                    "paused": "duraklatıldı"}.get(run.state, run.state)
            return self.ajan.run(goal, check=task.check, on_update=upd)

        def ok(run):
            kit.set_text(self.t_report, run.report or run.error or "(boş rapor)")
            if run.state == "done":
                self.say(f"Görev tamamlandı ({len(run.steps)} adım).", "ok")
            else:
                self.say(run.error or "Görev tamamlanamadı.", "err")
            self._show_agent()

        self.run("agent_run", "Otonom görev", work, on_ok=ok, on_err=lambda msg, exc: self._show_agent(), cancelable=True)

    def agent_pause(self):
        if self.ajan.paused:
            self.ajan.resume()
            self.say("Devam ediyor.", "info")
        elif self.ajan.pause():
            self.say("Görev bir sonraki adımdan önce duraklayacak.", "warn")
        else:
            self.say("Çalışan otonom görev yok.", "warn")
        self._show_agent()

    def agent_cancel(self):
        if self.cancel("agent_run"):
            self.ajan.resume()                         # duraklatilmissa iptal edilebilsin
            self.say("Görev iptal ediliyor.", "warn")
        else:
            self.say("Çalışan otonom görev yok.", "warn")

    # ---- planli otomasyon
    def refresh_sched(self):
        self.tv_sched.delete(*self.tv_sched.get_children())
        self._sched_rows.clear()
        tr = {"done": "tamam", "error": "hata", "running": "çalışıyor", "cancelled": "iptal", "": "-"}
        for it in self.zamanli.list_items():
            iid = self.tv_sched.insert("", "end", values=(it["hhmm"], it["days"], ("" if it.get("enabled", True) else "[KAPALI] ") + it["goal"],
                                                          tr.get(it.get("last_state", ""), it.get("last_state", ""))))
            self._sched_rows[iid] = it

    def _sched_sel(self):
        s = self.tv_sched.selection()
        return self._sched_rows.get(s[0]) if s else None

    def sched_add(self):
        it, msg = self.zamanli.add(self.s_goal.get(), self.s_time.get(), self.s_days.get())
        self.say(msg, "ok" if it else "warn")
        if it:
            self.s_goal.set("")
        self.refresh_sched()

    def sched_toggle(self):
        it = self._sched_sel()
        if not it:
            self.say("Önce listeden bir otomasyon seç.", "warn")
            return
        self.say(self.zamanli.set_enabled(it["id"], not it.get("enabled", True)), "info")
        self.refresh_sched()

    def sched_del(self):
        it = self._sched_sel()
        if not it:
            self.say("Önce listeden bir otomasyon seç.", "warn")
            return
        if not self.ask("Otomasyonu sil", f"“{it['goal'][:70]}” silinecek."):
            return
        self.say(self.zamanli.remove(it["id"]), "ok")
        self.refresh_sched()

    def sched_now(self):
        it = self._sched_sel()
        if not it:
            self.say("Önce listeden bir otomasyon seç.", "warn")
            return
        self.goal.set(it["goal"])
        self.agent_run()

    def _show_agent(self):
        run = self.ajan.current
        self.tv_steps.delete(*self.tv_steps.get_children())
        if run is None:
            return
        tr = {"pending": "bekliyor", "running": "çalışıyor", "done": "tamam", "error": "hata", "skipped": "atlandı",
              "cancelled": "iptal"}
        for s in run.steps:
            self.tv_steps.insert("", "end", values=(s.n, s.tool, tr.get(s.state, s.state), s.ms or "", s.why[:60]))
        st = {"planning": "plan yapılıyor…", "running": "çalışıyor", "paused": "duraklatıldı", "done": "tamamlandı",
              "error": "hata", "cancelled": "iptal edildi"}.get(run.state, run.state)
        extra = f"  ·  {run.note}" if run.note else ""
        self.l_agent.configure(text=f"Hedef: {run.goal[:70]}  ·  {st}{extra}",
                               fg=GOOD if run.state == "done" else (WARN if run.state in ("paused", "cancelled") else DIM))
        self.buttons["agent_pause"].configure(text="Devam" if self.ajan.paused else "Duraklat")

    def refresh(self):
        if self.ajan.version != self._agent_ver:
            self._agent_ver = self.ajan.version
            self._show_agent()
        self.tv.delete(*self.tv.get_children())
        self.rows.clear()
        items = list(TASKS.running()) + (TASKS.finished(30) if self.show_done else [])
        flow = [{"label": t.label, "module": t.module, "state": t.state, "pct": t.progress, "elapsed": t.elapsed}
                for t in items[:10]]
        run = self.ajan.current
        if run is not None and run.steps and run.state in ("running", "paused", "planning"):
            flow = [{"label": f"{s.n}. {s.tool}", "module": "otonom", "state": {"done": "done", "error": "error", "skipped": "cancelled",
                                                                               "cancelled": "cancelled", "pending": "pending"}.get(s.state, "running"),
                     "pct": 100 if s.state == "done" else 0, "elapsed": s.ms / 1000} for s in run.steps] + flow[:4]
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
            self.buttons["agent_pause"].configure(text="Devam" if self.ajan.paused else "Duraklat")

    def on_show(self):
        if self.built:
            self.refresh()
