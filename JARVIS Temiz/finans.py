"""Hisse senedi (Finnhub) ve altin/gumus (Alpha Vantage; yedek: gold-api.com) fiyatlari. Salt okunur, yalniz bilgi.

Anahtarlar API sekmesinden (`anahtarlar.get`) gelir; yoksa/gecersizse arac nazik bir mesaj doner, JARVIS cokmez.
Kota dostu: kisa onbellek (hisse 60 sn, maden 10 dk, sembol arama 6 sa), Alpha Vantage'e saniyede en fazla 1 istek.
JARVIS bu verilerle ASLA al/sat onerisi vermez (sistem kurali): yalnizca fiyat ve degisimi aktarir.
Dis veri guvenilmez sayilir: yalnizca sayi/metin olarak okunur, hicbir sey calistirilmaz.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

log = logging.getLogger("jarvis.finans")

UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"
TIMEOUT = 8.0
QUOTE_TTL, METAL_TTL, SEARCH_TTL = 60.0, 600.0, 6 * 3600.0
OUNCE_G = 31.1035                      # 1 troy ons = 31,1035 gram
NOTE = "Bilgi amaçlıdır, yatırım tavsiyesi değildir."

DECLARATIONS = [
    {"name": "get_stock",
     "description": ("ABD borsası hisse fiyatı: 'Apple hissesi kaç dolar?', 'Tesla ne kadar?'. Şirket adı ya da sembol "
                     "(AAPL, TSLA). Yalnız fiyat/değişim bilgisi verir; al-sat tavsiyesi verme. Borsa İstanbul yok."),
     "parameters": {"type": "OBJECT", "properties": {
         "symbol": {"type": "STRING", "description": "Şirket adı ya da sembol (Apple, AAPL, Nvidia...)"}},
         "required": ["symbol"]}},
    {"name": "get_gold",
     "description": "Altın ya da gümüş fiyatı: ons (dolar) ve gram (TL, tahmini). 'Altın kaç lira?', 'gram altın', 'gümüş'.",
     "parameters": {"type": "OBJECT", "properties": {
         "metal": {"type": "STRING", "description": "altın (varsayılan) ya da gümüş"}}}},
]

_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()
_av_last = [0.0]
_rejected: set[str] = set()            # 401/403 alan servisler (bu oturum): API sekmesine yonlendirilir


def _cached(key: str, ttl: float):
    hit = _cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < ttl else None


def _put(key: str, val):
    _cache[key] = (time.monotonic(), val)
    return val


def _fold(s: str) -> str:
    return (s or "").translate(str.maketrans("çğıöşüÇĞİÖŞÜI", "cgiosucgiosui")).lower().strip()


def _fmt(x: float, nd: int = 2) -> str:
    s = f"{x:,.{nd}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _key(sid: str) -> str:
    """Kayitli anahtar; 'gecersiz' dogrulanmis ya da bu oturumda reddedilmisse bos (kullanilmaz)."""
    if sid in _rejected:
        return ""
    try:
        import anahtarlar

        st = anahtarlar.status(sid)
        if st and st.get("state") == "gecersiz":
            return ""
        return anahtarlar.get(sid) or ""
    except Exception:  # noqa: BLE001
        return ""


def _http_json(url: str, headers: Optional[dict] = None, timeout: float = TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(300_000).decode("utf-8", "replace"))


# ---------------------------------------------------------------- hisse (Finnhub)

class _NoKey(Exception):
    pass


def _finnhub(path: str, **params):
    key = _key("finnhub")
    if not key:
        raise _NoKey()
    url = "https://finnhub.io/api/v1/" + path + ("?" + urllib.parse.urlencode(params) if params else "")
    try:
        return _http_json(url, {"X-Finnhub-Token": key})
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            _rejected.add("finnhub")
            raise _NoKey() from exc
        raise


def _resolve(query: str) -> tuple[str, str]:
    """Sirket adi/sembol -> (SEMBOL, ad). Buyuk harfli kisa sembol dogrudan kullanilir; digerleri Finnhub aramasiyla bulunur."""
    q = re.sub(r"\s+", " ", query or "").strip()[:60]
    if re.fullmatch(r"[A-Z]{1,5}([.\-][A-Z]{1,2})?", q):
        return q, ""
    hit = _cached("sym:" + _fold(q), SEARCH_TTL)
    if hit:
        return hit  # type: ignore[return-value]
    data = _finnhub("search", q=q)
    res = [r for r in (data.get("result") or []) if isinstance(r, dict) and r.get("symbol")]
    exact = [r for r in res if str(r["symbol"]).upper() == q.upper()]
    us = [r for r in res if "." not in str(r["symbol"]) and r.get("type") == "Common Stock"]
    # Ayni adla baslayanlar arasinda en kisa aciklama genelde ana sirkettir ("APPLE INC" < "APPLE HOSPITALITY REIT INC")
    us.sort(key=lambda r: (0 if str(r.get("description") or "").lower().startswith(q.lower()) else 1,
                           len(str(r.get("description") or ""))))
    pick = (exact or us or res or [None])[0]
    if not pick:
        return "", ""
    out = (str(pick["symbol"]).upper(), str(pick.get("description") or "").title()[:40])
    return _put("sym:" + _fold(q), out)  # type: ignore[return-value]


def get_stock(symbol: str = "", **_) -> str:
    symbol = (symbol or "").strip()
    if len(symbol) < 1:
        return "Hangi hisse? Şirket adını ya da sembolünü söyle (Apple, Tesla, AAPL...)."
    if re.search(r"\.IS\b|\bTHYAO\b|\bBIST\b|\bGARAN\b|\bASELS\b", symbol, re.I):
        return "Borsa İstanbul hisselerine ücretsiz veri kaynağımla ulaşamıyorum; ABD hisselerine bakabilirim."
    try:
        sym, name = _resolve(symbol)
        if not sym:
            return f"'{symbol}' için hisse bulamadım. Şirket adını ya da sembolü (AAPL gibi) söyler misin?"
        q = _cached("q:" + sym, QUOTE_TTL)
        if q is None:
            q = _finnhub("quote", symbol=sym)
            if isinstance(q, dict) and q.get("c"):
                _put("q:" + sym, q)
    except _NoKey:
        return "Finnhub anahtarı yok ya da geçersiz görünüyor. API sekmesinden Finnhub anahtarını kontrol et."
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            return f"'{symbol}' bu ücretsiz veri planında yok (bazı borsalar kapsam dışı)."
        if exc.code == 429:
            return "Hisse servisi şu an kota sınırında, biraz sonra tekrar dene."
        log.warning("hisse alinamadi: HTTP %s", exc.code)
        return "Hisse verisine şu anda ulaşamadım."
    except Exception as exc:  # noqa: BLE001
        log.warning("hisse alinamadi: %s", type(exc).__name__)
        return "Hisse verisine şu anda ulaşamadım."
    try:
        c, pc = float(q["c"]), float(q.get("pc") or 0)
    except (KeyError, TypeError, ValueError):
        return f"'{sym}' için fiyat bulamadım (sembol yanlış olabilir)."
    if c <= 0:
        return f"'{sym}' için fiyat bulamadım (sembol yanlış olabilir)."
    d, dp = q.get("d"), q.get("dp")
    when = ""
    try:
        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(int(q.get("t") or 0))) if q.get("t") else ""
    except (OverflowError, OSError, ValueError):
        when = ""
    head = f"{name} ({sym})" if name else sym
    parts = [f"{head}: {_fmt(c)} dolar"]
    if d is not None and dp is not None:
        sign = "+" if float(d) >= 0 else "-"
        parts.append(f"günlük {sign}%{_fmt(abs(float(dp)))} ({sign}{_fmt(abs(float(d)))} dolar)")
    if q.get("l") and q.get("h"):
        parts.append(f"gün içi {_fmt(float(q['l']))}–{_fmt(float(q['h']))}")
    if pc:
        parts.append(f"önceki kapanış {_fmt(pc)}")
    out = "; ".join(parts) + "."
    if when:
        out += f" Son veri: {when} (piyasa kapalıysa son kapanış)."
    return out + f" Kaynak: Finnhub. {NOTE}"


# ---------------------------------------------------------------- altin / gumus

def _spot_alpha(sym: str) -> Optional[float]:
    key = _key("alphavantage")
    if not key:
        return None
    with _lock:                                           # ucretsiz plan: saniyede 1 istek
        wait = _av_last[0] + 1.2 - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _av_last[0] = time.monotonic()
    try:
        d = _http_json("https://www.alphavantage.co/query?" + urllib.parse.urlencode(
            {"function": "GOLD_SILVER_SPOT", "symbol": sym, "apikey": key}))
    except Exception as exc:  # noqa: BLE001
        log.info("alpha vantage maden alinamadi: %s", type(exc).__name__)
        return None
    try:
        price = float(d["price"])
    except (KeyError, TypeError, ValueError):
        if "invalid" in json.dumps(d).lower() and "api" in json.dumps(d).lower():
            _rejected.add("alphavantage")
        return None                                       # kota/limit mesaji: yedek kaynaga gec
    return price if price > 0 else None


def _spot_keyless(sym: str) -> Optional[float]:
    try:
        d = _http_json("https://api.gold-api.com/price/" + ("XAU" if sym == "GOLD" else "XAG"))
        price = float(d["price"])
        return price if price > 0 else None
    except Exception as exc:  # noqa: BLE001
        log.info("gold-api maden alinamadi: %s", type(exc).__name__)
        return None


def spot_usd(metal: str) -> tuple[Optional[float], str]:
    """(ons fiyati USD, kaynak adi). metal: 'GOLD' | 'SILVER'."""
    hit = _cached("spot:" + metal, METAL_TTL)
    if hit:
        return hit  # type: ignore[return-value]
    p = _spot_alpha(metal)
    if p:
        return _put("spot:" + metal, (p, "Alpha Vantage"))  # type: ignore[return-value]
    p = _spot_keyless(metal)
    if p:
        return _put("spot:" + metal, (p, "gold-api.com"))  # type: ignore[return-value]
    return None, ""


def _usd_try() -> Optional[float]:
    try:
        import haber

        data = haber._rates("USD", ["TRY"])
        return float(data["rates"]["TRY"]) if data else None
    except Exception:  # noqa: BLE001
        return None


def get_gold(metal: str = "", **_) -> str:
    m = _fold(metal)
    sym, name = ("SILVER", "gümüş") if m.startswith(("gumus", "silver", "xag")) else ("GOLD", "altın")
    ons, src = spot_usd(sym)
    if not ons:
        return f"{name.capitalize()} fiyatına şu anda ulaşamadım."
    out = f"Ons {name} yaklaşık {_fmt(ons)} dolar"
    rate = _usd_try()
    if rate:
        gram = ons / OUNCE_G * rate
        out += f"; dolar {_fmt(rate)} liradan gram {name} yaklaşık {_fmt(gram)} lira"
        out += " (ons fiyatından hesaplandı; kuyumcu ve banka fiyatı genelde daha yüksektir)"
    return out + f". Kaynak: {src}. {NOTE}"


HANDLERS = {"get_stock": get_stock, "get_gold": get_gold}
