"""Haber basliklari (Google Haberler RSS) ve doviz kurlari (Frankfurter / AB Merkez Bankasi verisi).

Salt okunur, anahtarsiz, ucretsiz. Dis veri GUVENILMEZ sayilir: basliklar kisaltilir, yalnizca metin olarak doner.
Kisa onbellek (haber 5 dk, kur 15 dk): ayni soruda tekrar tekrar aga cikmaz. Hata olursa arac nazik bir mesaj doner, JARVIS cokmez.
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Optional

log = logging.getLogger("jarvis.haber")

UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"
MAX_BYTES = 1_500_000
NEWS_TTL, RATE_TTL = 300.0, 900.0
_cache: dict[str, tuple[float, object]] = {}

DECLARATIONS = [
    {"name": "get_news",
     "description": "Güncel Türkçe haber başlıkları getirir ('haberler', 'ekonomi haberleri', 'Galatasaray haberi'). Konu boşsa manşetler.",
     "parameters": {"type": "OBJECT", "properties": {
         "topic": {"type": "STRING", "description": "Konu (isteğe bağlı)"},
         "count": {"type": "INTEGER", "description": "Başlık sayısı, 1-8 (varsayılan 5)"}}}},
    {"name": "get_rates",
     "description": "Döviz kuru / çeviri: dolar, euro, sterlin, frank, yen... Varsayılan 1 USD ve 1 EUR kaç TL.",
     "parameters": {"type": "OBJECT", "properties": {
         "from_cur": {"type": "STRING", "description": "Kaynak para (dolar, EUR...)"},
         "to_cur": {"type": "STRING", "description": "Hedef para (TL varsayılan)"},
         "amount": {"type": "NUMBER", "description": "Miktar (varsayılan 1)"}}}},
]

CURRENCY_WORDS = {"dolar": "USD", "usd": "USD", "amerikan": "USD", "euro": "EUR", "eur": "EUR", "avro": "EUR",
                  "sterlin": "GBP", "pound": "GBP", "gbp": "GBP", "ingiliz": "GBP", "frank": "CHF", "chf": "CHF",
                  "isvicre": "CHF", "yen": "JPY", "jpy": "JPY", "ruble": "RUB", "rub": "RUB", "tl": "TRY", "lira": "TRY",
                  "try": "TRY", "turk": "TRY", "riyal": "SAR", "sar": "SAR", "dirhem": "AED", "aed": "AED",
                  "kanada": "CAD", "cad": "CAD", "avustralya": "AUD", "aud": "AUD", "yuan": "CNY", "cny": "CNY",
                  "kron": "SEK", "sek": "SEK", "zloti": "PLN", "pln": "PLN"}
NAMES = {"USD": "dolar", "EUR": "euro", "GBP": "sterlin", "CHF": "İsviçre frangı", "JPY": "yen", "RUB": "ruble", "TRY": "lira",
         "SAR": "riyal", "AED": "dirhem", "CAD": "Kanada doları", "AUD": "Avustralya doları", "CNY": "yuan", "SEK": "İsveç kronu",
         "PLN": "zloti"}


def _fold(s: str) -> str:
    return (s or "").translate(str.maketrans("çğıöşüÇĞİÖŞÜI", "cgiosucgiosui")).lower()


def _get(url: str, timeout: float = 8.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(MAX_BYTES)


def _cached(key: str, ttl: float):
    hit = _cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < ttl else None


def _ago(pub: str) -> str:
    try:
        secs = time.time() - parsedate_to_datetime(pub).timestamp()
    except Exception:  # noqa: BLE001
        return ""
    if secs < 0 or secs > 7 * 86400:
        return ""
    if secs < 3600:
        return f"{max(1, int(secs // 60))} dk önce"
    if secs < 86400:
        return f"{int(secs // 3600)} sa önce"
    return f"{int(secs // 86400)} gün önce"


def parse_rss(data: bytes, limit: int = 5) -> list[dict]:
    """RSS'ten {title, source, ago} listesi. Bozuk XML bos liste verir."""
    out: list[dict] = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return out
    for it in root.iter("item"):
        title = re.sub(r"\s+", " ", (it.findtext("title") or "")).strip()
        if not title:
            continue
        src = ""
        el = it.find("source")
        if el is not None and (el.text or "").strip():
            src = el.text.strip()
        if " - " in title:
            head, _, tail = title.rpartition(" - ")
            if head and (not src or tail.strip() == src):
                title, src = head.strip(), src or tail.strip()
        out.append({"title": title[:160], "source": src[:40], "ago": _ago(it.findtext("pubDate") or "")})
        if len(out) >= limit:
            break
    return out


