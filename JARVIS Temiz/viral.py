"""Viral kisa video oyun kitabi: internet arastirmasindan (2026-11-23) cikan ortak bulgular + senaryo puanlayici + konuya ozel canli analiz.

ONEMLI DURUSTLUK NOTU: Instagram/YouTube/TikTok siralama agirliklarini yayinlamaz. Asagidaki kurallar kaynaklarda TUTARLI cikan
ilkelerdir (kanca, izlenme suresi/bitirme, tekrar izleme, gonderme/paylasma, sessiz izlenebilirlik, tempo); sayisal hedefler
(or. "2-4 sn'de bir kesme", "21-34 sn") yontem blogu/arac saticisi tahminidir, resmi esik degildir. Hicbir video "viral olur"
garantisi vermez; skor yalniz senaryonun bu ilkelere ne kadar uydugunu olcer.

Kullanim: reels.write_script senaryo istemine kurallari ve (varsa) canli analizi ekler, taslagi puanlar, eksik varsa bir kez duzeltir.
Sesli arac: viral_analyze (konu verilirse internetten o konunun guncel acilarini da arastirir).
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import threading
import time
from typing import Callable, Optional

log = logging.getLogger("jarvis.viral")

# ------------------------------------------------------------------------------------------------ bulgular
SOURCES = {
    "ig": ("Instagram algoritmasi (Sprout Social)", "https://sproutsocial.com/insights/Instagram-algorithm/"),
    "ig2": ("Reels 3 resmi siralama faktoru (dev.to)", "https://dev.to/stklen/instagram-reels-algorithm-2026-the-3-official-ranking-factors-mme"),
    "yt": ("YouTube Shorts algoritmasi 2026 (vidIQ)", "https://vidiq.com/blog/post/youtube-shorts-algorithm/"),
    "yt2": ("YouTube'a gore Shorts algoritmasi (Buffer)", "https://buffer.com/resources/youtube-shorts-algorithm/"),
    "tt": ("TikTok uzunluk ve tutma (Opus)", "https://www.opus.pro/blog/tiktok-length-format-retention-data"),
    "tt2": ("32.000 TikTok calismasi (Fanpage Karma)", "https://www.fanpagekarma.com/insights/optimal-tiktok-video-length/"),
    "ed": ("Kisa video kurgu (Descript)", "https://descript.com/blog/article/edit-short-form-video"),
    "hk": ("Ilk 3 saniye kanca kaliplari (CapCut)", "https://www.capcut.com/create/short-form-video-hooks"),
    "cap": ("Altyazi stilleri (Kapwing)", "https://www.kapwing.com/resources/social-media-captions-styles-a-complete-guide/"),
}

# (kimlik, kural, guven) guven: "tutarli" = birden cok kaynakta ayni; "tahmin" = tek/ticari kaynak, resmi esik degil
PLAYBOOK = [
    ("kanca", "Ilk 1-3 saniye her sey: izleyici kaydirip gecme kararini burada verir. Selamlama/giris yok, ilk cumle merak ya da dikkat yaratsin.", "tutarli", ("ig", "yt", "hk")),
    ("bitirme", "Izlenme suresi ve sonuna kadar izlenme en guclu isaretlerdir; olu an, tekrar ve dolgu cumle terk oranini artirir.", "tutarli", ("ig", "yt", "tt")),
    ("dongu", "Sonu basa baglayan (dongu) video tekrar izletir; YouTube tekrar izlemeyi sayar, Instagram toplam sure + tekrar oranina bakar.", "tutarli", ("yt", "yt2", "ig")),
    ("gonderme", "Instagram'da 'gonderme' (DM ile paylasma) ve begeni/erisim orani yeni kitleye ulasmada onemli; sonda paylasmaya iten kisa cagri koy.", "tutarli", ("ig", "ig2")),
    ("test_havuzu", "Platformlar videoyu once kucuk bir kitleyle dener; ilk tepki zayifsa dagitim durur. Yani acilis, sonradan duzelmez.", "tutarli", ("ig", "yt")),
    ("sessiz", "Video sesi kapali da anlasilmali: yanmis (videoya gomulu) altyazi + her sahnede ekran basligi.", "tutarli", ("cap", "ed")),
    ("tek_fikir", "Klip basina tek mesaj, her sahne tek fikir; sadelestir, fazlayi kes.", "tutarli", ("ed", "hk")),
    ("uzunluk", "Uzunluktan cok bitirme onemli. Tamamlanma ~21-34 sn'de yuksek, toplam izlenme suresi ~30-60 sn'de yuksek (kaynaklar celisir); 25-45 sn guvenli aralik.", "tahmin", ("tt", "tt2")),
    ("tempo", "Gorsel/sahne degisimi yaklasik her 2-4 sn'de bir (ogretici icerikte biraz daha uzun) dikkat tutar.", "tahmin", ("ed",)),
    ("altyazi_hizi", "Altyazi ~2-3 kelime/sn, kelime kelime vurgulu (karaoke) tutma artirir.", "tahmin", ("cap", "ed")),
]

HOOK_FORMULAS = [
    "Çoğu kişi {k} hakkında bunu yanlış biliyor.",
    "{k} hakkında kimsenin söylemediği 3 şey.",
    "{k} için herkesin yaptığı büyük hata.",
    "{k} gerçekten düşündüğün gibi mi?",
    "{k} konusunun kimsenin bilmediği tarafı.",
    "Bunu duyunca {k} hakkındaki fikrin değişecek.",
    "{k}: kimse bundan bahsetmiyor ama...",
]

CTA_WORDS = ("gönder", "gonder", "paylaş", "paylas", "kaydet", "arkadaş", "arkadas", "yorum", "takip", "hatırla", "hatirla", "bilmesi gereken")
WEAK_OPENERS = ("merhaba", "selam", "herkese", "arkadaşlar", "arkadaslar", "hoş geldin", "hos geldin", "bugün", "bugun", "bu videoda",
                "bu videomuzda", "evet arkadaşlar")
HOOK_WORDS = ("yanlış", "yanlis", "kimse", "sır", "sir", "çoğu", "cogu", "hiç", "hic", "asla", "şaşır", "sasir", "gerçek", "gercek",
              "bilmiyor", "inanma", "dikkat", "dur", "aslında", "aslinda", "neden", "nasıl", "nasil", "hata", "yalan", "tehlike",
              "büyük", "buyuk", "değişecek", "degisecek", "bunu", "şok", "sok")
WORDS_PER_SEC = 2.3          # Turkce seslendirme


def rules_for_prompt(seconds: int = 40) -> str:
    """Senaryo istemine eklenecek kisa kural metni (oyun kitabindan)."""
    n = scene_target(seconds)
    k = random.Random(seconds).choice(HOOK_FORMULAS)           # ayni sureye ayni ilham; sabit olmasin diye konu eklenir
    return (
        "VIRAL KURALLARI (internet arastirmasindan; siralama agirliklari gizlidir, bunlar tutarli ilkelerdir):\n"
        f"- SAHNE 1 = KANCA: en fazla 10 kelime, ~2.5 sn. Selamlama/'bugun/bu videoda' ile BASLAMA. Merak acigi, sasirtici gercek, rakam ya da soruyla basla "
        f"(ilham: \"{k.format(k='konu')}\").\n"
        f"- Tempo: {n[0]}-{n[1]} sahne; her sahne 3-5 sn (6-11 kelime), tek fikir. Dolgu, tekrar, uzun giris yok.\n"
        "- Her sahnenin ekran basligi 1-3 kelime (video sessiz izlenince de anlasilsin).\n"
        "- DONGU: son sahne ilk sahnedeki merak/ifadeye geri baglansin (video basa sarsin) ve en sonda 1 kisa cumleyle "
        "izleyiciyi gondermeye/kaydetmeye it (or. 'Bunu bilmesi gereken birine gonder.').\n"
        "- Sonuc/surpriz ortaya yakin ver, kanca vaadini sonuna kadar tut (izleyici ayrilmasin).\n")


def scene_target(seconds: int) -> tuple[int, int]:
    n = max(5, round(seconds / 4.2))
    return n - 1, n + 1


# ------------------------------------------------------------------------------------------------ puanlayici
def _words(s: str) -> list[str]:
    return re.findall(r"[\wçğıöşüÇĞİÖŞÜ']+", s or "")


def _dur(text: str) -> float:
    return len(_words(text)) / WORDS_PER_SEC


def review(sc: dict, seconds: int = 40) -> dict:
    """Senaryoyu oyun kitabina gore puanlar: {score 0-100, checks[{id, ok, weight, msg}], advice[str], est_seconds}."""
    scenes = [s for s in (sc or {}).get("scenes", []) if s.get("text")]
    checks: list[dict] = []

    def add(cid: str, ok: bool, weight: int, msg_ok: str, msg_bad: str) -> None:
        checks.append({"id": cid, "ok": bool(ok), "weight": weight, "msg": msg_ok if ok else msg_bad})

    if not scenes:
        return {"score": 0, "checks": [], "advice": ["Senaryo bos."], "est_seconds": 0.0}
    first = scenes[0]["text"].strip()
    low = first.lower()
    first_words = _words(first)
    weak = low.startswith(WEAK_OPENERS)
    has_hook = ("?" in first) or bool(re.search(r"\d", first)) or any(w in low for w in HOOK_WORDS)
    add("kanca_kalip", has_hook and not weak, 25, "Açılış merak/dikkat çekiyor.",
        "Açılış kanca değil: selamlama/giriş yok, merak açığı, rakam ya da soruyla başla.")
    add("kanca_kisa", len(first_words) <= 12, 15, "Kanca kısa (ilk 3 sn içinde söylenir).",
        f"Kanca çok uzun ({len(first_words)} kelime): en fazla 10-12 kelimeye indir.")
    durs = [_dur(s["text"]) for s in scenes]
    avg = sum(durs) / len(durs)
    add("tempo", 2.0 <= avg <= 5.5 and max(durs) <= 7.5, 15, f"Tempo iyi (sahne başına ~{avg:.1f} sn).",
        f"Tempo zayıf (ort. {avg:.1f} sn, en uzun {max(durs):.1f} sn): sahneleri 3-5 sn'ye böl.")
    total = sum(durs)
    add("uzunluk", 18 <= total <= 50, 10, f"Uzunluk uygun (~{total:.0f} sn).",
        f"Uzunluk uygun değil (~{total:.0f} sn): 25-45 sn güvenli aralık.")
    last = scenes[-1]["text"].lower()
    cta = any(w in last for w in CTA_WORDS)
    keys = {w.lower() for w in first_words if len(w) >= 5}
    loop = bool(keys & {w.lower() for w in _words(last) if len(w) >= 5})
    add("kapanis", cta or loop, 15, "Kapanış gönderme/döngü ile bitiyor.",
        "Kapanış zayıf: sona paylaşmaya iten kısa çağrı ekle, ilk sahnedeki ifadeye geri bağla (döngü).")
    add("tek_fikir", all(len(_words(s["text"])) <= 24 for s in scenes), 10, "Her sahne tek fikir.",
        "Bazı sahneler çok uzun (24+ kelime): tek fikre indir.")
    add("sessiz", all((s.get("screen") or "").strip() for s in scenes), 10, "Her sahnede ekran başlığı var (sessiz izlenir).",
        "Bazı sahnelerde ekran başlığı yok (sessiz izlemede kaybolur).")
    score = round(sum(c["weight"] for c in checks if c["ok"]) * 100 / sum(c["weight"] for c in checks))
    return {"score": score, "checks": checks, "advice": [c["msg"] for c in checks if not c["ok"]], "est_seconds": round(total, 1)}


def analysis_text(rev: dict, brief: Optional[dict] = None) -> str:
    lines = [f"VİRAL ANALİZ (oyun kitabı uyumu: {rev.get('score', 0)}/100, tahmini {rev.get('est_seconds', 0):.0f} sn)"]
    for c in rev.get("checks", []):
        lines.append(("  ✔ " if c["ok"] else "  ✘ ") + c["msg"])
    if brief and brief.get("acilar"):
        lines += ["", "Konuya özel güncel araştırma (internetten): " + "; ".join(brief["acilar"][:3])]
    lines += ["", "Not: Platformlar sıralama ağırlıklarını yayınlamaz; skor yalnız senaryonun tutarlı ilkelere (kanca, bitirme, döngü, gönderme, "
              "sessiz izlenebilirlik, tempo) uyumunu ölçer, izlenme garantisi vermez."]
    return "\n".join(lines)


def improve_prompt(sc: dict, rev: dict, seconds: int) -> str:
    payload = {"baslik": sc.get("title", ""), "sahneler": [
        {"metin": s["text"], "ekran": s.get("screen", ""), "emoji": s.get("emoji", ""), "foto": s.get("photo_q", "")} for s in sc["scenes"]],
        "aciklama": sc.get("description", ""), "hashtagler": sc.get("tags", [])}
    return (f"Asagidaki Reels senaryosunu daha cok izlenecek sekilde DUZELT. Konu ve bilgiler ayni kalsin, yeni bilgi/istatistik uydurma.\n"
            "EKSIKLER:\n" + "\n".join("- " + a for a in rev["advice"]) + "\n\n" + rules_for_prompt(seconds) +
            f"\nToplam en fazla {int(seconds * WORDS_PER_SEC)} kelime.\nSENARYO (JSON):\n" + json.dumps(payload, ensure_ascii=False) +
            "\n\nSADECE ayni bicimde duzeltilmis JSON'u yaz (baslik, sahneler[metin, ekran, emoji, foto], aciklama, hashtagler).")


# ------------------------------------------------------------------------------------------------ canli analiz
_CACHE: dict[str, tuple[float, Optional[dict]]] = {}
CACHE_S = 6 * 3600


def brief_prompt(topic: str, web: str) -> str:
    return (f"Konu: {topic}\nAsagida internetten bulunan kisa kaynak metinleri var. Bunlara DAYANARAK, '{topic}' konulu kisa video "
            "(Reels/Shorts) icin en cok ilgi ceken 3 ACI (bakis acisi) ve 3 Turkce KANCA cumlesi cikar. Kaynakta olmayan rakam, istatistik "
            "ya da iddia uydurma; emin degilsen genel bir aci yaz.\n\nKAYNAKLAR:\n" + web[:3500] +
            "\n\nSADECE JSON: {\"acilar\": [\"...\"], \"kancalar\": [\"...\"], \"anahtar\": [\"kelime\"]}")


def live_brief(topic: str, llm: Optional[Callable] = None, lookup: Optional[Callable] = None, timeout: float = 20.0) -> Optional[dict]:
    """Konunun internetteki guncel acilari: web aramasi (Tavily/DuckDuckGo) + Gemini ozeti. Alinamazsa None (senaryo yine yazilir)."""
    topic = (topic or "").strip()
    if len(topic) < 2 or os.environ.get("JARVIS_NO_VIRAL_WEB"):          # testlerde ag kullanilmaz
        return None
    hit = _CACHE.get(topic.lower())
    if hit and time.time() - hit[0] < CACHE_S:
        return hit[1]
    box: dict = {}

    def work() -> None:
        try:
            lk = lookup
            if lk is None:
                import arastirma
                lk = arastirma.lookup
            web = lk(f"{topic} kısa video en çok izlenen açılar viral Instagram Reels YouTube Shorts")
            if not web or len(web) < 80:
                return
            import reels
            raw = llm(brief_prompt(topic, web), 0.4) if llm else reels.llm(brief_prompt(topic, web), 0.4, quick=True)
            obj = reels._extract_json(raw)
            if obj and obj.get("acilar"):
                box["r"] = {"acilar": [str(x)[:140] for x in obj.get("acilar", [])][:3],
                            "kancalar": [str(x)[:120] for x in obj.get("kancalar", [])][:3],
                            "anahtar": [str(x)[:30] for x in obj.get("anahtar", [])][:6]}
        except Exception as exc:  # noqa: BLE001 - analiz olmadan da video yapilir
            log.info("canli viral analiz alinamadi: %s", str(exc)[:120])

    t = threading.Thread(target=work, daemon=True, name="jarvis-viral-analiz")
    t.start()
    t.join(timeout)
    res = box.get("r")
    if res is not None or not t.is_alive():
        _CACHE[topic.lower()] = (time.time(), res)
    return res


def brief_for_prompt(brief: Optional[dict]) -> str:
    if not brief:
        return ""
    s = "\nGUNCEL ARASTIRMA (internetten, konuya ozel; ilham al, kopyalama, uydurma rakam ekleme):\n"
    s += "- Ilgi ceken acilar: " + "; ".join(brief.get("acilar", [])) + "\n"
    if brief.get("kancalar"):
        s += "- Ornek kancalar: " + " | ".join(brief["kancalar"]) + "\n"
    if brief.get("anahtar"):
        s += "- Anahtar kelimeler: " + ", ".join(brief["anahtar"]) + "\n"
    return s


# ------------------------------------------------------------------------------------------------ sesli arac
def summary_text(topic: str = "", brief: Optional[dict] = None) -> str:
    """Sesle okunacak ozet: arastirmadan cikan en onemli ilkeler (+ konuya ozel acilar)."""
    core = [r for r in PLAYBOOK if r[0] in ("kanca", "bitirme", "dongu", "gonderme", "sessiz", "tempo")]
    parts = ["İnternet araştırmasının ortak bulguları: "]
    parts.append("1) İlk 1-3 saniye kanca belirler, selamlama yapma, merak açığıyla başla. "
                 "2) İzlenme süresi ve sonuna kadar izlenme en güçlü işaret; ölü an bırakma. "
                 "3) Sonu başa bağlayan döngü tekrar izletir. "
                 "4) Instagram'da gönderme ve beğeni oranı önemli, sona 'bunu birine gönder' çağrısı koy. "
                 "5) Video sessiz de anlaşılmalı: gömülü altyazı ve ekran başlığı. "
                 "6) 25-45 saniye ve her 3-5 saniyede bir sahne değişimi güvenli aralık.")
    parts.append(" Önemli not: platformlar ağırlıkları açıklamaz, sayısal hedefler tahmindir, hiçbir video için viral garantisi yok.")
    if brief and brief.get("acilar"):
        parts.append(f" '{topic}' için güncel açılar: " + "; ".join(brief["acilar"][:3]) + ".")
    parts.append(" Reels hazırlarken bu kuralları otomatik uyguluyorum ve senaryoyu puanlıyorum.")
    return "".join(parts)


DECLARATIONS = [
    {"name": "viral_analyze",
     "description": ("Internette arastirip kisa videolarin (Reels/Shorts/TikTok) nasil cok izlendigini analiz eder ve bulgulari ozetler. "
                     "'nasil videolar cok izleniyor', 'viral video analizi', 'neden izleniyor' denince kullan. "
                     "Konu verilirse o konunun guncel acilarini da arastirir. Reels hazirlarken kurallar zaten otomatik uygulanir."),
     "parameters": {"type": "OBJECT", "properties": {
         "topic": {"type": "STRING", "description": "Istege bagli: video konusu (guncel acilari arastirilir)"}}}},
]


def run_tool(name: str, args: dict) -> str:
    if name == "viral_analyze":
        topic = str(args.get("topic") or "").strip()
        brief = live_brief(topic) if topic else None
        return summary_text(topic, brief)
    return "Böyle bir viral aracı yok."


HANDLERS = {"viral_analyze": lambda **kw: run_tool("viral_analyze", kw)}
