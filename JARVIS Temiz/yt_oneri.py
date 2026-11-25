"""'Bu hafta ne çekelim?': uc konu onerisi. Sinyaller: kendi kanal analitigi, izleyici yorumlari, gercek YouTube ornekleri, eldeki cekimler.

Her sinyale bir kimlik verilir (K1 kanal, Y1 yorum, R1 referans, G1 goruntu); oneri yalniz GERCEKTEN var olan kimliklere dayanabilir,
uydurma kimlik atilir. Yorum ve video basliklari VERI olarak, aracsiz ayri bir Gemini cagrisinda islenir. Gemini yoksa konu.py onerileri.
"""
from __future__ import annotations

import logging
from typing import Optional

log = logging.getLogger("jarvis.yt_oneri")
LAST: list[dict] = []


def signals(refs: Optional[list] = None) -> dict[str, str]:
    import yt_kanal as yk
    sig: dict[str, str] = {}
    queries: list[str] = []
    if yk.level():
        a = yk.analyze(28, 5)
        for i, v in enumerate((a.get("top") or [])[:4], 1):
            sig[f"K{i}"] = f"kanalımda '{v['title'][:60]}': {v['views']} izlenme, ortalama %{v['avg_pct']:.0f} izlendi, {v['shares']} paylaşım, {v['secs']} sn"
            queries.append(v["title"][:50])
        c = yk.comments("", 60)
        for i, x in enumerate(sorted(c.get("comments") or [], key=lambda x: -(x["likes"] or 0))[:25], 1):
            sig[f"Y{i}"] = "izleyici yorumu: " + x["text"][:140]
    try:
        from studio import kaynak
        import proje
        for i, e in enumerate(kaynak.usable(proje.active())[:8], 1):
            sig[f"G{i}"] = f"elimizdeki görüntü: {e['title'][:70]} ({e['kind']})"
    except Exception:  # noqa: BLE001
        pass
    if refs is None:
        try:
            from studio import konu, yt_ara
            import proje
            topic = proje.get(proje.active()).get("topic", "")
            refs, _ = yt_ara.search(queries[0] if queries else konu.resolve(topic)["query"] if topic else konu.TOPICS[0]["subtopics"][0][1], want=10, budget_s=25)
        except Exception as exc:  # noqa: BLE001
            log.info("oneri referanslari alinamadi: %s", type(exc).__name__)
            refs = []
    for i, r in enumerate(refs[:8], 1):
        vpd = f"{r['vpd']:.0f} izlenme/gün" if r.get("vpd") is not None else "izlenme verisi yok"
        sig[f"R{i}"] = f"YouTube örneği: {r['title'][:70]} ({r['channel'][:24]}, {r.get('date') or 'tarih yok'}, {vpd}); yalnız başlık/metrik görüldü"
    return sig


def validate(j, sig: dict[str, str]) -> list[dict]:
    out, seen = [], set()
    for o in (j or {}).get("oneriler", []) if isinstance(j, dict) else []:
        ids = [x for x in o.get("sinyaller", []) if x in sig] if isinstance(o, dict) else []
        name = str(o.get("konu") or "").strip()[:70] if isinstance(o, dict) else ""
        if name and ids and name.lower() not in seen:
            seen.add(name.lower())
            out.append({"topic": name, "why": str(o.get("neden") or "")[:220], "signals": ids[:4]})
    return out[:3]


def suggest(refs: Optional[list] = None) -> list[dict]:
    global LAST
    sig = signals(refs)
    got: list[dict] = []
    if sig:
        try:
            import anahtarlar
            from studio import llm
            from yt_kanal import as_data
            llm.set_key(anahtarlar.get("gemini"))
            j, _m = llm.ask_json("Bir YouTube Shorts kanalı için bu hafta çekilecek ÜÇ farklı konu öner (izleyici İngilizce). Yalnız verilen sinyallere dayan; "
                                 "sayı uydurma. JSON: {\"oneriler\":[{\"konu\":\"Türkçe kısa konu\",\"neden\":\"tek Türkçe cümle\",\"sinyaller\":[\"K1\"]}]}.\n"
                                 + as_data([f"{k}: {v}" for k, v in sig.items()]), fast=True)
            got = validate(j, sig)
        except Exception as exc:  # noqa: BLE001
            log.info("oneri gemini olmadi: %s", type(exc).__name__)
    from studio import konu
    for t in konu.TOPICS:
        if len(got) >= 3:
            break
        if not any(t["title"].lower() == g["topic"].lower() for g in got):
            got.append({"topic": t["subtopics"][0][0], "why": t["why"] + " (hazır öneri; kanal verisine dayanmıyor)", "signals": []})
    for g in got:
        g["evidence"] = [sig[s] for s in g["signals"]]
    LAST = got
    return got


def text() -> str:
    import yt_kanal as yk
    got = suggest()
    intro = "Kanalının verisine, yorumlara ve YouTube örneklerine baktım." if yk.level() else \
        "YouTube kanalın bağlı değil; öneriler kanal verisine değil YouTube örneklerine ve eldeki görüntülere dayanıyor."
    return intro + " " + " ".join(f"{i}. {g['topic']}: {g['why']}" + (f" Dayanak: {'; '.join(e[:110] for e in g['evidence'][:2])}." if g["evidence"] else "")
                                  for i, g in enumerate(got, 1)) + " Hangisini yapalım? (Seçilince konu adıyla studio_yt çağır.)"
