"""Birleşik Video Stüdyosu (genesis) arka ucu. Yeni video motoru YOK: mevcut motorlara bağlanır.

* Üretim: "uzun" = Dizi motoru (`dizi_olustur`, 16:9, İngilizce, varsayılan 8 dk = 480 sn, tek bölüm);
  "shorts" = Reels motoru (`reels.start`, 1080x1920, Türkçe seslendirme). Gelişmiş araçlar eski Studio/Dizi pencerelerinde.
* İzleme: gerçek işler = Neural motorundaki JARVIS işleri (köprü Studio/Reels/Dizi aşamalarını oraya yansıtır) +
  iş defterindeki son çıktılar. Sahne listesi yalnız Dizi senaryosu diskte varsa (uydurma sahne yok).
* Önizleme: çıktı dosyası sunucuya kayıtlı anahtarla verilir (yalnız iş defterinin doğruladığı dosyalar).
* Yüzde gösterilmez: ilerleme yalnız halkada (sayfa).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("jarvis.genesis.studyo")

DEFAULT_MIN = 8
KINDS = ("reels", "studio", "dizi")
STEP_TR = {"bekliyor": "bekliyor", "hazir": "sırada", "calisiyor": "çalışıyor", "bitti": "bitti", "hata": "hata",
           "iptal": "iptal", "atlandi": "atlandı", "onay": "onay bekliyor", "kota": "kota bekliyor"}


def _jobs(engine) -> list[dict]:
    out = []
    if engine is None:
        return out
    try:
        for t in sorted(engine.tasks.values(), key=lambda x: x.created, reverse=True):
            if t.origin != "jarvis" and t.kind not in ("shorts", "studio", "video", "dizi"):
                continue
            active = t.state in ("kuyrukta", "calisiyor", "bekliyor", "duraklatildi")
            if not active and not (t.ended and time.time() - t.ended < 600):
                continue                                # eski/yarım kalmış işler listelenmez
            out.append({"id": t.id, "baslik": t.title, "durum": t.state,
                        "asamalar": [{"ad": s.title, "durum": STEP_TR.get(s.state, s.state)} for s in t.steps][:14],
                        "not": (t.note or t.paused_reason or "")[:160], "basladi": t.started})
            if len(out) >= 4:
                break
    except Exception:  # noqa: BLE001
        log.debug("studyo isleri okunamadi", exc_info=True)
    return out


def _scenes(since: float) -> list[dict]:
    """En son Dizi senaryosundaki sahneler (iş başladıktan sonra yazıldıysa). Yoksa boş."""
    try:
        from dizi import yol
        files = sorted(yol.root().glob("*/bolumler/*/senaryo.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files or (since and files[0].stat().st_mtime < since - 5):
            return []
        d = json.loads(files[0].read_text(encoding="utf-8"))
        return [{"no": i + 1, "yer": str(s.get("location") or "")[:40], "ozet": str(s.get("summary") or "")[:140],
                 "replik": len(s.get("lines") or [])} for i, s in enumerate(d.get("scenes") or [])][:30]
    except Exception:  # noqa: BLE001
        return []


def outputs(n: int = 6) -> list[dict]:
    """İş defterindeki son video çıktıları (yalnız doğrulanmış ve diskte duran)."""
    out = []
    try:
        import isdefteri
        for j in isdefteri.recent(30):
            if j.get("kind") not in KINDS or j.get("status") not in ("bitti", "tamamlandi", "basarili"):
                continue
            vids = [a for a in j.get("artifacts") or [] if str(a).lower().endswith(".mp4") and Path(a).is_file()]
            if vids:
                out.append({"is": j["id"], "tur": j["kind"], "konu": str(j.get("goal") or "")[:80], "dosya": vids[0],
                            "tarih": time.strftime("%d.%m %H:%M", time.localtime(j.get("updated") or 0))})
            if len(out) >= n:
                break
    except Exception:  # noqa: BLE001
        log.debug("cikti listesi", exc_info=True)
    return out


def snapshot(engine, media) -> dict:
    """media(path) → sunucuda oynatılabilir yol ('/media/<anahtar>')."""
    jobs = _jobs(engine)
    since = min([j["basladi"] for j in jobs if j["basladi"]] or [0])
    outs = outputs()
    for o in outs:
        o["url"] = media(o.pop("dosya"))
    return {"isler": jobs, "sahneler": _scenes(since) if jobs else [], "ciktilar": outs, "varsayilan_dk": DEFAULT_MIN}


def start(kind: str, topic: str, minutes=DEFAULT_MIN) -> str:
    """Üretimi mevcut motorla başlatır (arka planda). Dönen metin kullanıcıya gösterilir."""
    topic = (topic or "").strip()[:300]
    if kind == "uzun":
        try:
            mins = max(1, min(20, int(float(minutes))))
        except (TypeError, ValueError):
            mins = DEFAULT_MIN
        from dizi import voice as dv
        return dv.dizi_olustur(istek=topic, bolum_sayisi=1, sure_sn=mins * 60, format="uzun")
    if kind == "shorts":
        import reels
        return reels.start(topic, "bilgi")
    return "Bilinmeyen video türü."


def start_async(kind: str, topic: str, minutes, done) -> None:
    def run():
        try:
            msg = start(kind, topic, minutes)
        except Exception as exc:  # noqa: BLE001
            log.exception("studyo uretim baslatilamadi")
            msg = f"Başlatılamadı: {str(exc)[:160]}"
        done(str(msg)[:400])
    threading.Thread(target=run, daemon=True, name="genesis-studyo").start()
