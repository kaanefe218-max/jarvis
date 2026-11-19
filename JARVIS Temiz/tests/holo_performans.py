"""Elle calistir: python tests\\holo_performans.py [JARVIS_klasoru]  (varsayilan: bu klasor)
Ekran disinda acilan gercek pencerede ana ekran cizim suresi (ms/kare) ve panel acilis animasyonunun gercek kare hizini olcer.
Eski surumle karsilastirmak icin: git archive ile cikarilmis eski klasoru arguman ver."""
import os
import statistics
import sys
import tempfile
import time

ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
TMP = tempfile.mkdtemp(prefix="jarvis_perf_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
             ("JARVIS_SETTINGS_FILE", "a.json"), ("JARVIS_PANEL_STATE", "panel.json"), ("JARVIS_LOG_FILE", "j.log")):
    os.environ[k] = os.path.join(TMP, v)
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ["JARVIS_COKLU"] = "1"
import tkinter as tk  # noqa: E402

orig = tk.Wm.wm_geometry


def geo(self, g=None):
    if g and g.endswith("+0+0"):
        g = g[:-4] + "+6000+0"
    return orig(self, g)


tk.Wm.wm_geometry = tk.Wm.geometry = geo
import jarvis  # noqa: E402

app = jarvis.App()
app.root.geometry("1900x1000+6000+0")
app.root.update()
app._boot_done_at = time.monotonic() - 99
for k in app._boot:
    app._boot[k] = True
try:
    from panel import hud
except Exception:  # noqa: BLE001
    hud = None


def bench(label, n=150):
    ts = []
    for i in range(n):
        t0 = time.perf_counter()
        app.draw()
        app.root.update_idletasks()
        ts.append((time.perf_counter() - t0) * 1000)
    ts = ts[10:]
    print(f"{label:28s} ort {statistics.mean(ts):6.1f} ms   p95 {sorted(ts)[int(len(ts) * .95)]:6.1f} ms   "
          f"(={1000 / statistics.mean(ts):5.1f} kare/sn tavan)", flush=True)


if hud is None:
    bench("ESKI surum ana ekran")
else:
    for lvl, name in ((2, "YENI yuksek"), (1, "YENI orta"), (0, "YENI dusuk")):
        hud.FX.forced = lvl
        bench(f"{name} ana ekran")
    # panel acilis animasyonu: gercek kare hizi
    hud.FX.forced = 2
    os.environ.pop("JARVIS_NO_ANIM", None)
    frames = []
    orig_redraw = app.panel.host.redraw

    def counting():
        frames.append(time.perf_counter())
        orig_redraw()
    app.panel.host.redraw = counting
    app.panel.show("memory")
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 0.7:
        app.root.update()
    anim_frames = [f for f in frames if f - t0 < 0.4]
    print(f"acilis animasyonu: {len(anim_frames)} kare / 0.4 sn  (~{len(anim_frames) / 0.4:.0f} kare/sn)", flush=True)
    app.panel.hide_host()
app.root.destroy()
