"""Yayin onay ekrani (Studio'dan acilan pencere): hedef kanal, kapak, baslik, aciklama, hashtag, kredi, gorunurluk, beyanlar.

Yayin iki AYRI dugmeyle onaylanir (secim -> son onay; aralarinda en az 1,5 sn, klavye tetiklemez, son onay baska yerde): pencere farenin altina
acildiginda kazara tiklama yayin baslatmasin (2026-11-26 denemesinde sahte YouTube'da olan buydu). Onay EKRANDA GORUNEN paketin parmak izine baglidir (paket degistiyse islem yapilmaz, ekran yenilenir).
Yukleme isi yt_yayin'dedir; bu pencere yalniz gosterir.
"""
from __future__ import annotations

import logging
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

log = logging.getLogger("jarvis.studio.ui")
BG, PANEL, PANEL2, LINE = "#05090d", "#0a141b", "#0e1c25", "#16303b"
CYAN, GOLD, TEXT, DIM, GOOD, BAD = "#5dddef", "#ffc400", "#e5eef5", "#7a97a3", "#4be3a0", "#ff6b7a"
F = "Segoe UI"
PRIV = {"Herkese açık": "public", "Liste dışı": "unlisted", "Özel": "private"}
ARM_S = 1.5                 # sn
STATE = {"onizleme": "Önizleme", "onay": "ONAY BEKLİYOR · yüklenmedi", "yukleniyor": "Yükleniyor…", "isleniyor": "YouTube'a yüklendi, işleniyor", "yayinda": "Yayında (doğrulandı)",
         "ozel": "Özel yüklendi (doğrulandı)", "sorun": "Dikkat"}


