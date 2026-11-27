"""Series Bible: dizinin kalıcı hafızası + tutarlılık denetimi.

Karakterin görünüşü (`look`) ve sesi (`voice`) yalnız SINIRLI seçeneklerden kurulur ve ilk kayıtta KİLİTLENİR (`locks` = özet).
Animasyon motoru karakteri bu parametrelerden kodla çizdiği için yüz/kıyafet/ses bölümler arasında birebir aynı kalır; senaryo bunları
değiştiremez. Bilinçli değişiklik (ör. kıyafet değişimi) yalnız `change_look(..., reason)` ile ve gerekçesi kaydedilerek yapılır.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Optional

from . import yol

# ---------------------------------------------------------------- görünüş seçenekleri (kukla.py bunları çizer)
SKIN = {"pale": "#f3d9c8", "light": "#e9c2a6", "tan": "#d19f7a", "olive": "#b98c5f", "brown": "#8d5a3b", "deep": "#5e3a26"}
HAIR_STYLE = ("short", "long", "bun", "spiky", "bald", "ponytail", "curly", "buzz", "bob")
HAIR_COLOR = {"black": "#1b1b22", "brown": "#5a3a22", "blonde": "#d9b65f", "red": "#a8401f", "gray": "#8f9196",
              "white": "#e6e6e8", "blue": "#2f5fbf", "pink": "#d0628f", "auburn": "#7b2f1d"}
EYES = {"brown": "#4a2e1c", "blue": "#2f6fb8", "green": "#2f8a55", "gray": "#6d7782", "amber": "#b5781d", "black": "#141414"}
HEAD = ("round", "oval", "square", "long")
BUILD = ("slim", "average", "broad", "child")
TOP = ("jacket", "hoodie", "raincoat", "suit", "sweater", "tshirt", "lab_coat", "uniform", "dress", "coat")
ACCESSORY = ("none", "glasses", "scarf", "cap", "beanie", "earring", "headphones", "badge")
MARK = ("none", "scar", "freckles", "beard", "mustache", "stubble", "eyepatch", "mole")
AGE = ("child", "teen", "adult", "elder")
EXPRESSIONS = ("neutral", "happy", "sad", "angry", "scared", "surprised", "suspicious", "determined", "worried", "smirk")

# Kokoro-82M (Apache-2.0) İngilizce sesleri: kimlik → kısa tarif (karakter seçerken model bunu görür)
VOICES = {
    "am_michael": "warm adult male", "am_adam": "plain adult male", "am_echo": "calm male", "am_eric": "confident male",
    "am_fenrir": "deep rough male", "am_liam": "young male", "am_onyx": "very deep male", "am_puck": "playful young male",
    "af_heart": "warm adult female", "af_bella": "bright female", "af_nicole": "soft whispery female", "af_sarah": "clear female",
    "af_sky": "young female", "af_nova": "crisp female", "af_river": "calm female", "af_jessica": "lively female",
    "bf_emma": "British female", "bf_isabella": "British young female", "bm_george": "older British male",
    "bm_lewis": "British male", "bm_daniel": "soft British male", "bm_fable": "storyteller British male",
}

LOCATION_TYPES = {
    "city_night": "rainy city street with neon signs and skyline", "apartment": "small apartment interior with a window",
    "diner": "late-night diner with booths and counter", "forest_night": "dark forest with tall trees and mist",
    "rooftop": "rooftop over the city skyline", "lab": "secret laboratory with screens and pipes",
    "desert_road": "empty desert highway with mountains", "school_hallway": "school hallway with lockers",
    "cliff_lighthouse": "sea cliff with a lighthouse", "subway": "underground subway platform",
    "office": "office at night with desks and monitors", "basement": "basement with a single hanging bulb",
}
TIMES = ("day", "dusk", "night")
WEATHER = ("clear", "rain", "snow", "fog")
GRADES = ("teal_orange", "noir", "warm", "cold", "neon", "sepia")
FORMATS = {"shorts": (1080, 1920), "uzun": (1920, 1080), "mini": (360, 640)}   # mini: hızlı önizleme/test

DEFAULT_LOOK = {"skin": "light", "hair_style": "short", "hair_color": "brown", "eyes": "brown", "head": "oval", "build": "average",
                "height": 1.0, "top": "jacket", "top_color": "#3b4a6b", "accent_color": "#c9a227", "pants_color": "#2a2d36",
                "accessory": "none", "mark": "none", "age": "adult"}


def _hex(v, default: str) -> str:
    v = str(v or "").strip()
    return v.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else default


def _pick(v, allowed, default):
    v = str(v or "").strip().lower().replace(" ", "_")
    keys = allowed if isinstance(allowed, (tuple, list)) else tuple(allowed)
    return v if v in keys else default


def clean_look(raw: dict | None) -> dict:
    r = dict(raw or {})
    d = DEFAULT_LOOK
    try:
        h = float(r.get("height", d["height"]))
    except (TypeError, ValueError):
        h = 1.0
    return {"skin": _pick(r.get("skin"), SKIN, d["skin"]), "hair_style": _pick(r.get("hair_style"), HAIR_STYLE, d["hair_style"]),
            "hair_color": _pick(r.get("hair_color"), HAIR_COLOR, d["hair_color"]), "eyes": _pick(r.get("eyes"), EYES, d["eyes"]),
            "head": _pick(r.get("head"), HEAD, d["head"]), "build": _pick(r.get("build"), BUILD, d["build"]),
            "height": round(min(1.12, max(0.72, h)), 2), "top": _pick(r.get("top"), TOP, d["top"]),
            "top_color": _hex(r.get("top_color"), d["top_color"]), "accent_color": _hex(r.get("accent_color"), d["accent_color"]),
            "pants_color": _hex(r.get("pants_color"), d["pants_color"]),
            "accessory": _pick(r.get("accessory"), ACCESSORY, "none"), "mark": _pick(r.get("mark"), MARK, "none"),
            "age": _pick(r.get("age"), AGE, "adult")}


def look_hash(look: dict, voice: dict) -> str:
    return hashlib.sha1(json.dumps([look, voice], sort_keys=True).encode()).hexdigest()[:12]


def _cid(name: str, used: set) -> str:
    base = yol.slug(name, 16).replace("-", "_") or "char"
    cid, i = base, 2
    while cid in used:
        cid, i = f"{base}{i}", i + 1
    used.add(cid)
    return cid


def normalize(raw: dict, request: str = "", fmt: str = "shorts") -> dict:
    """Modelden gelen (ya da yerleşik) evren/karakter taslağını doğrulanmış, kilitli bir Bible'a çevirir."""
    now = time.strftime("%Y-%m-%d %H:%M")
    b = {"version": 1, "title": str(raw.get("title") or "Untitled Series")[:60], "logline": str(raw.get("logline") or "")[:300],
         "genre": str(raw.get("genre") or "mystery thriller")[:60], "audience": str(raw.get("audience") or "US, 16-34, English")[:120],
         "request": request[:300], "format": fmt if fmt in FORMATS else "shorts", "language": "en", "created": now, "updated": now,
         "why": str(raw.get("why") or "")[:500]}
    st = dict(raw.get("style") or {})
    pal = [_hex(c, "") for c in (st.get("palette") or [])]
    b["style"] = {"palette": [c for c in pal if c][:6] or ["#0f1b2d", "#1f6f8b", "#e8a33d", "#c2304a", "#f2efe9"],
                  "grade": _pick(st.get("grade"), GRADES, "teal_orange"),
                  "camera": str(st.get("camera") or "slow push-ins, low angles for threat, tight close-ups on reveals")[:200],
                  "animation": str(st.get("animation") or "2D cut-out, cel-shaded, subtle breathing, expressive faces")[:200]}
    w = dict(raw.get("world") or {})
    b["world"] = {"setting": str(w.get("setting") or "")[:400], "tone": str(w.get("tone") or "")[:200],
                  "rules": [str(x)[:200] for x in (w.get("rules") or [])][:8]}
    used: set = set()
    chars = []
    for c in (raw.get("characters") or [])[:6]:
        name = str(c.get("name") or "").strip()[:30]
        if not name:
            continue
        look = clean_look(c.get("look"))
        v = dict(c.get("voice") or {}) if isinstance(c.get("voice"), dict) else {"id": c.get("voice")}
        vid = v.get("id") if v.get("id") in VOICES else None
        try:
            speed = round(min(1.15, max(0.8, float(v.get("speed", 1.0)))), 2)
        except (TypeError, ValueError):
            speed = 1.0
        chars.append({"id": _cid(name, used), "name": name, "role": str(c.get("role") or "")[:60], "age": str(c.get("age") or "")[:20],
                      "look": look, "voice": {"id": vid, "speed": speed},
                      "personality": str(c.get("personality") or "")[:200], "fears": str(c.get("fears") or "")[:160],
                      "goals": str(c.get("goals") or "")[:160], "backstory": str(c.get("backstory") or "")[:300],
                      "secret": str(c.get("secret") or "")[:200], "relationships": {}, "status": "alive",
                      "introduced_in": int(c.get("introduced_in") or 1), "rel_raw": c.get("relationships") or {}})
    _assign_voices(chars)
    names = {c["name"].lower(): c["id"] for c in chars}
    for c in chars:
        rr = c.pop("rel_raw")
        items = rr.items() if isinstance(rr, dict) else []
        for k, v in items:
            cid = names.get(str(k).lower()) or (k if k in {x["id"] for x in chars} else None)
            if cid and cid != c["id"]:
                c["relationships"][cid] = str(v)[:120]
    b["characters"] = chars
    b["locks"] = {c["id"]: look_hash(c["look"], c["voice"]) for c in chars}
    locs, lused = [], set()
    for i, L in enumerate((raw.get("locations") or [])[:8]):
        typ = _pick(L.get("type"), LOCATION_TYPES, "city_night")
        locs.append({"id": _cid(str(L.get("name") or typ), lused), "name": str(L.get("name") or typ)[:40], "type": typ,
                     "time": _pick(L.get("time"), TIMES, "night"), "weather": _pick(L.get("weather"), WEATHER, "clear"),
                     "accent": _hex(L.get("accent"), b["style"]["palette"][min(2, len(b["style"]["palette"]) - 1)]),
                     "seed": int(hashlib.sha1(f"{b['title']}|{i}|{typ}".encode()).hexdigest()[:6], 16),
                     "description": str(L.get("description") or LOCATION_TYPES[typ])[:200]})
    b["locations"] = locs or [{"id": "street", "name": "Street", "type": "city_night", "time": "night", "weather": "rain",
                               "accent": "#e8a33d", "seed": 7, "description": LOCATION_TYPES["city_night"]}]
    b["props"] = [{"id": yol.slug(str(p.get("name") or "prop"), 16).replace("-", "_"), "name": str(p.get("name") or "")[:40],
                   "kind": _pick(p.get("kind"), PROP_KINDS, "box"), "color": _hex(p.get("color"), "#c9a227"),
                   "meaning": str(p.get("meaning") or "")[:160]} for p in (raw.get("props") or [])[:5] if p.get("name")]
    b["secrets"] = [{"id": f"s{i + 1}", "text": str(s.get("text") or s)[:240] if isinstance(s, dict) else str(s)[:240],
                     "known_by": [names.get(str(k).lower(), k) for k in (s.get("known_by") or [])] if isinstance(s, dict) else [],
                     "reveal_ep": int(s.get("reveal_ep") or 0) if isinstance(s, dict) else 0, "revealed_in": None}
                    for i, s in enumerate((raw.get("secrets") or [])[:8])]
    b["plants"], b["timeline"], b["events"], b["lessons"], b["look_changes"] = [], [], [], [], []
    se = dict(raw.get("season") or {})
    b["season"] = {"mystery": str(se.get("mystery") or "")[:300], "answer": str(se.get("answer") or "")[:300], "episodes": []}
    for i, e in enumerate((se.get("episodes") or [])[:24]):
        b["season"]["episodes"].append({"no": i + 1, "title": str(e.get("title") or f"Episode {i + 1}")[:60],
                                        "logline": str(e.get("logline") or "")[:300], "purpose": str(e.get("purpose") or "")[:200],
                                        "cliffhanger": str(e.get("cliffhanger") or "")[:200],
                                        "reveals": [str(x) for x in (e.get("reveals") or [])][:4], "status": "plan"})
    return b


