"""Neural System V9 veri yolları. Testler JARVIS_NEURAL_DIR ile geçici klasöre yönlendirir (gerçek %APPDATA%'ya yazılmaz)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # JARVIS Temiz proje klasörü
WEB_DIR = Path(__file__).resolve().parent / "web"


def app_dir() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"


def data_dir() -> Path:
    d = Path(os.environ.get("JARVIS_NEURAL_DIR") or (app_dir() / "neural"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "neural.db"


def settings_file() -> Path:
    return Path(os.environ.get("JARVIS_SETTINGS_FILE") or (app_dir() / "ayarlar.json"))
