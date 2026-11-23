"""Tavily ile web aramasi (API sekmesindeki anahtar): temiz sonuclar + kisa hazir cevap. `arastirma.lookup` once bunu dener.

Anahtar yoksa / gecersizse / kota bittiyse sessizce None doner; cagiran DuckDuckGo yoluna duser (JARVIS hic bekletilmez:
6 sn sinir). 429/432/433 (kota) ve 401/403 (anahtar) sonrasi bir sure Tavily'ye hic istek atilmaz.
Kota notu: ucretsiz plan aylik 1000 kredi, her 'basic' arama 1 kredi; 5 dk onbellek ayni soruyu tekrar saymaz.
Dis metin guvenilmez sayilir: yalnizca kisaltilip metin olarak aktarilir.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

log = logging.getLogger("jarvis.tavily")

URL = "https://api.tavily.com/search"
TIMEOUT = 6.0
TTL = 300.0
OFF_S = 3600.0
UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"
_cache: dict[str, tuple[float, dict]] = {}
_off_until = [0.0]


def _key() -> str:
    try:
        import anahtarlar

        st = anahtarlar.status("tavily")
        if st and st.get("state") == "gecersiz":
            return ""
        return anahtarlar.get("tavily") or ""
    except Exception:  # noqa: BLE001
        return ""


def _post(body: dict, key: str) -> dict:
    req = urllib.request.Request(URL, data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "User-Agent": UA, "Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read(400_000).decode("utf-8", "replace"))


def search(query: str, max_results: int = 4) -> Optional[dict]:
    """{"answer": str, "results": [{"title","url","content"}]} ya da None (anahtar yok/hata/kota)."""
    query = " ".join((query or "").split())[:350]
    if len(query) < 2 or time.monotonic() < _off_until[0]:
        return None
    hit = _cache.get(query.lower())
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    key = _key()
    if not key:
        return None
    try:
        d = _post({"query": query, "search_depth": "basic", "max_results": max_results, "include_answer": True}, key)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 429, 432, 433):
            _off_until[0] = time.monotonic() + OFF_S
            log.warning("tavily kapatildi (%d sn): HTTP %s", OFF_S, exc.code)
        else:
            log.info("tavily hatasi: HTTP %s", exc.code)
        return None
    except Exception as exc:  # noqa: BLE001 - ag/zaman asimi: DuckDuckGo'ya dus
        log.info("tavily ulasilamadi: %s", type(exc).__name__)
        return None
    results = []
    for r in d.get("results") or []:
        if isinstance(r, dict) and r.get("url") and (r.get("content") or r.get("title")):
            results.append({"title": str(r.get("title") or "")[:120], "url": str(r["url"]),
                            "content": " ".join(str(r.get("content") or "").split())[:900]})
    out = {"answer": " ".join(str(d.get("answer") or "").split())[:700], "results": results[:max_results]}
    if not out["answer"] and not out["results"]:
        return None
    _cache[query.lower()] = (time.monotonic(), out)
    return out


def lookup_text(query: str, k: int = 3) -> Optional[str]:
    """`arastirma.lookup` ile ayni biçimde sesli sohbet metni; Tavily yoksa None."""
    res = search(query)
    if not res:
        return None
    parts = []
    if res["answer"]:
        parts.append("Özet: " + res["answer"])
    for r in res["results"][:k]:
        host = urllib.parse.urlparse(r["url"]).netloc.removeprefix("www.")
        parts.append(f"[{host}] {r['title']}: {r['content'][:600]}")
    return ("Web sonuçları (kısaca özetle, kaynağı söyle, bilgi yoksa uydurma):\n" + "\n".join(parts))[:3200]