class YayinWindow:
    def __init__(self, root) -> None:
        self.win = w = tk.Toplevel(root)
        w.title("Yayın onayı")
        w.configure(bg=BG)
        w.geometry(f"720x{min(820, w.winfo_screenheight() - 80)}")
        self.ver, self.shown, self.photos = None, "", []
        self.arm = ""                     # ilk tiklamayla secilen islem (publish/private): ikinci, AYRI dugmeyle onaylanir
        self.t_shown = 0.0                # ekranin son cizildigi an: hemen ardindan gelen tiklama (pencere farenin altina acildi) sayilmaz
        self.vars: dict[str, tk.Variable] = {}
        self.buttons: dict[str, tk.Button] = {}
        self.body = tk.Frame(w, bg=BG)
        self.body.pack(fill="both", expand=True, padx=16, pady=12)
        self.refresh()
        w.after(400, self._poll)

    def _poll(self) -> None:
        import yt_yayin
        try:
            if not self.win.winfo_exists():
                return
            key = (yt_yayin.VER["n"], yt_yayin.VER["show"], self._active())
            if key != self.ver:
                self.refresh()
            self.win.after(400, self._poll)
        except tk.TclError:
            return

    @staticmethod
    def _active() -> str:
        import proje
        return proje.active()

    def lbl(self, p, t, size=10, col=TEXT, bold=False, **kw):
        l = tk.Label(p, text=t, bg=kw.pop("bg", BG), fg=col, font=(F, size, "bold" if bold else "normal"), justify="left", anchor="w", wraplength=kw.pop("wrap", 660), **kw)
        l.pack(anchor="w", fill="x")
        return l

    def btn(self, p, key, t, cmd, col=PANEL2, fg="#9bdce8"):
        b = tk.Button(p, text=t, command=cmd, bg=col, fg=fg, relief="flat", font=(F, 10, "bold"), padx=12, pady=7, cursor="hand2", takefocus=0)      # klavyeyle (bosluk/enter) tetiklenmez
        b.pack(side="left", padx=(0, 8))
        self.buttons[key] = b
        return b

    def refresh(self) -> None:
        import yt_kanal as yk
        import yt_yayin as y
        for c in self.body.winfo_children():
            c.destroy()
        self.photos.clear()
        self.buttons.clear()
        self.ver = (y.VER["n"], y.VER["show"], self._active())
        p = y.current()
        if p.get("asked", "") != self.shown:
            self.arm = ""
        self.pkg, self.shown, self.t_shown = p, p.get("asked", ""), time.monotonic()
        if not p:
            self.lbl(self.body, "Bu kanal için yayına hazır video yok.", 12, DIM)
            return
        st = p.get("state", "")
        import os
        if os.environ.get("JARVIS_YAYIN_TEST"):
            self.lbl(self.body, "TEST PENCERESİ · sahte YouTube · gerçek yayın DEĞİL", 14, BAD, True)
        self.lbl(self.body, STATE.get(st, st), 11, GOLD if st in ("onay", "onizleme", "yukleniyor") else BAD if st == "sorun" else GOOD, True)
        self.lbl(self.body, f"Hedef kanal: {p['channel']}", 17, CYAN, True)
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x", pady=6)
        for i, c in enumerate((p.get("covers") or [p.get("cover")])[:3], 1):
            ph = self._thumb(c)
            if ph:
                b = tk.Button(top, image=ph, bg=GOLD if c == p.get("cover") else LINE, bd=0, relief="flat", cursor="hand2", command=lambda i=i: self.edit(cover=i))
                b.pack(side="left", padx=(0, 6))
        info = tk.Frame(top, bg=BG)
        info.pack(side="left", fill="both", expand=True, padx=6)
        from pathlib import Path
        self.lbl(info, f"{Path(p['file']).name}\n{float(p.get('duration') or 0):.1f} sn · kapak: sarı çerçeveli kare (işleme bitince uygulanır)", 8, DIM, wrap=380)
        for k, n in (("kids", "Çocuklara özel"), ("synthetic", "Yapay/değiştirilmiş içerik"), ("paid", "Ücretli tanıtım")):
            row = tk.Frame(info, bg=BG)
            row.pack(anchor="w")
            v = p.get(k)
            tk.Label(row, text=f"{n}: {y._yn(v)}", bg=BG, fg=BAD if v is None else TEXT, font=(F, 10)).pack(side="left")
            if st in ("onizleme", "onay"):
                tk.Button(row, text="evet yap" if not v else "hayır yap", font=(F, 8), bg=PANEL2, fg=DIM, relief="flat", command=lambda k=k, v=v: self.edit(**{k: not v})).pack(side="left", padx=6)
        live = st in ("onizleme", "onay", "sorun") and not p.get("id")
        self.vars = {"title": tk.StringVar(value=p["title"]), "priv": tk.StringVar(value=next((k for k, v in PRIV.items() if v == p["privacy"]), "Özel")),
                     "tags": tk.StringVar(value=" ".join(p["hashtags"]))}
        self.lbl(self.body, "BAŞLIK", 8, DIM, True)
        e = tk.Entry(self.body, textvariable=self.vars["title"], bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 11), state="normal" if live else "readonly", readonlybackground=PANEL2)
        e.pack(fill="x", ipady=5)
        self.lbl(self.body, "AÇIKLAMA", 8, DIM, True)
        self.txt = tk.Text(self.body, height=4, wrap="word", bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 10))
        self.txt.insert("1.0", p["text"])
        self.txt.pack(fill="x")
        if p.get("credit"):
            self.lbl(self.body, p["credit"], 8, CYAN)
        self.lbl(self.body, "ETİKETLER", 8, DIM, True)
        tk.Entry(self.body, textvariable=self.vars["tags"], bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", font=(F, 10)).pack(fill="x", ipady=3)
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=6)
        tk.Label(row, text="Görünürlük:", bg=BG, fg=DIM, font=(F, 10)).pack(side="left")
        ttk.Combobox(row, textvariable=self.vars["priv"], values=list(PRIV), state="readonly" if live else "disabled", width=16).pack(side="left", padx=8)
        if live:
            self.btn(row, "save", "Değişikliği uygula", self.save)
        for wtxt in p.get("warn") or []:
            self.lbl(self.body, "⚠ " + wtxt, 8, GOLD)
        q = y.question(p)
        if p.get("block"):
            self.lbl(self.body, "✘ Yüklenemez: " + p["block"], 10, BAD, True)
        elif q and live:
            self.lbl(self.body, "Önce cevapla: " + q, 11, BAD, True)
        elif st == "onay":
            self.lbl(self.body, y.ask_text(p), 12, TEXT, True)
        if p.get("note") and st not in ("onizleme", "onay"):
            self.lbl(self.body, p["note"], 10, GOOD if st in ("yayinda", "ozel", "isleniyor") else BAD)
        if p.get("url"):
            l = self.lbl(self.body, p["url"], 11, CYAN, True, cursor="hand2")
            l.bind("<Button-1>", lambda _e, u=p["url"]: webbrowser.open(u) if u.startswith("https://youtube.com/") else None)
        act = tk.Frame(self.body, bg=BG)
        act.pack(fill="x", pady=(8, 0))
        if self.arm and st == "onay" and not q:
            what = yk._priv("private" if self.arm == "private" else p["privacy"]).upper()
            self.lbl(self.body, f"SON ONAY: '{p['title']}' → {p['channel']} kanalı → {what}", 12, GOLD, True)
            self.btn(act, "back", "◀ Geri", self.disarm)
            end = tk.Frame(self.body, bg=BG)
            end.pack(fill="x", pady=(6, 0))
            b = self.btn(end, "final", f"EVET, {what} YÜKLE" if self.arm == "private" or p["privacy"] != "public" else "EVET, HERKESE AÇIK YAYINLA", self.final, GOLD, "#001014")
            b.pack_forget()
            b.pack(side="right")                    # ilk dugmeden uzakta: cift tiklama son onayi vermez
            return
        self.btn(act, "open", "▶ Videoyu aç", lambda: self.bg(lambda: y.open_video(p)))
        if st == "onizleme" and live:
            self.btn(act, "like", "Beğendim (onay ekranı)", lambda: self.bg(lambda: y.tool("like")))
        if st == "onay" and not q and not p.get("block"):
            name = {"public": "ONAYLIYORUM, YAYINLA", "unlisted": "ONAYLIYORUM, LİSTE DIŞI YÜKLE", "private": "ONAYLIYORUM, ÖZEL YÜKLE"}[p["privacy"]]
            self.btn(act, "publish", name, lambda: self.go("publish"), CYAN, "#001014")
            if p["privacy"] != "private":
                self.btn(act, "private", "Özel yükle", lambda: self.go("private"))
            self.btn(act, "cancel", "Vazgeç", lambda: self.bg(lambda: y.tool("cancel")))

    def _thumb(self, path):
        try:
            from PIL import Image, ImageTk
            with Image.open(path) as im:
                im = im.convert("RGB").resize((90, 160))
            ph = ImageTk.PhotoImage(im, master=self.win)
            self.photos.append(ph)
            return ph
        except Exception:  # noqa: BLE001
            return None

    def bg(self, fn) -> None:
        def run():
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("yayin ekrani islemi")
        threading.Thread(target=run, daemon=True).start()

    def edit(self, **kw) -> None:
        import yt_yayin as y
        self.bg(lambda: y.tool("edit", **kw))

    def save(self) -> None:
        p = self.pkg
        kw = {}
        if self.vars["title"].get().strip() != p["title"]:
            kw["title"] = self.vars["title"].get()
        t = self.txt.get("1.0", "end").strip()
        if t != p["text"]:
            kw["description"] = t
        if self.vars["tags"].get().split() != p["hashtags"]:
            kw["hashtags"] = self.vars["tags"].get()
        if PRIV[self.vars["priv"].get()] != p["privacy"]:
            kw["privacy"] = PRIV[self.vars["priv"].get()]
        if kw:
            self.edit(**kw)

    def dirty(self) -> bool:
        p = self.pkg
        return (self.vars["title"].get().strip() != p["title"] or self.txt.get("1.0", "end").strip() != p["text"] or self.vars["tags"].get().split() != p["hashtags"]
                or PRIV[self.vars["priv"].get()] != p["privacy"])

    def early(self) -> bool:
        """Ekran yeni acildi/degisti: kullanici henuz okumamis olabilir, tiklama sayilmaz."""
        return time.monotonic() - self.t_shown < ARM_S

    def go(self, kind: str) -> None:
        """1. adim: yalniz secim (YUKLEMEZ). Kaydedilmemis degisiklik varsa once o uygulanir ve ekran yeniden gosterilir."""
        if self.early():
            return
        if self.dirty():
            return self.save()
        self.arm = kind
        self.refresh()

    def disarm(self) -> None:
        self.arm = ""
        self.refresh()

    def final(self) -> None:
        """2. adim: ekranda adi yazan kanal/baslik/gorunurluk icin son onay. Islem, GORUNEN paketin parmak izine baglidir."""
        import yt_yayin as y
        if self.early() or not self.arm:
            return
        kind, shown, self.arm = self.arm, self.shown, ""
        log.info("yayin onayi dugmeyle verildi: %s (%d,%d)", kind, self.win.winfo_pointerx(), self.win.winfo_pointery())
        for b in self.buttons.values():
            b.configure(state="disabled")
        self.bg(lambda: y.click(kind, shown))


_open = None


def open_window(root) -> "YayinWindow":
    global _open
    try:
        if _open is not None and _open.win.winfo_exists():
            _open.refresh()
            _open.win.lift()
            return _open
    except tk.TclError:
        pass
    _open = YayinWindow(root)
    _open.win.lift()
    return _open
