"""Kontrol paneli ve internet arastirmasi icin SESLI komut araclari (Gemini): panel ac/kapat, arastirma baslat.

"Jarvis, hafiza panelini ac"      -> panel_open(module="hafiza")
"Jarvis, X hakkinda arastirma yap" -> research_start(query="X")          (arka planda; bitince haber verilir)
"Jarvis, X hakkinda rapor hazirla" -> research_start(query="X", report=True)   (Masaustu\\JARVIS Arastirma)
Arayuz islemleri Tk is parcaciginda yapilmalidir: jarvis.py UI_OPEN'i olay kuyruguna baglar.
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.panel_arac")

UI_OPEN: Optional[Callable[[str], None]] = None     # jarvis.py baglar: UI_OPEN("memory") / UI_OPEN("")  (bos = paneli kapat)

ALIASES = {
    "home": ("ana sayfa", "ana", "genel", "home"),
    "chat": ("sohbet", "gemini", "konusma", "konuşma", "chat"),
    "memory": ("hafiza", "hafıza", "bellek", "memory"),
    "pc": ("bilgisayar", "bilgisayar kontrolu", "bilgisayar kontrolü", "pc"),
    "screen": ("ekran", "ekran analizi", "screen"),
    "research": ("arastirma", "araştırma", "internet", "arama", "research"),
    "tasks": ("gorev", "görev", "gorevler", "görevler", "otonom"),
    "shorts": ("shorts", "studio", "stüdyo", "stüdyosu", "video"),
    "crypto": ("kripto", "coin", "crypto"),
    "reminders": ("hatirlatici", "hatırlatıcı", "hatirlaticilar", "hatırlatıcılar", "takvim", "alarm"),
    "system": ("sistem", "performans", "cpu", "system"),
    "settings": ("ayar", "ayarlar", "settings"),
    "modules": ("modul", "modül", "moduller", "modüller", "modul yoneticisi", "modül yöneticisi"),
}
CLOSE_WORDS = ("kapat", "gizle", "close", "hide")


def _norm(s: str) -> str:
    return (s or "").replace("İ", "i").replace("I", "ı").lower().strip()


def _hit(n: str, tokens: list[str], w: str) -> bool:
    w = _norm(w)
    if " " in w:                                   # cok kelimeli: kelime basinda eslesmeli
        return re.search(r"(^|\s)" + re.escape(w), n) is not None
    # tek kelime: tam esit ya da (>=4 harf) ek almis hali ("hafizayi" ~ "hafiza"); "ana" ile "analizi" karismaz
    return any(t == w or (len(w) >= 4 and t.startswith(w)) for t in tokens)


def resolve(name: str) -> Optional[str]:
    n = _norm(name)
    tokens = n.split()
    if n in ALIASES:
        return n
    best, best_len = None, 0
    for mid, words in ALIASES.items():          # en uzun (en belirgin) eslesen alias kazanir
        for w in words:
            if _hit(n, tokens, w) and len(w) > best_len:
                best, best_len = mid, len(w)
    return best


def panel_open(module: str = "", action: str = "open", **_) -> str:
    n = _norm(module)
    if UI_OPEN is None:
        return "Kontrol paneli şu an kullanılamıyor."
    if _norm(action) in CLOSE_WORDS or any(w in n for w in CLOSE_WORDS):
        UI_OPEN("")
        return "Paneli kapattım."
    mid = resolve(module) or ("home" if not n else None)
    if mid is None:
        return "Hangi paneli açayım? Örnek: hafıza, bilgisayar, kripto, Shorts, ayarlar."
    UI_OPEN(mid)
    return f"{module or 'Ana sayfa'} panelini açtım."


_TEAM_RX = re.compile(r"\b(ajan|ekib|ekip|ekiple|derinlemesine)\w*")


def _to_team(query: str) -> str | None:
    """Bilinen sorun #34: 'ajan ekibinle araştır' isteğinde Gemini Live 5 denemenin 2'sinde research_start seçiyordu.
    Kullanıcı ajan ekibini/derin araştırmayı istediyse iş burada Neural ajan motoruna devredilir (araç seçimine güvenilmez)."""
    try:
        import niyet
        said = niyet.norm(niyet.last_user_text() + " " + query)
    except Exception:  # noqa: BLE001
        said = query.lower()
    if not _TEAM_RX.search(said):
        return None
    try:
        from neural import ses as nses
        res = nses.neural_gorev(hedef=query)
    except Exception:  # noqa: BLE001
        log.exception("arastirma ajan ekibine devredilemedi; tek basina arastiriliyor")
        return None
    if res.startswith("Görev ekibe verildi"):
        log.info("research_start ajan ekibine devredildi: %s", query[:80])
        return res
    return None


def research_start(query: str = "", report: bool = False, **_) -> str:
    query = (query or "").strip()
    if len(query) < 3:
        return "Ne hakkında araştırayım? Konuyu söyle."
    routed = _to_team(query)
    if routed:
        return routed

    import isdefteri
    jid = isdefteri.start("rapor" if report else "arastirma", query)

    def work() -> None:
        try:
            import arastirma
            if report:
                res = arastirma.report(query)
                srcs = [{"title": s.get("title", ""), "url": s.get("uri", "")} for s in res.get("sources") or []
                        if isinstance(s, dict)]
                v = isdefteri.finish(jid, [res.get("path") or ""], srcs, summary=f"{len(srcs)} kaynaklı rapor",
                                     min_bytes=200)
                if v["ok"]:     # mesaj GERCEK dosya adini/yolunu ve dogrulanmis kaynak sayisini tasir
                    p = res["path"]
                    msg = (f"{query} raporu hazır ve diskte doğrulandı (iş #{jid}). Dosya: {Path(p).name}, "
                           f"klasör: {Path(p).parent}. {len(srcs)} gerçek web kaynağı kullandım.")
                else:
                    msg = f"Rapor yazılamadı ya da doğrulanamadı (iş #{jid}): {v['why']}. Kaydettim deme."
            else:
                res = arastirma.search(query)
                srcs = [{"title": s.get("title", ""), "url": s.get("uri", "")} for s in res.get("sources") or []
                        if isinstance(s, dict)]
                isdefteri.finish(jid, [], srcs, summary=str(res.get("answer") or "")[:500], need_artifact=False)
                msg = res["answer"]
        except Exception as exc:  # noqa: BLE001
            from panel.kit import friendly_error
            msg = f"Araştırma yapılamadı: {friendly_error(exc)}"
            isdefteri.fail(jid, msg)
        log.info("arastirma bitti: %s", msg[:120])
        try:
            from studio.pipeline import STUDIO
            if STUDIO.notifier:
                STUDIO.notifier(msg)
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=work, daemon=True, name="arastirma-sesli").start()
    tag = f" (iş #{jid}; henüz BİTMEDİ, bitti deme)" if jid else ""
    return ("Raporu hazırlamaya başladım; bitince haber veririm." + tag if report else
            "Araştırıyorum; bitince sonucu söylerim." + tag)


DECLARATIONS = [
    {"name": "panel_open",
     "description": ("JARVIS kontrol panelini açar ya da kapatır ve istenen modüle geçer: ana sayfa, sohbet, hafıza, bilgisayar, "
                     "ekran, araştırma, görevler, shorts, kripto, hatırlatıcılar, sistem, ayarlar, modüller."),
     "parameters": {"type": "OBJECT", "properties": {
         "module": {"type": "STRING", "description": "Açılacak panel (örn. hafıza)"},
         "action": {"type": "STRING", "description": "open ya da close"}}}},
    {"name": "research_start",
     "description": ("İnternette kaynaklara dayalı araştırma yapar (atıflı özet) ya da rapor hazırlar. Arka planda çalışır, "
                     "bitince sesli haber verilir. 'X hakkında araştırma yap', 'X için rapor hazırla' için kullan. "
                     "Kullanıcı 'ajan ekibi/ajanlarla/derinlemesine' derse bunun yerine neural_gorev kullan."),
     "parameters": {"type": "OBJECT", "properties": {
         "query": {"type": "STRING", "description": "Araştırılacak konu"},
         "report": {"type": "BOOLEAN", "description": "true ise bölümlü rapor dosyası üretir"}}, "required": ["query"]}},
]

HANDLERS = {"panel_open": panel_open, "research_start": research_start}
