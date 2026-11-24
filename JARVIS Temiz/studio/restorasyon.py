"""Restorasyon / ASMR Shorts akisi: sahne analizi -> kurgu plani -> render (ASMR + istege bagli anlatimli) -> kalite kontrol.

Varsayilan uretim tamamen YEREL ve ucretsizdir (FFmpeg + OpenCV + numpy; LLM yok, bulut yok).
Gemini goruntu analizi yalnizca acikca acilirsa ve en cok 1 cagriyla calisir (`gozlem.py`); kota/hata -> yerel analiz.
Hicbir sey otomatik yuklenmez.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from . import anlatim, common, dislama, kontrol, kurgu, montaj, sahne

log = logging.getLogger("jarvis.studio.restorasyon")

IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


@dataclass
class RestoreSettings:
    target: float = 28.0
    min_len: float = 20.0
    max_len: float = 35.0
    layout: str = "auto"            # auto | fill | wide | fit
    topic: str = ""
    make_asmr: bool = True
    make_narrated: bool = False
    narration_text: str = ""
    narration_engine: str = "dosya"  # dosya | kokoro | sapi | edge
    narration_file: str = ""
    narration_captions: bool = True  # anlatim cumlesi altyazi olarak yazilir (renk/boyut/konum videoya uyar)
    hook_text: str = ""             # acilis ekran yazisi; bos = yazi yok
    gemini_vision: bool = False     # varsayilan KAPALI: yalniz yerel analiz
    skip_faces: bool = True         # konusan yuz / baslik-bitis karti kurguya girmesin (dislama.py)


def _pipeline():
    from . import pipeline
    return pipeline


def split_sources(src: str) -> list[str]:
    return [p.strip().strip('"') for p in (src or "").replace("\n", ";").split(";") if p.strip()]


def is_photo_source(src: str) -> bool:
    parts = split_sources(src)
    return bool(parts) and all(Path(p).suffix.lower() in IMG_EXT for p in parts)


def story_options(rs: RestoreSettings, exclude: Optional[list] = None) -> kurgu.StoryOptions:
    mx = max(rs.min_len + 3, rs.max_len)
    return kurgu.StoryOptions(target=min(max(rs.target, rs.min_len), mx), min_len=rs.min_len, max_len=mx,
                              layout=rs.layout, topic=rs.topic, exclude=list(exclude or []) if rs.skip_faces else [])


# ---------------------------------------------------------------- analiz + plan

def analyze(src: str, rs: RestoreSettings, progress: Optional[common.Progress] = None) -> dict:
    progress = progress or common.Progress()
    pl = _pipeline()
    if is_photo_source(src):
        paths = [str(Path(p)) for p in split_sources(src)]
        for p in paths:
            if not Path(p).is_file():
                raise RuntimeError("Fotoğraf bulunamadı: " + p)
        plan = kurgu.plan_photos(paths, rs.topic)
        name = Path(paths[0]).stem
        return {"v": 1, "mode": "restore", "photo_only": True, "video": "", "name": name, "key": "photos",
                "info": {"width": 1080, "height": 1920, "has_audio": False, "duration": plan["total"], "fps": 30.0},
                "scene": {"candidates": [], "cuts": []}, "plan": plan, "settings": asdict(rs), "gemini": "kapalı",
                "created": time.time()}
    progress.set("kaynak hazırlanıyor", 1)
    video = pl.resolve_source(src, progress)
    ff = common.find_ffmpeg()
    info = common.probe(ff, video)
    if info["duration"] > 4 * 3600:
        raise RuntimeError("Video 4 saatten uzun; daha kısa bir kayıt dene.")
    key = common.video_key(video)
    sc = sahne.analyze(video, key, info, progress)
    data = sahne.Data.load(key)
    if data is None:
        raise RuntimeError("Sahne analizi okunamadı.")
    skip = {"intervals": [], "face_s": 0.0, "card_s": 0.0}
    if rs.skip_faces:
        try:
            skip = dislama.scan(video, info, key, progress)
        except common.Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("yuz/kart taramasi atlandi: %s", exc)
    progress.set("kurgu planı hazırlanıyor", 70)
    plan = kurgu.plan(sc, data, story_options(rs, skip["intervals"]))
    _note_skipped(plan, skip)
    gem = "kapalı"
    if rs.gemini_vision and plan["clips"]:
        try:
            from . import gozlem
            gem = gozlem.annotate(video, plan, progress)
        except common.Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("gemini goruntu analizi atlandi: %s", exc)
            gem = "kullanılamadı (yerel analiz kullanıldı)"
    _apply_hook(plan, rs)
    burned = _burned(video)
    _note_burned(plan, burned)
    a = {"v": 1, "mode": "restore", "photo_only": False, "burned": burned, "skip": skip, "video": str(video), "name": video.stem, "key": key,
         "info": info, "scene": sc, "plan": plan, "settings": asdict(rs), "gemini": gem, "created": time.time()}
    progress.set("analiz tamam", 100)
    return a


BURNED_NOTE = ("Kaynakta gömülü (yanık) altyazı/başlık yazısı görünüyor: dar kadrajda yarım kesilebilir. "
               "Görüntü bozulmasın diye kadraj değiştirilmedi; yazı rahatsız ederse kadrajı \"Tam kare\" yap ya da kesit başlangıcını kaydır.")


def _burned(video) -> bool:
    """Kaynakta alt bantta gomulu yazi var mi (OCR'siz olcum; hata verirse False). Yalniz bilgi: kurguyu degistirmez."""
    try:
        from . import bes
        return bool(bes.burned_text(Path(video)))
    except Exception as exc:  # noqa: BLE001
        log.info("yanik yazi olcumu atlandi: %s", exc)
        return False


def _note_burned(plan: dict, burned: bool) -> None:
    if burned and BURNED_NOTE not in plan.setdefault("notes", []):
        plan["notes"].append(BURNED_NOTE)


def _note_skipped(plan: dict, skip: dict) -> None:
    msg = dislama.describe(skip or {})
    if msg and msg not in plan.setdefault("notes", []):
        plan["notes"].append(msg)


def _apply_hook(plan: dict, rs: RestoreSettings) -> None:
    if rs.hook_text.strip() and plan.get("clips") and not plan["clips"][0].get("text"):
        plan["clips"][0]["text"] = rs.hook_text.strip()


def replan(analysis: dict, rs: RestoreSettings) -> dict:
    """Ayarlar (sure/kadraj/konu) degisince analizi tekrarlamadan plani yeniden kurar."""
    if analysis.get("photo_only"):
        return analysis["plan"]
    data = sahne.Data.load(analysis["key"])
    if data is None:
        raise RuntimeError("Sahne verisi önbellekte yok; yeniden analiz et.")
    skip = analysis.get("skip") or {"intervals": []}
    plan = kurgu.plan(analysis["scene"], data, story_options(rs, skip.get("intervals")))
    _note_skipped(plan, skip if rs.skip_faces else {})
    _apply_hook(plan, rs)
    _note_burned(plan, bool(analysis.get("burned")))
    analysis["plan"] = plan
    analysis["settings"] = asdict(rs)
    return plan


def apply_clip_edit(plan: dict, clip_id: int, **ch) -> dict:
    """Tek kesiti duzenler (baslangic/bitis/kadraj/yazi/dahil). Digerlerine dokunmaz."""
    c = next((x for x in plan["clips"] if x["id"] == clip_id), None)
    if c is None:
        raise RuntimeError("Böyle bir kesit yok.")
    for k in ("s", "e"):
        if ch.get(k) is not None:
            c[k] = round(float(ch[k]), 2)
    if c["e"] - c["s"] < 0.8:
        raise RuntimeError("Kesit en az 0,8 sn olmalı.")
    c["dur"] = round(c["e"] - c["s"], 2)
    if ch.get("layout") in ("fill", "wide", "fit"):
        c["layout"] = ch["layout"]
        c["win"] = kurgu.window_frac(plan["source"]["w"], plan["source"]["h"], c["layout"])
    for k in ("cx0", "cx1"):
        if ch.get(k) is not None:
            c[k] = round(min(max(float(ch[k]), c["win"] / 2), 1 - c["win"] / 2), 3)
    if "enabled" in ch and ch["enabled"] is not None:
        c["enabled"] = bool(ch["enabled"])
    if "text" in ch and ch["text"] is not None:
        c["text"] = str(ch["text"]).strip()
    c["edited"] = True
    c["uncertain"] = [u for u in c.get("uncertain", []) if "eylem alanı" not in u]
    plan["total"] = round(sum(x["dur"] + x.get("tail_hold", 0.0) for x in plan["clips"] if x.get("enabled", True)), 1)
    return c


# ---------------------------------------------------------------- render + kontrol

def render(analysis: dict, rs: RestoreSettings, progress: Optional[common.Progress] = None,
           folder: Optional[Path] = None, credit: str = "") -> dict:
    progress = progress or common.Progress()
    pl = _pipeline()
    plan = analysis["plan"]
    if not [c for c in plan.get("clips", []) if c.get("enabled", True)]:
        raise RuntimeError("Hazırlanacak kesit yok: " + ("; ".join(plan.get("missing", [])[:2]) or "kaynakta eylem bulunamadı"))
    photo = analysis.get("photo_only")
    video = Path(analysis["video"]) if analysis.get("video") else None
    info = analysis["info"]
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = folder or (pl.out_root() / f"{stamp} - {pl.safe_name(analysis['name'])}")
    folder.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    notes: list[str] = list(plan.get("notes", []))
    versions: list[tuple[str, Optional[Path]]] = []
    if rs.make_asmr or not rs.make_narrated:
        versions.append(("asmr", None))
    if rs.make_narrated:
        try:
            err = anlatim.check_line(rs.narration_text) if rs.narration_engine != "dosya" else []
            if rs.narration_engine != "dosya" and not rs.narration_text.strip():
                raise RuntimeError("Anlatım cümlesi boş.")
            progress.set("anlatım sesi hazırlanıyor", 3)
            wav = anlatim.make_voice(rs.narration_text, rs.narration_engine, folder / "anlatim.wav", rs.narration_file)
            for e in err:
                notes.append(e)
            versions.append(("anlatim", wav))
        except common.Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("anlatim uretilemedi: %s", exc)
            notes.append(f"Anlatımlı sürüm yapılamadı ({exc}); anlatımsız ASMR sürümü hazırlandı.")
            if not any(v == "asmr" for v, _ in versions):
                versions.insert(0, ("asmr", None))
    for vi, (version, wav) in enumerate(versions):
        progress.set(f"{'ASMR' if version == 'asmr' else 'Anlatımlı'} sürüm hazırlanıyor", 5 + 45 * vi)
        cap_text = rs.narration_text if (version == "anlatim" and rs.narration_captions) else ""
        r = montaj.render(video or Path("x"), info, plan, folder, analysis["key"], version, wav, progress,
                          caption_text=cap_text)
        q = kontrol.check(Path(r["file"]), plan, folder=folder, expect_audio=bool(info.get("has_audio")) or wav is not None)
        results.append({"version": version, **r, "qc": q})
    # plan + kayit
    rec = {"v": 1, "source": analysis["video"], "name": analysis["name"], "created": dt.datetime.now().isoformat(timespec="seconds"),
           "settings": asdict(rs), "plan": plan, "results": [{k: v for k, v in r.items() if k != "segments"} for r in results],
           "gemini": analysis.get("gemini", "kapalı")}
    (folder / "plan.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    if credit:                                             # indirilen serbest lisansli klip: kaynak + lisans + atif
        (folder / "kaynaklar.txt").write_text("KULLANILAN KAYNAK VE LİSANS\n" + credit + "\n", encoding="utf-8")
        notes.append("Kaynak/lisans: " + credit.splitlines()[0])
    summ = write_summary(folder, analysis, plan, results, notes)
    progress.set("hazır", 100)
    return {"folder": str(folder), "results": results, "summary": str(summ), "notes": notes}


def write_summary(folder: Path, analysis: dict, plan: dict, results: list[dict], notes: list[str]) -> Path:
    L = [f"RESTORASYON / ASMR SHORTS ÖZETİ — {analysis['name']}", f"Kaynak: {analysis['video'] or '(fotoğraflar)'}",
         "Üretim: tamamen yerel (FFmpeg + OpenCV + numpy); Gemini görüntü analizi: " + str(analysis.get("gemini", "kapalı")),
         "Hiçbir şey otomatik yüklenmez. Yayınlamadan önce kaynağın kullanım hakkını kontrol et.", ""]
    L.append("KURGU PLANI (kaynak zamanları; plan.json'da ayrıntı, tek kesit düzenlenip yeniden üretilebilir)")
    for c in plan["clips"]:
        flag = "" if c.get("enabled", True) else " [KAPALI]"
        unc = ("  ⚠ " + "; ".join(c["uncertain"])) if c.get("uncertain") else ""
        src = f"kaynak {c['s']:.1f}-{c['e']:.1f} sn" if not c.get("photo") else "fotoğraf"
        L.append(f"  {c['id']}. {c['role']:7s} {c['dur']:.1f} sn  {src}  kadraj {c['layout']} (merkez {c['cx0']}→{c['cx1']}){flag}{unc}")
    L.append(f"  Toplam: {plan['total']} sn")
    if plan.get("missing"):
        L += ["", "EKSİK / ÖNERİLEN ÇEKİMLER:"] + ["  - " + m for m in plan["missing"]]
    if notes:
        L += ["", "NOTLAR:"] + ["  - " + n for n in notes]
    for r in results:
        q = r["qc"]
        L += ["", f"=== {r['version'].upper()}: {Path(r['file']).name}  ({r['duration']} sn)  kontrol: {'GEÇTİ' if q['ok'] else 'SORUN VAR'}"]
        L += ["  Sorun: " + s for s in q["sorunlar"]] + ["  Uyarı: " + s for s in q["uyarilar"]]
        o = q["olcumler"]
        L.append(f"  Ölçüm: {o.get('cozunurluk')} {o.get('kodek')}, ses {o.get('lufs')} LUFS / tepe {o.get('tepe_dbfs')} dBFS, "
                 f"kesitler arası fark {o.get('kesit_farklari')}")
        a = r.get("audio", {})
        if a.get("spike_events") is not None:
            L.append(f"  Ses: {a.get('spike_events')} ani ses olayı bastırıldı (en çok {a.get('spike_reduced_db')} dB); kesit seviye düzeltmeleri {a.get('level_gains_db')}")
    p = folder / "restorasyon_ozeti.txt"
    p.write_text("\n".join(L), encoding="utf-8")
    return p