PROP_KINDS = ("box", "key", "letter", "phone", "photo", "map", "coin", "vial", "usb", "mask", "watch")


def _assign_voices(chars: list[dict]) -> None:
    """Ses verilmemiş ya da çakışan karakterlere farklı ses ata (iki karakter aynı sesi paylaşmaz)."""
    taken: set = set()
    female = [v for v in VOICES if v[1] == "f"]
    male = [v for v in VOICES if v[1] == "m"]
    for c in chars:
        v = c["voice"]["id"]
        if v and v not in taken:
            taken.add(v)
            continue
        hint = (c.get("role", "") + " " + c.get("personality", "") + " " + c["name"]).lower()
        pool = female if any(w in hint for w in ("she", "her", "girl", "woman", "mother", "sister", "daughter", "queen")) else male
        pool = [p for p in pool if p not in taken] or [p for p in VOICES if p not in taken] or list(VOICES)
        c["voice"]["id"] = pool[0]
        taken.add(pool[0])


# ---------------------------------------------------------------- kayıt
def path(sid: str) -> Path:
    return yol.series_dir(sid) / "bible.json"


def save(sid: str, b: dict) -> Path:
    b["updated"] = time.strftime("%Y-%m-%d %H:%M")
    return yol.write(path(sid), b)


def load(sid: str) -> Optional[dict]:
    return yol.read(path(sid))


