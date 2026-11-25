"""Gunun videosunu YouTube'a ONAYLI yayinlama: hazirla -> izlet -> onay ekrani -> "Onaylıyorum, yayınla" / "Özel yükle" -> yukle -> dogrula.

Durum (kanal projesi basina tek paket, gecmis\\yayin.json; yeniden acilista geri gelir):
  onizleme   paket hazir, onizleme acik            onay       onay ekrani gosterildi, kullanicinin sozu bekleniyor ("Beğendim" burada KALIR)
  yukleniyor yukleme suruyor                       isleniyor  YouTube'da, isleniyor      yayinda / ozel   dogrulandi        sorun   gercek durum yazili

Guvenlik:
- Onay, gosterilen SEYE baglidir: dosya ozeti + kanal kimligi + baslik/aciklama/etiket/gorunurluk/beyan/kapak -> parmak izi (fp). Biri degisirse onay duser.
- Hangi islemin onaylandigi modelin sozunden degil, kullanicinin DUYULAN sozunden (onay._heard) ya da ekrandaki dugmeden okunur.
- Video once OZEL yuklenir, hedef kanalda oldugu geri okunur, sonra (onaylandiysa) herkese acilir: yanlis kanala acik video dusmez.
- Ayni dosya ayni kanala bir kez yuklenir (yt_kanal yukleme defteri); kesilen oturumun durumu once YouTube'a sorulur.
- Kapak: thumbnails.set; Shorts'ta ancak isleme bitince uygulanir (resmi belge, 2026-11).
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import yt_kanal as yk

log = logging.getLogger("jarvis.ytyayin")

VER = {"n": 0, "show": 0}          # arayuz: n = paket degisti, show = onay ekranini ac
UI_OPEN: Optional[Callable[[], None]] = None          # testler/arayuz icin; yoksa studio.voice
MATURE = {"gta", "cod", "rdr"}                        # 17+/18+ oyunlar: 'cocuklara ozel degil' beyani kesin
READY_WAIT = 15.0                                     # hazir bildirimi konusulurken araya girmemek icin en az bekleme
POLL_S, POLL_MAX = 15.0, 60                           # isleme denetimi (sn, deneme)
_lock = threading.RLock()
_threads: list[threading.Thread] = []


# ---------------------------------------------------------------- saklama
def _file(cid: str) -> Path:
    import proje
    return proje.sub(cid, "gecmis") / "yayin.json"


def load(cid: str) -> dict:
    import proje
    return proje._rd(_file(cid), {}) if cid and proje.get(cid) else {}


def _save(p: dict) -> dict:
    import proje
    with _lock:
        proje._wr(_file(p["channel_id"]), p)
        VER["n"] += 1
    return p


def current() -> dict:
    import proje
    return load(proje.active())


def fp(p: dict) -> str:
    """Gosterilen her seyin parmak izi (dosyanin O ANKI ozetiyle)."""
    h = hashlib.sha256()
    for x in (_sha(p.get("file", "")), p.get("channel_id"), p.get("title"), p.get("description"), "|".join(p.get("tags") or []), p.get("privacy"), p.get("category"),
              p.get("lang"), p.get("kids"), p.get("synthetic"), p.get("paid"), _sha(p.get("cover", ""))):
        h.update(repr(x).encode("utf-8") + b"\0")
    return h.hexdigest()


def _sha(path: str) -> str:
    try:
        return yk._file_hash(Path(path)) if path else ""
    except OSError:
        return ""


# ---------------------------------------------------------------- hazirlik
def _hashtags(sub: dict, extra: list, lang: str) -> list[str]:
    """Alakali etiketler: konu + Gemini onerileri (baska surum/konu ve tuhaf karakterler elenir), en cok 5."""
    from studio import konu_uyum
    out = ["#Shorts", "#" + re.sub(r"\W+", "", sub["name"])]
    for t in extra or []:
        t = re.sub(r"[^0-9A-Za-zçğıöşüÇĞİÖŞÜ]", "", str(t))
        if 3 <= len(t) <= 24 and not t.isdigit() and konu_uyum.norm(t) not in SPAM and not konu_uyum.other_version(sub, t) and ("#" + t).lower() not in (x.lower() for x in out):
            out.append("#" + t)
    return out[:5]


def prompt_line(cid: str) -> str:
    """Sistem talimatina (baglanti aninda): bekleyen yayin varsa 'begendim' / 'videoyu ac' neyi kastediyor bilinsin."""
    p = load(cid)
    if p.get("state") in ("onizleme", "onay") and Path(p.get("file", "")).is_file():
        return (f" YAYINA HAZIR, YUKLENMEMIS VIDEO: '{p['title'][:70]}' ({'onay bekliyor' if p['state'] == 'onay' else 'onizlemede'}). 'Videoyu ac' / 'begendim' / 'yayinla' / "
                "'ozel yukle' sozleri BU video icindir: hemen yt_yayin cagir, 'neyi' diye sorma.")
    return ""


def credit(src: dict, lang: str) -> str:
    """CC BY atfi: eser, sahibi, lisans, baglanti ve degisiklik bildirimi. Kendi kaydinda bos."""
    if src.get("kind") != "cc-by" or not src.get("attribution"):
        return ""
    author = (src["attribution"].split(" — ") + ["", ""])[1].strip()
    url = re.sub(r"&t=\d+s$", "", src.get("url") or "")
    if lang == "tr":
        return f"Kaynak: \"{src.get('title', '')}\" — {author} ({url})\nLisans: Creative Commons Atıf (CC BY). Görüntü kısaltıldı, dikey kadrajlandı, yazı eklendi."
    return f"Source: \"{src.get('title', '')}\" — {author} ({url})\nLicense: Creative Commons Attribution (CC BY). Trimmed, reframed vertically and captioned."


def _write(s: dict, sub: dict, lang: str) -> dict:
    """Aciklama + etiket onerisi (kanal dili). Gemini yoksa kisa, dogru bir kalip."""
    secret = s.get("result", "")
    try:
        from studio import llm
        r, _m = llm.ask_json(
            f"YouTube Shorts için {'Türkçe' if lang == 'tr' else 'İngilizce'} açıklama yaz. Konu: {sub['name']}. Başlık: \"{s['title']}\". Açılış: {s.get('opening_2s', '')}. "
            f"Videoda olan (BUNU SÖYLEME, sürprizi bozma; yalnız doğruyu bil diye): {secret}. Uydurma bilgi, tarih, sayı, iddia ekleme; abartı yok; hashtag ve bağlantı yazma. "
            'JSON: {"aciklama": "1-2 kısa cümle, sonunda izleyiciye tek soru", "etiketler": ["en çok 4 alakalı etiket, # olmadan"]}', fast=True)
    except Exception:  # noqa: BLE001
        r = None
    r = r if isinstance(r, dict) else {}
    txt = yk._clean(str(r.get("aciklama") or ""), 400)
    if len(txt) < 15 or "http" in txt or "#" in txt:
        txt = (f"{sub['name']} dünyasından kısa bir an. Sen olsan ne yapardın?" if lang == "tr" else f"A short moment from {sub['name']}. What would you do?")
    return {"text": txt, "tags": r.get("etiketler") if isinstance(r.get("etiketler"), list) else []}


def compose(p: dict) -> str:
    """Aciklama = metin + (varsa) kredi + hashtag. Kredi kullanici duzenlese de dusmez."""
    parts = [p.get("text", "").strip(), p.get("credit", ""), " ".join(p.get("hashtags") or [])]
    return "\n\n".join(x for x in parts if x)[:4900]


def covers(video: str, until: float = 0.0, n: int = 3) -> list[str]:
    """Kapak adaylari: zirveden ONCEKI (surprizi bozmayan) en net kareler, birbirinden ayri."""
    from studio import kapak
    v = Path(video)
    return kapak.candidates(v, v.parent, until, n)


def prepare(cid: str, result: dict, n: int = 1) -> dict:
    """Hazir Shorts -> yayin paketi (yuklemez). Yeni paket eskisinin onayini gecersiz kilar."""
    import onay
    import proje
    from studio import gunluk, konu_uyum
    s = next(x for x in result["shorts"] if int(x["n"]) == int(n))
    d = proje.get(cid)
    lang = gunluk.language(d)
    sub = konu_uyum.subject((result.get("topic") or {}).get("label") or d.get("topic", ""))
    src = (s.get("sources") or [{}])[0]
    game = bool(set(sub["words"]) & set(konu_uyum.LONG))
    w = _write(s, sub, lang)
    cs = covers(s["file"], float((s.get("gunluk") or {}).get("peak_out") or 0))
    p = {"v": 1, "channel_id": cid, "channel": d.get("title", ""), "file": s["file"], "n": int(n), "folder": result.get("folder", ""), "duration": s.get("duration"),
         "title": yk._clean(s["title"], 100), "text": w["text"], "credit": credit(src, lang), "hashtags": _hashtags(sub, w["tags"], lang), "lang": lang,
         "tags": [sub["name"], *[t.strip("#") for t in _hashtags(sub, w["tags"], lang)[1:]]], "privacy": "public", "category": "20" if game else "24",
         "kids": False if set(sub["words"]) & MATURE else d.get("kids"), "synthetic": False if game else d.get("synthetic"),
         "paid": None if re.search(r"(?i)sponsor|#ad\b|reklam|paid promotion|iş ?birliği", src.get("title", "")) else False,
         "covers": cs, "cover": cs[0] if cs else s.get("cover", ""), "block": "", "state": "onizleme", "created": time.strftime("%Y-%m-%d %H:%M"), "t0": time.time(), "asked": "", "id": "", "url": ""}
    p["description"] = compose(p)
    p["block"] = s.get("rights_note") or yk._rights_block(s)
    p["warn"] = warnings(p, s)
    with _lock:
        if (onay._pending or {}).get("tool") == "yt_yayin":
            onay._pending = None
    log.info("yayin paketi hazir: %s", Path(p["file"]).name)
    return _save(p)


def warnings(p: dict, s: dict) -> list[str]:
    out = []
    if re.search(r"(?i)saldır|silah|kan\b|öldür|vur|patla|attack|kill|shoot", f"{s.get('result', '')} {s.get('reason', '')}"):
        out.append("Şiddet içeren oyun sahnesi: yaş sınırı API ile ayarlanamıyor, gerekiyorsa YouTube Studio'dan ekle.")
    if p.get("credit"):
        out.append("CC BY lisansı yükleyenin katkısını kapsar; oyunun görüntü hakkı yapımcısındadır.")
    return out


SPAM = {"kesfet", "kesfetteyiz", "fyp", "foryou", "viral", "trend", "trending", "shorts", "youtube", "abone", "takip"}      # alakasiz/genel etiketler
QUESTIONS = {"kids": "Bu video çocuklara özel mi?", "synthetic": "Videoda gerçekmiş gibi görünen yapay ya da değiştirilmiş içerik var mı?",
             "paid": "Bu videoda ücretli tanıtım ya da sponsorluk var mı?"}


def question(p: dict) -> str:
    """Emin olunmayan ilk zorunlu beyan sorusu ('' = hepsi belli)."""
    return next((q for k, q in QUESTIONS.items() if p.get(k) is None), "")


# ---------------------------------------------------------------- gosterim / onay ekrani
def _open_ui() -> None:
    try:
        if UI_OPEN:
            UI_OPEN()
        else:
            from studio import voice
            voice._open_ui()
    except Exception:  # noqa: BLE001
        log.info("studio penceresi acilamadi")


def _notify(msg: str) -> None:
    from studio.pipeline import STUDIO
    STUDIO.notify(msg)


def _yn(v) -> str:
    return "sorulacak" if v is None else "evet" if v else "hayır"


def summary(p: dict) -> str:
    """Onay ekraninin metni (sesli cevapta da kullanilir)."""
    return (f"Hedef kanal: {p['channel']}. Başlık: {p['title']}. Görünürlük: {yk._priv(p['privacy'])}. Açıklama: {p['text']} "
            f"{'Kaynak kredisi eklendi. ' if p['credit'] else ''}Etiketler: {' '.join(p['hashtags'])}. Çocuklara özel: {_yn(p['kids'])}; yapay içerik: {_yn(p['synthetic'])}; "
            f"ücretli tanıtım: {_yn(p['paid'])}.")


def ask_text(p: dict) -> str:
    if p["privacy"] == "public":
        return f"Video hazır. Bu başlık ve açıklamayla {p['channel']} kanalında herkese açık yayınlayayım mı?"
    return f"Video hazır. Bu başlık ve açıklamayla {p['channel']} kanalına {yk._priv(p['privacy'])} olarak yükleyeyim mi?"


def show(p: dict, speak: bool = False) -> str:
    """Onay ekranini gosterir ve onayi TAM gosterilen pakete baglar. Yukleme BASLATMAZ."""
    import onay
    import proje
    if p.get("channel_id") != proje.active():
        return wrong_channel(p)
    if locked(p):
        return status_text(p)
    if p.get("block"):
        return f"Bu videoyu yüklemiyorum: {p['block']}."
    bad = yk.check_video_file(p["file"])
    if bad:
        return bad
    p = _save({**p, "state": "onay", "asked": fp(p)})
    VER["show"] += 1
    _open_ui()
    q = question(p)
    if q:
        return f"Onay ekranını açtım. Önce bir beyan sorusu var, kullanıcıya sor: {q} (Cevabı yt_yayin edit ile kaydet.)"
    onay.request("yt_yayin", {"action": "publish", "fp": p["asked"]}, ask_text(p))
    msg = ask_text(p)
    if speak:
        _notify(f"{msg}")
    return (f"ONAY EKRANI AÇIK, YÜKLEME BAŞLAMADI. {summary(p)} Kullanıcıya aynen sor: \"{msg}\" "
            "('Onaylıyorum, yayınla' derse yt_yayin publish, 'özel yükle' derse yt_yayin private; 'beğendim/güzel/tamam' onay DEĞİLDİR, bekle.)")


def watched(cid: str, file: str) -> None:
    """Onizleme bir kez bitti (Studio oynatici ya da 'videoyu aç' suresi doldu): onay ekrani + sesli soru. Paket basina bir kez."""
    import proje
    with _lock:
        p = load(cid)
        if p.get("state") != "onizleme" or p.get("file") != file or proje.active() != cid:
            return
        wait = READY_WAIT - (time.time() - float(p.get("t0") or 0))
        if wait > 0:
            _later(wait, cid, file)
            return
        r = show(p, speak=True)
    if "Önce bir beyan sorusu" in r:
        _notify("Video hazır. Yayından önce bir soru: " + question(p))


def _later(sec: float, cid: str, file: str) -> None:
    t = threading.Timer(sec, watched, (cid, file))
    t.daemon = True
    t.start()


def open_video(p: dict) -> str:
    import os
    if not Path(p["file"]).is_file():
        return "Video dosyası bulunamadı."
    _open_ui()
    try:
        from studio.pipeline import STUDIO
        STUDIO.ui_mode, STUDIO.bes_sel = "bes", p["n"]
        STUDIO._bump()
        if not os.environ.get("JARVIS_NO_STARTFILE"):
            os.startfile(p["file"])  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        log.info("video acilamadi")
    if p.get("state") == "onizleme":
        _later(float(p.get("duration") or 10) + 3, p["channel_id"], p["file"])
    return f"'{p['title']}' videosunu açtım ({float(p.get('duration') or 0):.0f} sn). İzledikten sonra yayın bilgilerini gösterip soracağım."


def wrong_channel(p: dict) -> str:
    """Kanal degisti: yukleme yok; yeni hedef ve videonun asil kanali gosterilir."""
    import onay
    import proje
    with _lock:
        if (onay._pending or {}).get("tool") == "yt_yayin":
            onay._pending = None
        if p.get("channel_id") and p.get("state") == "onay":
            _save({**p, "asked": "", "state": "onizleme"})
        VER["show"] += 1
    now, own = proje.title(proje.active()), p.get("channel") or "başka"
    q = current()
    extra = f" {now} için hazır video: '{q['title']}'." if q else f" {now} için hazır video yok."
    return f"YÜKLEMEDİM: aktif kanal artık {now}, bu video ise {own} kanalı için hazırlandı. Yeni hedef {now}.{extra} {own} için yayınlamak istersen önce o kanala geç; bilgileri yeniden gösteririm."


# ---------------------------------------------------------------- duyulan onay
_PUB = re.compile(r"\b(onayliyorum|onayladim|onayla|onay veriyorum|evet)\b.{0,40}?\byayinla(yabilirsin|yalim|r misin)?\b")
_PRV = re.compile(r"\bozel(e| olarak)?\b.{0,20}?\byukle(yebilirsin|yelim|r misin)?\b")
_NEG = re.compile(r"\b(yayinlama\w*|yukleme\w*|hayir|dur|durun|iptal|vazgec\w*|bekle\w*|onaylamiyorum|henuz|sakin|degil|istemiyorum|yapma)\b")


def decision(heard: str) -> str:
    """Kullanicinin onay ekranindan SONRA duyulan sozunden karar: 'public' / 'private' / ''. Son acik soz gecerli; yaninda/sonrasinda olumsuzluk varsa karar yok."""
    from studio import konu_uyum
    t = konu_uyum.norm(heard)
    best = None
    for kind, rx in (("public", _PUB), ("private", _PRV)):
        for m in rx.finditer(t):
            if best is None or m.end() > best[0]:
                best = (m.end(), m.start(), kind)
    if not best or _NEG.search(t[best[0]:]) or _NEG.search(t[max(0, best[1] - 20):best[0]]):
        return ""
    return best[2]


NOT_HEARD = ("Kullanıcının açık onayını duymadım; HİÇBİR ŞEY YÜKLENMEDİ, onay ekranında bekliyorum. 'Beğendim' ya da 'tamam' onay sayılmaz: "
             "herkese açık için 'Onaylıyorum, yayınla', özel için 'Özel yükle' demesi gerekir. Bunu kısaca söyle ve bekle.")


# ---------------------------------------------------------------- yukleme
def start(p: dict, privacy: str, shown: str) -> str:
    """Onaylanan paketi yukler (arka planda). shown: kullaniciya gosterilen parmak izi."""
    import proje
    if p.get("channel_id") != proje.active():
        return wrong_channel(p)
    if not shown or p.get("asked") != shown:
        return "Onay gösterilen pakete ait değil; yükleme yapılmadı. " + show(p)
    if fp(p) != shown:
        return "Video ya da bilgiler onay ekranından sonra değişmiş; yükleme YAPILMADI. Güncel hali: " + show(p)
    if question(p):
        return "Önce beyan sorusu cevaplanmalı: " + question(p)
    if p.get("block"):
        return f"Bu videoyu yüklemiyorum: {p['block']}."
    err = yk._need("yukleme" if privacy == "private" else "tam")
    if err:
        return err
    if proje.owner(p["file"]) not in ("", p["channel_id"]):
        return "Bu dosya başka bir kanal projesine ait; yüklemedim."
    with _lock:
        if busy(load(p["channel_id"])):
            return "Bu video zaten yükleniyor."
        p = _save({**p, "state": "yukleniyor", "want": privacy, "shown": shown, "note": "", "approved": time.strftime("%Y-%m-%d %H:%M")})
        t = threading.Thread(target=_work, args=(p, privacy), daemon=True, name="yt-yayin")
        _threads[:] = [x for x in _threads if x.is_alive()] + [t]
    t.start()
    return f"Onayını aldım; '{p['title']}' {p['channel']} kanalına {'yükleniyor, sonra herkese açılacak' if privacy == 'public' else 'özel olarak yükleniyor'}. Bitince bağlantıyı söyleyeceğim."


def wait(timeout: float = 60) -> None:
    """Testler icin: yukleme ve sonrasinda acilan denetim is parcaciklari bitene kadar bekler."""
    end = time.monotonic() + timeout
    while time.monotonic() < end and any(t.is_alive() for t in _threads):
        for t in list(_threads):
            t.join(0.2)


def busy(p: dict) -> bool:
    """Bu paket gercekten (bu oturumda) yukleniyor mu? Yarida kalan 'yukleniyor' kaydi yuklenmiyor demektir."""
    return p.get("state") == "yukleniyor" and any(t.is_alive() for t in _threads)


def locked(p: dict) -> bool:
    return busy(p) or p.get("state") in ("isleniyor", "yayinda", "ozel")


def _work(p: dict, privacy: str) -> None:
    try:
        with yk.on_channel(p["channel_id"]):            # kullanici bu sirada kanal degistirse bile hedef sabit
            msg = _upload(p, privacy)
    except Exception as exc:  # noqa: BLE001
        log.exception("yayin isi basarisiz")
        msg = _set(p, "sorun", f"Yükleme tamamlanamadı ({type(exc).__name__}); tekrar dersen önce YouTube'daki durumu kontrol ederim.")
    _notify(msg)


def _merge(p: dict, **kw) -> bool:
    """Suren yuklemenin durumunu pakete yazar; bu arada YENI paket hazirlandiysa ona dokunmaz."""
    with _lock:
        cur = load(p["channel_id"])
        if cur.get("file") != p["file"] or cur.get("shown") != p.get("shown"):
            return False
        _save({**cur, **kw})
        return True


def _set(p: dict, state: str, note: str, **kw) -> str:
    _merge(p, state=state, note=note, **kw)
    return note


def _meta(p: dict) -> dict:
    return {"categoryId": p["category"], "defaultLanguage": p["lang"], "kids": bool(p["kids"]), "synthetic": bool(p["synthetic"]), "paid": bool(p["paid"])}


def _upload(p: dict, privacy: str) -> str:
    import proje
    ch = yk.channel(refresh=True)                       # jetonun GERCEKTEN bu kanala ait oldugu o an dogrulanir
    if ch.get("error") or ch.get("id") != p["channel_id"]:
        return _set(p, "sorun", "Hedef kanal doğrulanamadı, yüklemedim: " + (ch.get("error") or f"bağlantı '{ch.get('title')}' kanalına ait"))
    if fp(p) != p["shown"]:
        return _set(p, "onizleme", "Dosya yükleme başlamadan değişti; yüklemedim. Güncel hali yeniden göstereceğim.", asked="")
    r = yk.upload_private(p["file"], p["title"], p["description"], p["tags"], extra=_meta(p))
    if r.get("error"):
        return _set(p, "sorun", "Yükleme olmadı: " + r["error"])
    vid, url = r["id"], f"https://youtube.com/shorts/{r['id']}"
    _merge(p, id=vid, url=url)
    proje.record_upload(p["channel_id"], p["file"], vid, p["title"], "private")          # kimlik hemen kayda girer: sonraki adim kesilse de bilinir
    v = read(vid)
    if v.get("error"):
        return _finish(p, vid, url, {}, privacy, f"Yüklendi ama YouTube'dan geri okuyamadım ({v['error']}). Durumu bilinmiyor: {url}")
    if v["channel"] != p["channel_id"]:
        return _finish(p, vid, url, v, privacy, f"DİKKAT: video beklenmeyen bir kanala düştü ({v['channel']}); özel bıraktım, herkese açmadım: {url}", state="sorun")
    err = ""
    if v.get("privacy") != privacy and v.get("status") not in ("rejected", "failed") and not (r.get("already") and privacy == "private"):      # zaten yayindaki video 'ozel yukle' ile sessizce gizlenmez
        err = apply_privacy(vid, privacy)
        v2 = read(vid, want=privacy)
        v = v2 if not v2.get("error") else v
    return _finish(p, vid, url, v, privacy, err=err, already=bool(r.get("already")), note=r.get("note", ""))


def read(vid: str, want: str = "", tries: int = 5) -> dict:
    """Videonun GERCEK durumu: kanal, baslik, gorunurluk, yukleme/isleme durumu, red nedeni. Yeni video listeye gec dusebilir: kisa tekrar."""
    last: dict = {"error": "YouTube videoyu henüz göstermiyor"}
    for k in range(tries):
        r = yk._get("videos", {"part": "snippet,status,processingDetails", "id": vid})
        it = (r.get("items") or [None])[0]
        if r.get("error"):
            last = {"error": r["error"]}
        elif it:
            s, d = it.get("status") or {}, it.get("processingDetails") or {}
            last = {"id": vid, "channel": (it.get("snippet") or {}).get("channelId", ""), "title": (it.get("snippet") or {}).get("title", ""), "privacy": s.get("privacyStatus"),
                    "status": s.get("uploadStatus"), "processing": d.get("processingStatus"), "reason": s.get("rejectionReason") or s.get("failureReason") or d.get("processingFailureReason") or "",
                    "kids": s.get("selfDeclaredMadeForKids")}
            if not want or last["privacy"] == want:
                return last
        if k < tries - 1:
            time.sleep(yk.RETRY_BASE * 2)
    return last


def apply_privacy(vid: str, privacy: str) -> str:
    """Gorunurlugu degistirir (yalniz kendi kanalindaki video). Hata metni ya da ''."""
    import yt_yonet
    it, err = yt_yonet.resolve(vid)
    if err:
        return err
    st = {k: it["status"][k] for k in yt_yonet.STAT if k in (it.get("status") or {})}
    _r, err = yt_yonet._send("PUT", "videos", {"part": "status"}, {"id": vid, "status": {**st, "privacyStatus": privacy}})
    return err


def _finish(p: dict, vid: str, url: str, v: dict, want: str, text: str = "", err: str = "", state: str = "", already: bool = False, note: str = "") -> str:
    import proje
    real = v.get("privacy")
    busy = v.get("processing") == "processing" or v.get("status") == "uploaded"
    if not text:
        head = "Bu dosya zaten yüklüydü, ikinci kez yüklemedim. " if already else ""
        if v.get("status") in ("rejected", "failed"):
            state, text = "sorun", f"{head}YouTube videoyu kabul etmedi ({v.get('reason') or v['status']}). {url}"
        elif real != want:
            state, text = "sorun", (f"{head}YouTube'a yüklendi ama istenen görünürlük ({yk._priv(want)}) uygulanamadı. Gerçek durum: {yk._priv(real)}. "
                                    + (f"Neden: {err} " if err else "") + url)
        elif busy:
            state, text = "isleniyor", f"{head}YouTube'a yüklendi, işleniyor. Görünürlük doğrulandı: {yk._priv(real)}. {url}"
        else:
            state = "yayinda" if real == "public" else "ozel"
            text = f"{head}{p['channel']} kanalında {'yayınlandı' if real == 'public' else 'yüklendi'}. Görünürlük doğrulandı: {yk._priv(real)}. {url}"
        text += (" " + note) if note else ""
    proje.record_upload(p["channel_id"], p["file"], vid, p["title"], real or "", url=url, processing=v.get("processing") or v.get("status") or "", wanted=want)
    _set(p, state or "sorun", text, id=vid, url=url, real=real, verified=time.strftime("%Y-%m-%d %H:%M"))
    if v and v.get("status") not in ("rejected", "failed") and v.get("channel") == p["channel_id"]:
        t = threading.Thread(target=_after, args=(p, vid, url, want), daemon=True, name="yt-yayin-isleme")
        _threads.append(t)
        t.start()
    return text


def _after(p: dict, vid: str, url: str, want: str) -> None:
    """Isleme bitince: kapak (Shorts'ta ancak o zaman) + son durum. Yalniz haber degerinde bir sey olursa konusur."""
    try:
        with yk.on_channel(p["channel_id"]):
            v: dict = {}
            was_busy = load(p["channel_id"]).get("state") == "isleniyor"
            for _k in range(POLL_MAX):
                v = read(vid, tries=1)
                if v.get("processing") in ("succeeded", "failed", "terminated") or v.get("status") in ("processed", "rejected", "failed"):
                    break
                time.sleep(POLL_S)
            done = v.get("processing") == "succeeded" or v.get("status") == "processed"
            cov = ""
            if done and p.get("cover"):
                cov = set_cover(vid, p["cover"])
            import proje
            proje.record_upload(p["channel_id"], p["file"], vid, p["title"], v.get("privacy") or "", url=url, processing=v.get("processing") or v.get("status") or "", wanted=want,
                                cover="uygulandı" if done and p.get("cover") and not cov else cov or "")
            cur = load(p["channel_id"])
            if cur.get("id") != vid:
                return                                  # bu arada yeni paket hazirlandi: onun durumuna dokunma
            if v.get("status") in ("rejected", "failed") or v.get("processing") in ("failed", "terminated"):
                _notify(_set(p, "sorun", f"YouTube videoyu işleyemedi ya da reddetti ({v.get('reason') or v.get('status')}). {url}"))
            elif v.get("privacy") and v["privacy"] != want:
                _notify(_set(p, "sorun", f"Görünürlük şu an {yk._priv(v['privacy'])} (istenen: {yk._priv(want)}). {url}", real=v["privacy"]))
            elif done:
                note = f"İşleme bitti, {p['channel']} kanalında {yk._priv(want)}. {url}" + (f" Kapak uygulanamadı: {cov}" if cov else " Kapak uygulandı." if p.get("cover") else "")
                _set(p, "yayinda" if want == "public" else "ozel", note, real=want)
                if was_busy or cov:
                    _notify(note)
    except Exception:  # noqa: BLE001
        log.exception("isleme sonrasi denetim")


def set_cover(vid: str, image: str) -> str:
    """thumbnails.set. Hata metni ya da ''."""
    import yt_yonet
    img = yt_yonet._image(image)
    if not img:
        return "kapak görseli okunamadı"
    _r, err = yt_yonet._send("POST", "thumbnails/set", {"videoId": vid, "uploadType": "media"}, raw=img, ctype="image/jpeg", base="https://www.googleapis.com/upload/youtube/v3/")
    return err


def status_text(p: dict) -> str:
    if not p:
        return "Yayına hazır video yok. 'Bu kanala bugün yeni bir video üret' dersen hazırlarım."
    st = p.get("state")
    if st in ("isleniyor", "yayinda", "ozel", "sorun") and p.get("note"):
        return p["note"]
    if st == "yukleniyor":
        if busy(p):
            return f"'{p['title']}' {p['channel']} kanalına yükleniyor."
        return f"'{p['title']}' yüklemesi yarıda kalmış. 'Yayın ekranını aç' dersen yeniden onayını alır, önce YouTube'daki yarım yüklemeyi kontrol ederim (iki kez yüklenmez)."
    if st == "onay":
        return f"Onay ekranında bekliyor, yüklenmedi. {summary(p)}"
    return f"Önizleme hazır, yüklenmedi: '{p['title']}' ({p['channel']})."


# ---------------------------------------------------------------- duzenleme
def edit(p: dict, title: str = "", description: str = "", hashtags: str = "", privacy: str = "", kids=None, synthetic=None, paid=None, cover: int = 0) -> tuple[dict, str]:
    """(yeni paket, hata). Onay dusurulur; cagiran guncel ekrani yeniden gosterir."""
    from studio import konu_uyum
    import proje
    q = dict(p)
    if title:
        t = yk._clean(title, 100)
        if not t:
            return p, "Başlık boş olamaz."
        q["title"] = t
    if description:
        q["text"] = re.sub(r"[<>]", "", description).strip()[:3500]
    if hashtags:
        sub = konu_uyum.subject(proje.get(p["channel_id"]).get("topic", "")) or {}
        q["hashtags"] = _hashtags(sub, re.split(r"[\s,#]+", hashtags), p["lang"]) if sub.get("words") else ["#Shorts"]
        q["tags"] = [x.strip("#") for x in q["hashtags"][1:]]
    if privacy:
        if privacy not in ("public", "unlisted", "private"):
            return p, "Görünürlük public, unlisted ya da private olmalı."
        q["privacy"] = privacy
    for k, v in (("kids", kids), ("synthetic", synthetic), ("paid", paid)):
        if v is not None:
            q[k] = bool(v)
            if k != "paid":
                proje.update(p["channel_id"], **{k: bool(v)})      # kanal icin hatirlanir; ucretli tanitim video basina
    if cover:
        if not 1 <= int(cover) <= len(p.get("covers") or []):
            return p, f"Kapak adayı 1-{len(p.get('covers') or [])} arası."
        q["cover"] = p["covers"][int(cover) - 1]
    q["description"] = compose(q)
    if q == p:
        return p, "Ne değişsin: başlık, açıklama, etiketler, görünürlük, kapak ya da beyan?"
    q.update(asked="", state="onizleme")
    return _save(q), ""


# ---------------------------------------------------------------- sesli arac
def tool(action: str = "status", title: str = "", description: str = "", hashtags: str = "", privacy: str = "", kids=None, synthetic=None, paid=None, cover: int = 0,
         fp: str = "", decision: str = "", confirmed: bool = False, **_) -> str:
    import onay
    import proje
    p = current()
    if confirmed:                                           # yalniz onay.confirm (duyulan soz) ya da dugme: args modelden gelmez
        q = load_by_fp(fp) or p
        return start(q, "private" if decision == "private" else q.get("privacy", "public"), fp)
    a = (action or "status").lower()
    pend = onay._pending if (onay._pending or {}).get("tool") == "yt_yayin" else None
    if a in ("publish", "private"):
        if pend:
            return onay.confirm(True)                       # ne onaylandigini model degil, duyulan soz belirler
        if not p:
            return status_text(p)
        if locked(p):
            return status_text(p)
        return "Önce güncel bilgiler gösterilmeli. " + show(p)
    if not p:
        return status_text(p)
    if a == "open":
        return open_video(p)
    if a in ("like", "screen"):
        if pend and p.get("state") == "onay" and p.get("asked") == pend["args"].get("fp") and _same(p):
            VER["show"] += 1
            _open_ui()
            return f"Onay ekranında bekliyorum, HİÇBİR ŞEY YÜKLENMEDİ. Kullanıcıya sor: \"{ask_text(p)}\" ('Onaylıyorum, yayınla' ya da 'Özel yükle' demesini bekle.)"
        return show(p)
    if a == "edit":
        if locked(p) or p.get("id"):
            return "Bu video yüklendi; YouTube'daki başlığı için yt_video_yonet kullan."
        q, err = edit(p, title, description, hashtags, privacy, kids, synthetic, paid, cover)
        return err or ("Güncelledim. " + show(q))
    if a == "cancel":
        if pend:
            onay._pending = None
        if p.get("state") == "onay":
            _save({**p, "state": "onizleme", "asked": ""})
        return "Yayını iptal ettim; hiçbir şey yüklenmedi, video projede duruyor."
    return status_text(p)


def _same(p: dict) -> bool:
    return fp(p) == p.get("asked")


def asked_package(args: dict) -> dict:
    """Bekleyen onayin paketi (kanal degisse de)."""
    return load_by_fp(str((args or {}).get("fp") or "")) or {}


def load_by_fp(mark: str) -> Optional[dict]:
    """Onayin ait oldugu paket (hangi projede olursa olsun)."""
    import proje
    for cid in proje._index()["order"]:
        p = load(cid)
        if mark and p.get("asked") == mark:
            return p
    return None


def click(kind: str, shown: str) -> str:
    """Onay ekranindaki dugme (kullanicinin kendi tiklamasi). shown: ekranda GORUNEN paketin parmak izi."""
    import onay
    p = load_by_fp(shown)
    if not p:
        return "Ekrandaki bilgiler güncel değil; yenisini gösterdim." if current() and show(current()) else "Yayınlanacak paket yok."
    with _lock:
        if (onay._pending or {}).get("tool") == "yt_yayin":
            onay._pending = None
    return start(p, "private" if kind == "private" else p["privacy"], shown)


DECLARATIONS = [
    {"name": "yt_yayin", "description": "Hazır (günün) videosunu YouTube'a yayınlama akışı. open: 'videoyu aç/izle'; like: 'beğendim', 'güzel olmuş', 'yayın ekranını aç' (YÜKLEMEZ, onay ekranı); "
     "publish: YALNIZ 'onaylıyorum, yayınla'; private: YALNIZ 'özel yükle'; edit: başlık/açıklama/etiket/görünürlük/kapak/beyan değişikliği (sonra güncel ekran gösterilir); "
     "status: 'yüklendi mi, ne durumda'; cancel: vazgeç. Yayın/yüklemeyi kendiliğinden ASLA çağırma.",
     "parameters": {"type": "OBJECT", "properties": {
         "action": {"type": "STRING", "enum": ["open", "like", "publish", "private", "edit", "status", "cancel"]}, "title": {"type": "STRING"}, "description": {"type": "STRING"},
         "hashtags": {"type": "STRING"}, "privacy": {"type": "STRING", "enum": ["public", "unlisted", "private"]}, "kids": {"type": "BOOLEAN", "description": "çocuklara özel mi"},
         "synthetic": {"type": "BOOLEAN"}, "paid": {"type": "BOOLEAN", "description": "ücretli tanıtım"}, "cover": {"type": "INTEGER", "description": "kapak adayı 1-3"}}, "required": ["action"]}},
]
HANDLERS = {"yt_yayin": tool}
