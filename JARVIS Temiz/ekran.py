"""Ekran karesini Gemini'ye (normal goruntu cagrisi, ucretsiz katman) cozumletir; sonucu METIN olarak dondurur.

KULLANICININ canli (Live) oturumuna tek seferlik kare gondermek guvenilir degil (model karenin icerigini gormeden uyduruyor;
test edildi). Bu yuzden kare ayri bir cagriyla cozulur, cevap arac sonucu olarak Live oturuma doner.
Yol: AYRI, araçsiz kisa Live oturumu (client_content icinde gorsel parcasi; 2026-11-25'te 8/8 yaziyi birebir okudu, 1,4-11 sn, generate_content
kotasindan bagimsiz) -> lite modeller -> diger modeller.
Kare yalnizca kullanici isteyince gonderilir, diske yazilmaz.
"""
from __future__ import annotations

import logging
import os
import time

log = logging.getLogger("jarvis.ekran")

PROMPT = """Bu, kullanicinin bilgisayar ekraninin goruntusu. Turkce ve KISA cevap ver (en fazla 4 cumle, sesli okunacak).
Once hangi program/sayfa acik oldugunu, sonra ekrandaki onemli yazilari ve icerigi soyle. Yazilari oldugu gibi oku, uydurma.
{soru}
Sifre, kart/IBAN/kimlik numarasi, ozel mesaj icerigi gibi hassas bilgileri OKUMA; varsa sadece 'hassas bilgi var' de."""


ROUNDS_WAIT = (2.0, 4.0)        # gecici hatada (503/504/429) turlar arasi bekleme


def _why(errors: list[str]) -> str:
    """Hata listesinden DOGRU sebep ('kota' ile 'yogun' karistirilmasin)."""
    t = " ".join(errors).lower()
    busy, quota = any(x in t for x in ("503", "504", "unavailable", "deadline", "overloaded")), any(x in t for x in ("429", "resource_exhausted", "quota"))
    if busy and quota:
        return "Gemini görüntü modelleri hem yoğun hem bazılarının kotası dolu."
    if quota:
        return "Gemini görüntü kotası dolmuş."
    if busy:
        return "Gemini görüntü modelleri şu an çok yoğun (Google tarafında)."
    return "Gemini görüntü çağrısı başarısız oldu."


LIVE_MODELS = ("gemini-3.1-flash-live-preview", "gemini-3.8-live")