def char(b: dict, cid: str) -> Optional[dict]:
    return next((c for c in b.get("characters", []) if c["id"] == cid), None)


def find_char(b: dict, name_or_id: str) -> Optional[dict]:
    k = str(name_or_id or "").strip().lower()
    return next((c for c in b.get("characters", []) if c["id"] == k or c["name"].lower() == k or c["name"].split()[0].lower() == k),
                None)


def location(b: dict, lid: str) -> Optional[dict]:
    k = str(lid or "").strip().lower()
    return next((L for L in b.get("locations", []) if L["id"] == k or L["name"].lower() == k or L["type"] == k), None)


def change_look(b: dict, cid: str, changes: dict, reason: str, ep: int) -> bool:
    """Bilinçli, gerekçeli görünüş değişikliği (ör. 'yağmurdan sonra mont değişti'). Gerekçesiz değişiklik yapılmaz."""
    c = char(b, cid)
    if c is None or not reason.strip():
        return False
    before = copy.deepcopy(c["look"])
    c["look"] = clean_look({**c["look"], **changes})
    b["locks"][cid] = look_hash(c["look"], c["voice"])
    b["look_changes"].append({"char": cid, "ep": ep, "reason": reason[:200], "before": before, "after": c["look"]})
    return True


# ---------------------------------------------------------------- tutarlılık denetimi
def check_locks(b: dict) -> list[str]:
    """Kilitli görünüş/ses özetleri değişmiş mi? (gerekçesiz değişiklik = tutarsızlık)"""
    out = []
    for c in b.get("characters", []):
        h = look_hash(c["look"], c["voice"])
        if b.get("locks", {}).get(c["id"]) != h:
            out.append(f"{c['name']}: görünüş/ses kilidi bozulmuş (gerekçesiz değişiklik).")
    voices = [c["voice"]["id"] for c in b.get("characters", [])]
    dup = {v for v in voices if voices.count(v) > 1}
    if dup:
        out.append("Aynı sesi paylaşan karakterler var: " + ", ".join(sorted(dup)))
    return out


