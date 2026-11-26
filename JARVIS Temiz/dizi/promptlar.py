"""Dinamik prompt kütüphanesi: her yapım aşaması için şablon + türe göre uyarlama + başarı/başarısızlık istatistiği.

- `render(ad, tur, **alanlar)` şablonu doldurur, türün ton/tempo/kamera notlarını ve DOĞRULANMIŞ başarısızlıklardan öğrenilen
  düzeltme notlarını (en çok 3) ekler. Kullanıcıdan prompt yazması istenmez.
- `record(ad, ok, puan, not_)` sonucu kaydeder (`prompt_istatistik.json`). Başarısızlık nedeni (JSON bozuk, ilk 3 sn zayıf, sahne tekrarı...)
  ölçülebilir bir denetimden gelir; aynı neden 2 kez görülünce şablona kalıcı düzeltme notu olarak eklenir (sürüm artar).
- Görsel/animasyon/ışık/kamera şablonları ileride bir görüntü modeli (ör. SDXL/ComfyUI) bağlanırsa kullanılacak istemi de üretir;
  şu an bu istemler storyboard'da saklanır, çizim yerel kukla/mekân motoruyla yapılır.
"""
from __future__ import annotations

import threading
import time

from . import teknik, yol

GENRES = {
    "thriller": {"tone": "tense, grounded, morally grey", "pace": "short scenes, escalating, silence before reveals",
                 "camera": "slow push-ins, low angles for threat, handheld in danger", "grade": "teal_orange"},
    "horror": {"tone": "dread, quiet, unseen threat", "pace": "long holds then sudden stings", "camera": "wide empty frames, slow creep",
               "grade": "cold"},
    "mystery": {"tone": "curious, eerie, clue-driven", "pace": "question every scene, partial answers", "camera": "inserts on clues",
                "grade": "noir"},
    "scifi": {"tone": "awe and unease", "pace": "reveal the world through the problem", "camera": "wide establishing, lens drift",
              "grade": "neon"},
    "drama": {"tone": "intimate, emotional", "pace": "let moments breathe, one turn per scene", "camera": "close-ups on eyes",
              "grade": "warm"},
    "comedy": {"tone": "playful, absurd but logical", "pace": "fast, rule of three, button every scene", "camera": "flat frontal, snap zooms",
               "grade": "warm"},
    "fantasy": {"tone": "wonder with stakes", "pace": "mythic beats, one rule of magic", "camera": "sweeping pans", "grade": "sepia"},
}

JSON_RULE = "Return ONLY valid JSON, no markdown, no comments."

