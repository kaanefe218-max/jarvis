"""Proaktif zekâ (şartname §13): izin verilen sistem ölçümlerini izler, KRİTİK durumda tek, kısa uyarı verir; gereksiz bildirim üretmez.

* Yalnız `sistem.olc()` ölçümleri (CPU/RAM/disk/pil): başka veri okunmaz.
* Eşik aşımı kısa süreli dalgalanma değilse uyarır (RAM/CPU: ≥3 ardışık örnek). Her durum için bekleme süresi (varsayılan 30 dk);
  durum düzelip tekrar bozulursa yine bekleme süresi uygulanır → arka arkaya bildirim yok.
* Uyarı `Alert` döner; çağıran geçici panel açar ve (yalnız `sesli=True` kritiklerde) mevcut Gemini sesiyle söyletir.
* Odak modunda/uykuda çağıran susturur (`quiet`).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class Alert:
    kod: str
    baslik: str
    metin: str
    sesli: bool = False


RULES = (
    # kod, ölçüm, eşik, ardışık örnek, sesli, başlık, metin
    ("disk", "disk", 95.0, 1, True, "Disk dolmak üzere", "Disk doluluğu kritik düzeyde; yer açman gerekebilir."),
    ("ram", "ram", 94.0, 3, False, "Bellek yüksek", "Bellek kullanımı uzun süredir çok yüksek."),
    ("cpu", "cpu", 96.0, 5, False, "İşlemci yoğun", "İşlemci uzun süredir tam yükte."),
)


class Watcher:
    def __init__(self, cooldown: float = 1800.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.cooldown, self.clock = cooldown, clock
        self._streak: dict = {}
        self._last: dict = {}

    def check(self, m: dict, quiet: bool = False) -> list:
        """Bir ölçüm örneği → yeni uyarılar (çoğu çağrıda boş liste)."""
        out: list = []
        now = self.clock()
        for kod, key, thr, need, sesli, baslik, metin in RULES:
            v = m.get(key)
            if v is not None and v >= thr:
                self._streak[kod] = self._streak.get(kod, 0) + 1
            else:
                self._streak[kod] = 0
            if self._streak[kod] >= need and not quiet and now - self._last.get(kod, -1e12) >= self.cooldown:
                self._last[kod] = now
                out.append(Alert(kod, baslik, f"{metin} ({key.upper()} {round(v)})", sesli))
        pil, sarj = m.get("pil"), m.get("sarj")
        if pil is not None and not sarj and pil <= 8:
            self._streak["pil"] = self._streak.get("pil", 0) + 1
            if self._streak["pil"] >= 1 and not quiet and now - self._last.get("pil", -1e12) >= self.cooldown:
                self._last["pil"] = now
                out.append(Alert("pil", "Pil kritik", f"Pil %{round(pil)} ve şarjda değil.", True))
        else:
            self._streak["pil"] = 0
        return out