def _gnews_key() -> str:
    try:
        import anahtarlar

        st = anahtarlar.status("gnews")
        if st and st.get("state") == "gecersiz":
            return ""
        return anahtarlar.get("gnews") or ""
    except Exception:  # noqa: BLE001
        return ""


def _iso_ago(iso: str) -> str:
    import datetime as dt

    try:
        secs = time.time() - dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        return ""
    if secs < 0:
        return ""
    if secs < 3600:
        return f"{max(1, int(secs // 60))} dk önce"
    if secs < 86400:
        return f"{int(secs // 3600)} sa önce"
    return f"{int(secs // 86400)} gün önce"


def gnews_items(topic: str, limit: int = 5) -> list[dict]:
    """GNews (API sekmesindeki anahtar) yedegi: {title, source, ago}. Anahtar yok/gecersiz/hata -> bos liste.
    Ucretsiz planda haberler gecikmeli oldugu icin Google Haberler basarisiz/bos olunca kullanilir."""
    key = _gnews_key()
    if not key:
        return []
    params = {"lang": "tr", "country": "tr", "max": max(1, min(10, limit)), "apikey": key}
    if topic:
        url = "https://gnews.io/api/v4/search?" + urllib.parse.urlencode({"q": topic, **params})
    else:
        url = "https://gnews.io/api/v4/top-headlines?" + urllib.parse.urlencode(params)
    try:
        data = json.loads(_get(url).decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        log.info("gnews alinamadi: %s", type(exc).__name__)
        return []
    out = []
    for a in data.get("articles") or []:
        if not isinstance(a, dict):
            continue
        title = re.sub(r"\s+", " ", str(a.get("title") or "")).strip()
        if title:
            out.append({"title": title[:160], "source": str((a.get("source") or {}).get("name") or "")[:40],
                        "ago": _iso_ago(str(a.get("publishedAt") or ""))})
    return out


def get_news(topic: str = "", count: int = 5, **_) -> str:
    topic = re.sub(r"\s+", " ", (topic or "")).strip()[:80]
    try:
        n = max(1, min(8, int(count or 5)))
    except (TypeError, ValueError):
        n = 5
    tail = "hl=tr&gl=TR&ceid=TR:tr"
    url = (f"https://news.google.com/rss/search?q={urllib.parse.quote(topic)}&{tail}" if topic
           else f"https://news.google.com/rss?{tail}")
    items = _cached("news:" + url, NEWS_TTL)
    note = ""
    if items is None:
        failed = False
        try:
            items = parse_rss(_get(url), 8)
        except Exception as exc:  # noqa: BLE001
            log.warning("haber alinamadi: %s", exc)
            items, failed = [], True
        from_gnews = False
        if not items:                                    # Google Haberler olmadiysa GNews anahtari varsa onu dene
            items = gnews_items(topic, 8)
            from_gnews = bool(items)
        if items:
            _cache["news:" + url] = (time.monotonic(), items)
            if from_gnews:
                _cache["gnews:" + url] = (time.monotonic(), True)
        elif failed:
            return "Haberlere şu anda ulaşamadım."
    if items and _cached("gnews:" + url, NEWS_TTL):
        note = "\n(Kaynak GNews: ücretsiz planda haberler birkaç gün gecikmeli olabilir.)"
    if not items:
        return f"'{topic}' için haber bulamadım." if topic else "Şu an haber bulamadım."
    lines = []
    for i, h in enumerate(items[:n], 1):
        meta = ", ".join(x for x in (h["source"], h["ago"]) if x)
        lines.append(f"{i}. {h['title']}" + (f" ({meta})" if meta else ""))
    head = f"'{topic}' haberleri" if topic else "Manşetler"
    return head + ":\n" + "\n".join(lines) + note


def to_code(word: str, default: str = "") -> str:
    w = _fold(word).strip()
    if not w:
        return default
    if re.fullmatch(r"[a-z]{3}", w) and w.upper() in NAMES:
        return w.upper()
    for key, code in CURRENCY_WORDS.items():
        if w == key or (len(key) > 3 and w.startswith(key)):
            return code
    return ""


def _rates(base: str, symbols: list[str]) -> Optional[dict]:
    key = f"rate:{base}:{','.join(symbols)}"
    hit = _cached(key, RATE_TTL)
    if hit is not None:
        return hit  # type: ignore[return-value]
    last_exc: Optional[Exception] = None
    for url in (f"https://api.frankfurter.dev/v1/latest?base={base}&symbols={','.join(symbols)}",
                f"https://api.frankfurter.app/latest?from={base}&to={','.join(symbols)}"):
        try:
            data = json.loads(_get(url).decode("utf-8"))
            if isinstance(data.get("rates"), dict) and data["rates"]:
                _cache[key] = (time.monotonic(), data)
                return data
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    log.warning("kur alinamadi: %s", last_exc)
    return None


def _fmt(x: float) -> str:
    s = f"{x:,.2f}" if x >= 1 else f"{x:,.4f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def get_rates(from_cur: str = "", to_cur: str = "", amount: float = 1, **_) -> str:
    try:
        amt = float(amount or 1)
    except (TypeError, ValueError):
        amt = 1.0
    if not (0 < amt < 1e12):
        return "Miktar geçersiz."
    if not from_cur and not to_cur:
        data = _rates("TRY", ["USD", "EUR"])
        if not data:
            return "Kurlara şu anda ulaşamadım."
        try:
            usd, eur = 1 / data["rates"]["USD"], 1 / data["rates"]["EUR"]
        except (KeyError, ZeroDivisionError, TypeError):
            return "Kurlara şu anda ulaşamadım."
        return (f"1 dolar yaklaşık {_fmt(usd)} lira, 1 euro yaklaşık {_fmt(eur)} lira "
                f"(AB Merkez Bankası referans kuru, {data.get('date', '')}).")
    src, dst = to_code(from_cur, "USD"), to_code(to_cur, "TRY")
    if not src or not dst:
        bad = from_cur if not src else to_cur
        if _fold(bad).startswith(("altin", "gumus", "ons", "gram")):
            return f"'{bad}' bir para birimi değil; altın ve gümüş için get_gold aracını kullan (tanıyamadım)."
        return f"'{bad}' para birimini tanıyamadım (dolar, euro, sterlin, frank, yen, TL...)."
    if src == dst:
        return f"{_fmt(amt)} {NAMES.get(src, src)} zaten aynı para birimi."
    data = _rates(src, [dst])
    if not data or dst not in data["rates"]:
        return "Kura şu anda ulaşamadım (bu para birimi desteklenmiyor olabilir)."
    rate = float(data["rates"][dst])
    return (f"{_fmt(amt)} {NAMES.get(src, src)} yaklaşık {_fmt(amt * rate)} {NAMES.get(dst, dst)} "
            f"(1 {src} = {_fmt(rate)} {dst}; AB Merkez Bankası referans kuru, {data.get('date', '')}). Bankada kur farklı olabilir.")


HANDLERS = {"get_news": get_news, "get_rates": get_rates}
