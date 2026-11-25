"""Studio basligindaki kanal seridi: aktif kanalin profil gorseli + adi, kanal degistirme menusu. Ag isi arka planda; hata Studio'yu etkilemez."""
from __future__ import annotations

import logging
import threading
import time
import tkinter as tk

log = logging.getLogger("jarvis.studio.ui")
SIZE = 34


def avatar_photo(path, size: int = SIZE):
    """Yuvarlak profil gorseli (PhotoImage) ya da None."""
    try:
        from PIL import Image, ImageDraw, ImageTk
        with Image.open(path) as im:
            im = im.convert("RGB").resize((size, size))
        m = Image.new("L", (size, size), 0)
        ImageDraw.Draw(m).ellipse((0, 0, size - 1, size - 1), fill=255)
        bg = Image.new("RGB", (size, size), "#05090d")
        bg.paste(im, mask=m)
        return ImageTk.PhotoImage(bg)
    except Exception:  # noqa: BLE001
        return None


class ChannelBar:
    def __init__(self, win, parent, studio, label, button) -> None:
        self.win, self.studio = win, studio
        self.fr = tk.Frame(parent, bg="#05090d")
        self.fr.pack(side="left", padx=(18, 0))
        self.pic = tk.Label(self.fr, bg="#05090d")
        self.pic.pack(side="left")
        self.name = tk.StringVar(value="")
        label(self.fr, "", 12, "#e5eef5", True, bg="#05090d", textvariable=self.name).pack(side="left", padx=8)
        self.btn = button(self.fr, "Kanal ▾", self.menu)
        self.btn.pack(side="left")
        self.photo, self.key, self.t = None, None, 0.0
        self.tried: set[str] = set()
        self.refresh()

    def refresh(self) -> None:
        """_poll'dan cagrilir; saniyede bir bakar."""
        if time.monotonic() - self.t < 1.0:
            return
        self.t = time.monotonic()
        try:
            import proje
            cid = proje.active()
            if cid != self.studio.pid and not self.studio.busy:
                self.studio.restore_project()
            d = proje.get(cid) if cid else {}
            f = proje.folder(cid) / "gorseller" / "profil.jpg" if cid else None
            key = (cid, d.get("title"), f.stat().st_mtime if f and f.is_file() else 0)
            if key == self.key:
                return
            self.key = key
            self.name.set(d.get("title") or "Kanal bağlı değil")
            self.photo = avatar_photo(f) if f and f.is_file() else None
            self.pic.configure(image=self.photo or "")
            if cid and not self.photo and d.get("avatar") and cid not in self.tried:
                self.tried.add(cid)
                threading.Thread(target=self._fetch, args=(cid, d["avatar"]), daemon=True).start()
        except Exception:  # noqa: BLE001
            log.exception("kanal seridi")

    @staticmethod
    def _fetch(cid: str, url: str) -> None:
        try:
            import proje
            import yt_envanter
            jpeg, _why = yt_envanter.download(url)
            if jpeg:
                (proje.sub(cid, "gorseller") / "profil.jpg").write_bytes(jpeg)
        except Exception as exc:  # noqa: BLE001
            log.info("profil gorseli alinamadi: %s", type(exc).__name__)

    def menu(self) -> None:
        import proje
        m = tk.Menu(self.win, tearoff=0)
        act = proje.active()
        for p in proje.all_projects():
            m.add_command(label=("● " if p["id"] == act else "   ") + p["title"] + ("" if p["connected"] else "  (bağlantı yok)"),
                          command=lambda c=p["id"]: self.pick(c))
        m.add_separator()
        m.add_command(label="Proje klasörünü aç", command=lambda: proje.tool("folder"))
        m.add_command(label="Yeni kanal bağla…", command=self.connect)
        m.tk_popup(self.btn.winfo_rootx(), self.btn.winfo_rooty() + self.btn.winfo_height())

    def pick(self, cid: str) -> None:
        import proje
        self.studio.notify(proje.switch(cid))
        self.t = 0.0
        self.refresh()

    def connect(self) -> None:
        from tkinter import messagebox
        import yt_kanal as yk
        if messagebox.askyesno("YouTube", "Yeni kanal tam yetkiyle bağlansın mı? Google ekranında kanalı sen seçip onaylarsın; diğer kanalların bağlı kalır.", parent=self.win):
            self.studio.notify(yk.connect("tam"))
