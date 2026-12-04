"""Yerel (ücretsiz, çevrimdışı) kodlama modeli değerlendirme çerçevesi. Bu modül MODEL İNDİRMEZ ve model çalıştırmaz.

* `donanim()`: gerçek VRAM/RAM/disk ölçümü (nvidia-smi + psutil).
* `ADAYLAR`: bilinen açık ağırlıklı kodlama modelleri (boyut/lisans BİLGİSİ yayıncı model kartlarından derlenmiştir; **bu oturumda ağdan
  doğrulanmadı** — indirmeden önce model kartından lisans ve boyut yeniden doğrulanmalıdır). `uygun(...)` donanıma sığma tahmini yapar.
* `degerlendir(gorevler, uret)`: bir üretici (yerel model ya da mevcut Gemini yolu) AYNI görev setinde bağımsız testlerle ölçülür;
  üretilen kod AYRI süreçte (`python -I`, geçici klasör, zaman aşımı) çalıştırılır, ana süreçte ASLA.
* `karar(yerel, referans)`: yerel model ancak aynı görevlerde referansın en az %90'ı kadar geçiyor ve en az 8 görev ölçüldüyse "yeterli" sayılır.
  Aksi halde mevcut sistem kullanılmaya devam eder: yeterlilik doğrulanmadan yerel model devreye alınmaz.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import kaynak

# (ad, parametre, tahmini Q4 GGUF GB, lisans, not) — hafızadan; ağdan doğrulanmadı
ADAYLAR = [
    {"ad": "Qwen2.5-Coder-7B-Instruct (Q4_K_M)", "gb": 4.7, "lisans": "Apache-2.0", "dogrulandi": False,
     "not": "8 GB VRAM'e rahat sığar; kodlama için yaygın küçük model"},
    {"ad": "Qwen2.5-Coder-14B-Instruct (Q4_K_M)", "gb": 9.0, "lisans": "Apache-2.0", "dogrulandi": False,
     "not": "8 GB VRAM'e tam sığmaz; kısmi CPU boşaltmayla yavaş"},
    {"ad": "StarCoder2-7B (Q4)", "gb": 4.3, "lisans": "BigCode OpenRAIL-M (kullanım kısıtları)", "dogrulandi": False,
     "not": "lisans kısıtları var; Apache/MIT kadar serbest değil"},
    {"ad": "DeepSeek-Coder-V2-Lite (Q4)", "gb": 10.0, "lisans": "DeepSeek model lisansı (özel)", "dogrulandi": False,
     "not": "bellek ve lisans nedeniyle öncelik düşük"},
]


def donanim() -> dict:
    o = kaynak.olc(gpu=True)
    vram = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4)
            ad, mb = out.stdout.strip().splitlines()[0].split(",")
            vram = {"ad": ad.strip(), "gb": round(float(mb) / 1024, 1)}
        except Exception:  # noqa: BLE001
            vram = None
    return {"gpu": vram, "ram_bos_mb": round(o["ram_bos_mb"]), "disk_bos_gb": round(o["disk_bos_gb"], 1)}


def uygun(aday: dict, hw: dict, ek_gb: float = 1.5) -> dict:
    """Model dosyası + bağlam/KV önbelleği payı donanıma sığar mı? (tahmin; gerçek bellek model/bağlama göre değişir)"""
    vram = (hw.get("gpu") or {}).get("gb")
    gerek = aday["gb"] + ek_gb
    disk_ok = hw["disk_bos_gb"] >= aday["gb"] + 2
    gpu_ok = vram is not None and gerek <= vram
    return {"ad": aday["ad"], "gpu_sigar": gpu_ok, "disk_yeterli": disk_ok, "indirme_gb": aday["gb"], "lisans": aday["lisans"],
            "serbest_lisans": aday["lisans"].startswith(("Apache", "MIT")), "dogrulandi": aday["dogrulandi"],
            "tavsiye": bool(gpu_ok and disk_ok and aday["lisans"].startswith(("Apache", "MIT")))}


def kod_dene(kod: str, test_kodu: str, timeout: float = 20.0) -> bool:
    """Üretilen kodu ayrı süreçte, izole modda ve geçici klasörde çalıştırır; test_kodu (assert'ler) hatasız biterse True."""
    with tempfile.TemporaryDirectory(prefix="jarvis_kod_") as d:
        Path(d, "aday.py").write_text(kod, encoding="utf-8")
        Path(d, "dene.py").write_text("import sys\nsys.path.insert(0, '.')\nfrom aday import *\n" + test_kodu, encoding="utf-8")
        try:
            r = subprocess.run([sys.executable, "-I", "dene.py"], cwd=d, capture_output=True, timeout=timeout,
                               env={"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
        except subprocess.TimeoutExpired:
            return False
        return r.returncode == 0


def degerlendir(gorevler: list[dict], uret) -> dict:
    """gorevler: [{'istem':..., 'test':...}]; uret(istem)->kod. Dönen: geçen/toplam/oran."""
    gecen = 0
    for g in gorevler:
        try:
            kod = uret(g["istem"])
        except Exception:  # noqa: BLE001
            continue
        if kod_dene(kod, g["test"]):
            gecen += 1
    n = len(gorevler)
    return {"gecen": gecen, "toplam": n, "oran": (gecen / n) if n else 0.0}


def karar(yerel: dict, referans: dict, min_gorev: int = 8, oran: float = 0.9) -> dict:
    if yerel["toplam"] < min_gorev or referans["toplam"] != yerel["toplam"]:
        return {"yeterli": False, "neden": f"karşılaştırma geçersiz: en az {min_gorev} ortak görev gerekir"}
    if referans["oran"] <= 0:
        return {"yeterli": False, "neden": "referans hiçbir görevi geçemedi; karşılaştırma anlamsız"}
    r = yerel["oran"] / referans["oran"]
    return {"yeterli": r >= oran, "oran_referansa": round(r, 2),
            "neden": "yeterli" if r >= oran else f"referansın %{int(r * 100)}'i; eşik %{int(oran * 100)}: mevcut sistem kullanılmaya devam"}