async def _live_once(key: str, model: str, jpeg: bytes, prompt: str, schema: dict | None) -> str:
    from google import genai
    from google.genai import types
    import json as _json
    cfg = {"response_modalities": ["AUDIO"], "output_audio_transcription": types.AudioTranscriptionConfig()}
    if schema:
        cfg["tools"] = [{"function_declarations": [{"name": "sonuc", "description": "Gorselden gorduklerini bildirir. Cevabi YALNIZ bu araci cagirarak ver.",
                                                    "parameters": {"type": "OBJECT", "properties": schema, "required": list(schema)}}]}]
    client = genai.Client(api_key=key, http_options={"api_version": "v1alpha"})
    out = ""
    async with client.aio.live.connect(model=model, config=types.LiveConnectConfig(**cfg)) as s:
        await s.send_client_content(turns=types.Content(role="user", parts=[types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"), types.Part(text=prompt)]),
                                    turn_complete=True)
        async for m in s.receive():
            if m.tool_call and m.tool_call.function_calls:
                return _json.dumps(dict(m.tool_call.function_calls[0].args or {}), ensure_ascii=False)
            sc = m.server_content
            if sc and sc.output_transcription and sc.output_transcription.text:
                out += sc.output_transcription.text
            if sc and sc.turn_complete:
                break
    return "" if schema else out.strip()


def live_look(key: str, jpeg: bytes, prompt: str, schema: dict | None = None, timeout_s: float = 12.0) -> str:
    """Kullanicinin oturumundan AYRI kisa Live oturumu (dis arac yok). Olmazsa bos."""
    import asyncio
    for model in LIVE_MODELS:
        t0 = time.time()
        try:
            txt = asyncio.run(asyncio.wait_for(_live_once(key, model, jpeg, prompt, schema), timeout_s))
            if txt:
                log.info("gorsel cozumlendi: %s (canli, %.1f sn)", model, time.time() - t0)
                return txt
        except Exception as exc:  # noqa: BLE001
            log.info("canli gorsel olmadi: %s %s", model, type(exc).__name__)
    return ""


def look(jpeg: bytes, prompt: str, json_mode: bool = False, timeout_ms: int = 30_000, budget_s: float = 25.0, schema: dict | None = None) -> tuple[bool, str]:
    """Gorseli GERCEK gorsel girdisi olarak Gemini'ye verir: (True, metin) ya da (False, sebep). Gecici hatada soguma listesi yok sayilip tekrar denenir."""
    from google import genai
    from google.genai import types
    from studio import llm
    import modeller
    key = llm._KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return False, "Gemini anahtarı yok."
    parts = [types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"), prompt]
    errors: list[str] = []
    dead: set[str] = set()
    if not json_mode or schema:
        # cevap hep arac argumani olarak istenir: sesli anlatim uzunlugu kadar (15+ sn) beklenmez
        txt = live_look(key, jpeg, prompt, schema if json_mode else {"cevap": {"type": "STRING"}})
        if txt and not json_mode:
            txt = str(llm.extract_json(txt).get("cevap") or "").strip()
        if txt:
            return True, txt
    t_end = time.monotonic() + budget_s
    for k in range(len(ROUNDS_WAIT) + 1):
        avail = modeller.text_models()                       # sesli cevap bekliyor: once hizli (lite) modeller, olmazsa digerleri
        order = [m for m in avail if m not in modeller.BEST] + [m for m in avail if m in modeller.BEST]
        order += [m for m in (*modeller.LITE, *modeller.BEST[:3]) if m not in order]        # sogumadakiler de son care olarak
        for model in order:
            if model in dead or time.monotonic() > t_end:
                continue
            t0 = time.time()
            try:
                client = genai.Client(api_key=key, http_options=llm._opts(types, min(modeller.attempt_timeout(model, timeout_ms), max(10_000, int((t_end - time.monotonic()) * 1000)))))
                cfg = {"temperature": 0.2, "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True)}
                if json_mode:
                    cfg["response_mime_type"] = "application/json"
                r = client.models.generate_content(model=model, contents=parts, config=types.GenerateContentConfig(**cfg))
                text = (getattr(r, "text", "") or "").strip()
                if text:
                    modeller.mark_ok(model)
                    log.info("gorsel cozumlendi: %s (%.1f sn)", model, time.time() - t0)
                    return True, text
                errors.append(f"{model}: bos")
            except Exception as exc:  # noqa: BLE001
                modeller.mark_failed(model, exc)
                msg = f"{type(exc).__name__} {exc}".lower()
                errors.append(f"{model}: {msg[:90]}")
                if any(x in msg for x in ("404", "not_found", "429", "resource_exhausted")):
                    dead.add(model)                          # bu cagrida tekrar denemenin yarari yok
        if k < len(ROUNDS_WAIT) and time.monotonic() + ROUNDS_WAIT[k] < t_end:
            time.sleep(ROUNDS_WAIT[k])
        else:
            break
    log.warning("gorsel cozumlenemedi: %s", errors[-8:])
    return False, _why(errors)


def describe(jpeg: bytes, question: str = "", models: list | None = None, timeout_ms: int = 30_000) -> str:
    """Goruntuyu cozer. Basarisizsa istisna yerine kullaniciya soylenecek kisa bir metin doner."""
    if models is None:
        try:
            ok, txt = look(jpeg, PROMPT.format(soru=f"Kullanicinin sorusu: {question.strip()}" if question and question.strip() else ""), timeout_ms=timeout_ms)
            return txt if ok else "Ekranı şu an çözümleyemedim: " + txt
        except Exception as exc:  # noqa: BLE001
            log.exception("ekran cozumleme")
            return f"Ekran çözümlenirken hata oldu: {exc}"
    try:
        from google import genai
        from google.genai import types
        from studio import llm

        key = llm._KEY or os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            return "Gemini anahtarı yok; ekranı çözümleyemedim."
        try:
            opts = types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))
        except Exception:  # noqa: BLE001
            opts = types.HttpOptions(timeout=timeout_ms)
        client = genai.Client(api_key=key, http_options=opts)
        soru = f"Kullanicinin sorusu: {question.strip()}" if question and question.strip() else ""
        parts = [types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"), PROMPT.format(soru=soru)]
        errors = []
        import modeller
        for model in (models or modeller.text_models()):
            t0 = time.time()
            try:
                client = genai.Client(api_key=key, http_options=llm._opts(types, modeller.attempt_timeout(model, timeout_ms)))
                r = client.models.generate_content(
                    model=model, contents=parts,
                    config=types.GenerateContentConfig(
                        temperature=0.2,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
                text = (getattr(r, "text", "") or "").strip()
                if text:
                    modeller.mark_ok(model)
                    log.info("ekran cozumlendi: %s (%.1f sn)", model, time.time() - t0)
                    return text
                errors.append(f"{model}: bos")
            except Exception as exc:  # noqa: BLE001
                modeller.mark_failed(model, exc)
                errors.append(f"{model}: {str(exc)[:60]}")
        log.warning("ekran cozumlenemedi: %s", errors)
        return "Ekranı şu an çözümleyemedim (Gemini görüntü kotası dolmuş olabilir)."
    except Exception as exc:  # noqa: BLE001
        log.exception("ekran cozumleme")
        return f"Ekran çözümlenirken hata oldu: {exc}"
