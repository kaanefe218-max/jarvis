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
import os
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
    "bilgi": "Meraklı, akıcı ve samimi bir şekilde, hızlı tempoda oku",     # 'biliyor muydun' gibi konuşma diline benzeyen ifade YOK: model onu sesli okuyordu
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


RATE_ROUNDS = 7                          # dakikalik kota (429) varken bir sahne icin en fazla 7 tur (6 bekleme)
MAX_WAIT = 45.0                          # tek bekleme ust siniri (sn)


def _per_day(msg: str) -> bool:
    low = msg.lower()
    return "perday" in low or "per day" in low or "daily" in low


def _retry_delay(msg: str) -> float:
    """Google 'Please retry in 12.3s' / retryDelay: '12s' der; yoksa 20 sn. 5-45 sn arasina kisitlanir."""
    m = re.search(r"retry in ([\d.]+)\s*s", msg, re.I) or re.search(r"retrydelay\W+([\d.]+)\s*s", msg, re.I)
    try:
        v = float(m.group(1)) if m else 20.0
    except ValueError:
        v = 20.0
    return min(MAX_WAIT, max(5.0, v))


def _short_wait(names: list[str]) -> Optional[float]:
    """Modellerden en erken acilacak olanin kalan suresi; hepsi uzun sure (404/gunluk kota) kapaliysa None (beklemenin anlami yok)."""
    now = time.monotonic()
    with _dead_lock:
        left = [_dead.get(n, 0) - now for n in names]
    live = [x for x in left if 0 < x <= MAX_WAIT + 2]      # yalniz kisa sureli (dakikalik kota) kapali olanlar
    return max(1.0, min(live)) if live else None


def gemini_tts_clip(text: str, tone: str, voice: str, key: str, cancel=None,
                    models: Optional[list[str]] = None, timeout_ms: int = 45_000) -> bytes:
    """Metin -> ham 24 kHz int16 mono PCM (tek sahne ya da tum senaryo). Modeller sirayla denenir; hepsi basarisizsa RuntimeError."""
    from google import genai
    from google.genai import types

    prompt = f"{STYLE.get(tone, STYLE['makara'])}: {text}"
    try:
        opts = types.HttpOptions(timeout=timeout_ms, api_version="v1beta", retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:  # noqa: BLE001 - eski SDK
        opts = types.HttpOptions(timeout=timeout_ms, api_version="v1beta")
    client = genai.Client(api_key=key, http_options=opts)
    cfg = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(language_code="tr-TR", voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))))
    need = max(0.5, 0.12 * len(text.split()))           # bundan kisa ses = kesilmis/bos cevap
    errors: list[str] = []
    names = list(models or TTS_MODELS)
    for rnd in range(RATE_ROUNDS):
        for model in names:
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
                        # dakikalik sinir (RPM) saniyeler icinde acilir: kisa sure atla; GUNLUK kota ise bu is icin vazgec
                        _kill(model, 3600 if _per_day(msg) else _retry_delay(msg) + 1.0)
                        break                            # siradaki modeli dene
                    time.sleep(1.5)                      # 5xx / zaman asimi: bir kez daha
        # hicbiri olmadiysa: yalniz KISA sureli (dakikalik) kota yuzundense bekleyip yeniden dene (ses degismesin, Edge'e dusme)
        wait = _short_wait(names)
        if wait is None or rnd == RATE_ROUNDS - 1:
            break
        log.info("gemini tts dakikalik sinirda, %.0f sn bekleniyor (%d/%d)", wait, rnd + 1, RATE_ROUNDS - 1)
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            time.sleep(0.5)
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


def _recognize(samples) -> Optional[list[tuple[str, float, float]]]:
    """Whisper ile kelime zamanlari [(kelime, bas, bit)]; model/hata varsa None (cagiran tahmine duser)."""
    import numpy as np

    model = _asr_model()
    if model is None or samples.size < SR // 4:
        return None
    try:
        idx = np.arange(0, samples.size, SR / 16000.0)
        a16 = np.interp(idx, np.arange(samples.size), samples).astype(np.float32)
        segs, _ = model.transcribe(a16, language="tr", word_timestamps=True, beam_size=1, vad_filter=False,
                                   condition_on_previous_text=False)
        return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or []) if w.word.strip()]
    except Exception as exc:  # noqa: BLE001
        log.info("hizalama olmadi, tahmin kullaniliyor: %s", str(exc)[:100])
        return None


def lead_in_cut(script: list[str], rec: list[tuple[str, float, float]]) -> Optional[float]:
    """TTS bazen stil talimatinin bir kismini SESLI okur ('Biliyor muydun tadinda hizli tempoda' ... sonra asil metin). Taninan ilk kelimeler
    senaryonun basi degilse ve senaryonun ilk kelimeleri hemen ardindan geliyorsa, kesilecek an (sn) doner; yoksa None."""
    if len(script) < 2 or len(rec) < 3:
        return None
    s0, s1 = norm_word(script[0]), norm_word(script[1])
    norm = [norm_word(w) for w, _, _ in rec]
    if norm[0] == s0:
        return None                                              # normal baslangic
    for j in range(1, min(len(rec) - 1, 9)):
        if norm[j] == s0 and norm[j + 1] == s1:
            start = rec[j][1]
            return max(0.0, start - 0.06) if start > 0.35 else None
    return None


def match_ratio(script: list[str], rec: list[tuple[str, float, float]]) -> float:
    """Senaryo kelimelerinin kacta kaci taninan kelimelerle birebir eslesti (0-1)."""
    if not script:
        return 0.0
    a = [norm_word(w) for w in script]
    b = [norm_word(w) for w, _, _ in rec]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(i2 - i1 for tag, i1, i2, _j1, _j2 in sm.get_opcodes() if tag == "equal") / len(a)


