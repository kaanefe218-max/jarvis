"""Konu uyumu: bir videonun gercekten kanalin konusuna ait olup olmadigini kesin kurallarla belirler (ag yok, LLM yok).

"GTA 6 en dikkat çekici ve popüler anlar" -> ozne "gta 6". Surum numarasi ayirt edicidir: "GTA 5" ya da "GTA Online" videosu GTA 6 konusuna uymaz,
"GTA VI" / "Grand Theft Auto 6" / "#gta6" uyar.
"""
from __future__ import annotations

import re

_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}
GENERIC = set("""
the a an and or of to in on for with how my your this that is are best top new full video videos short shorts clip clips moment moments funny popular
viral daily quick official channel stream streams streamer streaming gameplay reaction reactions highlights
ve ile icin bir bu en cok daha dikkat cekici populer anlar an ani anlari anlarini yayin yayinci yayincilar yayinlari kesit kesitleri tepki tepkileri komik
ilginc eglenceli detay detaylar detaylari oyun oyunu oyununun oyunun dunyasi dunyasinin kanal kanali gunluk haber haberleri hakkinda konusu video videosu videolari
icerik icerikleri shortslari kisa guncel yeni bugun her gun paylasiyor paylasim
""".split())
LONG = {"gta": ["grand", "theft", "auto"], "cod": ["call", "of", "duty"], "rdr": ["red", "dead", "redemption"]}
WAITING = re.compile(r"\b(until|before|waiting for|while waiting|bekle\w*|cikana kadar|cikmadan)\b")


def norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "i").lower().translate(_FOLD)
    s = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", s)                # gta6quick -> gta 6 quick
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def toks(s: str) -> list[str]:
    return [ROMAN.get(t, t) for t in norm(s).split()]


def subject(text: str) -> dict:
    """{'name': 'GTA 6', 'words': ['gta'], 'num': '6'} -- num bos olabilir. Ozne bulunamazsa words bos."""
    ts = [t for t in toks(text) if t not in GENERIC]
    for long in LONG:                                                       # uzun yazim -> kisa ad
        seq = LONG[long]
        for i in range(len(ts) - len(seq) + 1):
            if ts[i:i + len(seq)] == seq:
                ts = ts[:i] + [long] + ts[i + len(seq):]
                break
    for i, t in enumerate(ts):
        if t.isdigit() and len(t) <= 4 and i:
            w = ts[max(0, i - 3):i]
            w = w[-1:] if w[-1] in LONG else w
            return {"name": " ".join([x.upper() if len(x) <= 3 else x.capitalize() for x in w] + [t]), "words": w, "num": t}
    w = [t for t in ts if not t.isdigit()][:3]
    return {"name": " ".join(x.upper() if len(x) <= 3 else x.capitalize() for x in w), "words": w, "num": ""}


def _hits(sub: dict, text: str) -> list[str]:
    """Metinde oznenin yanindaki surum numaralari ('' = numarasiz gecis)."""
    ts = toks(text)
    out = []
    alts = [sub["words"]] + ([LONG[sub["words"][0]]] if len(sub["words"]) == 1 and sub["words"][0] in LONG else [])
    for seq in alts:
        n = len(seq)
        for i in range(len(ts) - n + 1):
            if ts[i:i + n] == seq:
                out.append(ts[i + n] if i + n < len(ts) and ts[i + n].isdigit() else "")
    return out


def match(sub: dict, text: str) -> bool:
    if not sub.get("words"):
        return False
    if sub["num"]:
        return sub["num"] in _hits(sub, text)
    ts = toks(text)
    return all(any(t == w or (len(w) >= 5 and t.startswith(w[:5])) for t in ts) for w in sub["words"])


def other_version(sub: dict, text: str) -> bool:
    return bool(sub.get("num")) and any(h and h != sub["num"] for h in _hits(sub, text))


def glued_version(sub: dict, tag: str) -> bool:
    """Bitisik yazilmis BASKA surum: konu 'GTA 6' iken '#gtavii', '#gta5rp' (yazilmamis bosluk yuzunden other_version yakalamaz)."""
    if not sub.get("num") or len(sub.get("words") or []) != 1:
        return False
    t = norm(tag).replace(" ", "")
    w = sub["words"][0]
    if not t.startswith(w):
        return False
    m = re.match(r"(\d+|viii|vii|vi|iv|v|iii|ii|ix)", t[len(w):])
    return bool(m) and ROMAN.get(m[1], m[1]) != sub["num"]


def same_series(sub: dict, text: str) -> bool:
    return bool(sub.get("words")) and bool(_hits(sub, text))


_NOBODY = {"", "yok", "none", "bos", "hayir", "no"}
_GENERIC_WHO = re.compile(r"^(bir |the |a )?(youtube |twitch |kick )?(yayincinin kendisi|yayinci\w*|yukleyen\w*|streamer|oyuncu|kanal sahibi|uploader)( kamerasi| facecam)?$")


def own_name(text: str, channel: str) -> bool:
    """Goruntudeki 'ucuncu taraf' aslinda yok / yukleyenin kendisi mi? ('YouTube yayincisi' gibi adsiz cevap da kisinin kendisidir)"""
    if norm(text) in _NOBODY or _GENERIC_WHO.match(norm(text)):
        return True
    a, b = norm(text).replace(" ", ""), norm(channel).replace(" ", "")
    return bool(a and b) and len(a) >= 3 and (a in b or b in a)


def check(sub: dict, title: str, tags=(), desc: str = "") -> tuple[bool, str]:
    """(uygun mu, neden). Baslik esas; baslik susuyorsa etiket/aciklama."""
    if match(sub, title):
        if other_version(sub, title) and WAITING.search(norm(title)):
            return False, f"başka sürümün videosu ({sub['name']} yalnız bekleniyor)"
        return True, "başlık"
    if other_version(sub, title):
        return False, "başlık başka bir sürüme ait"
    t = " | ".join(tags or [])
    if match(sub, t) and match(sub, (desc or "")[:600]):
        return True, "etiket ve açıklama"
    return False, f"başlıkta {sub['name']} yok"


THIRD = re.compile(r"\b(clips?|compilations?|montage|best of|moments?|highlights?|reacts?|reaction|reacting|trailer|streamers?|explains|fails?|tiktok|vs real life)\b", re.I)
STREAMERS = ("xqc", "asmongold", "kai cenat", "ishowspeed", "speed", "caseoh", "jynxzi", "n3on", "ludwig", "hasan", "nickeh30", "pokimane", "sketch",
             "ninja", "shroud", "summit1g", "adin ross", "elraen", "jahrein", "wtcn", "rraenee", "kendine muzisyen")


def reuse_doubt(title: str, channel: str) -> str:
    """CC BY etiketi tek basina yetmez: baskasinin goruntusunu tasidigi basliktan belli olan videolar ('' = suphe yok)."""
    nt, nc = norm(title), norm(channel)
    for s in STREAMERS:
        if re.search(rf"\b{s}\b", nt) and norm(s) not in nc:
            return f"başkasının yayını olabilir ({s})"
    if THIRD.search(title) or THIRD.search(channel):
        return "derleme/tepki türü: içindeki görüntü başkasına ait olabilir"
    return ""
