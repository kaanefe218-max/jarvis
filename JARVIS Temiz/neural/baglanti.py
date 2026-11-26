"""Gerçekten bağlı/kullanılabilir araç ve servislerin tespiti (ağ isteği YAPMAZ; yalnız yerel kontrol + gerçek kullanım kaydı).

Her kayıt: {ad, bagli: True/False/None, ayrinti, son_kullanim}. None = yerelden doğrulanamıyor (ör. internet servisleri: yalnız
son gerçek başarılı çağrı gösterilir). Anahtar değerleri OKUNMAZ/gösterilmez; yalnız "kayıtlı mı" bilgisi.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import time
from typing import Optional

_cache: tuple = (0.0, None)


def _spec(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _key(sid: str) -> Optional[bool]:
    try:
        import anahtarlar
        return bool(anahtarlar.get(sid))
    except Exception:  # noqa: BLE001
        return None


def _gemini_key() -> bool:
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return True
    try:
        from studio import llm as sllm
        if sllm._KEY:
            return True
    except Exception:  # noqa: BLE001
        pass
    from . import yol
    return (yol.app_dir() / "anahtar.dpapi").exists()


def _ffmpeg() -> Optional[str]:
    try:
        import reels
        return reels.find_ffmpeg()
    except Exception:  # noqa: BLE001
        return shutil.which("ffmpeg")


def _youtube() -> tuple[Optional[bool], str]:
    try:
        import yt_kanal
        cid = yt_kanal.active_id()
        return (bool(cid), "bağlı kanal var" if cid else "kanal bağlı değil")
    except Exception:  # noqa: BLE001
        return None, "kontrol edilemedi"


def status(engine=None, ttl: float = 60.0) -> list[dict]:
    global _cache
    t, val = _cache
    if val is not None and time.time() - t < ttl:
        rows = val
    else:
        ff = _ffmpeg()
        yt_ok, yt_why = _youtube()
        rows = [
            {"ad": "Gemini API", "bagli": _gemini_key(), "ayrinti": "anahtar kayıtlı" if _gemini_key() else "anahtar yok", "araclar": ("gemini", "senaryo_yaz")},
            {"ad": "FFmpeg", "bagli": bool(ff), "ayrinti": "bulundu" if ff else "bulunamadı", "araclar": ("video_kodla", "cikti_dogrula")},
            {"ad": "Git", "bagli": bool(shutil.which("git")), "ayrinti": "kurulu" if shutil.which("git") else "kurulu değil",
             "araclar": ("git_calisma_kopyasi", "kod_aktar")},
            {"ad": "YouTube Data API", "bagli": yt_ok, "ayrinti": yt_why, "araclar": ("yayin_baslat",)},
            {"ad": "YouTube (yt-dlp)", "bagli": _spec("yt_dlp"), "ayrinti": "paket kurulu" if _spec("yt_dlp") else "paket yok", "araclar": ("yt_referans",)},
            {"ad": "Microsoft Edge TTS", "bagli": _spec("edge_tts"), "ayrinti": "paket kurulu" if _spec("edge_tts") else "paket yok", "araclar": ("seslendir",)},
            {"ad": "Web araması (Tavily/DuckDuckGo)", "bagli": None, "ayrinti": "internet servisi; Tavily anahtarı " + ("kayıtlı" if _key("tavily") else "yok (DuckDuckGo)"),
             "araclar": ("web_ara",)},
            {"ad": "Google Haberler RSS", "bagli": None, "ayrinti": "internet servisi (anahtarsız)", "araclar": ("haber",)},
            {"ad": "CoinGecko API", "bagli": None, "ayrinti": "internet servisi (anahtarsız)", "araclar": ("kripto_veri",)},
            {"ad": "Finnhub API", "bagli": _key("finnhub"), "ayrinti": "anahtar " + ("kayıtlı" if _key("finnhub") else "yok"), "araclar": ("hisse",)},
            {"ad": "JARVIS hafızası (bellek.db)", "bagli": _spec("bellek"), "ayrinti": "yerel", "araclar": ("hafiza_ara",)},
            {"ad": "Neural ortak hafıza (SQLite)", "bagli": True, "ayrinti": "yerel", "araclar": ("ortak_hafiza",)},
            {"ad": "GPU ölçümü (nvidia-smi)", "bagli": bool(shutil.which("nvidia-smi")), "ayrinti": "var" if shutil.which("nvidia-smi") else "yok", "araclar": ()},
        ]
        _cache = (time.time(), rows)
    out = []
    last: dict = {}
    if engine is not None:
        for e in engine.bus.query(types=("tool.completed", "tool.failed"), since_ts=time.time() - 7 * 86400, limit=2000):
            last[e.get("status")] = (e["timestamp"], e["event_type"] == "tool.completed")
    for r in rows:
        seen = [last[a] for a in r["araclar"] if a in last]
        lu = max(seen) if seen else None
        out.append({**{k: v for k, v in r.items() if k != "araclar"}, "araclar": list(r["araclar"]),
                    "son_kullanim": lu[0] if lu else None, "son_basarili": lu[1] if lu else None})
    return out
