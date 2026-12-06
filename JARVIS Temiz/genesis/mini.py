"""Mini masaüstü çekirdeği: sağ altta çerçevesiz, GERÇEK saydam (Windows `-transparentcolor`) küçük pencere.

* Ana pencere simge durumundayken (ya da menüden) açılır; çift tıklama ana ekrana döndürür, sürükleyerek taşınır.
* Sağ tık menüsü: Ana ekran / Kapat. Esc ve Alt+F4 JARVIS'i kapatır (2026-12-03: mini kipte kapatma yolu yoktu;
  Alt+F4 yalnız mini'yi yok edip JARVIS'i görünmez + mikrofon açık bırakıyordu).
* "Hep üstte" ayarlı (`genesis_mini_topmost`). Çizim tkinter tuvalinde, öğeler yeniden kullanılır (her karede yeni öğe
  oluşturulmaz): ~240 nokta + tek çember, 15 kare/sn (konuşurken 25) → çok düşük CPU. Ses kodu/Gemini'ye dokunmaz.
* Renk/hareket yalnız gerçek durumdan (ana ekranla aynı `durum.Builder` çıktısı): konuşurken genlik, hata kırmızı...
"""
from __future__ import annotations

import logging
import math
import time

log = logging.getLogger("jarvis.genesis.mini")

KEY = "#010203"            # saydam renk anahtarı (bu renk pencerede görünmez)
SIZE = 190
N = 240
COLORS = {"hata": (255, 64, 95), "basari": (48, 255, 165), "uyku": (0, 70, 140)}
BLUE, NEON, ICE = (10,140,255), (25,216,255), (158,243,255)   # film JARVIS'i: elektrik mavisi neon
RING = (40,222,255)                                                        # neon camgöbeği halka


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c)


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


