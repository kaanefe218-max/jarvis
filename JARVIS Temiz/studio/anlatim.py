r"""Anlatimli surum icin tek kisa Ingilizce cumle: kullanicinin kendi kaydi (ONERILEN) ya da yerel/cevrimici TTS.

Motorlar:
  dosya : kullanicinin kendi ses kaydi (wav/mp3/m4a...). Her zaman calisir, en dogal sonuc budur.
  sapi  : Windows'un yerel sesleri (SAPI5, internetsiz, ucretsiz). Robotik kalabilir: ONCE KISA ORNEK uretilir, kullanici dinleyip onaylar.
          Ticari kullanim: Windows ses lisansi bu surumde DOGRULANAMADI; kanalda ticari yayin oncesi kullanicinin kontrolu gerekir.
  edge  : Microsoft Edge okuma servisi (cevrimici, ucretsiz, resmi olmayan API). YEREL DEGIL; varsayilan KAPALI, yalniz acikca secilirse.
          Ticari kullanim kosullari dogrulanamadi.
  kokoro: Kokoro-82M (Apache-2.0) ONNX ile YEREL ve internetsiz; kokoro-onnx paketi + %APPDATA%\JARVIS Temiz\models\kokoro\ icindeki
          iki model dosyasi gerekir (yoksa acik hata verir, diger motorlar etkilenmez). SAPI'den belirgin daha dogal. Model dosyalari
          github.com/thewh1teagle/kokoro-onnx (model-files-v1.0) surumunden gelir; indirmek `kokoro_indir()`.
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

ENGINES = ("dosya", "kokoro", "sapi", "edge")
KOKORO_VOICE = "am_michael"
KOKORO_SPEED = 0.95
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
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


def kokoro_dir() -> Path:
    import os
    return Path(os.environ.get("JARVIS_KOKORO_DIR") or (common.APP_DIR / "models" / "kokoro"))


def kokoro_ready() -> bool:
    """Paket kurulu ve iki model dosyasi yerinde mi (agi/modeli yuklemeden)."""
    try:
        import importlib.util
        if importlib.util.find_spec("kokoro_onnx") is None:
            return False
    except Exception:  # noqa: BLE001
        return False
    d = kokoro_dir()
    return all((d / f).is_file() and (d / f).stat().st_size > 1_000_000 for f in KOKORO_FILES)


def kokoro_indir(progress=None) -> None:
    """Model dosyalarini (≈350 MB) bir kez indirir; yalniz github.com/thewh1teagle/kokoro-onnx (https). Eksik/yarim dosya yeniden indirilir."""
    import urllib.request
    d = kokoro_dir()
    d.mkdir(parents=True, exist_ok=True)
    for f in KOKORO_FILES:
        dst = d / f
        if dst.is_file() and dst.stat().st_size > 1_000_000:
            continue
        tmp = dst.with_suffix(dst.suffix + ".part")
        with urllib.request.urlopen(KOKORO_URL + f, timeout=60) as r, open(tmp, "wb") as fh:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                fh.write(b)
        tmp.replace(dst)


_KOKORO = None


def tts_kokoro(text: str, out: Path, voice: str = "") -> Path:
    global _KOKORO
    if not kokoro_ready():
        raise RuntimeError("Kokoro hazır değil: `pip install kokoro-onnx` ve model dosyaları gerekir (anlatim.kokoro_indir).")
    import numpy as np
    from kokoro_onnx import Kokoro

    d = kokoro_dir()
    if _KOKORO is None:
        _KOKORO = Kokoro(str(d / KOKORO_FILES[0]), str(d / KOKORO_FILES[1]))
    v = voice if voice in _KOKORO.get_voices() else KOKORO_VOICE
    samples, sr = _KOKORO.create(text, voice=v, speed=KOKORO_SPEED, lang="en-us")
    if len(samples) < sr * 0.3:
        raise RuntimeError("Kokoro boş/çok kısa ses üretti.")
    raw = out.with_suffix(".kokoro.wav")
    import wave
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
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
    if engine == "kokoro":
        return tts_kokoro(text, out, voice_hint)
    if engine == "sapi":
        return tts_sapi(text, out, voice_hint)
    if engine == "edge":
        return tts_edge(text, out)
    raise RuntimeError("Bilinmeyen anlatım motoru: " + engine)


def preview(text: str, engine: str, folder: Path, file: str = "") -> Optional[Path]:
    """Render'dan once dinlenecek kisa ornek (anlatim_ornek.wav)."""
    return make_voice(text, engine, folder / "anlatim_ornek.wav", file)
