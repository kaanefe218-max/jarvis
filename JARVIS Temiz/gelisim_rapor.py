"""'Bugün ne yaptın?' aracı (gelistirme_raporu): geliştirme raporunu SALT OKUNUR okur, kısa özet döndürür.

Rapor: proje klasöründeki JARVIS_GELISTIRME_RAPORU.md (otonom geliştirme oturumlarının kaydı; env JARVIS_GELISTIRME_RAPORU ile değişir).
Ağ yok, Gemini çağrısı yok, hiçbir şey yazmaz. Model raporu kendi cümleleriyle anlatır; raporda olmayanı uydurmaması araç
cevabında söylenir.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIMIT = 1800
# kullanıcının sorduğu konu -> rapor başlığında aranan kelimeler
TOPICS = {
    "hata": ("hata", "düzelt", "sorun"),
    "test": ("test",),
    "performans": ("performans", "ölçüm", "hız"),
    "cozulemeyen": ("çözülemeyen", "kalan", "açık", "doğrulanamayan"),
    "konusma": ("konuşma", "sohbet"),
    "evren": ("evren", "claude"),
    "geri": ("geri alma", "geri dönüş"),
}
DEFAULT = ("kısa özet", "güncel durum")


def path() -> Path:
    return Path(os.environ.get("JARVIS_GELISTIRME_RAPORU") or ROOT / "JARVIS_GELISTIRME_RAPORU.md")


def sections(text: str) -> list[tuple[str, str]]:
    """'## Başlık' bölümleri: [(başlık, gövde)]."""
    out, head, body = [], "", []
    for line in text.splitlines():
        m = re.match(r"^#{2,3}\s+(.*)", line)
        if m:
            if head or body:
                out.append((head, "\n".join(body).strip()))
            head, body = m.group(1).strip(), []
        else:
            body.append(line)
    if head or body:
        out.append((head, "\n".join(body).strip()))
    return out


def _clean(s: str) -> str:
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"\*\*([^*]*)\*\*", r"\1", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def gelistirme_raporu(konu: str = "", **_) -> str:
    p = path()
    if not p.is_file():
        return "Geliştirme raporu bulunamadı (henüz otonom geliştirme kaydı yok). Bir şey yapmış gibi anlatma."
    text = p.read_text(encoding="utf-8", errors="replace")
    secs = sections(text)
    k = (konu or "").lower()
    keys = next((v for t, v in TOPICS.items() if t in k or any(w in k for w in v)), DEFAULT)
    picked = [(h, b) for h, b in secs if any(w in h.lower() for w in keys)] or [(h, b) for h, b in secs if h][:2]
    body = "\n\n".join(f"{h}:\n{_clean(b)}" for h, b in picked)
    if len(body) > LIMIT:
        body = body[:LIMIT].rsplit("\n", 1)[0] + "\n…"
    when = time.strftime("%d.%m.%Y %H:%M", time.localtime(p.stat().st_mtime))
    return (f"Geliştirme raporu (son güncelleme {when}). Kullanıcıya kendi cümlelerinle, kısa ve anlaşılır anlat; teknik ayrıntıyı "
            f"sadeleştir; raporda olmayanı ekleme, 'doğrulanamadı' yazanları yapıldı deme.\n\n{body}")


DECLARATIONS = [{
    "name": "gelistirme_raporu",
    "description": ("JARVIS'in kendi gelistirme raporu (salt okunur). 'Bugun ne yaptin', 'neler gelistirdin', 'hangi hatalari duzelttin', "
                    "'son degisiklikler' sorulunca CAGIR; cevabi bundan ver."),
    "parameters": {"type": "OBJECT", "properties": {
        "konu": {"type": "STRING", "description": "Istege bagli: hata, test, performans, cozulemeyen, evren, geri alma"}}},
}]
HANDLERS = {"gelistirme_raporu": gelistirme_raporu}