class Mini:
    def __init__(self, app, state_fn, on_restore, on_quit=None) -> None:
        self.app = app
        self.state_fn = state_fn          # → son durum sözlüğü (cekirdek, ses, halka...)
        self.on_restore = on_restore
        self.on_quit = on_quit or app.quit
        self.win = None
        self.menu = None
        self.cv = None
        self.dots = []
        self.ring = None
        self.arc = None
        self._job = None
        self._spin = 0.0
        self._last = time.monotonic()
        self._drag = None
        self._fills = [None] * N
        self._asleep = False
        # Fibonacci küresi (sabit yönler)
        self.pts = []
        g = math.pi * (3 - math.sqrt(5))
        for i in range(N):
            y = 1 - 2 * (i + 0.5) / N
            r = math.sqrt(1 - y * y)
            self.pts.append((math.cos(g * i) * r, y, math.sin(g * i) * r))

    def is_open(self) -> bool:
        if self.win is not None:
            try:
                if not self.win.winfo_exists():      # dışarıdan yok edildi
                    self.close()
            except Exception:  # noqa: BLE001
                self.close()
        return self.win is not None

    def open(self, topmost: bool = True) -> None:
        if self.win is not None:
            return
        tk = self.app.tk
        w = tk.Toplevel(self.app.root)
        w.overrideredirect(True)
        w.configure(bg=KEY)
        try:
            w.attributes("-transparentcolor", KEY)
            w.attributes("-topmost", bool(topmost))
        except Exception:  # noqa: BLE001
            log.debug("saydamlik desteklenmiyor", exc_info=True)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"{SIZE}x{SIZE}+{sw - SIZE - 24}+{sh - SIZE - 64}")
        cv = tk.Canvas(w, width=SIZE, height=SIZE, bg=KEY, highlightthickness=0, bd=0)
        cv.pack()
        c = SIZE / 2
        rr = SIZE * 0.44
        self.ring = cv.create_oval(c - rr, c - rr, c + rr, c + rr, outline=_hex(RING), width=1.4)
        self.arc = cv.create_arc(c - rr, c - rr, c + rr, c + rr, start=90, extent=0, style="arc",
                                 outline=_hex(ICE), width=2.6, state="hidden")
        self.dots = [cv.create_rectangle(0, 0, 1, 1, outline="", fill=_hex(BLUE)) for _ in range(N)]
        cv.bind("<Double-Button-1>", lambda _e: self.on_restore())
        cv.bind("<ButtonPress-1>", self._press)
        cv.bind("<B1-Motion>", self._move)
        menu = tk.Menu(w, tearoff=0)
        menu.add_command(label="Ana ekran", command=lambda: self.on_restore())
        menu.add_command(label="Kapat", command=lambda: self.on_quit())
        cv.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        w.bind("<Escape>", lambda _e: self.on_quit())
        w.protocol("WM_DELETE_WINDOW", lambda: self.on_quit())
        self.menu = menu
        self.win, self.cv = w, cv
        self._fills, self._asleep = [None] * N, False
        self._last = time.monotonic()
        self._frame()
        log.info("mini cekirdek acildi")

    def close(self) -> None:
        if self._job is not None:
            try:
                self.app.root.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:  # noqa: BLE001
                pass
        self.win, self.cv, self.dots, self.menu = None, None, [], None

    def set_topmost(self, on: bool) -> None:
        if self.win is not None:
            try:
                self.win.attributes("-topmost", bool(on))
            except Exception:  # noqa: BLE001
                pass

    def _press(self, e) -> None:
        try:                              # tıklanınca klavye odağı mini'de olsun (Esc = kapat)
            self.win.focus_force()
        except Exception:  # noqa: BLE001
            pass
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _move(self, e) -> None:
        if self._drag is not None:
            self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _frame(self) -> None:
        self._job = None
        if self.win is None:
            return
        try:
            self.draw()
        except Exception:  # noqa: BLE001
            log.exception("mini cekirdek cizimi")
        d = self.state_fn() or {}
        busy = d.get("cekirdek") in ("konusma", "dusunme", "derin", "gorev")
        self._job = self.app.root.after(40 if busy else 66, self._frame)

    def draw(self) -> None:
        d = self.state_fn() or {}
        now = time.monotonic()
        dt, self._last = min(0.1, now - self._last), now
        st = d.get("cekirdek", "bekleme")
        amp = float(d.get("ses") or 0.0)
        self._spin += dt * {"dusunme": 0.5, "derin": 0.7, "gorev": 0.45, "konusma": 0.25}.get(st, 0.15)
        base = COLORS.get(st)
        c, R = SIZE / 2, SIZE * 0.30 * (1 + 0.07 * amp)
        ca, sa = math.cos(self._spin), math.sin(self._spin)
        sleeping = st == "uyku"
        cv = self.cv
        if sleeping:
            if not self._asleep:
                for dot in self.dots:
                    cv.itemconfigure(dot, state="hidden")
                self._fills = [None] * N
                self._asleep = True
        elif self._asleep:
            for dot in self.dots:
                cv.itemconfigure(dot, state="normal")
            self._asleep = False
        for i, (x, y, z) in enumerate(self.pts):
            if sleeping:
                break
            xr, zr = x * ca + z * sa, -x * sa + z * ca
            k = 1 + (0.10 * amp * math.sin(y * 6 + now * 5) if st == "konusma" else 0)
            px, py = c + xr * R * k, c - y * R * k
            front = (zr + 1) / 2
            col = base or _mix(_mix(BLUE, NEON, front), ICE, front ** 3 * 0.6)
            col = _mix((1, 2, 3), col, 0.25 + 0.75 * front ** 1.5)
            s = 1.6 if front > 0.6 else 1.0
            cv.coords(self.dots[i], px, py, px + s, py + s)
            fill = _hex(tuple(int(v) & 0xF8 for v in col))      # nicemleme: renk değişmedikçe tk çağrısı yok
            if fill != self._fills[i]:
                self._fills[i] = fill
                cv.itemconfigure(self.dots[i], fill=fill)
        ring_col = base or RING
        cv.itemconfigure(self.ring, outline=_hex(ring_col))
        h = d.get("halka") or {}
        if h.get("aktif") and h.get("deger") is not None:
            cv.itemconfigure(self.arc, state="normal", start=90, extent=-360 * max(0.0, min(1.0, float(h["deger"]))))
        elif h.get("aktif"):
            cv.itemconfigure(self.arc, state="normal", start=90 - (now * 160) % 360, extent=-48)
        else:
            cv.itemconfigure(self.arc, state="hidden")
