"""Shorts cikti dogrulamasi: render sonrasi dosya gercekten bir Shorts mu? (boyut, kodek, sure, ses, siyah acilis, tam sessizlik).

Sonuc BILGILENDIRICIDIR: render akisini asla durdurmaz / bozmaz; sorunlar kalite raporuna ve ozet.txt'ye yazilir.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

from . import common

W, H = 1080, 1920
MIN_BYTES = 20_000


def _ff(ffmpeg: str, args: list[str], timeout: int = 60) -> str:
    r = subprocess.run([ffmpeg, "-hide_banner", *args], capture_output=True, text=True, creationflags=common.NO_WINDOW,
                       timeout=timeout)
    return r.stderr or ""


def verify_output(path, ffmpeg: Optional[str] = None, max_len: float = 60.0, min_len: float = 3.0,
                  min_bytes: int = MIN_BYTES) -> dict:
    """Doner: {"ok": bool, "sorunlar": [str], "bilgi": {...}}. `ok` yalniz KRITIK sorun yoksa True."""
    path = Path(path)
    issues: list[str] = []
    critical = False
    info: dict = {}
    if not path.is_file():
        return {"ok": False, "sorunlar": ["Çıktı dosyası bulunamadı."], "bilgi": {}}
    info["bayt"] = path.stat().st_size
    if info["bayt"] < min_bytes:
        return {"ok": False, "sorunlar": [f"Çıktı dosyası çok küçük ({info['bayt']} bayt); bozuk olabilir."], "bilgi": info}
    ffmpeg = ffmpeg or common.find_ffmpeg()
    try:
        p = common.probe(ffmpeg, path)
        head = _ff(ffmpeg, ["-i", str(path)])
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "sorunlar": [f"Video okunamadı: {exc}"], "bilgi": info}
    info.update(p)
    codec = re.search(r"Video:\s*(\w+)", head)
    info["kodek"] = codec[1] if codec else ""
    if (p["width"], p["height"]) != (W, H):
        issues.append(f"Çözünürlük {p['width']}x{p['height']}; Shorts için {W}x{H} (9:16) olmalı.")
        critical = True
    if info["kodek"] and info["kodek"] not in ("h264", "hevc"):
        issues.append(f"Video kodeği {info['kodek']}; H.264 önerilir.")
    if not (20 <= p["fps"] <= 61):
        issues.append(f"Kare hızı {p['fps']:.0f} fps beklenmedik.")
    if not p["has_audio"]:
        issues.append("Ses kanalı yok.")
        critical = True
    if p["duration"] < min_len:
        issues.append(f"Klip çok kısa ({p['duration']:.1f} sn).")
        critical = True
    if p["duration"] > max_len + 0.5:
        issues.append(f"Klip {p['duration']:.0f} sn; ayarlanan en fazla süre {max_len:.0f} sn.")
    try:
        # siyah acilis: ilk 2 saniyede neredeyse tamami siyahsa uyar
        out = _ff(ffmpeg, ["-t", "2", "-i", str(path), "-an", "-vf", "blackdetect=d=0.5:pix_th=0.12", "-f", "null", "-"])
        m = re.search(r"black_start:(\d+(?:\.\d+)?)\s+black_end:(\d+(?:\.\d+)?)", out)
        if m and float(m[1]) < 0.2 and float(m[2]) - float(m[1]) >= 1.5:
            issues.append("Açılış karelerinin çoğu siyah.")
        info["siyah_acilis"] = bool(m)
        if p["has_audio"]:
            sil = _ff(ffmpeg, ["-i", str(path), "-vn", "-af", "silencedetect=noise=-50dB:d=1", "-f", "null", "-"])
            ss = re.findall(r"silence_duration:\s*(\d+(?:\.\d+)?)", sil)
            total_sil = sum(float(x) for x in ss)
            info["sessiz_sn"] = round(total_sil, 1)
            if total_sil >= p["duration"] - 0.5:
                issues.append("Ses tamamen sessiz.")
                critical = True
    except Exception as exc:  # noqa: BLE001 - ek denetimler basarisiz olursa temel sonuc korunur
        info["ek_kontrol_hatasi"] = str(exc)[:80]
    return {"ok": not critical, "sorunlar": issues, "bilgi": info}
