"""Kripto verisi: CoinGecko halka acik API'si (anahtar gerektirmez). Sadece veri; yorum ya da tavsiye yok.

Veri kaynagi: CoinGecko (https://www.coingecko.com). Gosterilen rakamlar gecikmeli olabilir.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request

log = logging.getLogger("jarvis.kripto")

API = "https://api.coingecko.com/api/v3"
UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"
TTL = 60.0   # saniye; ayni veriyi sik sik istememek icin

# Gosterilen bilgi kaynaklari. Sadece baglanti; icerikleri gomulmez, tiklayinca tarayicida acilir.
TRUSTED_SITES = [
    ("CoinGecko", "https://www.coingecko.com"),
    ("CoinMarketCap", "https://coinmarketcap.com"),
    ("TradingView", "https://www.tradingview.com/markets/cryptocurrencies/prices-all/"),
]

_cache: dict[str, tuple[float, object]] = {}


def _get(path: str, params: dict | None = None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def _cached(key: str, fn):
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < TTL:
        return hit[1]
    value = fn()
    _cache[key] = (now, value)
    return value


def find_id(name: str) -> str | None:
    """'bitcoin' gibi bir adi CoinGecko kimligine cevirir."""
    def run():
        data = _get("/search", {"query": name})
        coins = data.get("coins") or []
        return coins[0]["id"] if coins else None
    return _cached("find:" + name.lower(), run)


def _row(r: dict) -> dict:
    return {
        "id": r.get("id"),
        "name": r.get("name") or r.get("id"),
        "symbol": (r.get("symbol") or "").upper(),
        "rank": r.get("market_cap_rank"),
        "price": r.get("current_price"),
        "change24": r.get("price_change_percentage_24h"),
        "mcap": r.get("market_cap"),
        "volume": r.get("total_volume"),
        "circulating": r.get("circulating_supply"),
        "ath": r.get("ath"),
        "ath_change": r.get("ath_change_percentage"),
    }


def markets(ids: list[str]) -> list[dict]:
    """Coin kimlikleri icin fiyat, degisim, piyasa degeri vb."""
    if not ids:
        return []
    key = "mk:" + ",".join(sorted(ids))

    def run():
        rows = _get("/coins/markets", {"vs_currency": "usd", "ids": ",".join(ids),
                                       "price_change_percentage": "24h"})
        return [_row(r) for r in rows]
    return _cached(key, run)


def top(n: int = 100) -> list[dict]:
    """Piyasa degerine gore ilk n coin (tum coinler listesi icin)."""
    n = max(1, min(250, int(n)))

    def run():
        rows = _get("/coins/markets", {"vs_currency": "usd", "order": "market_cap_desc",
                                       "per_page": n, "page": 1, "price_change_percentage": "24h"})
        return [_row(r) for r in rows]
    return _cached(f"top:{n}", run)


def lookup(names: list[str]) -> list[dict]:
    """Adlari (en fazla 4) veriye cevirir. Bulunamayanlar atlanir."""
    ids = []
    for n in names[:4]:
        cid = find_id(n.strip())
        if cid:
            ids.append(cid)
    return markets(ids)


def fmt_usd(v) -> str:
    if v is None:
        return "-"
    if v >= 1:
        return f"${v:,.2f}"
    return f"${v:.6f}"


def fmt_big(v) -> str:
    if v is None:
        return "-"
    for unit, div in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if v >= div:
            return f"${v / div:,.2f}{unit}"
    return f"${v:,.0f}"
