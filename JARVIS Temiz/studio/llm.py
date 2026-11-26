"""Icerik degerlendirme / hafiza cikarimi icin dil modeli: YALNIZ Gemini (kullanicinin karari: beyin sadece Gemini).

Gemini kotasi dolarsa ya da internet yoksa sonuc "yok" doner; Studio sezgisel puanlamayla, hafiza cikarimi bir sonraki sefere kalir.
Yerel model (Ollama) bilerek KULLANILMAZ: bu dosya yerel bir servise baglanmaz ya da program baslatmaz.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Optional


log = logging.getLogger("jarvis.studio.llm")

_KEY = ""
# Model siralamasi modeller.py'de: en iyi ucretsiz Flash once, hata veren model bir sure atlanir, hizli yedekler sonda.


def set_key(key: str) -> None:
    global _KEY
    _KEY = key or ""


def _modeller():
    import modeller
    return modeller


def _strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return re.sub(r"^.*?</think>", "", text, flags=re.S).strip()


def _opts(types, timeout_ms: int):
    try:
        return types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:  # noqa: BLE001
        return types.HttpOptions(timeout=timeout_ms)


def gemini(prompt: str, temperature: float = 0.5, timeout_ms: int = 60_000, models: Optional[list] = None,
           meta: Optional[dict] = None) -> str:
    """meta verilirse (isteğe bağlı) kullanılan model ve Gemini'nin bildirdiği jeton sayıları içine yazılır."""
    key = _KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini anahtarı yok.")
    from google import genai
    from google.genai import types

    errors = []
    import modeller
    for model in (models or modeller.text_models()):
        t0 = time.time()
        try:
            client = genai.Client(api_key=key, http_options=_opts(types, modeller.attempt_timeout(model, timeout_ms)))
            resp = client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
            text = _strip_think(str(getattr(resp, "text", "") or ""))
            if text:
                if meta is not None:
                    um = getattr(resp, "usage_metadata", None)
                    meta.update(model=model, prompt_tokens=getattr(um, "prompt_token_count", None),
                                output_tokens=getattr(um, "candidates_token_count", None),
                                total_tokens=getattr(um, "total_token_count", None))
                modeller.mark_ok(model)
                log.info("gemini: %s (%.1f sn)", model, time.time() - t0)
                return text
            errors.append(f"{model}: bos")
        except Exception as exc:  # noqa: BLE001
            modeller.mark_failed(model, exc)
            errors.append(f"{model}: {str(exc)[:70]}")
            log.info("gemini %s olmadi: %s", model, str(exc)[:120])
    raise RuntimeError("Gemini cevap vermedi: " + "; ".join(errors[:2]))


def extract_json(text: str):
    """Metinden ilk gecerli JSON nesnesi ya da dizisini cikarir."""
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    pos = {o: text.find(o) for o in "[{"}
    order = sorted((o for o in "[{" if pos[o] != -1), key=lambda o: pos[o])   # en dıştaki yapı önce
    for opener in order:
        closer = "]" if opener == "[" else "}"
        start = text.find(opener)
        while start != -1:
            depth, in_str, esc = 0, False, False
            for i in range(start, len(text)):
                c = text[i]
                if in_str:
                    if esc:
                        esc = False
                    elif c == "\\":
                        esc = True
                    elif c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c == opener:
                    depth += 1
                elif c == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:i + 1])
                        except ValueError:
                            break
            start = text.find(opener, start + 1)
    return None


def ask_json(prompt: str, mode: str = "auto", schema: Optional[dict] = None, fast: bool = False):
    """(sonuc, kullanilan_model) dondurur. mode: auto (Gemini) ya da off. (Eski kayitlardaki "local" da Gemini'ye gider.)
    schema: eski cagrilarla uyum icin kabul edilir, kullanilmaz.
    fast: arka plan gorevleri icin kisa zaman asimi ve az model denemesi (kotayi/sureyi boguma)."""
    if mode == "off":
        return None, "yok"
    try:
        text = gemini(prompt, 0.3, 25_000, _modeller().text_models(limit=3)) if fast else gemini(prompt)
        obj = extract_json(text)
        if obj is not None:
            return obj, "gemini"
        log.info("gemini: JSON cikmadi")
    except Exception as exc:  # noqa: BLE001
        log.info("gemini kullanilamadi: %s", str(exc)[:140])
    return None, "yok"