TEMPLATES = {
    "fikir": ("Trend analyst + head writer. Audience: {audience}. Request: {request}\n"
              "Current trend notes (may be empty): {trends}\n"
              "Invent {n} ORIGINAL animated series concepts (no existing IP, no copied characters/plots). For each give: "
              "title, logline (<=30 words), genre (one of: {genres}), hook (the first 3-second image/line), season_mystery, "
              "why_viral (concrete reasons for this audience), risks, and scores 0-10 for hook, originality, bingeability, "
              "producibility (simple 2D animation, few characters, few locations).\n"
              'JSON: {{"ideas":[{{...}}]}}'),
    "evren": ("Showrunner + character designer. Build the series bible for: {idea}\n"
              "Episodes: {episodes}. Format: {fmt} vertical shorts ~{seconds}s each.\n"
              "Storytelling techniques to apply:\n{techniques}\n"
              "Rules: 3-5 characters, 3-6 locations, ORIGINAL names. Characters must be visually distinct.\n"
              "look fields allowed values: skin {skin}; hair_style {hair_style}; hair_color {hair_color}; eyes {eyes}; head {head}; "
              "build {build}; height 0.75-1.1; top {top}; top_color/accent_color/pants_color hex; accessory {accessory}; "
              "mark {mark}; age {age}.\nvoice.id one of: {voices}. Each character a different voice.\n"
              "location.type one of: {locations}; time {times}; weather {weather}.\nprops kind one of: {props}.\n"
              'JSON: {{"title":..,"logline":..,"genre":..,"audience":..,"why":..,"style":{{"palette":[hex..],"grade":"{grades}",'
              '"camera":..,"animation":..}},"world":{{"setting":..,"tone":..,"rules":[..]}},"characters":[{{"name":..,"role":..,"age":..,'
              '"look":{{..}},"voice":{{"id":..,"speed":1.0}},"personality":..,"fears":..,"goals":..,"backstory":..,"secret":..,'
              '"relationships":{{"OtherName":"relation"}},"introduced_in":1}}],"locations":[{{"name":..,"type":..,"time":..,"weather":..,'
              '"accent":"#hex","description":..}}],"props":[{{"name":..,"kind":..,"color":"#hex","meaning":..}}],'
              '"secrets":[{{"text":..,"known_by":[names],"reveal_ep":n}}],"season":{{"mystery":..,"answer":..,"episodes":[{{"title":..,'
              '"logline":..,"purpose":..,"cliffhanger":..,"reveals":[]}}]}}}}'),
    "senaryo": ("Head writer + director. Write episode {ep} of {total}: \"{ep_title}\" — {ep_logline}. Purpose: {ep_purpose}. "
                "Planned cliffhanger: {ep_cliff}.\n{brief}\n\nTechniques (apply them, they will be checked):\n{techniques}\n"
                "Constraints: total spoken+silent duration {seconds}s ({min_s}-{max_s}s). {scene_n} scenes, each 1-4 shots. "
                "LENGTH IS CHECKED: write AT LEAST {min_lines} dialogue lines in total (2-4 per scene, 6-14 words each, about "
                "{min_words}+ spoken words). Short drafts are rejected. "
                "Dialogue: natural spoken American English, short lines (<=14 words), subtext over exposition, NO greetings, NO "
                "narrator unless essential. FIRST LINE <= 10 words and must create a question or threat. Every scene must change the "
                "situation (BUT/THEREFORE). Last scene ends on an open question or new danger.\n"
                "shot.type one of {shot_types}; shot.camera one of {camera_moves}; cast/speaker = character ids; "
                "emotion one of {expressions}; action one of {actions}; sfx from {sfx}; lighting from {lighting}.\n"
                'JSON: {{"title":..,"logline":..,"hook":..,"plants":[{{"text":..,"payoff_ep":n}}],"payoffs":[plant ids],'
                '"reveals":[secret ids],"deaths":[],"teaser":"one-line tease for next episode","scenes":[{{"location":id,'
                '"summary":..,"purpose":"hook|setup|plant|reveal|twist|dilemma|cliffhanger","tension":0-10,"cast":[ids],'
                '"lighting":..,"music":"calm|uneasy|tense|chase|sad|reveal","shots":[{{"type":..,"camera":..,"focus":id or "",'
                '"prop":prop id or "","note":"what we see","text":"short text shown ON the prop in inserts (<=12 chars) or empty"}}],"lines":[{{"speaker":id,"text":..,"emotion":..,"action":..,'
                '"shot":index,"via":"radio|phone|thought or empty (voice heard but lips do not move)"}}],"sfx":[..]}}]}}'),
    "psikoloji": ("Story psychologist and script critic. Evaluate this episode script for a {audience} audience. Score 0-10: hook "
                  "(first 3 s), curiosity, coherence, emotion, character_consistency, pacing, ending, next_episode_pull. "
                  "List weak scene indexes with a concrete fix each (boring, repetitive, exposition, low tempo, no purpose). Be strict, "
                  "do not inflate.\nBIBLE SUMMARY:\n{brief}\nSCRIPT:\n{script}\n"
                  'JSON: {{"scores":{{..}},"weak":[{{"scene":i,"problem":..,"fix":..}}],"verdict":".."}}'),
    "duzelt": ("Rewrite ONLY the listed weak scenes of this episode, keep everything else identical (same ids, cast, locations, "
               "plants). Problems:\n{problems}\nKeep the JSON schema of the original.\nORIGINAL:\n{script}\n"
               'JSON: {{"scenes":[...full scene list...]}}'),
    "yayin": ("YouTube specialist. Write the publish package for an original animated series episode for {audience}.\n"
              "Series: {title} — {logline}\nEpisode {ep}: {ep_title} — {ep_logline}\nHook line: {hook}\n"
              "Title <= 60 chars, curiosity without clickbait lies, include 'Ep {ep}'. Description 2-4 short lines + 'Original animated "
              "series. Voices: AI (Kokoro TTS).' 6-10 tags, 3 hashtags incl #shorts if vertical.\n"
              'JSON: {{"title":..,"description":..,"tags":[..],"hashtags":[..]}}'),
    # Görsel/animasyon/ışık/kamera/ses: şu an yerel motorun yönetmen notu; görüntü modeli bağlanırsa doğrudan istem olur.
    "gorsel": "{style}, {location_desc}, {time} lighting, {weather}, {mood} mood, cinematic composition, {grade} color grade, "
              "no text, consistent character design: {cast_desc}",
    "animasyon": "{action} with {emotion} expression, subtle secondary motion (breathing, blink), {camera} camera",
    "kamera": "{shot_type} shot, {camera} move, focus on {focus}, {angle} angle",
    "isik": "{lighting} key light, rim light {accent}, {time} ambience, {weather}",
    "seslendirme": "{voice} voice, {emotion} delivery, speed {speed}",
    "kurgu": "cut on action, {pace}, J-cuts for dialogue, hold {hold}s on reveal, end on {ending}",
    "kalite": "check: hook<=3s, every scene has purpose, no repeated beats, characters match bible, audio -16 LUFS, no black frames",
}

