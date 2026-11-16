"""Konusma tanima: faster-whisper (MIT). GPU (CUDA) varsa int8_float16, yoksa CPU int8.

Cikti: {"language": "tr", "words": [{"w": "merhaba", "s": 1.2, "e": 1.6}], "segments": [{"s","e","text"}]}
Sonuc video basina onbellege yazilir; ayni video ikinci kez ucretsiz.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

from . import common

log = logging.getLogger("jarvis.studio.asr")

# Siraya gore denenir. 8 GB'lik kartta baska uygulamalar da bellek yiyebildigi icin kucukten buyuge degil,
# kalite/boyut dengesi iyi olandan baslayip bellek hatasinda kuculur.
GPU_MODELS = ["large-v3-turbo", "medium", "small"]
CPU_MODELS = ["small", "base"]

_model = None
_model_name = ""


def _load(models: list[str], device: str, compute: str):
    from faster_whisper import WhisperModel

    last = None
    for name in models:
        try:
            t0 = time.time()
            m = WhisperModel(name, device=device, compute_type=compute)
            log.info("whisper yuklendi: %s %s/%s (%.1f sn)", name, device, compute, time.time() - t0)
            return m, name
        except Exception as exc:  # noqa: BLE001
            last = exc
            log.warning("whisper %s yuklenemedi: %s", name, str(exc)[:150])
    raise RuntimeError(f"Konuşma tanıma modeli yüklenemedi: {last}")


def get_model():
    global _model, _model_name
    if _model is not None:
        return _model, _model_name
    if common.has_cuda():
        try:
            _model, _model_name = _load(GPU_MODELS, "cuda", "int8_float16")
            return _model, _model_name
        except Exception as exc:  # noqa: BLE001
            log.warning("GPU whisper olmadi, CPU'ya dusuluyor: %s", exc)
    _model, _model_name = _load(CPU_MODELS, "cpu", "int8")
    return _model, _model_name


def release_model() -> None:
    """GPU bellegini birakir (sonraki asamalarda Ollama/Gemini icin yer acar)."""
    global _model, _model_name
    _model, _model_name = None, ""
    try:
        import gc

        gc.collect()
    except Exception:  # noqa: BLE001
        pass


def transcribe(video: Path, key: str, progress: Optional[common.Progress] = None, language: str | None = None,
               force: bool = False) -> dict:
    cached = None if force else common.cache_load(key, "asr.json")
    if cached and cached.get("words") is not None and cached.get("v") == 2:
        log.info("konusma onbellekten alindi (%d kelime)", len(cached["words"]))
        return cached
    ff = common.find_ffmpeg()
    info = common.probe(ff, video)
    dur = info["duration"]
    if not info["has_audio"]:
        res = {"language": language or "", "words": [], "segments": [], "model": "", "duration": dur}
        common.cache_save(key, "asr.json", res)
        return res
    if progress:
        progress.set("ses çıkarılıyor", 2)
    wav = common.extract_audio(ff, video, common.cache_path(key, "audio16k.wav"))
    if progress:
        progress.set("konuşma tanıma modeli yükleniyor", 4)
    model, name = get_model()
    t0 = time.time()
    audio = common.load_wav_f32(wav)   # PyAV 19 faster-whisper'in kendi okuyucusuyla uyumsuz; biz okuyoruz
    seg_iter, ainfo = model.transcribe(
        audio, language=language, beam_size=5, vad_filter=True, word_timestamps=True,
        condition_on_previous_text=False, vad_parameters={"min_silence_duration_ms": 400})
    words, segments = [], []
    for seg in seg_iter:
        if progress:
            progress.set("konuşma yazıya çevriliyor", 5 + 30 * min(1.0, seg.end / max(dur, 1)))
        segments.append({"s": round(float(seg.start), 2), "e": round(float(seg.end), 2), "text": seg.text.strip(),
                         "lp": round(float(seg.avg_logprob), 2), "ns": round(float(seg.no_speech_prob), 2)})
        for w in seg.words or []:
            t = w.word.strip()
            if t:
                words.append({"w": t, "s": round(float(w.start), 2), "e": round(float(w.end), 2),
                              "p": round(float(w.probability), 2)})
    res = {"v": 2, "language": ainfo.language, "words": words, "segments": segments, "model": name,
           "duration": dur}
    log.info("konusma tanima: %s dil=%s %d kelime, %.1f sn (video %.0f sn)", name, ainfo.language,
             len(words), time.time() - t0, dur)
    common.cache_save(key, "asr.json", res)
    return res
