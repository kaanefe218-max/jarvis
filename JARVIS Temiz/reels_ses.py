"""Reels seslendirmesi: dogal Gemini TTS (ucretsiz anahtarla calisir) + kelime zamanli altyazi icin hizalama.

Akis: sahne metni -> Gemini TTS (stil talimatli, 24 kHz PCM) -> bas/son sessizlik kirpma + ses seviyesi dengeleme ->
sahneler arasi kisa nefes boslugu -> faster-whisper ile KELIME ZAMANLARI (senaryo kelimelerine eslenir; olmazsa
orantili tahmin). Gemini TTS olmazsa (kota/ag) reels.py Edge TTS'e (WordBoundary ile gercek kelime zamanlari) duser.
Bu modul `import jarvis/reels` yapmaz; reels.py cagirir.
"""
from __future__ import annotations

import difflib
import io
import logging
import re
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

log = logging.getLogger("jarvis.reels")

SR = 24000                               # Gemini TTS cikisi: 24 kHz, 16 bit, mono
GAP_S = 0.18                             # sahneler arasi nefes
LEAD_S, TAIL_S = 0.05, 0.12              # kirpmadan sonra birakilan pay
TARGET_RMS = 0.1                         # ~ -20 dBFS
TTS_MODELS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-3.8-flash-tts"]
DEFAULT_VOICE = "Puck"
GEMINI_VOICES = ["Puck", "Charon", "Orus", "Fenrir", "Kore", "Aoede", "Leda", "Zephyr"]

STYLE = {
    "makara": "Esprili, samimi, enerjik ve tempolu bir Türk içerik üreticisi gibi, rahat bir konuşma diliyle oku",
    "ciddi": "Net, güven veren, sakin ve akıcı bir sunucu gibi oku",
    "motivasyon": "Coşkulu, tempolu, insanı harekete geçiren bir konuşmacı gibi oku",
    "hikaye": "Merak uyandıran bir hikaye anlatıcısı gibi, doğal vurgu ve kısa duraklamalarla oku",
    "bilgi": "Meraklı, akıcı ve samimi bir şekilde, 'biliyor muydun' tadında, hızlı tempoda oku",
}

_dead: dict[str, float] = {}             # model -> ne zamana kadar atlanir
_dead_lock = threading.Lock()


class Cancelled(Exception):
    pass


def _fold(s: str) -> str:
    s = s.replace("İ", "i").replace("I", "ı").lower()
    return s.translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))


def norm_word(w: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", _fold(w))


# ------------------------------------------------------------------------------------------------- Gemini TTS

def _model_ok(name: str) -> bool:
    with _dead_lock:
        return _dead.get(name, 0) <= time.monotonic()


def _kill(name: str, seconds: float) -> None:
    with _dead_lock:
        _dead[name] = time.monotonic() + seconds


def gemini_tts_clip(text: str, tone: str, voice: str, key: str, cancel=None,
                    models: Optional[list[str]] = None) -> bytes:
    """Tek sahne metni -> ham 24 kHz int16 mono PCM. Modeller sirayla denenir; hepsi basarisizsa RuntimeError."""
    from google import genai
    from google.genai import types

    prompt = f"{STYLE.get(tone, STYLE['makara'])}: {text}"
    try:
        opts = types.HttpOptions(timeout=45_000, api_version="v1beta", retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:  # noqa: BLE001 - eski SDK
        opts = types.HttpOptions(timeout=45_000, api_version="v1beta")
    client = genai.Client(api_key=key, http_options=opts)
    cfg = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(language_code="tr-TR", voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))))
    need = max(0.5, 0.12 * len(text.split()))           # bundan kisa ses = kesilmis/bos cevap
    errors: list[str] = []
    for model in (models or TTS_MODELS):
        if not _model_ok(model):
            continue
        for attempt in range(2):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            try:
                r = client.models.generate_content(model=model, contents=prompt, config=cfg)
                data = r.candidates[0].content.parts[0].inline_data.data
                if len(data) / (2 * SR) >= need:
                    return bytes(data)
                errors.append(f"{model}: cok kisa ses")
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                errors.append(f"{model}: {msg[:70]}")
                if "404" in msg or "NOT_FOUND" in msg:
                    _kill(model, 6 * 3600)
                    break
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    _kill(model, 120)
                    break                                # siradaki modeli dene
                time.sleep(1.5)                          # 5xx / zaman asimi: bir kez daha
    log.warning("gemini tts olmadi: %s", errors[-3:])
    raise RuntimeError("Gemini seslendirmesi yapılamadı.")