def check_script(b: dict, script: dict, ep: int) -> list[dict]:
    """Senaryo ↔ Bible tutarsızlıkları: [{'sahne': i, 'tur': .., 'mesaj': ..}]."""
    issues: list[dict] = []
    ids = {c["id"] for c in b.get("characters", [])}
    for i, sc in enumerate(script.get("scenes", [])):
        if location(b, sc.get("location")) is None:
            issues.append({"sahne": i, "tur": "mekan", "mesaj": f"Bilinmeyen mekân: {sc.get('location')}"})
        for cid in sc.get("cast", []):
            c = char(b, cid)
            if c is None:
                issues.append({"sahne": i, "tur": "karakter", "mesaj": f"Bible'da olmayan karakter: {cid}"})
            elif c.get("status") == "dead":
                issues.append({"sahne": i, "tur": "karakter", "mesaj": f"{c['name']} önceki bölümde öldü ama sahnede."})
            elif int(c.get("introduced_in") or 1) > ep:
                issues.append({"sahne": i, "tur": "karakter", "mesaj": f"{c['name']} {c['introduced_in']}. bölümde tanıtılacaktı."})
        for ln in sc.get("lines", []):
            sp = ln.get("speaker")
            if sp != "narrator" and sp not in ids:
                issues.append({"sahne": i, "tur": "konusan", "mesaj": f"Konuşan karakter tanımsız: {sp}"})
            elif sp != "narrator" and sp not in sc.get("cast", []):
                issues.append({"sahne": i, "tur": "konusan", "mesaj": f"{sp} konuşuyor ama sahnede yok."})
    for s in b.get("secrets", []):
        if s.get("revealed_in") is None and s["id"] in script.get("reveals", []) and s.get("reveal_ep") and s["reveal_ep"] > ep:
            issues.append({"sahne": -1, "tur": "sir", "mesaj": f"Sır '{s['text'][:50]}' planlanandan erken ({s['reveal_ep']}. bölüm) açılıyor."})
    ans = (b.get("season", {}).get("answer") or "").lower()
    final_ep = len(b.get("season", {}).get("episodes", []))
    if ans and ep < final_ep:
        words = [w for w in re.findall(r"[a-z]{6,}", ans)][:6]
        text = " ".join(ln.get("text", "") for sc in script.get("scenes", []) for ln in sc.get("lines", [])).lower()
        if len(words) >= 3 and sum(w in text for w in words) >= max(3, len(words) - 1):
            issues.append({"sahne": -1, "tur": "gizem", "mesaj": "Sezon gizeminin cevabı son bölümden önce ağza alınıyor."})
    return issues


