"""Kaynak yöneticisi: CPU/RAM/GPU/disk/sıcaklık ve kullanıcı etkinliği. Otonom arka plan işi bunlara göre kısılır.

Ölçülemeyen değer uydurulmaz: `None` = "ölçülmüyor". Windows'ta CPU sıcaklığı psutil ile genellikle yoktur → None.
`izin(agir)`: (True, "") ya da (False, neden). Kullanıcı bilgisayarı kullanırken (son girdiden bu yana < 90 sn) yalnız hafif iş yapılır.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

ESIK = {"cpu": 70.0, "ram_bos_mb": 1500.0, "disk_bos_gb": 3.0, "sicaklik_c": 85.0, "gpu_bellek_pct": 85.0, "kullanici_sn": 90.0}


def bos_sure_sn() -> float | None:
    """Son klavye/fare girdisinden bu yana saniye (Windows GetLastInputInfo); başka sistemde None."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class LII(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        li = LII()
        li.cbSize = ctypes.sizeof(LII)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            return None
        return max(0.0, (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0)
    except Exception:  # noqa: BLE001
        return None


def _gpu() -> dict | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=4).stdout.strip().splitlines()[0]
        u, mu, mt, t = [float(x) for x in out.split(",")]
        return {"kullanim": u, "bellek_pct": 100.0 * mu / mt if mt else None, "sicaklik": t}
    except Exception:  # noqa: BLE001
        return None


def olc(gpu: bool = False, yol: str | None = None) -> dict:
    import psutil
    v = psutil.virtual_memory()
    d = psutil.disk_usage(yol or os.path.abspath(os.sep))
    temp = None
    try:
        s = psutil.sensors_temperatures()          # Windows'ta yok → AttributeError
        vals = [t.current for lst in s.values() for t in lst]
        temp = max(vals) if vals else None
    except Exception:  # noqa: BLE001
        pass
    r = {"cpu": psutil.cpu_percent(interval=0.2), "ram_bos_mb": v.available / 2 ** 20, "disk_bos_gb": d.free / 2 ** 30,
         "sicaklik_c": temp, "kullanici_bos_sn": bos_sure_sn(), "gpu": _gpu() if gpu else None}
    return r


def izin(agir: bool = False, olcum: dict | None = None, esik: dict | None = None) -> tuple[bool, str]:
    e = {**ESIK, **(esik or {})}
    o = olcum or olc(gpu=agir)
    if o["disk_bos_gb"] < e["disk_bos_gb"]:
        return False, f"disk dolu ({o['disk_bos_gb']:.1f} GB boş)"
    if o["ram_bos_mb"] < e["ram_bos_mb"] and agir:
        return False, f"bellek az ({o['ram_bos_mb']:.0f} MB boş)"
    if o["cpu"] > e["cpu"] and agir:
        return False, f"işlemci meşgul (%{o['cpu']:.0f})"
    if o.get("sicaklik_c") is not None and o["sicaklik_c"] > e["sicaklik_c"]:
        return False, f"sıcaklık yüksek ({o['sicaklik_c']:.0f}°C)"
    g = o.get("gpu")
    if agir and g and g.get("bellek_pct") and g["bellek_pct"] > e["gpu_bellek_pct"]:
        return False, f"GPU belleği dolu (%{g['bellek_pct']:.0f})"
    b = o.get("kullanici_bos_sn")
    if agir and b is not None and b < e["kullanici_sn"]:
        return False, f"kullanıcı bilgisayarı kullanıyor ({b:.0f} sn önce girdi); ağır iş bekletilir"
    return True, ""


def bekle_izin(agir: bool, durdu, azami_s: float = 600.0, aralik: float = 5.0, uyku=time.sleep, olc_fn=olc) -> tuple[bool, str]:
    """İzin çıkana kadar bekler (en çok azami_s). `durdu()` True olursa hemen çıkar (durdurma her şeyden önce gelir)."""
    t0 = time.monotonic()
    neden = ""
    while time.monotonic() - t0 < azami_s:
        if durdu():
            return False, "durduruldu"
        ok, neden = izin(agir, olc_fn(gpu=agir))
        if ok:
            return True, ""
        uyku(aralik)
    return False, neden or "zaman aşımı"