# ------------------------------------------------------------------------------------------------- ses isleme

def process_clip(pcm: bytes):
    """Bas/son sessizligi kirp, ses seviyesini dengele, tepe sinirla. float32 [-1,1] dizi dondurur."""
    import numpy as np

    a = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    if a.size == 0:
        return a
    win = max(1, int(SR * 0.01))
    env = np.convolve(np.abs(a), np.ones(win, dtype=np.float32) / win, mode="same")
    thr = max(0.004, 0.02 * float(env.max()))
    idx = np.flatnonzero(env > thr)
    if idx.size:
        a = a[max(0, idx[0] - int(LEAD_S * SR)): min(a.size, idx[-1] + int(TAIL_S * SR))]
    voiced = a[np.abs(a) > thr]
    rms = float(np.sqrt(np.mean(voiced ** 2))) if voiced.size else 0.0
    if rms > 1e-4:
        a = a * min(4.0, TARGET_RMS / rms)
    peak = float(np.abs(a).max()) if a.size else 0.0
    if peak > 0.95:
        a = a * (0.95 / peak)
    return a


def to_wav_bytes(samples) -> bytes:
    import numpy as np

    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------------- hizalama

_asr = {"model": None, "name": ""}
_asr_lock = threading.Lock()


def _asr_model():
    """Hizalama icin kucuk whisper (GPU varsa orada, yoksa CPU). Yuklenemezse None."""
    with _asr_lock:
        if _asr["model"] is not None:
            return _asr["model"]
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:  # noqa: BLE001
            log.info("hizalama icin faster-whisper yok: %s", exc)
            return None
        attempts = []
        try:
            from studio import common

            if common.has_cuda():
                attempts.append(("small", "cuda", "int8_float16"))
        except Exception:  # noqa: BLE001
            pass
        attempts += [("small", "cpu", "int8"), ("base", "cpu", "int8")]
        for name, dev, comp in attempts:
            try:
                t0 = time.time()
                _asr["model"] = WhisperModel(name, device=dev, compute_type=comp)
                _asr["name"] = f"{name}/{dev}"
                log.info("hizalama modeli: %s %s (%.1f sn)", name, dev, time.time() - t0)
                return _asr["model"]
            except Exception as exc:  # noqa: BLE001
                log.info("hizalama modeli %s/%s olmadi: %s", name, dev, str(exc)[:100])
        return None


def release_asr() -> None:
    with _asr_lock:
        _asr["model"] = None
    try:
        import gc

        gc.collect()
    except Exception:  # noqa: BLE001
        pass


def estimate_times(words: list[str], dur: float) -> list[tuple[float, float]]:
    """Ses analizi yokken: kelime uzunlugu + noktalamada kisa duraklama agirligiyla orantili dagit."""
    if not words:
        return []
    weights = [len(w) + 2 + (4 if re.search(r"[.!?]$", w) else 2 if re.search(r"[,;:]$", w) else 0) for w in words]
    total = float(sum(weights))
    out, t = [], 0.0
    for w, wt in zip(words, weights):
        d = dur * wt / total
        out.append((t, t + d))
        t += d
    return out


