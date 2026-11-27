"""Riskli islemler icin sesli onay mekanizmasi.

Silme gibi geri alinamayan bir islem istendiginde arac HEMEN calismaz; bekleyen islemi kaydeder ve
kullaniciya sormasi icin metin doner. Kullanici 'evet' derse Gemini confirm_action(yes=true) cagirir ve
islem ancak o zaman calisir. 'hayir' ya da yeni bir istek bekleyen islemi iptal eder.
"""
from __future__ import annotations

import re
import threading
import time

_lock = threading.Lock()
_pending: dict | None = None
_heard = ""                    # bekleyen istekten SONRA kullanicinin soyledikleri (Core transkripti -> bellek.note)
_segs: list = []               # bekleyen istekten sonraki kullanici sozleri, JARVIS'in her cevabiyla ayrilmis (olumsuzluk yalniz kendi sozunde gecerli)
_recent: list = []             # son kullanici sozleri [(zaman, metin)] (yalniz bellekte, ~2 dk): komutun kendisi yetki olan islemler icin
# Bu araclarda modelin "onaylandi" demesi yetmez: kullanicinin onay kelimesi gercekten duyulmus olmali.
STRICT = {"yt_yukle", "yt_yayinla", "yt_altyazi_yukle", "yt_yorum_cevapla", "yt_kanal_uygula", "yt_video_yonet", "yt_video_sil", "yt_liste", "yt_yorum_yonet", "yt_studio", "yt_yayin", "neural_onay", "neural_geri_al"}
# Kalici silmede siradan "evet" yetmez: bu kelime de duyulmus olmali.
PHRASE = {"yt_video_sil": re.compile(r"\bsil(elim|ebilirsin|iyorum|meyi|inmesini|insin|in)?\b", re.I)}
_YES = re.compile(r"\b(evet|onaylıyorum|onayla|onay|tamam|olur|aynen|tabii|tabi|kabul|hadi)\b", re.I)
_NO = re.compile(r"\b(hayır|hayir|yok|dur|iptal|vazgeç\w*|vazgec\w*|istemiyorum|bekle|yapma|yükleme|gönderme|yayınlama|onaylamıyorum|onaylama|değil)\b", re.I)
WAIT_S = 2.0


def user_spoke(text: str) -> None:
    """Kullanici transkripti parcasi. Yalniz bekleyen islem varken tutulur, diske yazilmaz."""
    global _heard
    with _lock:
        if _pending is not None:
            _heard = (_heard + text)[-400:]
            if not _segs or _segs[-1] is None:
                _segs.append("")
            if _segs[-1] is None:
                _segs[-1] = ""
            _segs[-1] = (_segs[-1] + text)[-300:]
            del _segs[:-12]
        now = time.monotonic()
        _recent.append((now, text))
        while _recent and (now - _recent[0][0] > 120 or len(_recent) > 200):
            _recent.pop(0)


def mark() -> None:
    """JARVIS konustu: bundan sonra gelen kullanici sozu YENI bir soz sayilir."""
    with _lock:
        if _segs and _segs[-1] is not None:
            _segs.append(None)


def segments() -> list:
    with _lock:
        return [s for s in _segs if s]


def recent(wait: float = WAIT_S, rx=None, seconds: float = 30.0) -> str:
    """Son `seconds` icinde DUYULAN kullanici sozu (dokum arac cagrisindan sonra gelebilir: rx eslesene ya da `wait` dolana kadar bekler)."""
    end = time.monotonic() + wait
    while True:
        with _lock:
            t = "".join(x for at, x in _recent if time.monotonic() - at <= seconds)
        if rx is None or time.monotonic() >= end:
            return t
        try:
            from studio import konu_uyum
            if rx.search(konu_uyum.norm(t)):
                return t
        except Exception:  # noqa: BLE001
            return t
        time.sleep(0.1)


def _user_said_yes(need=None) -> bool:
    end = time.monotonic() + WAIT_S              # transkript arac cagrisindan biraz sonra gelebilir
    while True:
        with _lock:
            t = _heard
        if _NO.search(t):
            return False
        if _YES.search(t) and (need is None or need.search(t)):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.1)


def _decide() -> str:
    """Yayin onayi: hangi islemin onaylandigi ('public'/'private') kullanicinin DUYULAN sozunden okunur; 'evet/tamam/beğendim' yetmez."""
    import yt_yayin
    end = time.monotonic() + WAIT_S
    while True:
        d = yt_yayin.decision_segments(segments())
        if d or time.monotonic() >= end:
            return d
        time.sleep(0.1)


def request(tool: str, args: dict, question: str) -> str:
    global _pending, _heard
    pend = {"tool": tool, "args": dict(args or {})}
    if tool.startswith("yt_"):                          # onay O kanal icin alinir: arada kanal degisirse gecersiz
        try:
            import yt_kanal
            pend["kanal"] = yt_kanal.active_id()
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        _pending = pend
        _heard = ""
        _segs.clear()
    return (f"ONAY GEREKİYOR. Kullanıcıya şunu sor: {question} "
            "Kullanıcı 'evet' derse confirm_action(yes=true), 'hayır' derse confirm_action(yes=false) çağır. "
            "Onay gelmeden işlemi tekrar çağırma.")


def confirm(yes: bool = False, **_) -> str:
    global _pending
    with _lock:
        strict = bool(_pending and _pending["tool"] in STRICT)
        need = PHRASE.get(_pending["tool"]) if _pending else None
        tool = _pending["tool"] if _pending else ""
    decided = ""
    if yes and tool == "yt_yayin":
        import yt_yayin
        decided = _decide()
        if not decided:
            return yt_yayin.NOT_HEARD
    elif yes and strict and not _user_said_yes(need):
        return "Kullanıcının açık onayını duymadım; işlem YAPILMADI. Kullanıcıya sor, " + ("'evet, sil' demesini" if need else "'evet' demesini") + " bekle, sonra confirm_action çağır."
    with _lock:
        pending, _pending = _pending, None
    if not pending:
        return "Bekleyen bir işlem yok."
    if not yes:
        return "Tamam, işlemi iptal ettim."
    if "kanal" in pending:
        import yt_kanal
        if yt_kanal.active_id() != pending["kanal"]:
            if tool == "yt_yayin":
                return yt_yayin.wrong_channel(yt_yayin.asked_package(pending["args"]))
            return "Onaydan sonra aktif kanal değişmiş; işlem YAPILMADI. Hangi kanal için olduğunu sor, sonra yeniden iste."
    import araclar
    args = dict(pending["args"])
    args["confirmed"] = True
    if decided:
        args["decision"] = decided
    fn = araclar.HANDLERS.get(pending["tool"])
    if fn is None:
        return "Bu işlem artık kullanılamıyor."
    try:
        if "kanal" in pending:
            with yt_kanal.on_channel(pending["kanal"]):      # islem boyunca hedef kanal sabit
                return fn(**args)
        return fn(**args)
    except Exception as exc:  # noqa: BLE001
        return f"İşlem sırasında hata oldu: {exc}"


DECLARATIONS = [
    {"name": "confirm_action",
     "description": ("Bekleyen riskli bir işlemi onaylar ya da iptal eder. Kullanıcı açıkça 'evet' ya da "
                     "'hayır' dediğinde kullan."),
     "parameters": {"type": "OBJECT", "properties": {
         "yes": {"type": "BOOLEAN", "description": "true = onay, false = iptal"}},
         "required": ["yes"]}},
]