def record_episode(b: dict, script: dict, ep: int) -> None:
    """Bölüm bitince olayları, ipuçlarını, açılan sırları ve karşılıkları hafızaya yaz."""
    b["events"] = [e for e in b.get("events", []) if e.get("ep") != ep]
    b["timeline"] = [e for e in b.get("timeline", []) if e.get("ep") != ep]
    for i, sc in enumerate(script.get("scenes", [])):
        if sc.get("summary"):
            b["events"].append({"ep": ep, "scene": i, "text": str(sc["summary"])[:200]})
    b["timeline"].append({"ep": ep, "event": str(script.get("logline") or script.get("title") or "")[:200]})
    for p in script.get("plants", []):
        txt = str(p.get("text") if isinstance(p, dict) else p)[:200]
        if txt and not any(x["text"] == txt for x in b["plants"]):
            b["plants"].append({"id": f"p{len(b['plants']) + 1}", "text": txt, "planted_in": ep,
                                "payoff_ep": int(p.get("payoff_ep") or 0) if isinstance(p, dict) else 0, "paid_in": None})
    for pid in script.get("payoffs", []):
        for p in b["plants"]:
            if p["id"] == pid and p["paid_in"] is None:
                p["paid_in"] = ep
    for sid in script.get("reveals", []):
        for s in b["secrets"]:
            if s["id"] == sid and s["revealed_in"] is None:
                s["revealed_in"] = ep
    for cid in script.get("deaths", []):
        c = char(b, cid)
        if c:
            c["status"] = "dead"
    for e in b["season"]["episodes"]:
        if e["no"] == ep:
            e["status"] = "yazildi"


