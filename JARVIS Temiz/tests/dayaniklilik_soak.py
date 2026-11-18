"""Uzun sure calisma (soak) olcumu: gercek arayuzu ekran disinda acip binlerce kare cizer, durum/mesaj olaylari yagdirir;
bellek (RSS), is parcacigi sayisi, tuval ogesi ve liste boyutlarinin SINIRSIZ BUYUMEDIGINI dogrular.
Elle calistir: python tests\\dayaniklilik_soak.py [kare_sayisi]   (varsayilan 4000, ~1-2 dk)"""
import gc
import os
import sys
import tempfile
import threading
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
TMP = tempfile.mkdtemp(prefix="jarvis_soak_")
for k, v in (("JARVIS_BELLEK_DB", "b.db"), ("JARVIS_PERF_FILE", "p.jsonl"), ("JARVIS_PCLOG_FILE", "l.jsonl"),
             ("JARVIS_SETTINGS_FILE", "a.json"), ("JARVIS_PANEL_STATE", "panel.json"), ("JARVIS_LOG_FILE", "j.log")):
    os.environ[k] = os.path.join(TMP, v)
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ["JARVIS_COKLU"] = "1"

import psutil  # noqa: E402
import jarvis  # noqa: E402

orig = tk.Wm.wm_geometry


def geo(self, g=None):
    if g and g.endswith("+0+0"):
        g = g[:-4] + "+6000+0"
    return orig(self, g)


tk.Wm.wm_geometry = tk.Wm.geometry = geo

N = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
app = jarvis.App()
app.root.update()
proc = psutil.Process()
statuses = ["DİNLİYOR", "DÜŞÜNÜYOR", "KONUŞUYOR", "DİNLİYOR"]
rows = []
t0 = time.time()
for i in range(1, N + 1):
    if i % 7 == 0:
        app.events.put(("status", statuses[(i // 7) % 4]))
    if i % 11 == 0:
        app.events.put(("text", ("user" if i % 2 else "jarvis", f"deneme mesajı {i} " + "x" * 40)))
    if i % 50 == 0:
        app.events.put(("turn_end", None))
    app.tick()
    app.root.update_idletasks()
    if i % (N // 8) == 0:
        gc.collect()
        rows.append((i, proc.memory_info().rss / 1e6, threading.active_count(), len(app.canvas.find_all()),
                     len(app.lines), len(app.history)))
print(f"{N} kare, {time.time() - t0:.0f} sn")
print("kare      RSS(MB)  parcacik  tuval_ogesi  satir  gecmis")
for r in rows:
    print(f"{r[0]:6d}  {r[1]:8.1f}  {r[2]:8d}  {r[3]:11d}  {r[4]:5d}  {r[5]:6d}")
first, last = rows[1], rows[-1]              # ilk olcum (isinma) sonrasini karsilastir
bad = []
if last[1] - first[1] > 40:
    bad.append(f"bellek {last[1] - first[1]:.0f} MB artti")
if last[2] > first[2] + 2:
    bad.append("is parcacigi sayisi artiyor")
if last[3] > first[3] * 1.5 + 20:
    bad.append("tuval ogesi artiyor")
if last[4] > 2000 or last[5] > 600:
    bad.append("liste sinirsiz buyuyor")
print("SONUC:", "SORUN: " + "; ".join(bad) if bad else "OK (sinirsiz buyume yok)")
try:
    app.root.destroy()
except tk.TclError:
    pass
sys.exit(1 if bad else 0)
