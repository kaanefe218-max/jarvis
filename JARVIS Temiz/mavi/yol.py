"""Mavi arayüz veri yolları. Testler JARVIS_MAVI_DIR ile geçici klasöre yönlendirir (gerçek %APPDATA%'ya yazılmaz)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = Path(__file__).resolve().parent / "web"
THREE_DIR = ROOT / "neural" / "web" / "vendor" / "three"      # mevcut three.js kopyası yeniden kullanılır (ikinci kopya yok)


def app_dir() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"


def data_dir() -> Path:
    d = Path(os.environ.get("JARVIS_MAVI_DIR") or (app_dir() / "mavi"))
    d.mkdir(parents=True, exist_ok=True)
    return d
