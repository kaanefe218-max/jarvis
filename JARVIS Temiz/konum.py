"""Konum ve minimal harita.

Konum kaynagi: once Windows konum servisi (Wi-Fi tabanli, birkac on-yuzlerce metre; API anahtari gerekmez),
olmazsa IP'den yaklasik konum (sehir duzeyi). Karolar OpenStreetMap'ten, %APPDATA%\\JARVIS Temiz\\harita\\
altinda onbellege alinir. Konum bilgisi yalnizca bu bilgisayarda kullanilir.
"""
from __future__ import annotations

import json
import logging
import math
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

log = logging.getLogger("jarvis.konum")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
CACHE = APP_DIR / "harita"
UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"
ZOOM = 12
ZOOM_MIN, ZOOM_MAX = 0, 19   # OpenStreetMap karolarinin tam araligi (0 = tum dunya)
LAST_ACCURACY = None   # son konumun tahmini hassasiyeti (metre)
# Onbellek (gece taramasi 2026-11-26): dongu dakikada bir cagiriyordu -> her dakika ipapi.co istegi (gunluk ucretsiz sinir asilip 59 kez 429) ve
# her dakika PowerShell ile Windows konum sorgusu (25 sn'ye kadar). Basari bir sure tutulur, hata/izin yok durumunda uzun sure yeniden denenmez.
IP_OK_S, IP_FAIL_S = 6 * 3600, 30 * 60
WIN_OK_S, WIN_NONE_S = 5 * 60, 6 * 3600
_cache: dict = {"ip": (0.0, None), "win": (0.0, None)}           # kaynak -> (gecerlilik sonu, deger)
_clock = threading.Lock()


def _cached(kind: str, fetch, ok_s: float, fail_s: float):
    now = time.monotonic()
    with _clock:
        until, val = _cache[kind]
        if now < until:
            return val
    val = fetch()
    with _clock:
        _cache[kind] = (time.monotonic() + (ok_s if val else fail_s), val)
    return val

_WIN_PS = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(); $task.Result }
$null = [Windows.Devices.Geolocation.Geolocator, Windows.Devices.Geolocation, ContentType=WindowsRuntime]
$status = Await ([Windows.Devices.Geolocation.Geolocator]::RequestAccessAsync()) ([Windows.Devices.Geolocation.GeolocationAccessStatus])
if ($status -ne 'Allowed') { 'IZIN_YOK'; exit }
$geo = New-Object Windows.Devices.Geolocation.Geolocator
$pos = Await ($geo.GetGeopositionAsync()) ([Windows.Devices.Geolocation.Geoposition])
"{0};{1};{2}" -f $pos.Coordinate.Point.Position.Latitude, $pos.Coordinate.Point.Position.Longitude, $pos.Coordinate.Accuracy
"""


def _windows_location(timeout: float = 25.0):
    """(lat, lon, hassasiyet_m) ya da None. Windows konum servisi (izin ve konum acik olmali)."""
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _WIN_PS],
                             capture_output=True, text=True, timeout=timeout, creationflags=flags)
        line = (out.stdout or "").strip().splitlines()[-1] if (out.stdout or "").strip() else ""
        if not line or line == "IZIN_YOK" or line.count(";") != 2:
            log.info("windows konumu yok: %s", line or out.stderr.strip()[:120])
            return None
        lat, lon, acc = (float(x.replace(",", ".")) for x in line.split(";"))
        return lat, lon, acc
    except Exception as exc:  # noqa: BLE001
        log.warning("windows konumu alinamadi: %s", exc)
        return None


def _ip_location(timeout: float = 5.0):
    """(lat, lon, sehir) ya da None. IP tabanli, yaklasik."""
    try:
        req = urllib.request.Request("https://ipapi.co/json/", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
        return float(d["latitude"]), float(d["longitude"]), str(d.get("city") or "")
    except Exception as exc:  # noqa: BLE001
        log.warning("ip konumu alinamadi: %s", exc)
        return None


def get_location():
    """(lat, lon, sehir) ya da None. Windows konumu varsa onu kullanir; sehir IP'den gelir."""
    global LAST_ACCURACY
    ip = _cached("ip", _ip_location, IP_OK_S, IP_FAIL_S)
    win = _cached("win", _windows_location, WIN_OK_S, WIN_NONE_S)
    if win:
        LAST_ACCURACY = win[2]
        return win[0], win[1], (ip[2] if ip else "")
    if ip:
        LAST_ACCURACY = 5000.0   # IP tabanli: sehir duzeyi
        return ip
    LAST_ACCURACY = None
    return None


def _tile_xy(lat: float, lon: float, z: int):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n
    return x, y


def _tile(z: int, x: int, y: int):
    """Karo PNG baytlari (onbellekten ya da indirerek)."""
    path = CACHE / str(z) / str(x) / f"{y}.png"
    if path.exists():
        return path.read_bytes()
    req = urllib.request.Request(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=6) as r:
        data = r.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def map_image(width: int, height: int, lat: float, lon: float, zoom: int = ZOOM):
    """Konum etrafinda PIL goruntusu: arayuz paletinde karolar, ince artı cizgi, merkez isareti."""
    import io
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps

    tx, ty = _tile_xy(lat, lon, zoom)
    cx, cy = int(tx), int(ty)
    mosaic = Image.new("L", (256 * 3, 256 * 3), 0)
    n = 2 ** zoom
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            ty_ = cy + dy
            if not (0 <= ty_ < n):          # dunyanin kuzey/guney disi: karo yok
                continue
            try:
                tile = Image.open(io.BytesIO(_tile(zoom, (cx + dx) % n, ty_))).convert("L")  # x dunyayi sarar
                mosaic.paste(tile, ((dx + 1) * 256, (dy + 1) * 256))
            except Exception as exc:  # noqa: BLE001
                log.warning("karo alinamadi: %s", exc)
    px = int((tx - (cx - 1)) * 256)
    py = int((ty - (cy - 1)) * 256)
    left, top = px - width // 2, py - height // 2
    gray = mosaic.crop((left, top, left + width, top + height))
    # detaylar (yollar, binalar) okunsun diye kontrast yuksek, genel ton yine koyu
    gray = ImageEnhance.Contrast(gray).enhance(1.35).point(lambda v: int(v * 0.7))
    img = ImageOps.colorize(gray, black=(2, 6, 8), white=(104, 221, 235), mid=(14, 40, 46)).convert("RGB")
    draw = ImageDraw.Draw(img)
    mx, my = width // 2, height // 2
    faint = (24, 70, 80)
    draw.line((mx, 0, mx, height), fill=faint)           # artı cizgisi
    draw.line((0, my, width, my), fill=faint)
    cyan = (104, 221, 235)
    draw.ellipse((mx - 11, my - 11, mx + 11, my + 11), outline=cyan, width=1)
    draw.ellipse((mx - 4, my - 4, mx + 4, my + 4), fill=cyan)
    return img
