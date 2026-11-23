"""ISTEGE BAGLI Gemini goruntu denetimi: secilen kesitlerin 3'er karesi tek bir istekte Gemini'ye gosterilir.

- Varsayilan KAPALI (RestoreSettings.gemini_vision=False). Yerel akis buna hic ihtiyac duymaz.
- Ucretsiz oldugu DOGRULANAMAZ: Google bir anahtarin ucretsiz katmanda olup olmadigini API'den soylemez. Bu yuzden yalniz kullanici
  acikca acarsa, yalniz kucuk (flash-lite) modellerle, en cok 2 deneme ve TEK basarili istekle calisir; kota/hata -> istisna ->
  cagiran yerel analizle devam eder. Faturalandirmali projede bu cagri ucretli olabilir: arayuz bunu yazar.
- Cikti yalnizca plana NOT dusurur (emin degilim bayragi); kesit secimini/zamanlarini kendisi degistirmez.
- Kareler kullanicinin videosundan gelir ve Google'a gonderilir; ses gonderilmez.
"""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
from typing import Optional

from . import common

log = logging.getLogger("jarvis.studio.gozlem")

MAX_CLIPS = 12
PROMPT = """Bir restorasyon / temizlik / "satisfying" videosundan seçilmiş kesitlerin kareleri (her kesit için 3 kare: başı, ortası, sonu).
Her kesit için gerçekte görüneni dürüstçe değerlendir; emin değilsen "belirsiz" yaz, UYDURMA.
Sadece şu biçimde JSON dizisi yaz:
[{{"id":1,"eylem":"görünen işlem, en fazla 12 kelime","asama":"hasar|ilk_temas|surec|sonuc|bekleme|belirsiz",
"netlik":0-10,"el_alet_yuzey_kadrajda":true/false,"onceki_ile_ayni":true/false,"not":"kısa, yoksa boş"}}]
KESİTLER:
{liste}"""


def _grab(ff: str, video: Path, t: float) -> Optional[bytes]:
    r = subprocess.run([ff, "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=360:-2",
                        "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, creationflags=common.NO_WINDOW)
    return r.stdout if r.returncode == 0 and r.stdout else None


def annotate(video: Path, plan: dict, progress: Optional[common.Progress] = None) -> str:
    """Plana 'gemini' notlari ekler. Basarida kullanilan modeli, aksi halde istisna dondurur/firlatir."""
    from google import genai
    from google.genai import types

    from . import llm
    import modeller

    key = llm._KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini anahtarı yok")
    ff = common.find_ffmpeg()
    clips = [c for c in plan["clips"] if not c.get("photo")][:MAX_CLIPS]
    parts: list = []
    liste = []
    for c in clips:
        if progress:
            progress.check()
        imgs = [_grab(ff, video, t) for t in (c["s"] + 0.1, (c["s"] + c["e"]) / 2, c["e"] - 0.2)]
        imgs = [i for i in imgs if i]
        if not imgs:
            continue
        liste.append(f"#{c['id']} (plan rolü: {c['role']}, {c['dur']:.1f} sn)")
        parts.append(f"Kesit #{c['id']}:")
        parts += [types.Part.from_bytes(data=i, mime_type="image/jpeg") for i in imgs]
    if not parts:
        raise RuntimeError("kare alınamadı")
    parts.append(PROMPT.format(liste="\n".join(liste)))
    last = None
    for model in modeller.LITE[:2]:                       # en cok 2 deneme
        try:
            client = genai.Client(api_key=key, http_options=llm._opts(types, 40_000))
            r = client.models.generate_content(model=model, contents=parts, config=types.GenerateContentConfig(
                temperature=0.1, automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
            obj = llm.extract_json(str(getattr(r, "text", "") or ""))
            if isinstance(obj, list):
                _merge(plan, obj)
                modeller.mark_ok(model)
                return f"kullanıldı ({model})"
            last = RuntimeError("JSON çıkmadı")
        except Exception as exc:  # noqa: BLE001
            modeller.mark_failed(model, exc)
            last = exc
            if any(w in str(exc).lower() for w in ("429", "quota", "resource_exhausted", "billing", "permission")):
                break                                      # kota/izin: bir daha deneme (ucret/kota riski)
    raise RuntimeError(f"Gemini görüntü analizi olmadı: {str(last)[:100]}")


def _merge(plan: dict, items: list) -> None:
    by_id = {c["id"]: c for c in plan["clips"]}
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            c = by_id.get(int(it.get("id")))
        except (TypeError, ValueError):
            continue
        if not c:
            continue
        g = {"eylem": str(it.get("eylem") or "")[:90], "asama": str(it.get("asama") or "belirsiz")[:16],
             "netlik": it.get("netlik"), "kadrajda": it.get("el_alet_yuzey_kadrajda"), "ayni": it.get("onceki_ile_ayni"),
             "not": str(it.get("not") or "")[:120]}
        c["gemini"] = g
        if g["ayni"] is True:
            c.setdefault("uncertain", []).append("Gemini: önceki kesitle aynı görünüyor olabilir")
        if g["kadrajda"] is False:
            c.setdefault("uncertain", []).append("Gemini: el/alet/yüzey kadrajda olmayabilir")
        if g["asama"] not in ("belirsiz", "") and c["role"] == "sonuc" and g["asama"] not in ("sonuc", "bekleme"):
            c.setdefault("uncertain", []).append(f"Gemini: sonuç kesidi '{g['asama']}' gibi görünüyor")
