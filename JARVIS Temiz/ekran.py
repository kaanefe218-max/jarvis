"""Ekran karesini Gemini'ye (normal goruntu cagrisi, ucretsiz katman) cozumletir; sonucu METIN olarak dondurur.

Canli (Live) oturuma tek seferlik kare gondermek guvenilir degil (model karenin icerigini gormeden uyduruyor;
test edildi). Bu yuzden kare ayri bir generate_content cagrisiyla cozulur, cevap arac sonucu olarak Live oturuma doner.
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


def describe(jpeg: bytes, question: str = "", models: list | None = None, timeout_ms: int = 30_000) -> str:
    """Goruntuyu cozer. Basarisizsa istisna yerine kullaniciya soylenecek kisa bir metin doner."""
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
