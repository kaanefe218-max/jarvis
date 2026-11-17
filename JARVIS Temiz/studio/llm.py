"""Icerik degerlendirme icin dil modeli: Gemini (ucretsiz anahtar) -> yerel Ollama -> yok.

Ucretsiz Gemini kotasi dolarsa ya da internet yoksa yerel Ollama modeline (GPU) dusulur; o da yoksa
sezgisel puanlama tek basina calisir. Cagrilar tek dosyada toplanir; baska modul dogrudan agi kullanmaz.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
import urllib.request
from typing import Optional

from . import common

log = logging.getLogger("jarvis.studio.llm")

_KEY = ""
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash-lite"]
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_PREFER = ["qwen3.5:4b", "qwen3.5:9b", "qwen3.5:2b", "llama3.1:latest"]
OLLAMA_EXE = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")


def set_key(key: str) -> None:
    global _KEY
    _KEY = key or ""


def _strip_think(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return re.sub(r"^.*?</think>", "", text, flags=re.S).strip()


def gemini(prompt: str, temperature: float = 0.5, timeout_ms: int = 60_000, models: Optional[list] = None) -> str:
    key = _KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini anahtarı yok.")
    from google import genai
    from google.genai import types

    try:
        opts = types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:  # noqa: BLE001
        opts = types.HttpOptions(timeout=timeout_ms)
    client = genai.Client(api_key=key, http_options=opts)
    errors = []
    for model in (models or GEMINI_MODELS):
        t0 = time.time()
        try:
            resp = client.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
            text = _strip_think(str(getattr(resp, "text", "") or ""))
            if text:
                log.info("gemini: %s (%.1f sn)", model, time.time() - t0)
                return text
            errors.append(f"{model}: bos")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{model}: {str(exc)[:70]}")
            log.info("gemini %s olmadi: %s", model, str(exc)[:120])
    raise RuntimeError("Gemini cevap vermedi: " + "; ".join(errors[:2]))


def _ollama_up() -> bool:
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=3):
            return True
    except Exception:  # noqa: BLE001
        return False


def _ollama_start() -> bool:
    if _ollama_up():
        return True
    if not os.path.isfile(OLLAMA_EXE):
        return False
    try:
        subprocess.Popen([OLLAMA_EXE, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))   # normal oncelik
    except Exception:  # noqa: BLE001
        return False
    for _ in range(20):
        time.sleep(1)
        if _ollama_up():
            return True
    return False


def ollama_model() -> Optional[str]:
    try:
        with urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=5) as r:
            names = [m["name"] for m in json.loads(r.read().decode())["models"]]
    except Exception:  # noqa: BLE001
        return None
    for p in OLLAMA_PREFER:
        if p in names:
            return p
    return names[0] if names else None


def ollama(prompt: str, temperature: float = 0.4, timeout: int = 240, schema: Optional[dict] = None) -> str:
    if not _ollama_start():
        raise RuntimeError("Ollama çalışmıyor.")
    model = ollama_model()
    if not model:
        raise RuntimeError("Ollama'da model yok.")
    body = json.dumps({"model": model, "stream": False, "think": False, "format": schema or "json",
                       "messages": [{"role": "user", "content": prompt}],
                       "options": {"temperature": temperature, "num_ctx": 8192, "num_predict": 3000}}).encode()
    req = urllib.request.Request(OLLAMA_URL + "/api/chat", body, {"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode())
    text = _strip_think((data.get("message") or {}).get("content", ""))
    if not text:
        raise RuntimeError("Ollama boş cevap verdi.")
    log.info("ollama: %s (%.1f sn)", model, time.time() - t0)
    return text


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
    """(sonuc, kullanilan_model) dondurur. mode: auto (Gemini->Ollama), local (Ollama), off.
    schema: Ollama icin yapilandirilmis cikti semasi (kok nesne olmali).
    fast: arka plan gorevleri icin kisa zaman asimi ve az model denemesi (kotayi/sureyi boguma)."""
    if mode == "off":
        return None, "yok"
    order = ["ollama"] if mode == "local" else ["gemini", "ollama"]
    for name in order:
        try:
            if name == "gemini":
                text = gemini(prompt, 0.3, 25_000, GEMINI_MODELS[:2]) if fast else gemini(prompt)
            else:
                text = ollama(prompt, schema=schema, timeout=120 if fast else 240)
            obj = extract_json(text)
            if obj is not None:
                return obj, name
            log.info("%s: JSON cikmadi", name)
        except Exception as exc:  # noqa: BLE001
            log.info("%s kullanilamadi: %s", name, str(exc)[:140])
    return None, "yok"