def align_scene(samples, text: str) -> list[tuple[float, float]]:
    """Sahne sesi (float32, 24 kHz) + metin -> her senaryo kelimesi icin (basla, bit) sn."""
    script = text.split()
    dur = samples.size / SR
    rec = _recognize(samples)
    if rec is None:
        return estimate_times(script, dur)
    return map_to_script(script, rec, dur)


# ------------------------------------------------------------------------------------------------- ana islev

class BatchUnusable(Exception):
    """Tek istekli anlatim guvenle bolunemedi (hizalama yok/zayif): sahne sahne yonteme donulur."""


BATCH_TIMEOUT_MS = 120_000
MIN_MATCH = 0.80                         # taninan kelimelerin senaryoyla eslesme orani; altinda sahne sinirlari guvenilmez
MIN_SCENE_S = 0.6


def narrate_gemini_batch(scenes: list[dict], tone: str, voice: str, key: str, cancel=None,
                         progress: Optional[Callable[[int], None]] = None) -> dict:
    """TUM senaryoyu TEK Gemini TTS istegiyle okut (ucretsiz kota gunde 10 istek: sahne basi istek 1 videoda biterdi),
    sonra whisper kelime zamanlariyla sahne sinirlarini bul. Cikti `narrate_gemini` ile ayni bicimde.
    Whisper yoksa / senaryoyla yeterince eslesmezse BatchUnusable (TTS istegi harcanmadan ya da sonrasinda sahne sahne yonteme donulur)."""
    import numpy as np

    voice = voice if voice in GEMINI_VOICES else DEFAULT_VOICE
    toks_per = [sc["text"].split() for sc in scenes]
    if not scenes or not all(toks_per):
        raise BatchUnusable("bos sahne")
    if _asr_model() is None:
        raise BatchUnusable("hizalama modeli yok: sinirlar bulunamaz")           # istek harcamadan vazgec
    lines = []
    for sc in scenes:
        t = sc["text"].strip()
        lines.append(t if re.search(r"[.!?…]$", t) else t + ".")
    pcm = gemini_tts_clip("\n".join(lines), tone, voice, key, cancel, timeout_ms=BATCH_TIMEOUT_MS)
    if progress:
        progress(60)
    samples = process_clip(pcm)
    dur = samples.size / SR
    script = [w for toks in toks_per for w in toks]
    rec = _recognize(samples)
    if rec is None:
        raise BatchUnusable("hizalama olmadi")
    cut = lead_in_cut(script, rec)
    if cut:                                                     # okunmus stil talimatini at: asil metin 0. saniyede baslasin
        log.info("seslendirme basindaki %.1f sn'lik talimat metni kesildi", cut)
        samples = samples[int(cut * SR):]
        dur = samples.size / SR
        rec = [(w, max(0.0, s - cut), max(0.0, e - cut)) for w, s, e in rec if s >= cut - 0.02]
    ratio = match_ratio(script, rec)
    if ratio < MIN_MATCH:
        raise BatchUnusable(f"ses senaryoyla yeterince eslesmedi (%{ratio * 100:.0f})")
    spans = map_to_script(script, rec, dur)
    firsts, lasts, k = [], [], 0
    for toks in toks_per:
        firsts.append(k)
        lasts.append(k + len(toks) - 1)
        k += len(toks)
    bounds = [0.0]
    for i in range(len(scenes) - 1):
        e, s = spans[lasts[i]][1], spans[firsts[i + 1]][0]
        bounds.append(max(bounds[-1], (e + s) / 2.0 if s >= e else e))      # sahneler arasi susmanin ortasi
    bounds.append(dur)
    durations = [bounds[i + 1] - bounds[i] for i in range(len(scenes))]
    if min(durations) < MIN_SCENE_S:
        raise BatchUnusable("bir sahne cok kisa cikti: sinirlar guvenilmez")
    words = []
    for toks, f in zip(toks_per, firsts):
        words.append([{"t": w, "s": round(spans[f + j][0], 3), "e": round(min(dur, spans[f + j][1]), 3)}
                      for j, w in enumerate(toks)])
    release_asr()
    if progress:
        progress(100)
    log.info("gemini tts: tek istek, %d sahne, %.1f sn, eslesme %%%.0f", len(scenes), dur, ratio * 100)
    return {"wav": to_wav_bytes(samples), "durations": durations, "words": words, "engine": "gemini"}


def narrate_gemini(scenes: list[dict], tone: str, voice: str, key: str, cancel=None,
                   progress: Optional[Callable[[int], None]] = None, align: bool = True) -> dict:
    """Once TEK istekle (kota dostu), olmazsa sahne sahne (2 paralel) Gemini TTS. Donus: {"wav": bytes, "durations": [...],
    "words": [[{"t","s","e"}]], "engine": "gemini"}. Herhangi bir sahne olmazsa RuntimeError (cagiran Edge TTS'e duser: tek ses tutarli kalsin).
    JARVIS_REELS_TTS_BATCH=0 tek istegi kapatir."""
    if align and os.environ.get("JARVIS_REELS_TTS_BATCH", "1") != "0":
        try:
            return narrate_gemini_batch(scenes, tone, voice, key, cancel, progress)
        except BatchUnusable as exc:
            log.info("tek istekli anlatim olmadi (%s); sahne sahne okutuluyor", exc)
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
        clip = process_clip(pcm)
        try:                                                    # okunmus stil talimati varsa at (yalniz ilk ~5 sn taninir)
            head = _recognize(clip[: int(5 * SR)])
            cut = lead_in_cut(scenes[i]["text"].split(), head) if head else None
            if cut:
                clip = clip[int(cut * SR):]
        except Exception:  # noqa: BLE001
            pass
        return clip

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
