"""Önceki (tkinter sade/atlas) ve yeni (mavi) arayüzün Python tarafı maliyeti + mini pencere + ses gecikmesi altyapısı ölçümü.
Ekran dışında gerçek jarvis.App (Xvfb/Windows). Sonuçları stdout'a yazar. Gerçek GPU/donanım ölçümü DEĞİLDİR."""
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

td = tempfile.mkdtemp(prefix="mavi_olcum_")
os.environ.update({"JARVIS_NEURAL_DIR": td + "/n", "JARVIS_MAVI_DIR": td + "/m", "JARVIS_SETTINGS_FILE": td + "/a.json",
                   "JARVIS_NEURAL_NO_BROWSER": "1", "JARVIS_NO_NEURAL": "1", "JARVIS_NO_WEATHER": "1", "JARVIS_NO_SOUND": "1",
                   "JARVIS_LOG_FILE": td + "/j.log", "JARVIS_COKLU": "1"})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import psutil  # noqa: E402

mode = sys.argv[1] if len(sys.argv) > 1 else "yeni"
if mode == "eski":
    os.environ["JARVIS_NO_MAVI"] = "1"
import tkinter as tk  # noqa: E402
import jarvis  # noqa: E402

orig = tk.Wm.wm_geometry
tk.Wm.wm_geometry = tk.Wm.geometry = lambda s, g=None: orig(s, g[:-4] + "+6000+0" if g and g.endswith("+0+0") else g)
app = jarvis.App()
tk.Wm.wm_geometry = tk.Wm.geometry = orig
app.root.geometry("1920x1080+6000+0")
app.root.update()
proc = psutil.Process()
if mode == "yeni":
    app._mavi.start()
    app.root.update()
ms, cpu = [], []
c0, t0 = sum(proc.cpu_times()[:2]), time.perf_counter()
for i in range(150):
    a = time.perf_counter()
    app._tick_body()
    app.root.update()
    ms.append((time.perf_counter() - a) * 1000)
    time.sleep(0.016)
wall = time.perf_counter() - t0
cpu_s = sum(proc.cpu_times()[:2]) - c0
print(f"[{mode}] tkinter ana döngü adımı: ort {statistics.mean(ms):.2f} ms, p95 {sorted(ms)[int(len(ms) * .95)]:.2f} ms; "
      f"süreç CPU {cpu_s / wall * 100:.0f}% (1 çekirdek); RSS {proc.memory_info().rss / 1e6:.0f} MB")
if mode == "yeni":
    from mavi import mini, ses_fx
    import numpy as np
    t = []
    for i in range(80):
        a = time.perf_counter()
        mini.render(168, i * .05, "thinking", .3, {"aktif": 1, "doluluk": .4}, 1.0, False)
        t.append((time.perf_counter() - a) * 1000)
    print(f"[yeni] mini çekirdek kare çizimi: ort {statistics.mean(t):.2f} ms (20 kare/sn ⇒ ≈{statistics.mean(t) * 20 / 10:.1f}% 1 çekirdek)")
    a = time.perf_counter(); y = ses_fx.chime(); b = time.perf_counter()
    print(f"[yeni] çing sentezi (numpy): {(b - a) * 1000:.2f} ms")
    app._mavi.stop()
app.root.destroy()
