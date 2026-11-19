"""Hafiza Yonetimi: kayitlari goruntule, ara, filtrele, ekle, duzenle, sil, geri al, gorevi bitir (bellek.py)."""
from __future__ import annotations

import datetime as dt
import tkinter as tk

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .theme import DIM, PANEL2

KINDS = {"Tümü": "", "Bilgi": "fact", "Tercih": "preference", "Proje": "project", "Görev": "task", "Not": "note",
         "Konuşma özeti": "episode"}


class MemoryModule(Module):
    ID, TITLE, ICON = "memory", "Hafıza Yönetimi", "🧠"
    DESC = "JARVIS'in kalıcı hafızası (yalnızca bu bilgisayarda): ara, filtrele, ekle, düzenle, sil."
    TOOLS = ("memory_save", "memory_search", "memory_manage", "task_manage", "project_update")
    PY_MODULES = ("bellek",)

    def status(self):
        try:
            import bellek
        except Exception:  # noqa: BLE001
            return ("na", "Hafıza modülü yok")
        try:
            n = len(bellek.list_items(limit=1000))
            return ("ok", f"{n} kayıt")
        except Exception:  # noqa: BLE001
            return ("err", "Veritabanı açılamadı")

    def build(self, f):
        import bellek
        self.bellek = bellek
        self.rows: dict[str, dict] = {}
        top = tk_row(f)
        top.configure(bg=f.cget("bg"))
        self.q = tk.StringVar()
        kit.entry(top, self.q, 24).pack(side="left", ipady=4)
        self.q.trace_add("write", lambda *_: self._debounce())
        self.kind = tk.StringVar(value="Tümü")
        cb = kit.combo(top, self.kind, list(KINDS), 12)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self.button(top, "refresh", "Yenile", self.refresh)

        self.graph = viz.NodeGraph(f, 210, bellek.KIND_TR, on_pick=self._graph_pick)
        self.graph.pack(fill="x", padx=12, pady=(6, 0))
        fr, self.tv = kit.tree(f, [("id", "#", 32), ("tur", "Tür", 58), ("metin", "Kayıt", 200), ("onem", "Önem", 42),
                                   ("kaynak", "Kaynak", 56)], height=6)
        fr.pack(fill="both", expand=True, padx=12, pady=6)
        self.tv.bind("<<TreeviewSelect>>", lambda _e: self._on_select())

        ed = kit.card(f, "Ekle / düzenle")
        ed.pack(fill="x", padx=12, pady=(0, 6))
        self.text = tk.StringVar()
        kit.entry(ed, self.text, 40).pack(fill="x", padx=10, pady=(0, 6), ipady=4)
        r = tk_row(ed)
        self.new_kind = tk.StringVar(value="Bilgi")
        kit.combo(r, self.new_kind, [k for k in KINDS if k not in ("Tümü", "Konuşma özeti")], 9).pack(side="left", padx=(0, 6))
        self.button(r, "add", "Ekle", self.add, "primary")
        self.button(r, "update", "Seçileni güncelle", self.update_sel)
        r2 = tk_row(ed)
        self.button(r2, "done", "Görevi bitir", self.done)
        self.button(r2, "delete", "Seçileni sil", self.delete, "danger")
        self.button(r2, "restore", "Geri al", self.restore)
        self.refresh()

    # ---- veri
    def _debounce(self):
        if getattr(self, "_job", None):
            try:
                self.root.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
        self._job = self.root.after(250, self._deb_run)

    def _deb_run(self):
        try:
            self.refresh()
        except tk.TclError:          # panel kapandiysa sessizce birak
            pass

    def refresh(self, announce: bool = True):
        try:
            kind = KINDS.get(self.kind.get(), "")
            q = self.q.get().strip()
            if q:
                items = self.bellek.search(q, [kind] if kind else None, 100, touch=False)
            else:
                items = self.bellek.list_items(kind or None, limit=300)
                if kind in ("", "task"):
                    items += self.bellek.list_items("task", "done", 50)
            self.tv.delete(*self.tv.get_children())
            self.rows.clear()
            self.graph.set_items(items)
            for r in items:
                tur = self.bellek.KIND_TR.get(r["kind"], r["kind"]) + (" ✔" if r.get("status") == "done" else "")
                iid = self.tv.insert("", "end", values=(r["id"], tur, r["text"], r["importance"], r["source"]))
                self.rows[iid] = r
            if announce:
                self.say(f"{len(items)} kayıt listelendi.", "info")
        except Exception as exc:  # noqa: BLE001
            self.say("Hafıza okunamadı: " + kit.friendly_error(exc), "err")

    def _sel(self):
        s = self.tv.selection()
        return self.rows.get(s[0]) if s else None

    def _on_select(self):
        r = self._sel()
        if r:
            self.text.set(r["text"])
            self.graph.select_id(r["id"])

    def _graph_pick(self, rec: dict) -> None:
        """Graftaki dugume tiklayinca listede ayni kaydi sec."""
        for iid, r in self.rows.items():
            if r["id"] == rec["id"]:
                self.tv.selection_set(iid)
                self.tv.see(iid)
                break

    # ---- eylemler
    def add(self):
        mid, st = self.bellek.save(self.text.get(), KINDS.get(self.new_kind.get(), "fact"), 3, "user")
        if mid is None:
            self.say("Kaydedilmedi: " + st.replace("reddedildi: ", ""), "warn")
        else:
            self.say({"yeni": "Kaydedildi.", "var": "Bu zaten vardı.", "guncellendi": "Benzer kayıt güncellendi."}[st], "ok")
            self.text.set("")
        self.refresh(False)

    def update_sel(self):
        r = self._sel()
        if not r:
            self.say("Önce bir kayıt seç.", "warn")
            return
        self.say(self.bellek.update(r["id"], text=self.text.get()), "ok")
        self.refresh(False)

    def delete(self):
        r = self._sel()
        if not r:
            self.say("Önce bir kayıt seç.", "warn")
            return
        if not self.ask("Kaydı sil", f"“{r['text'][:80]}” hafızadan silinecek. (Geri al düğmesiyle döndürebilirsin.)"):
            return
        self.say(self.bellek.delete(r["id"]), "ok")
        self.text.set("")
        self.refresh(False)

    def done(self):
        r = self._sel()
        if not r or r["kind"] != "task":
            self.say("Bir görev seç.", "warn")
            return
        self.say(self.bellek.task_done(str(r["id"])), "ok")
        self.refresh(False)

    def restore(self):
        self.say(self.bellek.restore_last(), "ok")
        self.refresh(False)
