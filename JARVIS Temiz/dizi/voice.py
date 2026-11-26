"""Animasyon dizisi stüdyosunun sesli araçları (Gemini Live çağırır). Tanımlar kısa tutuldu (bağlam boyutu).

"JARVIS, Amerika'da viral olabilecek dokuz bölümlük bir animasyon dizisi oluştur" → dizi_olustur
"Dizi ne durumda?" → dizi_durum ; "ikinci bölümü üret" → dizi_bolum ; "yayınla" → dizi_yayinla (onaylı akışa devreder)
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from . import yapim, yol

UI_OPEN: Optional[Callable[[], None]] = None

NUM = {"bir": 1, "iki": 2, "üç": 3, "uc": 3, "dört": 4, "dort": 4, "beş": 5, "bes": 5, "altı": 6, "alti": 6, "yedi": 7, "sekiz": 8,
       "dokuz": 9, "on": 10, "on iki": 12, "one": 1, "two": 2, "three": 3, "nine": 9, "ten": 10}


def _int(v, default: int) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v or "").strip().lower()
    m = re.search(r"\d+", s)
    if m:
        return int(m.group())
    return NUM.get(s, default)


def _series(name: str = "") -> Optional[str]:
    ss = yol.list_series()
    if not ss:
        return None
    k = (name or "").strip().lower()
    if k:
        hit = next((s for s in ss if k in s["title"].lower() or k == s["id"]), None)
        if hit:
            return hit["id"]
    return (yapim.latest_series() or {}).get("id")


def _open() -> None:
    if UI_OPEN:
        try:
            UI_OPEN()
        except Exception:  # noqa: BLE001
            pass


def dizi_olustur(istek: str = "", bolum_sayisi=9, sure_sn=45, format: str = "shorts", **_) -> str:  # noqa: A002
    n = max(1, min(24, _int(bolum_sayisi, 9)))
    fmt = "uzun" if str(format).lower() in ("uzun", "long", "16:9", "yatay") else "shorts"
    msg = yapim.new_series(istek or "original animated series that could go viral in the US", n, fmt, _int(sure_sn, 45))
    _open()
    return msg


def dizi_bolum(dizi: str = "", bolum=0, yeniden_yaz: bool = False, **_) -> str:
    sid = _series(dizi)
    if not sid:
        return "Henüz bir dizi yok; önce dizi_olustur ile pilotu üretelim."
    from . import bible as B
    b = B.load(sid) or {}
    ep = _int(bolum, 0)
    if ep <= 0:
        made = [e["no"] for e in b.get("season", {}).get("episodes", []) if e.get("status") in ("hazir", "kalite_dusuk")]
        ep = (max(made) + 1) if made else 1
    return yapim.make_episode(sid, ep, bool(yeniden_yaz))


def dizi_durum(**_) -> str:
    s = yapim.STUDIO.status()
    half = yapim.STUDIO.resume_info()
    if half and not yapim.STUDIO.busy():
        h = half[0]
        s += f" {h['title']} dizisinin {h['ep']}. bölümü yarım kaldı; 'devam et' dersen kaldığı yerden sürdürürüm."
    return s


def dizi_devam(**_) -> str:
    half = yapim.STUDIO.resume_info()
    if not half:
        return "Yarım kalan bir bölüm yok."
    h = half[0]
    return yapim.make_episode(h["series"], h["ep"])


def dizi_iptal(**_) -> str:
    return yapim.STUDIO.cancel()


def dizi_ac(**_) -> str:
    _open()
    return "Dizi stüdyosunu açtım."


def dizi_yayinla(dizi: str = "", bolum=1, **_) -> str:
    sid = _series(dizi)
    if not sid:
        return "Yayınlanacak bir dizi bölümü yok."
    return yapim.STUDIO.publish(sid, _int(bolum, 1))


def dizi_ogren(dizi: str = "", bolum=1, **_) -> str:
    from . import ogren
    sid = _series(dizi)
    if not sid:
        return "Dizi yok."
    a = ogren.analyze_episode(sid, _int(bolum, 1))
    if not a.get("veri"):
        return a.get("mesaj", "Veri yok.")
    m = a.get("metrikler") or {}
    parts = [f"{a['video']} için gerçek veriler:"]
    if m:
        parts.append(f"{m['views']} izlenme, ortalama izleme %{m['avg_pct']:.0f}, {m['likes']} beğeni, {m['shares']} paylaşım, "
                     f"{m['subs']} abone kazanımı.")
    else:
        parts.append("YouTube henüz izlenme verisi üretmemiş.")
    if a.get("ayrilma"):
        d = a["ayrilma"][0]
        parts.append(f"En çok ayrılma {d['sn']:.0f}. saniyede" + (f" (sahne {d.get('sahne')})." if d.get("sahne") else "."))
    parts.append(ogren.summary(sid))
    return " ".join(parts)


DECLARATIONS = [
    {"name": "dizi_olustur",
     "description": "Özgün ANİMASYON DİZİSİ (karakterli, bölümlü hikâye) kurar ve pilot bölümü üretir: kitle araştırması, fikir, karakter, "
                    "sezon planı, senaryo, animasyon, seslendirme, kalite kontrol. Kullanıcı 'dizi', 'animasyon dizisi', 'bölümlük' derse "
                    "BU aracı çağır (make_reels/kanal_uret değil). Konu sorma; istek cümlesini aynen ver.",
     "parameters": {"type": "OBJECT", "properties": {
         "istek": {"type": "STRING", "description": "kullanıcının isteği (ör. 'Amerika'da viral olabilecek gerilim dizisi')"},
         "bolum_sayisi": {"type": "INTEGER", "description": "sezondaki bölüm sayısı (varsayılan 9)"},
         "sure_sn": {"type": "INTEGER", "description": "bölüm süresi saniye (varsayılan 45)"},
         "format": {"type": "STRING", "description": "shorts (9:16, varsayılan) ya da uzun (16:9)"}}}},
    {"name": "dizi_bolum", "description": "Var olan animasyon dizisinin sıradaki (ya da verilen) bölümünü üretir. Pilot kaliteyi geçmeden 2+. bölüm üretilmez.",
     "parameters": {"type": "OBJECT", "properties": {"dizi": {"type": "STRING"}, "bolum": {"type": "INTEGER"},
                                                     "yeniden_yaz": {"type": "BOOLEAN", "description": "senaryoyu baştan yaz"}}}},
    {"name": "dizi_durum", "description": "Animasyon dizisi yapımının durumu (hangi aşamada, hangi uzman çalışıyor).",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "dizi_devam", "description": "Yarım kalan dizi bölümünü kaldığı yerden sürdürür.", "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "dizi_iptal", "description": "Süren dizi yapımını durdurur (biten aşamalar saklanır).", "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "dizi_ac", "description": "Dizi stüdyosu penceresini açar (projeler, karakterler, senaryo, storyboard, önizleme).",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "dizi_yayinla", "description": "Hazır dizi bölümü için YouTube yayın onay akışını başlatır (kullanıcı onayı olmadan yüklemez).",
     "parameters": {"type": "OBJECT", "properties": {"dizi": {"type": "STRING"}, "bolum": {"type": "INTEGER"}}}},
    {"name": "dizi_ogren", "description": "Yayınlanmış dizi bölümünün GERÇEK YouTube verilerini (izlenme, tutma, ayrılma anı, yorumlar) okur ve sonraki bölümler için ders çıkarır.",
     "parameters": {"type": "OBJECT", "properties": {"dizi": {"type": "STRING"}, "bolum": {"type": "INTEGER"}}}},
]
HANDLERS = {"dizi_olustur": dizi_olustur, "dizi_bolum": dizi_bolum, "dizi_durum": dizi_durum, "dizi_devam": dizi_devam,
            "dizi_iptal": dizi_iptal, "dizi_ac": dizi_ac, "dizi_yayinla": dizi_yayinla, "dizi_ogren": dizi_ogren}
