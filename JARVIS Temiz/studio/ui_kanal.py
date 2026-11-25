"""YouTube kanal paneli (Studio'dan acilan pencere): baglan, yayinlar, yorumlar, kurulum. Ag isleri is parcaciginda; eksik metrik 'veri yok'."""
from __future__ import annotations

import io
import queue
import threading
import tkinter as tk
import urllib.parse
import urllib.request
import webbrowser
from tkinter import filedialog, messagebox

import yt_kanal as yk

BG, PANEL2, TEXT, DIM, CYAN, GOLD = "#03080c", "#0b1c24", "#e6f7fb", "#7f9aa3", "#5dddef", "#f2c14e"
F = "Segoe UI"
_WIN = None


def open_window(root, studio=None):
    global _WIN
    if _WIN is not None and _WIN.win.winfo_exists():
        _WIN.win.lift()
        return _WIN
    _WIN = KanalWindow(root, studio)
    return _WIN


def metric(v, name: str) -> str:
    return f"{v} {name}" if v is not None else f"{name}: veri yok"


class KanalWindow:
    def __init__(self, root, studio=None):
        self.win = w = tk.Toplevel(root)
        self.studio = studio
        self.q: queue.Queue = queue.Queue()
        self.imgs: list = []
        self.buttons: dict[str, tk.Button] = {}
        w.title("YouTube kanalım")
        w.geometry("860x760")
        w.configure(bg=BG)
        try:
            from panel import hud
            hud.decorate_window(w)
        except Exception:  # noqa: BLE001
            pass
        self.state = tk.StringVar(value="")
        self._lbl(w, "", 12, CYAN, textvariable=self.state, wraplength=820, justify="left").pack(anchor="w", padx=16, pady=(14, 4))
        r = tk.Frame(w, bg=BG)
        r.pack(fill="x", padx=16)
        self._btn(r, "connect", "YouTube Kanalını Bağla", self.connect)
        self._btn(r, "full", "Tam erişimle bağla", self.connect_full)
        self._btn(r, "secret", "client_secret.json seç…", self.secret)
        self._btn(r, "videos", "Yayınlar", lambda: self.job(lambda: yk.videos(12), self.show_videos))
        self._btn(r, "inv", "Envanter + taslaklar", lambda: self.job(self._inventory, self.show_text))
        self._btn(r, "best", "Bu ayın en iyisi", lambda: self.job(yk.best_text, self.show_text))
        self._btn(r, "ideas", "Bu hafta ne çekelim?", lambda: self.job(self._ideas, self.show_text))
        r = tk.Frame(w, bg=BG)
        r.pack(fill="x", padx=16, pady=4)
        self._btn(r, "studio", "YouTube Studio / topluluk gönderileri", self.open_studio)
        self._btn(r, "setup", "Kanal kurulumu", self.setup)
        self._btn(r, "off", "Bağlantıyı kes", lambda: (self.state.set(yk.disconnect())))
        c = tk.Canvas(w, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(w, command=c.yview)
        sb.pack(side="right", fill="y")
        c.pack(fill="both", expand=True, padx=12, pady=8)
        c.configure(yscrollcommand=sb.set)
        self.body = tk.Frame(c, bg=BG)
        c.create_window((0, 0), window=self.body, anchor="nw", width=810)
        self.body.bind("<Configure>", lambda _e: c.configure(scrollregion=c.bbox("all")))
        self.state.set(yk.status())
        self.poll()

    def _lbl(self, p, t, size=10, col=TEXT, **kw):
        kw.setdefault("bg", BG)
        return tk.Label(p, text=t, fg=col, font=(F, size), **kw)

    def _btn(self, p, key, t, cmd):
        b = tk.Button(p, text=t, command=cmd, bg=PANEL2, fg=CYAN, relief="flat", font=(F, 10), padx=10, pady=4, cursor="hand2")
        b.pack(side="left", padx=(0, 6))
        self.buttons[key] = b
        return b

    # ---- is parcacigi
    def job(self, fn, done):
        self.state.set("Okunuyor…")

        def work():
            try:
                res = fn()
            except Exception as exc:  # noqa: BLE001
                res = {"error": "Beklenmeyen hata: " + type(exc).__name__}
            self.q.put((done, res))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        if not self.win.winfo_exists():
            return
        try:
            while True:
                fn, res = self.q.get_nowait()
                fn(res)
        except queue.Empty:
            pass
        if yk._conn["state"] == "bekliyor":
            self.state.set(yk.status())
            self._waiting = True
        elif getattr(self, "_waiting", False):
            self._waiting = False
            self.state.set(yk.status())
        self.win.after(250, self.poll)

    def clear(self):
        for x in self.body.winfo_children():
            x.destroy()
        self.imgs.clear()
        self.state.set(yk.status())

    @staticmethod
    def _inventory():
        import yt_envanter
        return yt_envanter.text("hepsi")

    @staticmethod
    def _ideas():
        import yt_oneri
        return yt_oneri.text()

    def show_text(self, res):
        self.clear()
        t = res["error"] if isinstance(res, dict) else str(res)
        self._lbl(self.body, t.replace(" 2. ", "\n\n2. ").replace(" 3. ", "\n\n3. "), 11, wraplength=780, justify="left").pack(anchor="w", padx=8, pady=8)

    def show_videos(self, res):
        self.clear()
        if res.get("error"):
            return self.show_text(res)
        if not res["videos"]:
            return self.show_text("Kanalda henüz video yok.")
        for v in res["videos"]:
            fr = tk.Frame(self.body, bg=PANEL2)
            fr.pack(fill="x", pady=3)
            im = tk.Label(fr, bg=PANEL2, width=22)
            im.pack(side="left", padx=6, pady=6)
            self._thumb(v["thumb"], im)
            t = tk.Frame(fr, bg=PANEL2)
            t.pack(side="left", fill="x", expand=True)
            self._lbl(t, v["title"], 11, bg=PANEL2, wraplength=470, justify="left").pack(anchor="w")
            self._lbl(t, f"{v['published'][:10]} · görünürlük: {yk._priv(v['privacy'])} · {metric(v['views'], 'izlenme')} · {metric(v['likes'], 'beğeni')} · "
                         f"{metric(v['comments'], 'yorum')}", 9, DIM, bg=PANEL2, wraplength=470, justify="left").pack(anchor="w")
            tk.Button(fr, text="Yorumlar", command=lambda v=v: self.job(lambda: yk.comments(v["id"]), self.show_comments), bg=BG, fg=CYAN,
                      relief="flat").pack(side="right", padx=4)
            tk.Button(fr, text="Tutma", command=lambda v=v: self.job(lambda: yk.retention(v["id"]), self.show_retention), bg=BG, fg=CYAN,
                      relief="flat").pack(side="right", padx=4)

    def _thumb(self, url, label):
        h = (urllib.parse.urlparse(url or "").hostname or "")
        if not (url or "").startswith("https://") or not h.endswith(".ytimg.com"):
            return

        def load():
            try:
                with urllib.request.urlopen(url, timeout=10) as r:
                    return r.read(2_000_000)
            except Exception:  # noqa: BLE001
                return b""

        def put(data):
            if not data or not label.winfo_exists():
                return
            from PIL import Image, ImageTk
            im = Image.open(io.BytesIO(data)).convert("RGB").resize((160, 90))
            ph = ImageTk.PhotoImage(im)
            self.imgs.append(ph)
            label.configure(image=ph, width=160)
        threading.Thread(target=lambda: self.q.put((put, load())), daemon=True).start()

    def show_comments(self, res):
        self.clear()
        if res.get("error"):
            return self.show_text(res)
        yk._last_comments[:] = res["comments"]
        for i, c in enumerate(res["comments"], 1):
            self._lbl(self.body, f"{i}. {c['author']} · {c['at'][:10]} · {metric(c['likes'], 'beğeni')}\n{c['text']}", 10, wraplength=780,
                      justify="left").pack(anchor="w", padx=8, pady=4)
        if not res["comments"]:
            self._lbl(self.body, "Yorum yok.", 11).pack()

    def show_retention(self, res):
        self.clear()
        c = res.get("curve") or []
        if not c:
            return self.show_text(res if res.get("error") else "İzleyici tutma verisi yok.")
        cv = tk.Canvas(self.body, width=780, height=260, bg=PANEL2, highlightthickness=0)
        cv.pack(pady=8)
        mx = max(1.0, max(b for _a, b in c))
        cv.create_line(*[z for a, b in c for z in (10 + a * 760, 250 - b / mx * 230)], fill=CYAN, width=2)
        self._lbl(self.body, "Yatay: videonun ilerlemesi · dikey: izleyen oranı", 9, DIM).pack()

    # ---- baglanti / kurulum
    def secret(self):
        p = filedialog.askopenfilename(parent=self.win, filetypes=[("client_secret", "*.json")])
        if p:
            self.state.set(yk.import_client(p))

    def connect(self):
        if not yk.has_client() and messagebox.askyesno("YouTube", "Önce Google Cloud'da 'Masaüstü uygulaması' OAuth istemcisi gerekiyor. Sayfası açılsın mı?",
                                                       parent=self.win):
            webbrowser.open("https://console.cloud.google.com/apis/credentials")
        self.state.set(yk.connect("okuma"))             # once yalniz okuma; yukleme/cevap izni gerektiginde istenir

    def connect_full(self):
        if messagebox.askyesno("YouTube", "JARVIS kanalında yükleme, düzenleme, yorum ve ayar değişikliği yapabilsin mi? Google izni sen verirsin; her değişiklik ayrıca onay ister.",
                               parent=self.win):
            self.state.set(yk.connect("tam"))

    def open_studio(self):
        ch = yk._load().get("channel") or {}
        webbrowser.open(f"https://studio.youtube.com/channel/{ch['id']}" if ch.get("id") else "https://studio.youtube.com")

    def setup(self):
        import yt_kurulum as kur
        self.clear()
        cur = kur.load()
        vs = {}
        for k, t in (("name", "Kanal adı"), ("handle", "@kullanıcıadı"), ("tagline", "Banner sloganı"), ("description", "Açıklama")):
            self._lbl(self.body, t, 9, DIM).pack(anchor="w", padx=8)
            vs[k] = tk.StringVar(value=cur.get(k, ""))
            tk.Entry(self.body, textvariable=vs[k], bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", width=80).pack(anchor="w", padx=8, pady=(0, 6))
        self._lbl(self.body, "Kanalını anlat (konu, kime hitap ediyor, varsa ad) → gerisini JARVIS hazırlar", 9, DIM).pack(anchor="w", padx=8)
        brief = tk.Text(self.body, height=3, width=80, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief="flat", wrap="word", font=(F, 10))
        brief.pack(anchor="w", padx=8, pady=(0, 6))
        prev = tk.Label(self.body, bg=BG)

        def design():
            t = brief.get("1.0", "end").strip()
            if not t:
                return self.state.set("Önce kanalını birkaç cümleyle anlat.")

            def done(msg):
                self.setup()
                self.state.set(msg["error"] if isinstance(msg, dict) else msg)
            self.job(lambda: kur.tool(brief=t), done)

        def preview():
            try:
                k = kur.prepare(vs["name"].get(), vs["handle"].get(), vs["description"].get(), vs["tagline"].get(), kur.load().get("accent", ""))
            except ValueError as exc:
                return self.state.set(str(exc))
            from PIL import Image, ImageTk
            im = Image.open(k["banner"]).resize((768, 432))
            av = Image.open(k["avatar"]).resize((120, 120))
            im.paste(av, (10, 302))
            ph = ImageTk.PhotoImage(im)
            self.imgs.append(ph)
            prev.configure(image=ph)
            vs["handle"].set(k["handle"])
            self.state.set("Önizleme hazır; hiçbir şey uygulanmadı.")

        def apply():
            import onay
            msg = kur.apply(False)
            if not msg.startswith("ONAY"):
                return self.state.set(msg)
            onay._pending = None                             # sesli onay degil: bu penceredeki kutu onaydir
            if messagebox.askyesno("Kanala uygula", msg.split("sor: ", 1)[1].split(" Kullanıcı 'evet'")[0], parent=self.win):
                self.job(lambda: kur.apply(True), lambda m: self.state.set(m if isinstance(m, str) else m["error"]))
        r = tk.Frame(self.body, bg=BG)
        r.pack(anchor="w", padx=8)
        self._btn(r, "design", "Anlatımdan hazırla", design)
        self._btn(r, "preview", "Önizle", preview)
        self._btn(r, "apply", "Açıklama + banner uygula (onayla)", apply)
        self._btn(r, "page", "Ad / profil: resmi ekran", lambda: self.job(kur.studio_url, lambda u: webbrowser.open(u) if isinstance(u, str) else None))
        self._btn(r, "new", "Yeni kanal oluştur", lambda: self.job(kur.create, lambda m: self.state.set(m if isinstance(m, str) else m["error"])))
        prev.pack(anchor="w", padx=8, pady=8)
        if cur.get("name"):
            preview()
