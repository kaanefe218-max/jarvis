"""Story Intelligence Engine: fikir → seçim → evren/karakter (Bible) → sezon planı → bölüm senaryosu → psikoloji denetimi → düzeltme.

Beyin yalnız Gemini (kullanıcı kararı). Gemini yoğun/kotalıysa yerleşik ÖZGÜN yedek dizi ("STATIC") kullanılır ve bu açıkça raporlanır
(`source="yedek"`): uydurma "Gemini yazdı" denmez. Model çıktısı sözlükle (sozluk.py) ve Bible'la doğrulanır; geçersiz kimlik/değer
düzeltilir ya da atılır, motorun çizemeyeceği hiçbir şey senaryoda kalmaz.
"""
from __future__ import annotations

import copy
import difflib
import json
import logging
import re
from typing import Callable, Optional

from . import bible as B
from . import promptlar as P
from . import sozluk as S
from . import teknik

log = logging.getLogger("jarvis.dizi.hikaye")

LLM: Optional[Callable[[str, float], str]] = None      # testlerde sahte model enjekte edilir: fn(prompt, temperature) -> text
WPS = 2.55                                              # Kokoro am/af ≈2,5-2,7 kelime/sn (ölçüldü, speed 1.0)


def _llm(prompt: str, temperature: float = 0.8, timeout_ms: int = 90_000) -> str:
    if LLM is not None:
        return LLM(prompt, temperature)
    return gemini_json(prompt, temperature, timeout_ms)