_LOCK = threading.Lock()


def _stats_path():
    return yol.root() / "prompt_istatistik.json"


def stats() -> dict:
    return yol.read(_stats_path(), {}) or {}


def genre_key(genre: str) -> str:
    g = (genre or "").lower()
    for k in GENRES:
        if k in g:
            return k
    if "sci" in g or "space" in g:
        return "scifi"
    return "thriller"


def render(name: str, genre: str = "", **fields) -> str:
    base = TEMPLATES[name]
    g = GENRES[genre_key(genre)] if genre else None
    try:
        text = base.format(**fields)
    except (KeyError, IndexError) as exc:
        raise ValueError(f"prompt '{name}' alanı eksik: {exc}") from exc
    extra = []
    if g and name in ("evren", "senaryo", "duzelt"):
        extra.append(f"GENRE STYLE: tone {g['tone']}; pacing {g['pace']}; camera {g['camera']}.")
    notes = stats().get(name, {}).get("notes", [])
    if notes:
        extra.append("LEARNED FIXES (from verified failures): " + " ".join(notes[-3:]))
    if name not in ("gorsel", "animasyon", "kamera", "isik", "seslendirme", "kurgu", "kalite"):
        extra.append(JSON_RULE)
    return text + ("\n" + "\n".join(extra) if extra else "")


FIX_NOTES = {
    "json": "Output must be a single JSON object; close every bracket; no trailing commas.",
    "kanca": "The first line must be <= 10 words and contain a question, threat or impossible image.",
    "tekrar": "Do not repeat the same beat or line twice; every scene must change the situation.",
    "uzun": "Keep dialogue lines <= 14 words; cut exposition.",
    "sure": "Respect the duration budget: fewer lines, more silent action shots.",
    "tutarlilik": "Use only character and location ids from the bible; dead characters cannot appear.",
    "son": "End on an unanswered question or a new danger.",
}


def record(name: str, ok: bool, score: float | None = None, reason: str = "") -> None:
    """Sonucu kaydet. `reason` FIX_NOTES anahtarıysa ve 2. kez görülürse şablona kalıcı düzeltme notu eklenir."""
    with _LOCK:
        s = stats()
        e = s.setdefault(name, {"uses": 0, "ok": 0, "fail": 0, "score_sum": 0.0, "scored": 0, "reasons": {}, "notes": [],
                                "version": 1})
        e["uses"] += 1
        e["ok" if ok else "fail"] += 1
        if score is not None:
            e["score_sum"] += float(score)
            e["scored"] += 1
        if reason:
            e["reasons"][reason] = e["reasons"].get(reason, 0) + 1
            note = FIX_NOTES.get(reason)
            if note and e["reasons"][reason] >= 2 and note not in e["notes"]:
                e["notes"].append(note)
                e["version"] += 1
        e["last"] = time.strftime("%Y-%m-%d %H:%M")
        yol.write(_stats_path(), s)


def summary() -> list[dict]:
    out = []
    for k, e in stats().items():
        out.append({"ad": k, "kullanim": e["uses"], "basari": e["ok"], "hata": e["fail"], "surum": e.get("version", 1),
                    "ort_puan": round(e["score_sum"] / e["scored"], 1) if e.get("scored") else None,
                    "notlar": e.get("notes", [])})
    return out


def technique_block(ids=None) -> str:
    return teknik.prompt_block(ids)
