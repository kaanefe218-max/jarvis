"""Cevrimdisi performans olcumu: yeni modullerin maliyeti. Sonuc %APPDATA%\\JARVIS Temiz\\performans_olcum.json'a yazilir.

Kullanim: python tests/performans_olcumu.py [eski_surum_klasoru]
(eski_surum_klasoru verilirse arac sayisi/boyut/import suresi karsilastirilir)
"""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = sys.argv[1] if len(sys.argv) > 1 else None
_d = tempfile.mkdtemp()
os.environ["JARVIS_BELLEK_DB"] = os.path.join(_d, "b.db")
os.environ.setdefault("JARVIS_LOG_FILE", os.path.join(_d, "j.log"))
os.environ["JARVIS_BELLEK_NO_WORKER"] = "1"
os.environ["JARVIS_PERF_FILE"] = os.path.join(_d, "p.jsonl")
os.environ["JARVIS_PCLOG_FILE"] = os.path.join(_d, "l.jsonl")
sys.path.insert(0, ROOT)

SNIP = ("import sys, time, json, os\nos.environ['JARVIS_BELLEK_NO_WORKER']='1'\nsys.path.insert(0, sys.argv[1])\n"
        "t=time.perf_counter()\nimport araclar\ndt=time.perf_counter()-t\n"
        "print(json.dumps({'import_s': round(dt,3), 'arac': len(araclar.DECLARATIONS), "
        "'json_karakter': len(json.dumps(araclar.DECLARATIONS, ensure_ascii=False))}))")


def import_cost(path):
    runs = []
    for _ in range(3):
        p = subprocess.run([sys.executable, "-c", SNIP, path], capture_output=True, text=True, timeout=120)
        runs.append(json.loads(p.stdout.strip().splitlines()[-1]))
    return {"import_s_medyan": statistics.median(r["import_s"] for r in runs), "arac": runs[0]["arac"],
            "json_karakter": runs[0]["json_karakter"]}


def timeit(fn, n=200):
    t = time.perf_counter()
    for _ in range(n):
        fn()
    return round((time.perf_counter() - t) / n * 1000, 3)


res = {"tarih": time.strftime("%Y-%m-%d %H:%M"), "yeni": import_cost(ROOT)}
if OLD:
    res["eski"] = import_cost(OLD)

import araclar  # noqa: E402
import bellek  # noqa: E402
import jarvis  # noqa: E402
import pc  # noqa: E402
import router  # noqa: E402

for i in range(1500):
    bellek.save(f"Rastgele bilgi {i} konu{i % 50} kelime{i % 97}", "fact", 1 + i % 5)
res["sistem_talimati_karakter"] = len(jarvis.SYSTEM_PROMPT)
res["hafiza_profili_karakter"] = len(bellek.profile_text())
res["ms"] = {
    "hafiza_arama": timeit(lambda: bellek.search("konu7 kelime3", limit=5)),
    "hafiza_kayit": timeit(lambda: bellek.save("Ornek bir kayit metni " + str(time.perf_counter()), "note"), 100),
    "hafiza_profil_olustur": timeit(bellek.profile_text, 50),
    "baglanti_aninda_memory_prompt": timeit(jarvis.memory_prompt, 50),
    "arac_dispatch_ek_yuk": timeit(lambda: router.dispatch("x", {}, {"x": lambda **k: "ok"}), 2000),
    "pc_yerel_ayristirma_route": timeit(lambda: pc.route("sesi yüzde 30 yap"), 2000),
    "pc_status_cpu": timeit(lambda: pc.status_tool("cpu"), 5),
    "pc_pencere_listesi": timeit(pc.list_windows, 10),
}
out = os.path.join(os.environ.get("APPDATA", "."), "JARVIS Temiz", "performans_olcum.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
print("->", out)
