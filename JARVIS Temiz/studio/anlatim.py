"""Anlatimli surum icin tek kisa Ingilizce cumle: kullanicinin kendi kaydi (ONERILEN) ya da yerel/cevrimici TTS.

Motorlar:
  dosya : kullanicinin kendi ses kaydi (wav/mp3/m4a...). Her zaman calisir, en dogal sonuc budur.
  sapi  : Windows'un yerel sesleri (SAPI5, internetsiz, ucretsiz). Robotik kalabilir: ONCE KISA ORNEK uretilir, kullanici dinleyip onaylar.
          Ticari kullanim: Windows ses lisansi bu surumde DOGRULANAMADI; kanalda ticari yayin oncesi kullanicinin kontrolu gerekir.
  edge  : Microsoft Edge okuma servisi (cevrimici, ucretsiz, resmi olmayan API). YEREL DEGIL; varsayilan KAPALI, yalniz acikca secilirse.
          Ticari kullanim kosullari dogrulanamadi.
Dogal ses elde edilemezse anlatimsiz (ASMR) surum zaten bagimsiz calisir.
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Optional

from . import common

log = logging.getLogger("jarvis.studio.anlatim")

ENGINES = ("dosya", "sapi", "edge")
MAX_WORDS = 12
MAX_SEC = 4.8


def suggest_line(topic: str = "") -> str:
    """LLM'siz sade, konusma dilinde acilis cumlesi onerisi (kullanici duzenler)."""
    t = (topic or "").strip().rstrip("?.! ")
    return f"Can we save this {t}?" if t else ""


def check_line(text: str) -> list[str]:
    w = (text or "").split()
    out = []
    if not w:
        out.append("Anlatım cümlesi boş.")
    if len(w) > MAX_WORDS:
        out.append(f"Cümle uzun ({len(w)} kelime); tek kısa cümle (≤{MAX_WORDS} kelime) önerilir.")
    return out


def sapi_voices() -> list[str]:
    try:
        import win32com.client

        sp = win32com.client.Dispatch("SAPI.SpVoice")
        return [v.GetDescription() for v in sp.GetVoices()]
    except Exception:  # noqa: BLE001
        return []


def _to_wav(src: Path, dst: Path) -> Path:
    r = subprocess.run([common.find_ffmpeg(), "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "48000", str(dst)],
                       capture_output=True, creationflags=common.NO_WINDOW)
    if r.returncode != 0 or not dst.is_file():
        raise RuntimeError("Ses dönüştürülemedi: " + r.stderr.decode("utf-8", "replace")[-160:])
    return dst


def tts_sapi(text: str, out: Path, voice_hint: str = "") -> Path:
    import win32com.client

    sp = win32com.client.Dispatch("SAPI.SpVoice")
    voices = sp.GetVoices()
    pick = None
    for i in range(voices.Count):
        d = voices.Item(i).GetDescription()
        if voice_hint and voice_hint.lower() in d.lower():
            pick = voices.Item(i)
            break
        if pick is None and ("english" in d.lower() or "en-us" in d.lower() or "zira" in d.lower() or "david" in d.lower()):
            pick = voices.Item(i)
    if pick is not None:
        sp.Voice = pick
    raw = out.with_suffix(".sapi.wav")
    fs = win32com.client.Dispatch("SAPI.SpFileStream")
    fs.Format.Type = 22                         # 22 kHz, 16 bit, mono
    fs.Open(str(raw), 3)
    sp.AudioOutputStream = fs
    sp.Rate = -1                                # biraz acele etmeden
    sp.Speak(text)
    fs.Close()
    try:
        return _to_wav(raw, out)
    finally:
        raw.unlink(missing_ok=True)


def tts_edge(text: str, out: Path, voice: str = "en-US-AriaNeural") -> Path:
    import edge_tts

    mp3 = out.with_suffix(".edge.mp3")
    asyncio.run(edge_tts.Communicate(text, voice, rate="-4%").save(str(mp3)))
    try:
        return _to_wav(mp3, out)
    finally:
        mp3.unlink(missing_ok=True)


def make_voice(text: str, engine: str, out: Path, file: str = "", voice_hint: str = "") -> Path:
    """Anlatim sesini `out` (wav) olarak uretir/hazirlar. Hata durumunda RuntimeError (cagiran anlatimsiz surume doner)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if engine == "dosya":
        p = Path(file.strip().strip('"'))
        if not p.is_file():
            raise RuntimeError("Anlatım ses dosyası bulunamadı: " + str(file))
        return _to_wav(p, out)
    if engine == "sapi":
        return tts_sapi(text, out, voice_hint)
    if engine == "edge":
        return tts_edge(text, out)
    raise RuntimeError("Bilinmeyen anlatım motoru: " + engine)


def preview(text: str, engine: str, folder: Path, file: str = "") -> Optional[Path]:
    """Render'dan once dinlenecek kisa ornek (anlatim_ornek.wav)."""
    return make_voice(text, engine, folder / "anlatim_ornek.wav", file)
