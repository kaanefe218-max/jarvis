"""Dayaniklilik (kararlilik) altyapisi: JARVIS bir telefon isletim sistemi gibi cokmemeli, donmamali, bozulsa kendini toparlamali.

- tek_kopya(): ikinci JARVIS acilirsa mikrofon/hoparlor kavgasi olmasin (Windows adli mutex).
- kancalari_kur(): yakalanmamis her hata (ana, is parcacigi, Tk geri cagrisi) kayda yazilir; ayni hata art arda kayit seline cevrilmez.
- log_isleyici(): kayit dosyasi donen (1,5 MB x 3); sonsuza kadar buyumez.
- oku_json(): bozuk JSON dosyasini karantinaya alir (.bozuk-<zaman>), son otomatik yedekten geri yukler, yoksa varsayilani doner.
- karantina()/geri_yukle(): bozuk veritabani/dosya icin ayni mantik (bellek.py kullanir).
"""
from __future__ import annotations

import ctypes
import json
import logging
import logging.handlers
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("jarvis.saglamlik")

_MUTEX_HANDLE = None
_last: dict[tuple, float] = {}
_counts = {"hata": 0, "bastirilan": 0}
_REPEAT_S = 30.0
KEEP_BAD = 3


# ---------------------------------------------------------------- tek kopya
def tek_kopya(name: str = "Local\\JARVIS_Temiz_Tek_Kopya") -> bool:
    """True: bu surec tek kopya. False: baska bir JARVIS zaten acik. JARVIS_COKLU=1 ile (testler) kapatilir."""
    global _MUTEX_HANDLE
    if os.environ.get("JARVIS_COKLU") or os.name != "nt":
        return True
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        handle = k32.CreateMutexW(None, False, name)
        if k32.GetLastError() == 183:           # ERROR_ALREADY_EXISTS
            return False
        _MUTEX_HANDLE = handle                  # surec bitene kadar tut
        return True
    except Exception:  # noqa: BLE001 - mutex kurulamazsa JARVIS yine acilsin
        log.exception("tek kopya kilidi kurulamadi")
        return True


def zaten_acik_mesaji() -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, "JARVIS zaten açık. Ekranda ya da görev çubuğunda aç.", "JARVIS", 0x40)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- hata kancalari
def _report(kind: str, exc_type, exc, tb) -> None:
    if exc_type is not None and issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
        return
    key = (kind, getattr(exc_type, "__name__", "?"), str(exc)[:80])
    now = time.monotonic()
    _counts["hata"] += 1
    if now - _last.get(key, -1e9) < _REPEAT_S:
        _counts["bastirilan"] += 1
        return
    _last[key] = now
    if len(_last) > 200:
        _last.clear()
    log.error("yakalanmamis hata [%s]", kind, exc_info=(exc_type, exc, tb))


def kancalari_kur(root=None) -> None:
    """sys.excepthook + threading.excepthook (+ Tk geri cagrilari). Cokmek yerine kayda yazar."""
    def hook(exc_type, exc, tb):
        _report("ana", exc_type, exc, tb)
    sys.excepthook = hook
    threading.excepthook = lambda a: _report("is parcacigi:" + (a.thread.name if a.thread else "?"),
                                              a.exc_type, a.exc_value, a.exc_traceback)
    if root is not None:
        root.report_callback_exception = lambda exc_type, exc, tb: _report("tk", exc_type, exc, tb)


def rapor(kind: str, exc: BaseException) -> None:
    """Yakalanan ama kaydedilmesi gereken hata (tick/draw gibi dongulerde seli onleyerek)."""
    _report(kind, type(exc), exc, exc.__traceback__)


def istatistik() -> dict[str, int]:
    return dict(_counts)


# ---------------------------------------------------------------- kayit dosyasi
def log_isleyici(path: Path, max_bytes: int = 1_500_000, backups: int = 3) -> logging.Handler:
    h = logging.handlers.RotatingFileHandler(str(path), maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    return h


# ---------------------------------------------------------------- bozuk dosya kurtarma
def karantina(path: Path) -> Optional[Path]:
    """Bozuk dosyayi (ve SQLite -wal/-shm yanlarini) silmeden .bozuk-<zaman> adiyla kenara alir."""
    path = Path(path)
    if not path.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.bozuk-{stamp}")
    try:
        os.replace(path, dest)
    except OSError:
        try:
            shutil.copy2(path, dest)
            path.unlink()
        except OSError:
            log.exception("karantinaya alinamadi: %s", path)
            return None
    for suffix in ("-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            try:
                side.unlink()
            except OSError:
                pass
    old = sorted(path.parent.glob(path.name + ".bozuk-*"), key=lambda p: p.name, reverse=True)
    for p in old[KEEP_BAD:]:
        try:
            p.unlink()
        except OSError:
            pass
    log.warning("bozuk dosya karantinaya alindi: %s -> %s", path.name, dest.name)
    return dest


def geri_yukle(path: Path, backup_root: Optional[Path] = None) -> bool:
    """En yeni otomatik yedekten (yedek.py) dosyayi geri koyar. Basarili ise True."""
    path = Path(path)
    try:
        import yedek
        for day in yedek.list_backups(backup_root):
            src = day / path.name
            if src.is_file():
                shutil.copy2(src, path)
                log.warning("yedekten geri yuklendi: %s (%s)", path.name, day.name)
                return True
    except Exception:  # noqa: BLE001
        log.exception("yedekten geri yukleme basarisiz: %s", path.name)
    return False


def oku_json(path: Path, default: Any, yedekten: bool = True, backup_root: Optional[Path] = None) -> Any:
    """JSON okur. Dosya yoksa default. Bozuksa: karantina -> (yedek varsa) geri yukle -> yoksa default. Asla istisna firlatmaz."""
    path = Path(path)
    if not path.exists():
        return default
    for attempt in (0, 1):
        try:
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:                      # gecici kilit/izin: dosya bozuk degil, karantinaya alma
                time.sleep(0.05)
                text = path.read_text(encoding="utf-8")
            return json.loads(text)
        except OSError:
            return default
        except (ValueError, UnicodeDecodeError):
            if attempt == 1:
                break
            log.warning("JSON bozuk: %s", path.name)
            if karantina(path) is None:
                return default
            if not (yedekten and geri_yukle(path, backup_root)):
                return default
    return default


def yaz_json(path: Path, data: Any) -> None:
    """Atomik yazim: once gecici dosya, sonra degistir (guc kesilse bile yarim dosya kalmaz)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
