"""Kripto teknik analiz ve risk raporu (CoinGecko, ucretsiz). SADECE BETIMLEYICI rakamlar: al/sat onerisi ya da tahmin YOK.

Gosterge hesaplari (SMA, EMA, RSI, MACD, volatilite, en buyuk dusus) saf Python'dur; veri gecmis fiyatlardan gelir.
Gecmis performans gelecegi garanti etmez; yatirim tavsiyesi degildir.
"""
from __future__ import annotations

import math
import statistics
from typing import Optional

import kripto

DISCLAIMER = "Bu rakamlar geçmiş fiyatlardan hesaplanan betimleyici göstergelerdir; yatırım tavsiyesi değildir."


def series(coin_id: str, days: int = 90) -> list[tuple[float, float]]:
    """[(zaman_ms, fiyat_usd)] gunluk kapanislar (gun sonu degeri)."""
    days = max(7, min(365, int(days)))

    def run():
        data = kripto._get(f"/coins/{coin_id}/market_chart", {"vs_currency": "usd", "days": days})
        pts = [(float(t), float(p)) for t, p in (data.get("prices") or []) if p is not None]
        daily: dict[int, tuple[float, float]] = {}
        for t, p in pts:                                  # ayni gunun sonuncusu
            daily[int(t // 86_400_000)] = (t, p)
        return [daily[k] for k in sorted(daily)]
    return kripto._cached(f"series:{coin_id}:{days}", run)


def sma(v: list[float], n: int) -> Optional[float]:
    return sum(v[-n:]) / n if len(v) >= n else None


def ema_series(v: list[float], n: int) -> list[float]:
    if not v:
        return []
    k = 2 / (n + 1)
    out = [v[0]]
    for x in v[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def rsi(v: list[float], n: int = 14) -> Optional[float]:
    if len(v) <= n:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = v[i] - v[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(v)):                       # Wilder duzeltmesi
        d = v[i] - v[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def macd(v: list[float]) -> Optional[tuple[float, float, float]]:
    if len(v) < 35:
        return None
    e12, e26 = ema_series(v, 12), ema_series(v, 26)
    line = [a - b for a, b in zip(e12, e26)]
    sig = ema_series(line, 9)
    return line[-1], sig[-1], line[-1] - sig[-1]


def returns(v: list[float]) -> list[float]:
    return [v[i] / v[i - 1] - 1 for i in range(1, len(v)) if v[i - 1] > 0]


def max_drawdown(v: list[float]) -> float:
    peak, mdd = v[0], 0.0
    for x in v:
        peak = max(peak, x)
        mdd = min(mdd, x / peak - 1)
    return mdd


def analyze(prices: list[float]) -> dict:
    if len(prices) < 15:
        raise ValueError("Analiz için yeterli fiyat geçmişi yok.")
    last = prices[-1]
    out = {"last": last, "sma20": sma(prices, 20), "sma50": sma(prices, 50), "rsi14": rsi(prices, 14),
           "macd": macd(prices)}
    for n, key in ((7, "chg7"), (30, "chg30")):
        out[key] = (last / prices[-n - 1] - 1) * 100 if len(prices) > n else None
    notes = []
    if out["sma20"]:
        notes.append(f"Fiyat 20 günlük ortalamanın {'üstünde' if last > out['sma20'] else 'altında'} "
                     f"(%{(last / out['sma20'] - 1) * 100:+.1f}).")
    if out["sma50"]:
        notes.append(f"Fiyat 50 günlük ortalamanın {'üstünde' if last > out['sma50'] else 'altında'} "
                     f"(%{(last / out['sma50'] - 1) * 100:+.1f}).")
    if out["rsi14"] is not None:
        r = out["rsi14"]
        zone = "yüksek bölgede (70 üstü)" if r >= 70 else "düşük bölgede (30 altı)" if r <= 30 else "orta bölgede"
        notes.append(f"RSI(14) {r:.0f}: göreceli olarak {zone}.")
    if out["macd"]:
        m, s, h = out["macd"]
        notes.append(f"MACD çizgisi sinyal çizgisinin {'üstünde' if h > 0 else 'altında'} (fark {h:+.4g}).")
    out["notes"] = notes
    out["disclaimer"] = DISCLAIMER
    return out


def risk(prices: list[float], row: Optional[dict] = None) -> dict:
    if len(prices) < 15:
        raise ValueError("Risk raporu için yeterli fiyat geçmişi yok.")
    rets = returns(prices[-31:])
    vol = statistics.pstdev(rets) if len(rets) > 2 else 0.0
    ann = vol * math.sqrt(365)
    mdd = max_drawdown(prices)
    worst, best = (min(rets), max(rets)) if rets else (0.0, 0.0)
    level = ("Düşük" if vol < 0.015 else "Orta" if vol < 0.03 else "Yüksek" if vol < 0.05 else "Çok yüksek")
    notes = [f"Son 30 günde günlük dalgalanma (standart sapma) %{vol * 100:.2f}; yıllıklandırılmış ≈ %{ann * 100:.0f}.",
             f"Son {len(prices)} gündeki en büyük tepeden düşüş %{abs(mdd) * 100:.1f}.",
             f"En kötü gün %{worst * 100:+.1f}, en iyi gün %{best * 100:+.1f}."]
    if row:
        if row.get("rank"):
            notes.append(f"Piyasa değeri sıralaması #{row['rank']}; küçük sıralar genelde daha az likit ve daha oynaktır.")
        if row.get("ath_change") is not None:
            notes.append(f"Tüm zamanların zirvesinden %{row['ath_change']:.0f} uzakta.")
    return {"level": level, "vol_daily": vol, "vol_annual": ann, "max_drawdown": mdd, "worst": worst, "best": best,
            "notes": notes, "disclaimer": DISCLAIMER + " Risk düzeyi yalnızca son dalgalanmayı özetler."}


def full_report(coin_id: str, days: int = 90) -> dict:
    """Panel icin: seri + gostergeler + risk (tek cagri)."""
    s = series(coin_id, days)
    prices = [p for _, p in s]
    row = None
    try:
        rows = kripto.markets([coin_id])
        row = rows[0] if rows else None
    except Exception:  # noqa: BLE001
        pass
    return {"series": s, "analysis": analyze(prices), "risk": risk(prices, row), "row": row}
