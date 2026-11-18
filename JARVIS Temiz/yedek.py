"""Gunluk otomatik yedek: hafiza (bellek.db), eski hafiza, notlar/hatirlaticilar, ayarlar, panel durumu.

- Acilista arka planda bir kez/gun calisir (konusmayi geciktirmez); son 7 gun saklanir.
- bellek.db SQLite yedekleme API'siyle alinir (JARVIS acikken bile tutarli) ve butunlugu denetlenir.
- API anahtari (anahtar.dpapi) bilerek yedeklenmez; kayit dosyalari (jarvis.log, studio onbellegi, modeller) de degil.
- Konum: %APPDATA%\\JARVIS Temiz\\yedek\\otomatik\\<YYYY-MM-DD>\\  (geri yuklemek icin dosyalari bir ust klasore kopyala).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.yedek")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
FILES = ("hafiza.json", "ayarlar.json", "notlar.json", "panel_durumu.json", "bellek_bekleyen.json")
KEEP_DAYS = 7
MARKER = "tamam.txt"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_lock = threading.Lock()


def root_dir() -> Path:
    return Path(os.environ.get("JARVIS_YEDEK_DIR") or (APP_DIR / "yedek" / "otomatik"))


def _copy_db(src: Path, dst: Path) -> bool:
    """SQLite'i tutarli kopyalar; kopyanin butunlugunu dogrular."""
    s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=5)
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
        ok = d.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.Error:                 # bozuk/kilitli veritabani: yarim kopyayi birakma
        log.exception("yedek: bellek.db kopyalanamadi")
        ok = False
    finally:
        d.close()
        s.close()
    if not ok:
        log.warning("yedek: bellek.db kopyasi butunluk denetiminden gecemedi")
        dst.unlink(missing_ok=True)
    return ok


def backup(app_dir: Optional[Path] = None, root: Optional[Path] = None, today: Optional[date] = None,
           keep: int = KEEP_DAYS, force: bool = False) -> Optional[Path]:
    """Bugunun yedegini alir. Bugun zaten alindiysa (force degilse) None doner."""
    app_dir = Path(app_dir or os.environ.get("JARVIS_YEDEK_KAYNAK") or APP_DIR)
    root = Path(root or root_dir())
    day = (today or date.today()).isoformat()
    target = root / day
    with _lock:
        if (target / MARKER).exists() and not force:
            return None
        target.mkdir(parents=True, exist_ok=True)
        saved = []
        db = app_dir / "bellek.db"
        if db.exists():
            try:
                if _copy_db(db, target / "bellek.db"):
                    saved.append("bellek.db")
            except sqlite3.Error:
                log.exception("yedek: bellek.db alinamadi")
        for name in FILES:
            f = app_dir / name
            if f.exists():
                try:
                    shutil.copy2(f, target / name)
                    saved.append(name)
                except OSError:
                    log.exception("yedek: %s kopyalanamadi", name)
        (target / MARKER).write_text("yedeklenen: " + ", ".join(saved) + "\n", encoding="utf-8")
        prune(root, keep)
    log.info("otomatik yedek alindi: %s (%s)", target, ", ".join(saved) or "dosya yok")
    return target


def list_backups(root: Optional[Path] = None) -> list[Path]:
    root = Path(root or root_dir())
    if not root.is_dir():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir() and _DATE.match(p.name)), key=lambda p: p.name, reverse=True)


def prune(root: Path, keep: int) -> int:
    """Yalniz tarih adli klasorleri siler (baska hicbir seye dokunmaz); en yeni `keep` tanesi kalir."""
    removed = 0
    for p in list_backups(root)[max(1, keep):]:
        try:
            shutil.rmtree(p)
            removed += 1
        except OSError:
            log.exception("yedek: eski yedek silinemedi: %s", p)
    return removed


def run_async() -> None:
    """JARVIS acilisinda cagrilir; hata JARVIS'i etkilemez."""
    def work() -> None:
        try:
            backup()
        except Exception:  # noqa: BLE001
            log.exception("otomatik yedek basarisiz")
    threading.Thread(target=work, daemon=True, name="yedek").start()
