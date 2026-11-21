"""Bilgisayar Kontrolu: uygulama ac, acik pencereler, Spotify, dosya ara, ses (pc.py / araclar / sistem.py)."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .theme import DIM, PANEL, PANEL2


class PcModule(Module):
    ID, TITLE, ICON = "pc", "Bilgisayar Kontrolü", "🖥"
    DESC = "Uygulama aç, pencereleri yönet, müzik, dosya bul, sesi ayarla. Riskli işlemler onay ister."
    TOOLS = ("pc_do", "pc_app", "pc_window", "pc_volume", "pc_input", "pc_browser", "pc_spotify", "pc_files",
             "pc_clipboard", "pc_status", "pc_screenshot", "pc_command", "open_app", "control_media")
    PY_MODULES = ("pc", "router")

    def status(self):
        try:
            import pc, router  # noqa: F401
        except Exception:  # noqa: BLE001
            return ("na", "pc modülü yok")
        if not router.pc_enabled():
            return ("off", "Kapalı (ayarlardan)")
        return ("ok", "Hazır")

    def build(self, f):
        import pc
        self.pc = pc
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner
        self.win_rows: dict[str, dict] = {}
        self.file_rows: dict[str, dict] = {}

        # --- canli kaynak kullanimi (gercek psutil olcumu)
        c = kit.card(body, "Sistem bağlantısı · canlı kaynak")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.res_bars = {}
        for key, title in (("cpu", "CPU"), ("ram", "RAM")):
            rr = tk_row(c)
            kit.lbl(rr, title, 8, DIM, True, bg=PANEL2, width=5, anchor="w").pack(side="left")
            b = viz.LiveBar(rr)
            b.pack(side="left", fill="x", expand=True)
            lab = kit.lbl(rr, "-", 8, DIM, bg=PANEL2, width=6, anchor="e")
            lab.pack(side="right")
            self.res_bars[key] = (b, lab)

        # --- uygulama ac
        c = kit.card(body, "Uygulama aç")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.app_name = tk.StringVar()
        e = kit.entry(r, self.app_name, 24)
        e.pack(side="left", ipady=4, padx=(0, 6))
        e.bind("<Return>", lambda _e: self.open_app())
        self.button(r, "open_app", "Aç", self.open_app, "primary")

        # --- acik pencereler
        c = kit.card(body, "Açık pencereler")
        c.pack(fill="x", padx=12, pady=6)
        fr, self.tv_win = kit.tree(c, [("title", "Pencere", 230), ("exe", "Uygulama", 90)], height=6)
        fr.pack(fill="x", padx=10)
        r = tk_row(c)
        self.button(r, "win_refresh", "Yenile", self.refresh_windows)
        self.button(r, "win_focus", "Öne getir", lambda: self.window_action("focus"))
        self.button(r, "win_min", "Küçült", lambda: self.window_action("minimize"))
        self.button(r, "win_close", "Kapat", self.close_window, "danger")

        # --- spotify
        c = kit.card(body, "Spotify / Müzik")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.button(r, "sp_prev", "⏮", lambda: self.media("onceki"))
        self.button(r, "sp_play", "⏯ Oynat/Duraklat", lambda: self.media("oynat"))
        self.button(r, "sp_next", "⏭", lambda: self.media("sonraki"))
        self.button(r, "sp_open", "Spotify'ı aç", lambda: self.spotify(""))
        r = tk_row(c)
        self.sp_q = tk.StringVar()
        kit.entry(r, self.sp_q, 24).pack(side="left", ipady=4, padx=(0, 6))
        self.button(r, "sp_search", "Spotify'da ara", lambda: self.spotify(self.sp_q.get()))

        # --- dosya ara
        c = kit.card(body, "Dosya ara")
        c.pack(fill="x", padx=12, pady=6)
        r = tk_row(c)
        self.file_q = tk.StringVar()
        e = kit.entry(r, self.file_q, 24)
        e.pack(side="left", ipady=4, padx=(0, 6))
        e.bind("<Return>", lambda _e: self.find_files())
        self.button(r, "file_find", "Ara", self.find_files, "primary")
        fr, self.tv_file = kit.tree(c, [("name", "Ad", 170), ("folder", "Klasör", 150)], height=5)
        fr.pack(fill="x", padx=10)
        r = tk_row(c)
        self.button(r, "file_open", "Aç", lambda: self.file_action("open"))
        self.button(r, "file_reveal", "Klasörde göster", lambda: self.file_action("reveal"))
        self.button(r, "file_delete", "Geri Dönüşüm'e gönder", self.delete_file, "danger")

        # --- ses
        c = kit.card(body, "Sistem sesi")
        c.pack(fill="x", padx=12, pady=(6, 12))
        r = tk_row(c)
        self.vol = tk.IntVar(value=40)
        tk.Scale(r, from_=0, to=100, orient="horizontal", variable=self.vol, length=190, bg=PANEL2, fg="#e9f6f9",
                 troughcolor=PANEL, highlightthickness=0, bd=0, activebackground="#5dddef").pack(side="left")
        self.button(r, "vol_set", "Uygula", self.set_volume, "primary")
        self.button(r, "vol_mute", "Sessize al/aç", lambda: self.volume("mute"))
        kit.lbl(c, "Ses, tuş vuruşlarıyla ayarlanır (yaklaşık değer).", 8, DIM, bg=PANEL2).pack(anchor="w", padx=12, pady=(0, 8))
        self.refresh_windows()

    def tick(self):
        if not self.built:
            return
        try:
            import psutil
            vals = {"cpu": psutil.cpu_percent(interval=None), "ram": psutil.virtual_memory().percent}
        except Exception:  # noqa: BLE001
            return
        for k, v in vals.items():
            b, lab = self.res_bars[k]
            b["value"] = v
            lab.configure(text=f"%{v:.0f}")

    # ---- eylemler
    def open_app(self):
        name = self.app_name.get().strip()
        if not name:
            self.say("Hangi uygulamayı açayım?", "warn")
            return
        import araclar
        self.run("open_app", f"{name} açılıyor", lambda t: araclar.open_app(name),
                 on_ok=lambda r: self.say(str(r), "ok"))

    def refresh_windows(self):
        try:
            wins = self.pc.list_windows()
        except Exception as exc:  # noqa: BLE001
            self.say("Pencereler alınamadı: " + kit.friendly_error(exc), "err")
            return
        self.tv_win.delete(*self.tv_win.get_children())
        self.win_rows.clear()
        for w in wins:
            if w["exe"] in ("textinputhost", "applicationframehost"):
                continue
            iid = self.tv_win.insert("", "end", values=(w["title"][:60], w["exe"]))
            self.win_rows[iid] = w
        self.say(f"{len(self.win_rows)} açık pencere.", "info")

    def _sel_win(self):
        s = self.tv_win.selection()
        return self.win_rows.get(s[0]) if s else None

    def window_action(self, action: str):
        w = self._sel_win()
        if not w:
            self.say("Önce bir pencere seç.", "warn")
            return
        self.say(self.pc.window_tool(action, title=w["title"]), "ok")

    def close_window(self):
        w = self._sel_win()
        if not w:
            self.say("Önce bir pencere seç.", "warn")
            return
        if not self.ask("Pencereyi kapat", f"“{w['title'][:60]}” penceresi kapatılacak. Kaydedilmemiş çalışma varsa uygulama "
                                           "kendisi soracaktır."):
            return
        self.say(self.pc.window_tool("close", title=w["title"]), "ok")
        self.root.after(1200, self.refresh_windows)

    def media(self, action: str):
        import sistem
        self.say(sistem.control_media(action), "ok")

    def spotify(self, query: str):
        self.say(self.pc.spotify_tool(query), "ok")

    def find_files(self):
        q = self.file_q.get().strip()
        if len(q) < 2:
            self.say("Aranacak dosya adını yaz.", "warn")
            return
        self.run("file_find", f"'{q}' aranıyor", lambda t: self.pc.find_files(q), cancelable=False,
                 on_ok=self._show_files)

    def _show_files(self, hits):
        self.tv_file.delete(*self.tv_file.get_children())
        self.file_rows.clear()
        for h in hits or []:
            p = Path(h["path"])
            iid = self.tv_file.insert("", "end", values=(p.name + ("/" if h["dir"] else ""), p.parent.name))
            self.file_rows[iid] = h
        self.say(f"{len(self.file_rows)} sonuç." if self.file_rows else "Sonuç bulunamadı.", "ok" if self.file_rows else "warn")

    def _sel_file(self):
        s = self.tv_file.selection()
        return self.file_rows.get(s[0]) if s else None

    def file_action(self, action: str):
        h = self._sel_file()
        if not h:
            self.say("Önce bir dosya seç.", "warn")
            return
        out = self.pc.files_tool(action, path=h["path"])
        if "ONAY GEREKİYOR" in out:                    # program/betik acma onay ister: panel kendi onay penceresini gosterir
            if self.ask("Dosyayı aç", f"{Path(h['path']).name} bir program ya da betik olabilir ve çalıştırılacak."):
                out = self.pc.files_tool(action, path=h["path"], confirmed=True)
            else:
                out = "Vazgeçildi."
            self._clear_pending()
        self.say(out, "ok")

    def delete_file(self):
        h = self._sel_file()
        if not h:
            self.say("Önce bir dosya seç.", "warn")
            return
        name = Path(h["path"]).name
        if not self.ask("Dosyayı sil", f"{name} Geri Dönüşüm Kutusu'na taşınacak (oradan geri alabilirsin)."):
            return
        self.say(self.pc.files_tool("delete", path=h["path"], confirmed=True), "ok")
        self._clear_pending()

    def _clear_pending(self):
        try:
            import onay
            onay._pending = None
        except Exception:  # noqa: BLE001
            pass

    def set_volume(self):
        self.volume("set", self.vol.get())

    def volume(self, action: str, level: int = 0):
        self.run("vol_set" if action == "set" else "vol_mute", "Ses ayarlanıyor",
                 lambda t: self.pc.volume_tool(action, level=level), on_ok=lambda r: self.say(str(r), "ok"))
