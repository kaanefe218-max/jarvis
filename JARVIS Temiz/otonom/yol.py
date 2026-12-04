"""Otonom çekirdek veri yolları. Testler JARVIS_OTONOM_DIR ile geçici klasöre yönlendirir (gerçek %APPDATA%'ya yazılmaz).

Bu modül YALNIZ standart kütüphane kullanır: Guardian ve kurtarıcı JARVIS'in geri kalanına bağımlı olmamalı.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # JARVIS Temiz proje klasörü


def app_dir() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"


def data_dir() -> Path:
    d = Path(os.environ.get("JARVIS_OTONOM_DIR") or (app_dir() / "otonom"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings_file() -> Path:
    return Path(os.environ.get("JARVIS_SETTINGS_FILE") or (app_dir() / "ayarlar.json"))
