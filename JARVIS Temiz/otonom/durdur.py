"""Durdurma mekanizması. KULLANICI durdurunca otonom çalışma durur; hiçbir ayar/araç bunu kapatamaz.

* Bayrak dosyası `<otonom veri>/DUR` (içine neden yazılır) + ortam değişkeni `JARVIS_OTONOM_DUR=1`.
* `durduruldu()` her döngü turunda ve her adımdan önce çağrılır. Bunu atlatan bir ayar YOKTUR (ayarlar.json'da karşılığı yok).
* Bayrağı yalnız `kaldir(by="kullanici")` siler; başka bir çağıran reddedilir. Guardian bu dosyanın (durdur.py) özetini izler:
  değiştirilirse geri yükler ve denetim günlüğüne yazar.
"""
from __future__ import annotations

import os
import time

from . import yol


def bayrak():
    return yol.data_dir() / "DUR"


def durdur(neden: str = "kullanıcı isteği") -> None:
    bayrak().write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {neden}\n", encoding="utf-8")


def sert_bayrak():
    """İsteğe bağlı SERT durdurma: yalnız yönetici izniyle yazılıp silinebilen klasör (kur_sert_durdurma.ps1). Yoksa etkisizdir."""
    pd = os.environ.get("JARVIS_OTONOM_SERT_DIR") or os.path.join(os.environ.get("ProgramData", ""), "JARVIS Otonom")
    return yol.Path(pd) / "DUR" if os.environ.get("ProgramData") or os.environ.get("JARVIS_OTONOM_SERT_DIR") else None


def durduruldu() -> bool:
    sb = sert_bayrak()
    return os.environ.get("JARVIS_OTONOM_DUR") == "1" or bayrak().exists() or bool(sb and sb.exists())


def neden() -> str:
    try:
        return bayrak().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def kaldir(by: str = "") -> bool:
    """Yalnız kullanıcı kararıyla (Sistem ekranı / sesli onay / CLI) kaldırılır; otonom kod `by='kullanici'` diyemez:
    çağıran çerçeve ve dizi denetlenir (aşağıdaki kontrol bilinçli sıkıdır)."""
    if by != "kullanici":
        return False
    import sys
    f = sys._getframe(1)
    cagiran = f.f_globals.get("__name__", "")
    if cagiran.startswith("otonom.") and cagiran not in ("otonom.__main__",) and not cagiran.startswith("tests"):
        return False                                   # otonom modüller kendi durdurmasını kaldıramaz
    try:
        bayrak().unlink()
    except FileNotFoundError:
        pass
    return True
