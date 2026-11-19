"""Sistem Performansi: CPU / RAM / GPU / disk, JARVIS modul durumlari, arac istatistikleri, hata kayitlari."""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path

from . import kit, viz
from .base import Module
from .m_home import tk_row
from .theme import BAD, CYAN, DIM, GOOD, PANEL2, STATUS_COLORS, WARN, WHITE

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
LOG_FILE = Path(os.environ.get("JARVIS_LOG_FILE") or (APP_DIR / "jarvis.log"))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def read_gpu() -> dict | None:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6,
                           creationflags=NO_WINDOW)
        n, u, mu, mt, t = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        return {"name": n, "util": float(u), "mem_used": float(mu), "mem_total": float(mt), "temp": float(t)}
    except Exception:  # noqa: BLE001
        return None


def error_lines(path: Path = LOG_FILE, n: int = 14) -> list[str]:
    """jarvis.log'dan son hata/uyari satirlari."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 200_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    keep = [ln for ln in lines if re.search(r"\b(ERROR|CRITICAL|Traceback|WARNING)\b|Error:|Exception", ln)]
    return keep[-n:]


class SystemModule(Module):
    ID, TITLE, ICON = "system", "Sistem Performansı", "📈"
    DESC = "CPU, RAM, GPU ve disk kullanımı; JARVIS modüllerinin durumu; araç istatistikleri; hata kayıtları."
    PY_MODULES = ("psutil",)

    def status(self):
        try:
            import psutil
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
        except Exception:  # noqa: BLE001
            return ("na", "psutil yok")
        if cpu > 90 or ram > 92:
            return ("warn", f"CPU %{cpu:.0f} · RAM %{ram:.0f}")
        return ("ok", f"CPU %{cpu:.0f} · RAM %{ram:.0f}")

    def build(self, f):
        import psutil
        self.psutil = psutil
        self.gpu = None
        self._gpu_t = 0.0
        self._gpu_busy = False
        sc = kit.Scrolled(f)
        sc.pack(fill="both", expand=True)
        body = sc.inner
        c = kit.card(body, "Kullanım")
        c.pack(fill="x", padx=12, pady=(10, 6))
        self.bars: dict[str, tuple] = {}
        for key, title in (("cpu", "CPU"), ("ram", "RAM"), ("gpu", "GPU"), ("vram", "GPU belleği"), ("disk", "Disk (C:)")):
            r = tk_row(c)
            kit.lbl(r, title, 9, WHITE, bg=PANEL2, width=11, anchor="w").pack(side="left")
            pb = viz.LiveBar(r)
            pb.pack(side="left", fill="x", expand=True, padx=6)
            lab = kit.lbl(r, "-", 9, DIM, bg=PANEL2, width=18, anchor="e")
            lab.pack(side="right")
            self.bars[key] = (pb, lab)
        r = tk_row(c)
        self.button(r, "refresh", "Yenile", self.refresh_all)
        self.button(r, "open_log", "Günlüğü aç", self.open_log)

        c = kit.card(body, "JARVIS modül durumları")
        c.pack(fill="x", padx=12, pady=6)
        fr, self.tv_mod = kit.tree(c, [("mod", "Modül", 150), ("durum", "Durum", 70), ("not", "Not", 150)], height=7)
        fr.pack(fill="x", padx=10, pady=(0, 8))

        c = kit.card(body, "Araç istatistikleri")
        c.pack(fill="x", padx=12, pady=6)
        fr, self.tv_tool = kit.tree(c, [("arac", "Araç", 130), ("n", "Çağrı", 50), ("ms", "Ort. ms", 60), ("hata", "Hata", 50)],
                                    height=5)
        fr.pack(fill="x", padx=10, pady=(0, 8))

        c = kit.card(body, "Hata kayıtları (son)")
        c.pack(fill="x", padx=12, pady=(6, 12))
        box, self.t_err = kit.text_box(c, 8, mono=True)
        box.pack(fill="x", padx=10, pady=(0, 8))
        self.refresh_all()

    def _gpu_async(self):
        if self._gpu_busy:
            return
        self._gpu_busy = True

        def work():
            self.gpu = read_gpu()
            self._gpu_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _set_bar(self, key: str, pct: float, text: str):
        pb, lab = self.bars[key]
        pb["value"] = pct
        lab.configure(text=text, fg=BAD if pct > 90 else WARN if pct > 75 else DIM)

    def refresh_usage(self):
        ps = self.psutil
        self._set_bar("cpu", ps.cpu_percent(interval=None), f"%{ps.cpu_percent(interval=None):.0f}")
        vm = ps.virtual_memory()
        self._set_bar("ram", vm.percent, f"%{vm.percent:.0f} ({vm.used / 1e9:.1f}/{vm.total / 1e9:.1f} GB)")
        try:
            du = ps.disk_usage("C:\\")
            self._set_bar("disk", du.percent, f"%{du.percent:.0f} ({du.free / 1e9:.0f} GB boş)")
        except Exception:  # noqa: BLE001
            self._set_bar("disk", 0, "-")
        g = self.gpu
        if g:
            self._set_bar("gpu", g["util"], f"%{g['util']:.0f} · {g['temp']:.0f}°C")
            self._set_bar("vram", 100 * g["mem_used"] / g["mem_total"], f"{g['mem_used']:.0f}/{g['mem_total']:.0f} MB")
        else:
            self._set_bar("gpu", 0, "NVIDIA yok / okunamadı")
            self._set_bar("vram", 0, "-")

    def refresh_modules(self):
        self.tv_mod.delete(*self.tv_mod.get_children())
        for m in self.panel.modules:
            st, text = self.panel.statuses.get(m.ID, ("off", ""))
            self.tv_mod.insert("", "end", values=(f"{m.ICON} {m.TITLE}", {"ok": "Hazır", "busy": "Çalışıyor", "off": "Kapalı",
                                                                       "na": "Kullanılamıyor", "err": "Hata", "warn": "Dikkat"}
                                                  .get(st, st), text))

    def refresh_tools(self):
        self.tv_tool.delete(*self.tv_tool.get_children())
        try:
            import router
            st = router.stats()
        except Exception:  # noqa: BLE001
            st = {}
        for name, v in sorted(st.items(), key=lambda kv: -kv[1]["n"])[:20]:
            self.tv_tool.insert("", "end", values=(name, v["n"], v["avg_ms"], v["err"]))

    def refresh_errors(self):
        lines = error_lines()
        kit.set_text(self.t_err, "\n".join(ln[:240] for ln in lines) or "Hata kaydı yok. 🎉")

    def refresh_all(self):
        self._gpu_async()
        self.refresh_usage()
        self.refresh_modules()
        self.refresh_tools()
        self.refresh_errors()
        self.say("Güncellendi.", "info")

    def open_log(self):
        if LOG_FILE.is_file():
            os.startfile(str(LOG_FILE))  # type: ignore[attr-defined]
        else:
            self.say("Günlük dosyası henüz yok.", "warn")

    def tick(self):
        if not self.built:
            return
        if time.time() - self._gpu_t > 3:                 # GPU sorgusu yalniz panel acikken, 3 sn'de bir
            self._gpu_t = time.time()
            self._gpu_async()
        self.refresh_usage()
        if int(time.time()) % 6 == 0:                      # agir olmayanlar daha seyrek
            self.refresh_modules()
            self.refresh_tools()
            self.refresh_errors()
