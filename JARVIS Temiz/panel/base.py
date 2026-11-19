"""Modul taban sinifi. Her modul: build() ile kendi sayfasini kurar, butonlarini self.button() ile kaydeder
(testler butonlari anahtarlariyla bulup cagirabilir), uzun isleri self.run() ile arka planda calistirir."""
from __future__ import annotations

import logging
import tkinter as tk
from typing import Callable, Optional

from . import hud, kit
from .tasks import TASKS, Task
from .theme import BAD, DIM, PANEL, WHITE

log = logging.getLogger("jarvis.panel")

NA_TEXT = "Henüz kullanılamıyor"


class Module:
    ID = ""
    TITLE = ""
    SHORT = ""              # menude gosterilecek kisa baslik (bos ise TITLE)
    ICON = "•"
    DESC = ""
    AVAILABLE = True            # False: modul tamamen devre disi ("Henüz kullanılamıyor")
    NA_REASON = NA_TEXT
    TOOLS: tuple = ()           # ilgili Gemini arac adlari (Modul Yoneticisi icin)
    PY_MODULES: tuple = ()      # gereken python modulleri (durum gostergesi icin)

    def __init__(self, panel) -> None:
        self.panel = panel
        self.app = panel.app
        self.root = panel.root
        self.frame: Optional[tk.Frame] = None
        self.buttons: dict[str, tk.Button] = {}
        self.na_buttons: dict[str, tk.Button] = {}
        self.tasks: dict[str, Task] = {}
        self.built = False
        self.error = ""          # build/tick hatasi (durum: err)

    # ---- yasam dongusu (alt siniflar ezer)
    def build(self, parent: tk.Frame) -> None:
        raise NotImplementedError

    def on_show(self) -> None:
        pass

    def on_hide(self) -> None:
        pass

    def tick(self) -> None:
        pass

    def status(self) -> tuple[str, str]:
        """(durum, kisa metin): ok | busy | off | na | err | warn. UCUZ olmali (ag cagrisi yok)."""
        return ("ok", "Hazır")

    # ---- panel tarafindan cagrilir
    def ensure_built(self, parent: tk.Frame) -> None:
        if self.built:
            return
        self.frame = tk.Frame(parent, bg=PANEL)
        try:
            if not self.AVAILABLE:
                self._build_na(self.frame)
            else:
                self.build(self.frame)
            self.built = True
        except Exception as exc:  # noqa: BLE001
            log.exception("modul kurulamadi: %s", self.ID)
            self.error = kit.friendly_error(exc)
            for w in self.frame.winfo_children():
                w.destroy()
            kit.lbl(self.frame, "Bu panel açılamadı", 13, BAD, True).pack(anchor="w", padx=16, pady=(20, 4))
            kit.lbl(self.frame, self.error, 10, WHITE, wraplength=420, justify="left").pack(anchor="w", padx=16)
            self.built = True

    def _build_na(self, f: tk.Frame) -> None:
        kit.lbl(f, self.NA_REASON, 16, DIM, True).pack(anchor="w", padx=16, pady=(24, 6))
        kit.lbl(f, self.DESC or "Bu modül henüz geliştirilmedi.", 10, DIM, wraplength=420, justify="left").pack(
            anchor="w", padx=16)

    # ---- yardimcilar
    def button(self, parent, key: str, text: str, cmd: Callable, kind: str = "normal", pack: bool = True,
               **packkw) -> tk.Button:
        """Buton olusturur ve anahtariyla kaydeder (testler self.buttons[key].invoke() ile cagirir)."""
        b = kit.btn(parent, text, cmd, kind)
        self.buttons[key] = b
        if pack:
            b.pack(**({"side": "left", "padx": (0, 6)} | packkw))
        return b

    def disabled_button(self, parent, key: str, text: str, **pack) -> tk.Button:
        """Henuz gelistirilmemis ozellik: devre disi, uzerinde 'Henüz kullanılamıyor' yazar."""
        b = kit.btn(parent, f"{text} · {NA_TEXT}", lambda: None, "ghost", enabled=False)
        self.na_buttons[key] = b
        b.pack(**({"side": "left", "padx": (0, 6)} | pack))
        return b

    def run(self, key: str, label: str, fn: Callable[[Task], object], on_ok: Optional[Callable] = None,
            on_err: Optional[Callable] = None, cancelable: bool = False, say_start: bool = True) -> Optional[Task]:
        """Uzun isi arka planda calistirir: dugme kilitlenir, durum 'Çalışıyor' olur, bitince sonuc/hata gosterilir."""
        if key in self.tasks and self.tasks[key].state == "running":
            self.say("Bu işlem zaten çalışıyor.", "warn")
            return None
        btn_ = self.buttons.get(key)
        if btn_ is not None and not cancelable:
            kit.set_enabled(btn_, False)
        if say_start:
            self.say(f"{label}…", "info")
        if self.ID in ("research", "screen", "shorts"):
            hud.sfx("scan")                                    # tarama efekti (gercek bir tarama/analiz basladiginda)

        def ok(res) -> None:
            self._finish(key, btn_)
            if on_ok:
                on_ok(res)

        def err(msg: str, exc) -> None:
            self._finish(key, btn_)
            if exc is None:
                self.say("İşlem iptal edildi.", "warn")
            else:
                self.say(msg, "err")
            if on_err:
                on_err(msg, exc)

        t = TASKS.submit(self.ID, label, fn, ok, err, cancelable=cancelable)
        self.tasks[key] = t
        self.panel.touch()
        return t

    def _finish(self, key: str, btn_) -> None:
        if btn_ is not None:
            try:
                kit.set_enabled(btn_, True)
            except tk.TclError:
                pass
        self.panel.touch()

    def cancel(self, key: str) -> bool:
        t = self.tasks.get(key)
        return bool(t and TASKS.cancel(t))

    def is_busy(self) -> bool:
        return any(t.state == "running" for t in self.tasks.values())

    def say(self, msg: str, kind: str = "info") -> None:
        self.panel.message(self, msg, kind)

    def ask(self, title: str, msg: str, danger: bool = True) -> bool:
        return kit.confirm_dialog(self.root, title, msg, danger)

    def invoke(self, key: str) -> None:
        """Testler/otomasyon icin: dugmeyi tiklamis gibi calistirir."""
        self.buttons[key].invoke()

    def module_ok(self, *names: str) -> bool:
        import importlib
        for n in names:
            try:
                importlib.import_module(n)
            except Exception:  # noqa: BLE001
                return False
        return True