def gemini_json(prompt: str, temperature: float, timeout_ms: int = 90_000) -> str:
    """Gemini'yi JSON KİPİNDE çağırır (response_mime_type=application/json, uzun çıktı payı): uzun Bible/senaryo JSON'u bozulmasın.
    Model sırası ve hata soğuması mevcut `modeller` modülünden (en iyi ücretsiz → hızlı yedekler)."""
    import os

    import modeller
    from google import genai
    from google.genai import types

    from studio import llm as L
    key = L._KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini anahtarı yok.")
    errors = []
    for model in modeller.text_models():
        try:
            client = genai.Client(api_key=key, http_options=L._opts(types, modeller.attempt_timeout(model, timeout_ms)))
            resp = client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(
                temperature=temperature, response_mime_type="application/json", max_output_tokens=16000,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
            text = str(getattr(resp, "text", "") or "")
            if text.strip():
                modeller.mark_ok(model)
                log.info("hikaye gemini: %s", model)
                return text
            errors.append(f"{model}: boş")
        except Exception as exc:  # noqa: BLE001
            modeller.mark_failed(model, exc)
            errors.append(f"{model}: {str(exc)[:60]}")
    raise RuntimeError("Gemini cevap vermedi: " + "; ".join(errors[:2]))


def ask(name: str, prompt: str, temperature: float = 0.8, tries: int = 1):
    """(json, kaynak) — kaynak 'gemini' ya da 'yok'. Bozuk JSON'da `tries` kadar yeniden dener. Sonuç prompt istatistiğine yazılır."""
    from studio.llm import extract_json
    for k in range(max(1, tries)):
        try:
            text = _llm(prompt, temperature)
        except Exception as exc:  # noqa: BLE001
            log.info("hikaye %s: Gemini yok (%s)", name, str(exc)[:120])
            return None, "yok"
        obj = extract_json(text)
        if isinstance(obj, (dict, list)):
            P.record(name, True)
            return obj, "gemini"
        P.record(name, False, reason="json")
        log.info("hikaye %s: JSON bozuk (deneme %d)", name, k + 1)
    return None, "yok"


# ---------------------------------------------------------------- 1-3: araştırma, fikir, seçim
def trends(request: str) -> str:
    try:
        import viral
        r = viral.live_brief(request, timeout=18.0)
        if r:
            return json.dumps(r, ensure_ascii=False)[:1200]
    except Exception:  # noqa: BLE001
        pass
    return ""


def ideas(request: str, audience: str, n: int = 4, trend_notes: str = "") -> tuple[list[dict], str]:
    prompt = P.render("fikir", request=request, audience=audience, n=n, trends=trend_notes or "none",
                      genres=", ".join(P.GENRES))
    obj, src = ask("fikir", prompt, 0.95)
    out = obj.get("ideas") if isinstance(obj, dict) else obj if isinstance(obj, list) else None
    if not out:
        return [dict(FALLBACK_IDEA)], "yedek"
    return [i for i in out if isinstance(i, dict) and i.get("title")][:n] or [dict(FALLBACK_IDEA)], src


WEIGHTS = {"hook": 0.3, "bingeability": 0.25, "originality": 0.2, "producibility": 0.25}


def choose(cands: list[dict]) -> tuple[dict, str]:
    """En uygun fikri GEREKÇESİYLE seçer (ağırlıklı puan; model puanları tahmindir)."""
    def sc(i):
        s = 0.0
        for k, w in WEIGHTS.items():
            try:
                s += w * max(0.0, min(10.0, float((i.get("scores") or {}).get(k, i.get(k, 5)))))
            except (TypeError, ValueError):
                s += w * 5
        return s
    ranked = sorted(cands, key=sc, reverse=True)
    best = ranked[0]
    why = (f"'{best.get('title')}' seçildi: ağırlıklı puan {sc(best):.1f}/10 (kanca %30, devamını izletme %25, özgünlük %20, "
           f"yerel animasyonla üretilebilirlik %25). Neden: {str(best.get('why_viral') or '')[:200]}")
    if len(ranked) > 1:
        why += " Diğerleri: " + ", ".join(f"{r.get('title')} {sc(r):.1f}" for r in ranked[1:])
    return best, why


# ---------------------------------------------------------------- 4-5: evren, karakterler, sezon
def build_bible(idea: dict, request: str, episodes: int, fmt: str = "shorts", seconds: int = 45) -> tuple[dict, str]:
    prompt = P.render("evren", idea.get("genre", ""), idea=json.dumps(idea, ensure_ascii=False)[:1500], episodes=episodes, fmt=fmt,
                      seconds=seconds, techniques=teknik.prompt_block(["sir_tehdit_secim", "gizem_kutusu", "sezon_gizemi",
                                                                       "karakter_gelisimi", "ahlaki_ikilem", "yerlestir_karsilik"]),
                      skin="/".join(B.SKIN), hair_style="/".join(B.HAIR_STYLE), hair_color="/".join(B.HAIR_COLOR),
                      eyes="/".join(B.EYES), head="/".join(B.HEAD), build="/".join(B.BUILD), top="/".join(B.TOP),
                      accessory="/".join(B.ACCESSORY), mark="/".join(B.MARK), age="/".join(B.AGE),
                      voices=", ".join(f"{k} ({v})" for k, v in B.VOICES.items()), locations="/".join(B.LOCATION_TYPES),
                      times="/".join(B.TIMES), weather="/".join(B.WEATHER), props="/".join(B.PROP_KINDS), grades="|".join(B.GRADES))
    obj, src = ask("evren", prompt, 0.85, tries=2)
    raw = obj if isinstance(obj, dict) and obj.get("characters") else None
    if raw is None:
        raw, src = copy.deepcopy(FALLBACK_BIBLE), "yedek"
    b = B.normalize(raw, request, fmt)
    if len(b["characters"]) < 2:
        b, src = B.normalize(copy.deepcopy(FALLBACK_BIBLE), request, fmt), "yedek"
    eps = b["season"]["episodes"]
    while len(eps) < episodes:
        eps.append({"no": len(eps) + 1, "title": f"Episode {len(eps) + 1}", "logline": "", "purpose": "", "cliffhanger": "",
                    "reveals": [], "status": "plan"})
    b["season"]["episodes"] = eps[:episodes]
    b["seconds"] = seconds
    b["source"] = src
    return b, src


# ---------------------------------------------------------------- 6-7: senaryo + storyboard (sahne/çekim listesi)
def write_episode(b: dict, ep: int) -> tuple[dict, str]:
    plan = next((e for e in b["season"]["episodes"] if e["no"] == ep), {"title": f"Episode {ep}", "logline": "", "purpose": "",
                                                                        "cliffhanger": ""})
    secs = int(b.get("seconds") or 45)
    tech = ["soguk_acilis", "uc_saniye", "sir_tehdit_secim", "ama_bu_yuzden", "masa_alti_bomba", "yerlestir_karsilik", "ters_kose",
            "duygusal_bag", "kademeli_gerilim", "acik_dongu"] + (["geri_anlam"] if ep > 1 else [])
    prompt = P.render("senaryo", b.get("genre", ""), ep=ep, total=len(b["season"]["episodes"]), ep_title=plan["title"],
                      ep_logline=plan.get("logline", ""), ep_purpose=plan.get("purpose", ""), ep_cliff=plan.get("cliffhanger", ""),
                      brief=B.writer_brief(b, ep), techniques=teknik.prompt_block(tech), seconds=secs, min_s=int(secs * 0.75),
                      max_s=int(secs * 1.25), scene_n="4-6" if secs <= 60 else "8-14",
                      min_lines=max(6, round(secs * WPS / 9)), min_words=int(secs * WPS * 0.85), shot_types="/".join(S.SHOT_TYPES),
                      camera_moves="/".join(S.CAMERA_MOVES), expressions="/".join(B.EXPRESSIONS), actions="/".join(S.ACTIONS),
                      sfx="/".join(S.SFX), lighting="/".join(S.LIGHTING))
    obj, src = ask("senaryo", prompt, 0.9, tries=2)
    if isinstance(obj, dict) and obj.get("scenes"):
        draft = normalize_script(b, obj, ep)
        dur = est_seconds(draft)
        if dur < 0.7 * secs:      # süre bütçesinin çok altında: bir kez genişlet (daha çok sahne/replik, aynı hikâye)
            obj2, _s = ask("senaryo", prompt + f"\nYOUR PREVIOUS DRAFT WAS ONLY ~{dur:.0f}s ({sum(len(x['lines']) for x in draft['scenes'])} lines). Add dialogue lines. Write a fuller episode of ~{secs}s: "
                                               f"{'4-6' if secs <= 60 else '8-14'} scenes, 2-4 lines each, same premise.", 0.9)
            if isinstance(obj2, dict) and obj2.get("scenes") and est_seconds(normalize_script(b, obj2, ep)) > dur:
                obj = obj2
            else:
                P.record("senaryo", False, reason="sure")
    if not isinstance(obj, dict) or not obj.get("scenes"):
        if b.get("title") == FALLBACK_BIBLE["title"] and ep == 1:
            obj, src = copy.deepcopy(FALLBACK_PILOT), "yedek"
        else:
            return {}, "yok"
    sc = normalize_script(b, obj, ep)
    if not sc["scenes"]:
        P.record("senaryo", False, reason="tutarlilik")
        return {}, "yok"
    return sc, src


def _cid(b: dict, v) -> Optional[str]:
    if str(v or "").lower() in ("narrator", "anlatici", "anlatıcı"):
        return "narrator"
    c = B.find_char(b, v)
    return c["id"] if c else None


def normalize_script(b: dict, raw: dict, ep: int) -> dict:
    """Model senaryosunu motorun çizebileceği biçime getirir (geçersiz değer → güvenli varsayılan, bilinmeyen kimlik → atılır)."""
    def pick(v, allowed, d):
        v = str(v or "").strip().lower().replace(" ", "_").replace("-", "_")
        return v if v in allowed else d
    out = {"ep": ep, "title": str(raw.get("title") or f"Episode {ep}")[:70], "logline": str(raw.get("logline") or "")[:300],
           "hook": str(raw.get("hook") or "")[:200], "teaser": str(raw.get("teaser") or "")[:160],
           "plants": [p for p in (raw.get("plants") or []) if isinstance(p, (dict, str))][:4],
           "payoffs": [str(x) for x in (raw.get("payoffs") or [])][:4], "reveals": [str(x) for x in (raw.get("reveals") or [])][:3],
           "deaths": [c for c in (_cid(b, x) for x in (raw.get("deaths") or [])) if c and c != "narrator"], "scenes": []}
    for sc in (raw.get("scenes") or [])[:16]:
        if not isinstance(sc, dict):
            continue
        L = B.location(b, sc.get("location")) or B.location(b, b["locations"][0]["id"])
        cast = []
        for x in sc.get("cast") or []:
            c = _cid(b, x)
            if c and c != "narrator" and c not in cast:
                cast.append(c)
        lines = []
        for ln in (sc.get("lines") or [])[:10]:
            if not isinstance(ln, dict):
                continue
            sp = _cid(b, ln.get("speaker"))
            text = re.sub(r"\s+", " ", str(ln.get("text") or "")).strip().strip('"')[:220]
            if not sp or not text:
                continue
            if sp != "narrator" and sp not in cast:
                cast.append(sp)
            try:
                shot = int(ln.get("shot") or 0)
            except (TypeError, ValueError):
                shot = 0
            lines.append({"speaker": sp, "text": text, "emotion": pick(ln.get("emotion"), B.EXPRESSIONS, "neutral"),
                          "action": pick(ln.get("action"), S.ACTIONS, "talk"), "shot": max(0, shot),
                          "via": pick(ln.get("via"), ("radio", "phone", "thought"), "")})
        shots = []
        for sh in (sc.get("shots") or [])[:5]:
            if not isinstance(sh, dict):
                continue
            f = _cid(b, sh.get("focus"))
            prop = str(sh.get("prop") or "").strip().lower()
            shots.append({"type": pick(sh.get("type"), S.SHOT_TYPES, "medium"), "camera": pick(sh.get("camera"), S.CAMERA_MOVES, "push_in"),
                          "focus": f if f and f != "narrator" else "",
                          "prop": prop if any(p["id"] == prop for p in b.get("props", [])) else "",
                          "note": str(sh.get("note") or "")[:200], "text": str(sh.get("text") or "")[:24]})
        if not shots:
            shots = [{"type": "medium", "camera": "push_in", "focus": cast[0] if cast else "", "prop": "", "note": ""}]
        for ln in lines:
            ln["shot"] = min(ln["shot"], len(shots) - 1)
        try:
            tension = max(0, min(10, int(float(sc.get("tension") or 5))))
        except (TypeError, ValueError):
            tension = 5
        out["scenes"].append({"location": L["id"], "summary": str(sc.get("summary") or "")[:220],
                              "purpose": pick(sc.get("purpose"), S.PURPOSES, "setup"), "tension": tension, "cast": cast[:4],
                              "lighting": pick(sc.get("lighting"), S.LIGHTING, "normal"), "music": pick(sc.get("music"), S.MUSIC, "uneasy"),
                              "sfx": [s for s in (pick(x, S.SFX, "") for x in (sc.get("sfx") or [])) if s][:4],
                              "shots": shots, "lines": lines})
    out["scenes"] = [s for s in out["scenes"] if s["lines"] or s["shots"]]
    return out


def est_seconds(script: dict) -> float:
    t = 0.0
    for sc in script.get("scenes", []):
        spoken = sum(len(ln["text"].split()) / WPS + 0.35 for ln in sc["lines"])
        silent = max(0, len(sc["shots"]) - len({ln["shot"] for ln in sc["lines"]})) * 1.3
        t += spoken + silent + 0.4
    return round(t, 1)


# ---------------------------------------------------------------- psikoloji denetimi + sınırlı düzeltme
def review(b: dict, script: dict, use_llm: bool = True) -> dict:
    from . import dikkat
    det = dikkat.script_scores(b, script)
    rep = {"olcum": det, "model": None, "weak": list(det["weak"])}
    if use_llm:
        brief = B.writer_brief(b, script["ep"])[:2500]
        obj, src = ask("psikoloji", P.render("psikoloji", audience=b.get("audience", ""), brief=brief,
                                             script=json.dumps(script, ensure_ascii=False)[:6000]), 0.2)
        if isinstance(obj, dict) and isinstance(obj.get("scores"), dict):
            rep["model"] = {"scores": {k: _num(v) for k, v in obj["scores"].items()}, "verdict": str(obj.get("verdict") or "")[:300]}
            for w in obj.get("weak") or []:
                try:
                    i = int(w.get("scene"))
                except (TypeError, ValueError, AttributeError):
                    continue
                if 0 <= i < len(script["scenes"]) and not any(x["scene"] == i for x in rep["weak"]):
                    rep["weak"].append({"scene": i, "problem": str(w.get("problem") or "")[:160], "fix": str(w.get("fix") or "")[:200],
                                        "kaynak": "model"})
    return rep


def _num(v) -> Optional[float]:
    try:
        return round(max(0.0, min(10.0, float(v))), 1)
    except (TypeError, ValueError):
        return None


def revise(b: dict, script: dict, weak: list[dict]) -> tuple[dict, bool]:
    """Zayıf sahneleri bir kez yeniden yazdırır; ölçülen puan artmazsa ESKİ senaryo kalır."""
    from . import dikkat
    if not weak:
        return script, False
    probs = "\n".join(f"- scene {w['scene']}: {w['problem']} → {w.get('fix', '')}" for w in weak[:5])
    obj, _src = ask("duzelt", P.render("duzelt", b.get("genre", ""), problems=probs, script=json.dumps(script, ensure_ascii=False)[:7000]),
                    0.8)
    if not isinstance(obj, dict) or not obj.get("scenes"):
        return script, False
    new = normalize_script(b, {**script, "scenes": obj["scenes"]}, script["ep"])
    if not new["scenes"]:
        return script, False
    before, after = dikkat.script_scores(b, script)["toplam"], dikkat.script_scores(b, new)["toplam"]
    secs = float(b.get("seconds") or 45)
    d_old, d_new = est_seconds(script), est_seconds(new)
    in_window = 0.7 * secs <= d_new <= 1.3 * secs or abs(d_new - secs) <= abs(d_old - secs)
    ok = after > before and len(new["scenes"]) >= len(script["scenes"]) and in_window
    P.record("duzelt", ok, after, "" if ok else ("sure" if not in_window else "tekrar"))
    return (new, True) if ok else (script, False)


def dedupe_lines(script: dict) -> int:
    """Birebir/çok benzer tekrar eden replikleri siler (tekrarlanan olay). Silinen sayısı."""
    seen: list[str] = []
    n = 0
    for sc in script.get("scenes", []):
        keep = []
        for ln in sc["lines"]:
            t = ln["text"].lower()
            if any(difflib.SequenceMatcher(None, t, s).ratio() > 0.9 for s in seen):
                n += 1
                continue
            seen.append(t)
            keep.append(ln)
        sc["lines"] = keep
    return n


# ---------------------------------------------------------------- yerleşik ÖZGÜN yedek (Gemini yoksa; açıkça "yedek" etiketli)
FALLBACK_IDEA = {"title": "STATIC", "genre": "mystery thriller",
                 "logline": "A night-shift radio operator in a fog-bound harbor town starts receiving distress calls in her own voice, "
                            "timestamped tomorrow.",
                 "hook": "Her own voice on the radio: 'Don't open the door at 3:17.'",
                 "season_mystery": "Who is sending the calls from tomorrow, and what happens at 3:17 on the last night?",
                 "why_viral": "Instant impossible hook, one-location intimacy, every episode ends on a new call; ideal for vertical "
                              "short-form bingeing.", "scores": {"hook": 9, "originality": 7, "bingeability": 9, "producibility": 9}}

FALLBACK_BIBLE = {
    "title": "STATIC", "logline": FALLBACK_IDEA["logline"], "genre": "mystery thriller", "audience": "US, 16-34, English",
    "why": "Yerleşik yedek dizi (Gemini yoksa).",
    "style": {"palette": ["#0b1622", "#1d5c74", "#e3a43a", "#b8323f", "#eef2f3"], "grade": "teal_orange",
              "camera": "slow push-ins, tight close-ups on the radio and eyes, dutch angles when the voice speaks",
              "animation": "2D cut-out, cel-shaded, rain on glass, breathing and blinking characters"},
    "world": {"setting": "Greyhaven, a fog-bound harbor town in Maine. The old coast-guard radio room still works at night.",
              "tone": "quiet dread, small-town secrets", "rules": ["The calls only come between 3:00 and 3:30 a.m.",
                                                                   "Every call describes something that has not happened yet."]},
    "characters": [
        {"name": "Mara Vance", "role": "night-shift radio operator, protagonist", "age": "29",
         "look": {"skin": "light", "hair_style": "ponytail", "hair_color": "auburn", "eyes": "green", "head": "oval", "build": "slim",
                  "height": 0.96, "top": "sweater", "top_color": "#2e5a4f", "accent_color": "#e3a43a", "pants_color": "#23262e",
                  "accessory": "headphones", "mark": "freckles", "age": "adult"},
         "voice": {"id": "af_sarah", "speed": 1.0}, "personality": "dry humor, stubborn, protective of strangers",
         "fears": "being the reason someone dies", "goals": "find out who is using her voice", "backstory": "Took the night shift after "
         "her brother vanished at sea two winters ago.", "secret": "She hears the calls a few seconds before the radio plays them.",
         "relationships": {"Eli Brooks": "ex-boyfriend, still trusts him", "Ruth Calder": "her late mother's friend"}},
        {"name": "Eli Brooks", "role": "sheriff's deputy", "age": "31",
         "look": {"skin": "brown", "hair_style": "buzz", "hair_color": "black", "eyes": "brown", "head": "square", "build": "broad",
                  "height": 1.06, "top": "raincoat", "top_color": "#c9a227", "accent_color": "#1d2a3a", "pants_color": "#1d2a3a",
                  "accessory": "badge", "mark": "stubble", "age": "adult"},
         "voice": {"id": "am_michael", "speed": 0.98}, "personality": "calm, warm, keeps too many secrets",
         "fears": "the town learning what he covered up", "goals": "keep Mara safe without telling her the truth",
         "backstory": "Was on duty the night Mara's brother disappeared.", "secret": "He found the brother's radio and hid it.",
         "relationships": {"Mara Vance": "ex, still in love"}},
        {"name": "Ruth Calder", "role": "lighthouse keeper", "age": "68",
         "look": {"skin": "pale", "hair_style": "bun", "hair_color": "white", "eyes": "gray", "head": "long", "build": "slim",
                  "height": 0.9, "top": "coat", "top_color": "#5b3a29", "accent_color": "#e3a43a", "pants_color": "#2b2b2b",
                  "accessory": "glasses", "mark": "mole", "age": "elder"},
         "voice": {"id": "bf_emma", "speed": 0.9}, "personality": "cryptic, gentle, tired of lying",
         "fears": "the tower waking up again", "goals": "make Mara leave Greyhaven", "backstory": "Heard the same calls in 1987.",
         "secret": "In 1987 she ignored a call, and someone died at 3:17.", "relationships": {"Mara Vance": "godmother"}},
    ],
    "locations": [
        {"name": "Radio Room", "type": "office", "time": "night", "weather": "rain", "accent": "#e3a43a",
         "description": "old coast-guard radio room, rain on the window, glowing dials"},
        {"name": "Harbor Street", "type": "city_night", "time": "night", "weather": "rain", "accent": "#b8323f",
         "description": "wet harbor street with a flickering diner sign"},
        {"name": "Lighthouse", "type": "cliff_lighthouse", "time": "night", "weather": "fog", "accent": "#e3a43a",
         "description": "the cliff lighthouse in fog, beam sweeping"},
    ],
    "props": [{"name": "Old radio", "kind": "phone", "color": "#e3a43a", "meaning": "the call log shows a call made tomorrow"},
              {"name": "Brass key", "kind": "key", "color": "#c9a227", "meaning": "opens the lighthouse radio room"}],
    "secrets": [{"text": "Eli hid her brother's radio the night he vanished.", "known_by": ["Eli Brooks"], "reveal_ep": 5},
                {"text": "Ruth ignored a call in 1987 and someone died at 3:17.", "known_by": ["Ruth Calder"], "reveal_ep": 3}],
    "season": {"mystery": "Who sends the calls from tomorrow, and what happens at 3:17 on the last night?",
               "answer": "The calls are Mara's own future transmissions from the lighthouse radio, looping back through the storm.",
               "episodes": [
                   {"title": "3:17", "logline": "Mara hears her own voice warn her not to open the door at 3:17.",
                    "purpose": "hook the mystery, introduce Mara, Eli, Ruth", "cliffhanger": "The voice says Eli is lying."},
                   {"title": "Call Log", "logline": "Mara traces the call to a number that will not exist until tomorrow.",
                    "purpose": "rules of the calls", "cliffhanger": "The next call names the diner."},
                   {"title": "1987", "logline": "Ruth admits she heard the same voice decades ago.", "purpose": "reveal Ruth's secret",
                    "cliffhanger": "Ruth's old recording is Mara's voice."}]},
}

FALLBACK_PILOT = {
    "title": "3:17", "logline": "Mara hears her own voice warn her not to open the door at 3:17.",
    "hook": "Don't open the door at 3:17.", "teaser": "Next call: the voice knows where Eli was that night.",
    "plants": [{"text": "The clock in the radio room is exactly one minute fast.", "payoff_ep": 3},
               {"text": "Eli's raincoat has sand on it though it never left town.", "payoff_ep": 5}],
    "payoffs": [], "reveals": [], "deaths": [],
    "scenes": [
        {"location": "radio_room", "summary": "Mara's own voice crackles through the radio with a warning.", "purpose": "hook",
         "tension": 7, "cast": ["mara_vance"], "lighting": "screen_glow", "music": "uneasy", "sfx": ["static", "rain", "radio"],
         "shots": [{"type": "extreme_close", "camera": "push_in", "focus": "mara_vance", "prop": "", "note": "radio dial glowing"},
                   {"type": "close", "camera": "dutch", "focus": "mara_vance", "prop": "", "note": "Mara freezes"}],
         "lines": [{"speaker": "mara_vance", "text": "Mara. Don't open the door at 3:17.", "emotion": "scared", "action": "idle", "shot": 0,
                    "via": "radio"},
                   {"speaker": "mara_vance", "text": "That's... that's my voice.", "emotion": "scared", "action": "step_back", "shot": 1},
                   {"speaker": "mara_vance", "text": "Mara, listen. He's already on the stairs.", "emotion": "scared", "action": "idle",
                    "shot": 0, "via": "radio"},
                   {"speaker": "mara_vance", "text": "Who is this? How do you know my name?", "emotion": "angry", "action": "gasp",
                    "shot": 1}]},
        {"location": "radio_room", "summary": "A knock at 3:17. Eli is outside, soaked, saying she called him.", "purpose": "setup",
         "tension": 8, "cast": ["mara_vance", "eli_brooks"], "lighting": "flicker", "music": "tense", "sfx": ["clock", "knock", "rain"],
         "shots": [{"type": "insert", "camera": "push_in", "focus": "", "prop": "old_radio", "note": "clock flips to 3:17",
                    "text": "3:17 AM"},
                   {"type": "two_shot", "camera": "push_in", "focus": "eli_brooks", "prop": "", "note": "Eli in the doorway"}],
         "lines": [{"speaker": "eli_brooks", "text": "You called me. You said you were in danger.", "emotion": "worried",
                    "action": "walk_in", "shot": 1},
                   {"speaker": "mara_vance", "text": "I didn't call anyone, Eli.", "emotion": "suspicious", "action": "cross_arms", "shot": 1},
                   {"speaker": "eli_brooks", "text": "Then why does my phone say you called... tomorrow?", "emotion": "scared",
                    "action": "hold_prop", "shot": 1}]},
        {"location": "lighthouse", "summary": "Ruth hints the tower only calls people it is about to lose.", "purpose": "plant",
         "tension": 7, "cast": ["ruth_calder", "mara_vance"], "lighting": "spotlight", "music": "sad", "sfx": ["wind"],
         "shots": [{"type": "wide", "camera": "pan_right", "focus": "ruth_calder", "prop": "", "note": "lighthouse beam in fog"},
                   {"type": "close", "camera": "push_in", "focus": "ruth_calder", "prop": "", "note": "Ruth looks away"}],
         "lines": [{"speaker": "ruth_calder", "text": "The tower only talks to people it's going to lose.", "emotion": "sad",
                    "action": "turn", "shot": 0},
                   {"speaker": "mara_vance", "text": "Lose? Ruth, lose how?", "emotion": "worried", "action": "talk", "shot": 1},
                   {"speaker": "ruth_calder", "text": "In 1987 it called me too. I didn't listen.", "emotion": "sad", "action": "idle",
                    "shot": 1},
                   {"speaker": "mara_vance", "text": "And what happened at 3:17?", "emotion": "scared", "action": "step_back", "shot": 1}]},
        {"location": "radio_room", "summary": "The radio wakes again: the voice says Eli is lying. Eli is right behind her.",
         "purpose": "cliffhanger", "tension": 10, "cast": ["mara_vance", "eli_brooks"], "lighting": "lightning", "music": "reveal",
         "sfx": ["thunder", "static", "heartbeat"],
         "shots": [{"type": "close", "camera": "crash_zoom", "focus": "mara_vance", "prop": "", "note": "radio speaks"},
                   {"type": "over_shoulder", "camera": "handheld", "focus": "eli_brooks", "prop": "", "note": "Eli behind her"}],
         "lines": [{"speaker": "mara_vance", "text": "He's lying to you. He was there that night.", "emotion": "angry", "action": "idle",
                    "shot": 0, "via": "radio"},
                   {"speaker": "eli_brooks", "text": "Mara... who's on the radio?", "emotion": "suspicious", "action": "step_back",
                    "shot": 1}]},
    ],
}