def map_to_script(script: list[str], rec: list[tuple[str, float, float]], dur: float) -> list[tuple[float, float]]:
    """Whisper kelimelerini (yanlis tanimalar olabilir) senaryo kelimelerine esle; bosluklari araliklarla doldur."""
    n = len(script)
    if n == 0:
        return []
    if not rec:
        return estimate_times(script, dur)
    a = [norm_word(w) for w in script]
    b = [norm_word(w) for w, _, _ in rec]
    times: list[Optional[tuple[float, float]]] = [None] * n
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = (rec[j1 + k][1], rec[j1 + k][2])
        elif tag == "replace" and (i2 - i1) == (j2 - j1):
            for k in range(i2 - i1):
                times[i1 + k] = (rec[j1 + k][1], rec[j1 + k][2])
    # eslesmeyen senaryo kelimeleri: onceki/sonraki capalar arasina agirlikli dagit
    i = 0
    while i < n:
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < n and times[j] is None:
            j += 1
        left = times[i - 1][1] if i > 0 and times[i - 1] else 0.0
        right = times[j][0] if j < n and times[j] else dur
        right = max(right, left + 0.08 * (j - i))
        for k, (s, e) in enumerate(estimate_times(script[i:j], right - left)):
            times[i + k] = (left + s, left + e)
        i = j
    out, prev = [], 0.0
    for s, e in times:                                   # tek yonlu artan, en az 80 ms
        s = max(s, prev)
        e = max(e, s + 0.08)
        out.append((s, e))
        prev = s
    return out


def align_scene(samples, text: str) -> list[tuple[float, float]]:
    """Sahne sesi (float32, 24 kHz) + metin -> her senaryo kelimesi icin (basla, bit) sn."""
    import numpy as np

    script = text.split()
    dur = samples.size / SR
    model = _asr_model()
    if model is None or samples.size < SR // 4:
        return estimate_times(script, dur)
    try:
        idx = np.arange(0, samples.size, SR / 16000.0)
        a16 = np.interp(idx, np.arange(samples.size), samples).astype(np.float32)
        segs, _ = model.transcribe(a16, language="tr", word_timestamps=True, beam_size=1, vad_filter=False,
                                   condition_on_previous_text=False)
        rec = [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or []) if w.word.strip()]
        return map_to_script(script, rec, dur)
    except Exception as exc:  # noqa: BLE001
        log.info("hizalama olmadi, tahmin kullaniliyor: %s", str(exc)[:100])
        return estimate_times(script, dur)


# ------------------------------------------------------------------------------------------------- ana islev

def narrate_gemini(scenes: list[dict], tone: str, voice: str, key: str, cancel=None,
                   progress: Optional[Callable[[int], None]] = None, align: bool = True) -> dict:
    """Her sahneyi Gemini TTS ile okut (2 paralel). Donus: {"wav": bytes, "durations": [...], "words": [[{"t","s","e"}]],
    "engine": "gemini"}. Herhangi bir sahne olmazsa RuntimeError (cagiran Edge TTS'e duser: tek ses tutarli kalsin)."""
    voice = voice if voice in GEMINI_VOICES else DEFAULT_VOICE
    n = len(scenes)
    done = [0]
    lock = threading.Lock()

    def one(i: int):
        pcm = gemini_tts_clip(scenes[i]["text"], tone, voice, key, cancel)
        with lock:
            done[0] += 1
            if progress:
                progress(int(100 * done[0] / n))
        return process_clip(pcm)

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="reels-tts") as ex:
        clips = list(ex.map(one, range(n)))
    import numpy as np

    gap = np.zeros(int(GAP_S * SR), dtype=np.float32)
    durations, words, parts, t = [], [], [], 0.0
    for sc, c in zip(scenes, clips):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        toks = sc["text"].split()
        spans = align_scene(c, sc["text"]) if align else estimate_times(toks, c.size / SR)
        words.append([{"t": w, "s": round(t + s, 3), "e": round(t + e, 3)} for w, (s, e) in zip(toks, spans)])
        d = c.size / SR + GAP_S
        durations.append(d)
        parts += [c, gap]
        t += d
    if align:
        release_asr()
    return {"wav": to_wav_bytes(np.concatenate(parts)), "durations": durations, "words": words, "engine": "gemini"}
