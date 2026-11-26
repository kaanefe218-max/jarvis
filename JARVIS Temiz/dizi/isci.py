"""Yapım işçisi: AYRI süreçte (düşük öncelik) çalışır → JARVIS'in sesli sohbeti ağır render sırasında takılmaz.

Kullanım: python -m dizi.isci <is.json>
Her aşama bitince diske yazılır (kaldığı yerden devam): bible.json, bolumler/BNN/{senaryo.json, denetim.json, storyboard.png,
bolum.mp4, kalite.json, yayin.json, kapak.png, durum.json}. İlerleme stdout'a JSON satırı olarak basılır:
  {"ev": "phase", "stage": "...", "agent": "a06", "role": "Baş senarist", "pct": 37}
Gemini anahtarı yalnız ortam değişkeniyle (GEMINI_API_KEY) gelir; diske/loga yazılmaz.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dizi import bible as B  # noqa: E402
from dizi import dikkat, ekip, hikaye, promptlar, yol  # noqa: E402

log = logging.getLogger("jarvis.dizi.isci")
MAX_REVISE = 2              # senaryo düzeltme turu sınırı (sonsuz döngü yok)
MAX_RERENDER = 1            # karanlık/bozuk sahne için yeniden render turu
QC_PASS = 6.0               # tahmini toplam puan eşiği (pilot geçiş)


def emit(ev: str, **f) -> None:
    sys.stdout.write(json.dumps({"ev": ev, **f}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def phase(role: str, stage: str, pct: float) -> None:
    aid, title = ekip.ROLES[role]
    emit("phase", stage=stage, agent=aid, role=title, pct=round(pct, 1))


def prog(stage: str, pct: float) -> None:
    emit("progress", stage=stage, pct=round(pct, 1))


class Iptal(Exception):
    pass


def _cancelled(job: dict) -> bool:
    return Path(job["cancel_file"]).exists()


def state_path(ep_dir: Path) -> Path:
    return ep_dir / "durum.json"


def mark(ep_dir: Path, step: str, **extra) -> None:
    st = yol.read(state_path(ep_dir), {}) or {}
    st.setdefault("done", {})[step] = time.strftime("%Y-%m-%d %H:%M:%S")
    st.update(extra)
    yol.write(state_path(ep_dir), st)


def done(ep_dir: Path, step: str) -> bool:
    return step in ((yol.read(state_path(ep_dir), {}) or {}).get("done") or {})


# ---------------------------------------------------------------- dizi oluştur (fikir → Bible)
def new_series(job: dict) -> str:
    req = job.get("request") or "an original animated mystery series"
    eps = int(job.get("episodes") or 9)
    fmt = job.get("format") or "shorts"
    secs = int(job.get("seconds") or 45)
    aud = job.get("audience") or "United States, ages 16-34, English-speaking, mobile vertical video viewers"
    phase("trend", "Hedef kitle ve trend araştırması", 2)
    trends = hikaye.trends(job.get("trend_topic") or "viral animated short series storytelling 2026")
    phase("senarist", "Özgün dizi fikirleri", 6)
    ideas, src_i = hikaye.ideas(req, aud, 4, trends)
    phase("yapimci", "En uygun fikrin seçimi", 10)
    best, why = hikaye.choose(ideas)
    phase("karakter", "Evren, karakterler ve sezon planı", 13)
    b, src_b = hikaye.build_bible(best, req, eps, fmt, secs)
    b["audience"] = aud if not b.get("audience") else b["audience"]
    b["why"] = why
    b["ideas"] = [{"title": i.get("title"), "logline": i.get("logline"), "scores": i.get("scores")} for i in ideas]
    b["sources"] = {"fikir": src_i, "evren": src_b, "trend": "web" if trends else "yok"}
    sid = yol.slug(b["title"]) + "-" + time.strftime("%m%d%H%M")
    B.save(sid, b)
    emit("series", id=sid, title=b["title"], source=src_b)
    return sid


# ---------------------------------------------------------------- bölüm üret
def episode(job: dict, sid: str, ep: int) -> dict:
    b = B.load(sid)
    if not b:
        raise RuntimeError(f"Dizi bulunamadı: {sid}")
    ep_dir = yol.episode_dir(sid, ep)
    cache = yol.series_dir(sid) / "onbellek"
    base = 18 if job.get("kind") == "yeni_dizi" else 0
    span = 100 - base

    def P(x):
        return base + span * x / 100

    # 6-7: senaryo + psikoloji denetimi + sınırlı düzeltme
    sp = ep_dir / "senaryo.json"
    if job.get("rewrite"):            # baştan yaz: eski denetim/storyboard/bitti işaretleri geçersiz
        state_path(ep_dir).unlink(missing_ok=True)
    if not sp.exists() or job.get("rewrite"):
        phase("senarist", f"{ep}. bölüm senaryosu", P(4))
        script, src = hikaye.write_episode(b, ep)
        if not script:
            raise RuntimeError("Senaryo yazılamadı: Gemini şu an cevap vermiyor (yerleşik yedek yalnız STATIC pilotu için var).")
        script["source"] = src
        hikaye.dedupe_lines(script)
        yol.write(sp, script)
    script = yol.read(sp)
    if not done(ep_dir, "denetim"):
        phase("psikoloji", "Hikâye psikolojisi denetimi (merak, gerilim, duygu)", P(12))
        rep = hikaye.review(b, script, use_llm=script.get("source") == "gemini")
        rounds = 0
        while rounds < MAX_REVISE and (rep["weak"] or rep["olcum"]["toplam"] < 7):
            if _cancelled(job):
                raise Iptal()
            rounds += 1
            phase("senarist", f"Zayıf sahneleri yeniden yazma ({rounds}/{MAX_REVISE})", P(14 + rounds * 3))
            new, changed = hikaye.revise(b, script, rep["weak"])
            if not changed:
                break
            script = new
            rep = hikaye.review(b, script, use_llm=False)
        rep["duzeltme_turu"] = rounds
        yol.write(sp, script)
        yol.write(ep_dir / "denetim.json", rep)
        for issue in rep["olcum"]["tutarsizlik"]:
            promptlar.record("senaryo", False, reason="tutarlilik") if issue["tur"] != "kilit" else None
        promptlar.record("senaryo", True, rep["olcum"]["toplam"])
        mark(ep_dir, "denetim")
    if _cancelled(job):
        raise Iptal()
    from dizi import render as R
    rr = R.EpisodeRenderer(b, script, ep_dir, cache, progress=lambda s, p: prog(s, P(30 + p * 0.55)),
                           cancel=lambda: _cancelled(job))
    if not done(ep_dir, "storyboard"):
        phase("yonetmen", "Storyboard (çekim listesi, kamera, ışık)", P(24))
        phase("ses", "Seslendirme (Kokoro, karakter sesleri)", P(26))
        rr.storyboard(ep_dir / "storyboard.png")
        mark(ep_dir, "storyboard")
    phase("animasyon", "Animasyon ve render (sahne sahne)", P(32))
    info = rr.render()
    yol.write(ep_dir / "render.json", {k: v for k, v in info.items()})
    phase("kurgu", "Montaj, müzik, efekt ve ses miksajı", P(88))
    # 11: kalite kontrol + sınırlı yeniden üretim (karanlık sahne)
    phase("kalite", "Kalite kontrol (görüntü, ses, tutarlılık, dikkat puanları)", P(90))
    qc = dikkat.report(b, script, info, Path(info["file"]))
    rerender = 0
    while rerender < MAX_RERENDER:
        br = dikkat.scene_brightness(Path(info["file"]), info)
        dark = [s for s, v in br.items() if v < 24]
        if not dark:
            break
        rerender += 1
        for s in dark:
            script["scenes"][s]["lighting"] = "normal" if script["scenes"][s]["lighting"] in ("dim", "flicker") else "spotlight"
        yol.write(sp, script)
        prog(f"karanlık sahneler yeniden üretiliyor: {[x + 1 for x in dark]}", P(91))
        rr = R.EpisodeRenderer(b, script, ep_dir, cache, cancel=lambda: _cancelled(job))
        info = rr.render(only_scenes=set(dark))
        qc = dikkat.report(b, script, info, Path(info["file"]))
    qc["yeniden_render"] = rerender
    tgt = float(b.get("seconds") or 45)
    dur_ok = 0.6 * tgt <= float(info.get("story_end") or 0) <= 1.5 * tgt
    black = (qc.get("video") or {}).get("siyah", 0)
    reasons = []
    if not (qc["toplam"] and qc["toplam"] >= QC_PASS):
        reasons.append(f"tahmini toplam {qc['toplam']} < {QC_PASS}")
    for k in ("gorsel", "ses"):
        if (qc["puanlar"].get(k) or 0) < 5:
            reasons.append(f"{qc['adlar'][k]} {qc['puanlar'].get(k)} < 5")
    if not dur_ok:
        reasons.append(f"süre {info.get('story_end')} sn (hedef {tgt:.0f} sn ±%40-50)")
    if black > 2:
        reasons.append(f"{black} siyah kare")
    if any(i["tur"] in ("karakter", "konusan", "mekan") for i in qc["tutarsizlik"]):
        reasons.append("Bible tutarsızlığı")
    qc["gecti"] = not reasons
    qc["kalmadi_nedeni"] = reasons
    yol.write(ep_dir / "kalite.json", qc)
    # 12: yayın paketi (YÜKLEME YOK)
    phase("youtube", "Başlık, açıklama, etiket ve kapak (yükleme yok)", P(96))
    pkg = publish_package(b, script, ep_dir, info)
    yol.write(ep_dir / "yayin.json", pkg)
    B.record_episode(b, script, ep)
    for e in b["season"]["episodes"]:
        if e["no"] == ep:
            e["status"] = "hazir" if qc["gecti"] else "kalite_dusuk"
            e["file"] = info["file"]
    B.save(sid, b)
    mark(ep_dir, "bitti", qc=qc["toplam"], gecti=qc["gecti"])
    return {"series": sid, "ep": ep, "file": info["file"], "qc": qc, "pkg": pkg, "duration": info["duration"], "tts": info["tts"],
            "source": script.get("source")}


def publish_package(b: dict, script: dict, ep_dir: Path, info: dict) -> dict:
    hook = next((ln["text"] for sc in script["scenes"] for ln in sc["lines"]), "")
    plan = next((e for e in b["season"]["episodes"] if e["no"] == script["ep"]), {})
    obj, src = hikaye.ask("yayin", promptlar.render("yayin", audience=b.get("audience", ""), title=b["title"], logline=b["logline"],
                                                    ep=script["ep"], ep_title=script["title"], ep_logline=script.get("logline", ""),
                                                    hook=hook), 0.7)
    if not isinstance(obj, dict) or not obj.get("title"):
        obj, src = {"title": f"{b['title']} · Ep {script['ep']}: {script['title']}"[:60],
                    "description": f"{script.get('logline') or b['logline']}\nOriginal animated series. Voices: AI (Kokoro TTS).",
                    "tags": [b["title"], "animated series", "mystery", "original story", "animation"],
                    "hashtags": ["#shorts", "#animation", "#mystery"]}, "yedek"
    desc = str(obj.get("description") or "")
    if "Kokoro" not in desc:
        desc += "\nOriginal animated series. Voices: AI (Kokoro TTS)."
    cover = make_cover(b, script, ep_dir, info, str(obj.get("cover_text") or script["title"]))
    return {"title": str(obj["title"])[:100], "description": desc[:4500], "tags": [str(t)[:40] for t in (obj.get("tags") or [])][:12],
            "hashtags": [h if str(h).startswith("#") else "#" + str(h) for h in (obj.get("hashtags") or [])][:5], "cover": cover,
            "category": "1", "synthetic": False, "source": src, "file": info["file"], "plan_title": plan.get("title", ""),
            "not": "Hiçbir şey yüklenmedi. Yayın yalnız kullanıcı onayıyla, mevcut yt_yayin akışıyla yapılır."}


def make_cover(b: dict, script: dict, ep_dir: Path, info: dict, text: str) -> str:
    """Kapak: en gergin sahnenin yakın çekiminden kare + kısa başlık."""
    import subprocess

    from PIL import Image, ImageDraw

    from dizi import render as R
    from studio import common
    tl = info.get("timeline") or []
    if not tl:
        return ""
    best = max(tl, key=lambda bt: (script["scenes"][bt["scene"]]["tension"], bt["scene"]))
    t = (best["start"] + best["end"]) / 2
    png = ep_dir / "kapak.png"
    subprocess.run([common.find_ffmpeg(), "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", info["file"], "-frames:v", "1", str(png)],
                   capture_output=True, creationflags=0x08000000)
    if not png.exists():
        return ""
    im = Image.open(png).convert("RGB")
    d = ImageDraw.Draw(im)
    f = R._font(int(im.width * 0.11))
    words = text.upper().split()[:4]
    rows, cur = [], []
    for w in words:
        if cur and f.getlength(" ".join(cur + [w])) > im.width * 0.86:
            rows.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    rows.append(" ".join(cur))
    y = int(im.height * 0.12)
    for r in rows:
        d.text(((im.width - f.getlength(r)) / 2, y), r, font=f, fill=(255, 236, 160), stroke_width=8, stroke_fill=(0, 0, 0))
        y += int(f.size * 1.15)
    im.save(png)
    return str(png)


def main(job_path: str) -> int:
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    logging.basicConfig(filename=str(yol.root() / "uretim.log"), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    key = os.environ.get("GEMINI_API_KEY", "")
    if key:
        from studio import llm
        llm.set_key(key)
    try:
        if os.name == "nt":
            import psutil
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:  # noqa: BLE001
        pass
    try:
        if job["kind"] == "yeni_dizi":
            sid = job.get("series") or new_series(job)
            job["series"] = sid
            Path(job_path).write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
            res = episode(job, sid, 1)
        else:
            res = episode(job, job["series"], int(job.get("ep") or 1))
        emit("end", state="bitti", result=res)
        return 0
    except Iptal:
        emit("end", state="iptal", message="İptal edildi; biten aşamalar kayıtlı, devam edersen kaldığı yerden sürer.")
        return 2
    except Exception as exc:  # noqa: BLE001
        log.exception("yapim hatasi")
        emit("end", state="hata", message=str(exc)[:300], trace=traceback.format_exc()[-1500:])
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
