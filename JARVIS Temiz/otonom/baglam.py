"""Türkçe bağlam ve niyet çözümü (yerel, LLM'siz): `niyet.classify` üstüne diyalog durumu.

Çözdüğü: "onu aç", "az önceki rapor", "ikincisini", "yok ilkini kastetmiştim", "bunu da yap", "devam et" gibi GÖNDERMELER;
kendini düzeltme ("üçte, yok yok dörtte"); belirsiz hedefte soru gerekliliği. Canlı sesli sohbette asıl anlayış Gemini'dedir
(`niyet.py` yalnız selamda iş aracını engeller); bu modül otonom çekirdeğe gelen METİN hedefler içindir ve sınırı dürüsttür:
kural tabanlıdır, serbest dil anlayışı iddia etmez. Emin değilse `soru` döner (yanlış işlem yapmaktan iyidir).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import niyet

_GONDERME = re.compile(r"\b(onu|bunu|sunu|onlari|bunlari|az once\w*|bir onceki|onceki|son(?:\w*)? (?:rapor|video|dosya|is|gorev)|"
                       r"ayni(?:sini)?|yine|tekrar|devam)\b")
_SIRA = {"ilk": 0, "birinci": 0, "ikinci": 1, "ucuncu": 2, "dorduncu": 3, "son": -1, "sonuncu": -1}
_DUZELT = re.compile(r"\b(yok yok|hayir|degil|pardon|yanlis soyledim|kastettim|kastetmistim)\b")
_VARLIK = re.compile(r"\b(rapor|video|dosya|klasor|gorev|is|hatirlatici|arastirma|proje|kanal)\b")


@dataclass
class Sonuc:
    niyet: str
    guven: float
    hedef: str | None = None            # çözülen varlık (örn. "rapor#2")
    soru: str | None = None             # emin değilse kullanıcıya TEK kısa soru
    notlar: list[str] = field(default_factory=list)


class Baglam:
    """Konuşma boyunca son varlıkları ve açık soruyu tutar."""

    def __init__(self, n: int = 8) -> None:
        self.varliklar: list[dict] = []          # [{'tur':'rapor','ad':'x.md'}] en yeni sonda
        self.bekleyen_soru: str | None = None
        self.son_niyet: str = "belirsiz"
        self.n = n

    def varlik_ekle(self, tur: str, ad: str) -> None:
        self.varliklar = [v for v in self.varliklar if not (v["tur"] == tur and v["ad"] == ad)] + [{"tur": tur, "ad": ad}]
        self.varliklar = self.varliklar[-self.n:]

    def coz(self, metin: str) -> Sonuc:
        t = niyet.norm(metin)
        kind = niyet.classify(metin)
        if self.bekleyen_soru and kind in ("belirsiz", "devam") and len(t.split()) <= 4:
            kind = self.son_niyet                      # kısa cevap, önceki sorunun devamı
            self.bekleyen_soru = None
        s = Sonuc(kind, 0.9 if kind not in ("belirsiz",) else 0.4)
        tur_m = _VARLIK.search(t)
        tur = tur_m.group(1) if tur_m else None
        if _DUZELT.search(t):
            s.notlar.append("kendini düzeltme: son söylenen esas alınır")
            parts = re.split(_DUZELT, t)
            t = parts[-1].strip() or t
        if _GONDERME.search(t) or any(k in t.split() for k in _SIRA):
            adaylar = [v for v in self.varliklar if tur is None or v["tur"] == tur]
            sira = next((_SIRA[k] for k in t.split() if k in _SIRA), None)
            if sira is not None and adaylar:
                try:
                    s.hedef = f"{adaylar[sira]['tur']}:{adaylar[sira]['ad']}"
                    s.guven = max(s.guven, 0.85)
                except IndexError:
                    s.soru = f"{sira + 1}. {tur or 'öğe'} yok; hangisini kastettin?"
            elif len(adaylar) == 1:
                s.hedef = f"{adaylar[0]['tur']}:{adaylar[0]['ad']}"
            elif len(adaylar) > 1:
                s.soru = "Birden çok seçenek var (" + ", ".join(a["ad"] for a in adaylar[-3:]) + "); hangisi?"
                s.guven = 0.5
            else:
                s.soru = "Neyi kastettiğini bilmiyorum; hangi öğe?"
                s.guven = 0.3
        elif kind == "belirsiz" and len(t.split()) >= 1:
            s.soru = "Tam anlayamadım; ne yapmamı istersin?"
        if s.soru:
            self.bekleyen_soru = s.soru
        self.son_niyet = kind if kind != "belirsiz" else self.son_niyet
        return s