def writer_brief(b: dict, ep: int) -> str:
    """Senariste verilen özet: evren, karakterler, önceki olaylar, açık ipuçları, açılmamış sırlar."""
    lines = [f"SERIES: {b['title']} — {b['logline']}", f"GENRE: {b['genre']}. AUDIENCE: {b['audience']}.",
             f"WORLD: {b['world'].get('setting', '')} TONE: {b['world'].get('tone', '')}"]
    if b["world"].get("rules"):
        lines.append("WORLD RULES: " + "; ".join(b["world"]["rules"]))
    lines.append("CHARACTERS (use ids exactly):")
    for c in b["characters"]:
        if c.get("status") == "dead":
            lines.append(f"- {c['id']} ({c['name']}): DEAD, cannot appear.")
            continue
        rel = ", ".join(f"{k}: {v}" for k, v in c["relationships"].items())
        lines.append(f"- {c['id']} ({c['name']}, {c['role']}, {c['age']}): personality {c['personality']}; fears {c['fears']}; "
                     f"goal {c['goals']}; secret {c['secret']}; first appears ep {c['introduced_in']}" + (f"; relations {rel}" if rel else ""))
    lines.append("LOCATIONS (use ids exactly): " + "; ".join(f"{L['id']} = {L['name']} ({L['type']}, {L['time']}, {L['weather']})"
                                                         for L in b["locations"]))
    if b.get("props"):
        lines.append("PROPS: " + "; ".join(f"{p['id']} = {p['name']} ({p['kind']}): {p['meaning']}" for p in b["props"]))
    lines.append(f"SEASON MYSTERY: {b['season']['mystery']} (true answer, reveal only in the finale: {b['season']['answer']})")
    prev = [e for e in b.get("timeline", []) if e["ep"] < ep]
    if prev:
        lines.append("PREVIOUSLY: " + " | ".join(f"E{e['ep']}: {e['event']}" for e in prev[-6:]))
    open_p = [p for p in b.get("plants", []) if p["paid_in"] is None]
    if open_p:
        lines.append("OPEN CLUES you may pay off (use ids in 'payoffs'): " + "; ".join(f"{p['id']}: {p['text']}" for p in open_p[-6:]))
    sec = [s for s in b.get("secrets", []) if s["revealed_in"] is None]
    if sec:
        lines.append("UNREVEALED SECRETS (reveal only if planned for this episode): " +
                     "; ".join(f"{s['id']}: {s['text']} (planned ep {s['reveal_ep'] or '?'})" for s in sec))
    if b.get("lessons"):
        lines.append("LESSONS FROM REAL VIEWER DATA: " + "; ".join(x["text"] for x in b["lessons"][-5:]))
    try:                                      # kalıcı stüdyo hafızası: önceki üretimlerin ÖLÇÜLMÜŞ kalite dersleri
        import studyo_hafiza
        qc = studyo_hafiza.lessons("dizi")
        if qc:
            lines.append("STUDIO QC LESSONS (measured in earlier productions; do not repeat these problems): " + "; ".join(qc[:4]))
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(lines)
