"""Kanal projeleri: her YouTube kanali = ayri yerel proje klasoru. Anahtar SABIT kanal kimligidir (UC...); ad ve @ad degisebilir.

Konum: Videolar\\JARVIS Kanallar\\<kanal kimligi>\\
  proje.json   ad, konu, dil, hedef kitle, baglanan eski paketler
  isler.json   uretim isleri (durum, klasor, baslangic) -- yarim kalan is buradan bilinir
  gorseller\\   profil / banner / kapak    kaynaklar\\  cekimler    arastirma\\  referans + guclu anlar (zaman damgali)
  senaryolar\\  metinler                    uretim\\     taslak paketleri ve MP4'ler
  gecmis\\      yuklemeler.json (YouTube kimlikleri), envanter.json (son basarili senkron)
Google erisim bilgileri BURADA DEGIL: yt_kanal.py'nin DPAPI sifreli deposunda.
Var olan dosyalar tasinmaz/silinmez: kanal bagi dogrulananlar (ya da kullanicinin soyledikleri) proje.json'a baglanti olarak yazilir.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.proje")

SUB = ("gorseller", "kaynaklar", "arastirma", "senaryolar", "uretim", "gecmis")
VIDEO = (".mp4", ".mov", ".webm", ".mkv")
OTURUM = f"{os.getpid()}-{int(time.time())}"          # 'suruyor' isi bu oturumdan degilse yarim kalmistir
_lock = threading.RLock()
_tl = threading.local()


# ---------------------------------------------------------------- yollar / json
def root() -> Path:
    e = os.environ.get("JARVIS_PROJE_DIR")
    if e:
        return Path(e)
    import yt_kanal as yk
    st = yk._store()
    if st != yk.APP_DIR / "youtube_kanal.dpapi":          # test/ayri depo: gercek projelere yazma
        return st.parent / "JARVIS Kanallar"
    return Path.home() / "Videos" / "JARVIS Kanallar"


def valid(cid: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{2,40}", cid or ""))


def folder(cid: str) -> Path:
    if not valid(cid):
        raise ValueError("kanal kimliği geçersiz")
    return root() / cid


def sub(cid: str, name: str) -> Path:
    p = folder(cid) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def _rd(p: Path, default):
    import saglamlik
    d = saglamlik.oku_json(p, default)
    return d if isinstance(d, type(default)) else default


def _wr(p: Path, d) -> None:
    import saglamlik
    p.parent.mkdir(parents=True, exist_ok=True)
    saglamlik.yaz_json(p, d)


# ---------------------------------------------------------------- proje listesi
def _index() -> dict:
    return {"active": "", "order": [], **_rd(root() / "projeler.json", {})}


def get(cid: str) -> dict:
    return _rd(folder(cid) / "proje.json", {}) if valid(cid) else {}


def update(cid: str, **kw) -> dict:
    with _lock:
        d = {**get(cid), **{k: v for k, v in kw.items() if v is not None}}
        _wr(folder(cid) / "proje.json", d)
    return d


def ensure(ch: dict) -> dict:
    """Kanal bilgisi -> proje (yoksa olusturur; ad/@ad degistiyse gunceller, klasor ayni kalir)."""
    cid = ch["id"]
    with _lock:
        for n in SUB:
            sub(cid, n)
        old = get(cid)
        d = update(cid, id=cid, title=ch.get("title") or old.get("title", ""), handle=ch.get("handle") or old.get("handle", ""),
                   description=ch.get("description", old.get("description", "")), avatar=ch.get("avatar") or old.get("avatar", ""),
                   created=old.get("created") or time.strftime("%Y-%m-%d %H:%M"))
        ix = _index()
        if cid not in ix["order"]:
            ix["order"].append(cid)
            _wr(root() / "projeler.json", ix)
    return d


def sync() -> None:
    """Bagli hesaplarin projelerini olusturur (ag yok)."""
    import yt_kanal as yk
    raw = yk._read()
    for cid, a in raw["accounts"].items():
        if cid and valid(cid) and a.get("channel"):
            c, old = a["channel"], get(cid)
            if not old or old.get("title") != c.get("title") or old.get("handle") != c.get("handle") or (c.get("avatar") and old.get("avatar") != c.get("avatar")):
                ensure(c)
                adopt(cid)


def connected(ch: dict) -> None:
    """Yeni kanal baglandi: proje acilir ve aktif olur."""
    ensure(ch)
    adopt(ch["id"])
    _set_active(ch["id"])


def all_projects() -> list[dict]:
    try:
        sync()
    except Exception as exc:  # noqa: BLE001
        log.info("proje eslenemedi: %s", type(exc).__name__)
    import yt_kanal as yk
    con = {a["id"]: a for a in yk.accounts()}
    out = []
    for cid in _index()["order"]:
        d = get(cid)
        if d:
            out.append({**d, "connected": bool((con.get(cid) or {}).get("connected"))})
    return out


def active() -> str:
    """Aktif proje kimligi ('' = yok). Gercek: YouTube deposundaki aktif kanal."""
    import yt_kanal as yk
    a = yk.active_id() or _index()["active"]
    if not a or not valid(a):
        return ""
    if not get(a):
        sync()
    return a if get(a) else ""


def title(cid: str) -> str:
    return get(cid).get("title") or cid or "bilinmeyen kanal"


def _set_active(cid: str) -> None:
    import yt_kanal as yk
    with _lock:
        ix = _index()
        ix["active"] = cid
        _wr(root() / "projeler.json", ix)
        if yk.active_id() != cid:
            yk.set_active(cid)                       # hesabi bagli degilse YouTube islemleri 'bagli degil' der: baska kanala gidemez
    import sys
    m = sys.modules.get("studio.pipeline")
    if m is not None and m.STUDIO.pid != cid:
        m.STUDIO.project_changed(cid)


def _norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return re.sub(r"[^a-z0-9]+", "", s)


_ORD = {"ilk": 1, "birinci": 1, "ikinci": 2, "ucuncu": 3, "dorduncu": 4, "besinci": 5, "son": -1}


def find(name: str = "", number: int = 0):
    """(proje, hata). Sira, ad ya da @ad; belirsizse kisa soru."""
    ps = all_projects()
    if not ps:
        return None, "Henüz bağlı bir kanal projesi yok; önce kanalını bağlayalım."
    n, words = int(number or 0), [w for w in re.split(r"\W+", (name or "").lower()) if w]
    if not n:
        for w in words:
            n = n or _ORD.get(_norm(w), 0)
    q = _norm(re.sub(r"['’]\w+", "", name or ""))
    hits = [p for p in ps if q and (q in (_norm(p["title"]), _norm(p.get("handle", "")), p["id"].lower()))]
    if not hits and q:
        hits = [p for p in ps if len(q) >= 3 and (q in _norm(p["title"]) or q in _norm(p.get("handle", "")))]
    if len(hits) == 1:
        return hits[0], ""
    if len(hits) > 1:
        return None, "Hangisi: " + " mi, ".join(p["title"] for p in hits) + " mi?"
    if n:
        i = len(ps) if n == -1 else n
        if 1 <= i <= len(ps):
            return ps[i - 1], ""
        return None, f"{len(ps)} kanal projen var ({', '.join(p['title'] for p in ps)}); {i}. yok. Yeni kanal için 'kanal bağla' de."
    return None, "Hangi kanal? Projelerin: " + ", ".join(p["title"] for p in ps) + "."


def switch(cid: str) -> str:
    _set_active(cid)
    p = next((x for x in all_projects() if x["id"] == cid), {})
    return f"Şu an {title(cid)} için çalışıyoruz." + ("" if p.get("connected") else " (Bu kanalın YouTube bağlantısı yok; dosyalarına bakabilirim ama YouTube işlemi yapamam.)")


# ---------------------------------------------------------------- is baglama (uretim baslangicindaki kanal)
class bound:
    """Bu is parcaciginda uretilen her sey verilen projeye yazilir (kullanici o sirada baska kanala gecse bile)."""

    def __init__(self, cid: str):
        self.cid = cid

    def __enter__(self):
        self.old = getattr(_tl, "cid", None)
        _tl.cid = self.cid
        return self

    def __exit__(self, *_a):
        _tl.cid = self.old
        return False


def job_pid() -> str:
    return getattr(_tl, "cid", None) or ""


def output_root() -> Optional[Path]:
    """Bagli bir is varsa o projenin uretim klasoru; yoksa None (eski Masaustu klasoru)."""
    c = job_pid()
    return sub(c, "uretim") if c and get(c) else None


def jobs(cid: str) -> list[dict]:
    out = _rd(folder(cid) / "isler.json", [])
    for j in out:
        if j.get("state") == "sürüyor" and j.get("session") != OTURUM:
            j["state"] = "yarım kaldı"
    return out


def job_start(cid: str, what: str, detail: str = "") -> str:
    jid = f"{time.strftime('%Y%m%d%H%M%S')}-{time.time_ns() // 1000 % 100000}"
    with _lock:
        js = jobs(cid)[-40:]
        js.append({"id": jid, "what": what, "detail": detail[:200], "state": "sürüyor", "session": OTURUM,
                   "start": time.strftime("%Y-%m-%d %H:%M"), "stage": "", "folder": ""})
        _wr(folder(cid) / "isler.json", js)
    return jid


def job_set(cid: str, jid: str, **kw) -> None:
    with _lock:
        js = jobs(cid)
        for j in js:
            if j["id"] == jid:
                j.update(kw)
        _wr(folder(cid) / "isler.json", js)


# ---------------------------------------------------------------- taslaklar
def _pack_json(d: Path) -> dict:
    try:
        j = json.loads((d / "bes_shorts.json").read_text(encoding="utf-8"))
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _pack(d: Path) -> Optional[dict]:
    """Bir klasor -> taslak paketi {'folder','title','created','drafts':[{n,title,file,cover}]}"""
    j = _pack_json(d)
    drafts = []
    for s in j.get("shorts") or []:
        f = Path(s.get("file") or "")
        f = f if f.is_file() else d / f.name          # klasor tasinmis olabilir
        if f.is_file():
            drafts.append({"n": int(s.get("n", 0)), "title": s.get("title", f.stem), "file": str(f), "cover": s.get("cover", "")})
    if not drafts and not j:
        vids = sorted(x for x in d.glob("*") if x.suffix.lower() in VIDEO and x.is_file())
        drafts = [{"n": i, "title": x.stem if x.stem != "video" else d.name, "file": str(x), "cover": ""} for i, x in enumerate(vids, 1)]
    if not drafts:
        return None
    t = max(Path(x["file"]).stat().st_mtime for x in drafts)
    return {"folder": str(d), "title": (j.get("topic") or {}).get("label") or re.sub(r"^\d{4}-\d\d-\d\d_\d\d-\d\d - ", "", d.name), "t": t,
            "created": dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M"), "drafts": drafts, "group": bool(j), "channel_id": j.get("channel_id", "")}


def packages(cid: str) -> list[dict]:
    """Projenin taslak paketleri (en yeni once): proje klasorundekiler + baglananlar."""
    dirs = [d for d in (folder(cid) / "uretim").glob("*") if d.is_dir()] if (folder(cid) / "uretim").is_dir() else []
    dirs += [Path(x["path"]) for x in get(cid).get("links") or []]
    out = []
    for d in dict.fromkeys(dirs):
        if d.is_dir():
            p = _pack(d)
            if p and p["channel_id"] in ("", cid):
                out.append(p)
    return sorted(out, key=lambda p: -p["t"])


def group(cid: str) -> Optional[dict]:
    """'Ucuncu taslagi ac' icin projenin secili (yoksa en yeni) numarali grubu: bes_shorts.json icerigi."""
    want = get(cid).get("group", "")
    ps = [p for p in packages(cid) if p["group"]]
    ps.sort(key=lambda p: p["folder"] != want)
    for p in ps:
        j = _pack_json(Path(p["folder"]))
        if j.get("shorts"):
            files = {x["n"]: x["file"] for x in p["drafts"]}
            j["shorts"] = [{**s, "file": files[int(s["n"])]} for s in j["shorts"] if int(s.get("n", 0)) in files]
            j["folder"] = p["folder"]
            return j
    return None


def legacy_dirs() -> list[Path]:
    e = os.environ.get("JARVIS_ESKI_TASLAK")             # test: gercek Masaustu'ne bakma
    if e is not None:
        return [Path(x) for x in e.split(os.pathsep) if x]
    from studio import pipeline
    d = pipeline.desktop_dir()
    return [d / "shorts", d / "JARVIS Reels"]


def unbound() -> list[dict]:
    """Hicbir projeye baglanmamis eski paketler (Masaustu\\shorts, JARVIS Reels)."""
    taken = {str(Path(x["path"])) for p in (get(c) for c in _index()["order"]) for x in p.get("links") or []}
    out = []
    for base in legacy_dirs():
        if not base.is_dir():
            continue
        for d in base.iterdir():
            if d.is_dir() and str(d) not in taken:
                p = _pack(d)
                if p:
                    out.append(p)
    return sorted(out, key=lambda p: -p["t"])


def link(cid: str, path: str, how: str) -> None:
    """Eski paketi projeye BAGLAR (dosyalar yerinde kalir)."""
    with _lock:
        ls = [x for x in get(cid).get("links") or [] if x["path"] != str(path)]
        ls.append({"path": str(path), "how": how, "at": time.strftime("%Y-%m-%d %H:%M")})
        update(cid, links=ls)


def adopt(cid: str) -> int:
    """Kanal bagi DOGRULANABILEN eski paketleri baglar: paketteki kanal kimligi ya da yukleme defterindeki dosya ozeti/yolu."""
    n = 0
    led = ledger(cid)
    paths, hashes = {v.get("path") for v in led.values()}, set(led)
    for p in unbound():
        ok = p["channel_id"] == cid
        if not ok and led:
            ok = any(x["file"] in paths or file_hash(x["file"]) in hashes for x in p["drafts"])
        if ok:
            link(cid, p["folder"], "doğrulandı")
            n += 1
    return n


def owner(path: str) -> str:
    """Dosyanin ait oldugu proje ('' = baglanmamis)."""
    try:
        f = Path(path).resolve()
    except OSError:
        return ""
    for cid in _index()["order"]:
        for d in (folder(cid), *(Path(x["path"]) for x in get(cid).get("links") or [])):
            try:
                if f.is_relative_to(d.resolve()):
                    return cid
            except OSError:
                continue
    return ""


# ---------------------------------------------------------------- yukleme gecmisi
def ledger(cid: str) -> dict:
    """{dosya ozeti: {'id','path','title','loc'...}} -- yukleme defteri (DPAPI) bu kanalin kayitlari."""
    import yt_kanal as yk
    return {k.split(":", 1)[1]: v for k, v in (yk._read().get("uploads") or {}).items() if k.startswith(cid + ":")}


def uploads(cid: str) -> list[dict]:
    return _rd(folder(cid) / "gecmis" / "yuklemeler.json", [])


def record_upload(cid: str, path: str, vid: str, ttl: str, privacy: str = "", **kw) -> None:
    if not valid(cid) or not get(cid):
        return
    with _lock:
        old = next((u for u in uploads(cid) if u.get("id") == vid), {})
        ups = [u for u in uploads(cid) if u.get("id") != vid]
        ups.append({**old, "id": vid, "title": ttl, "file": str(path), "hash": file_hash(path), "at": old.get("at") or time.strftime("%Y-%m-%d %H:%M"), "privacy": privacy,
                    **{k: v for k, v in kw.items() if v not in ("", None)}, "checked": time.strftime("%Y-%m-%d %H:%M")})
        _wr(folder(cid) / "gecmis" / "yuklemeler.json", ups)


def used_ranges(cid: str) -> dict:
    """{kaynak dosya: [(s, e)]}: bu kanalda daha once YUKLENMIS taslaklarin kullandigi anlar."""
    done = {v.get("path") for v in ledger(cid).values() if v.get("id")} | {u["file"] for u in uploads(cid)}
    out: dict = {}
    for p in packages(cid):
        for s in _pack_json(Path(p["folder"])).get("shorts") or []:
            if s.get("file") in done and s.get("sources"):
                out.setdefault(s["sources"][0].get("path", ""), []).extend((r["s"], r["e"]) for r in s.get("ranges") or [])
    return out


def file_hash(path: str) -> str:
    """SHA-256 (boyut+zaman ile onbellekli)."""
    import yt_kanal as yk
    try:
        st = Path(path).stat()
    except OSError:
        return ""
    key, cf = f"{path}|{st.st_size}|{int(st.st_mtime)}", root() / "ozetler.json"
    with _lock:
        c = _rd(cf, {})
        if key not in c:
            try:
                c[key] = yk._file_hash(Path(path))
            except OSError:
                return ""
            _wr(cf, dict(list(c.items())[-2000:]))
        return c[key]


# ---------------------------------------------------------------- nerede kalmistik
def status_text(cid: str) -> str:
    js = jobs(cid)
    parts = [f"{title(cid)} projesi."]
    if js:
        j = js[-1]
        live = ""
        try:
            from studio.pipeline import STUDIO
            if j["state"] == "sürüyor" and STUDIO.busy:
                live = f" Şu an: {STUDIO.stage} (yüzde {STUDIO.pct:.0f})."
        except Exception:  # noqa: BLE001
            pass
        parts.append(f"Son iş: {j['what']}{' (' + j['detail'] + ')' if j.get('detail') else ''}, {j['state']}, {j['start']}." + live
                     + (f" Kaldığı yer: {j['stage']}. Yeniden istersen bugünkü araştırmayı ve indirilen kesitleri yeniden kullanırım." if j["state"] == "yarım kaldı" else ""))
    try:
        import yt_yayin
        y = yt_yayin.load(cid)
        if y:
            parts.append("Yayın: " + yt_yayin.status_text(y))
    except Exception:  # noqa: BLE001
        pass
    else:
        parts.append("Bu projede henüz üretim işi yok.")
    g = group(cid)
    ps = packages(cid)
    if g:
        parts.append(f"Hazır taslak grubu: {(g.get('topic') or {}).get('label', '')}, {len(g['shorts'])} video.")
    if ps:
        parts.append(f"Toplam {sum(len(p['drafts']) for p in ps)} taslak dosya, {len(ps)} pakette.")
    else:
        parts.append("Kayıtlı taslak yok.")
    ups = uploads(cid)
    parts.append(f"JARVIS'ten yüklenen {len(ups)} video: " + ", ".join(u["title"] for u in ups[-3:]) + "." if ups else "JARVIS'ten yüklenmiş video yok.")
    d = get(cid)
    miss = [n for k, n in (("topic", "konu"), ("language", "dil"), ("audience", "hedef kitle")) if not d.get(k)]
    if miss:
        parts.append("Kayıtlı değil: " + ", ".join(miss) + ".")
    return " ".join(parts)


def _yayin_line(cid: str) -> str:
    try:
        import yt_yayin
        return yt_yayin.prompt_line(cid)
    except Exception:  # noqa: BLE001
        return ""


def prompt_line() -> str:
    """Sistem talimatina eklenen tek satir (baglanti aninda)."""
    try:
        cid = active()
        if not cid:
            return ""
        ps = all_projects()
        d = get(cid)
        return (f"\nYOUTUBE PROJELERI: {', '.join(p['title'] for p in ps)}. Aktif: {d.get('title')}"
                + (f" (konu: {d['topic'][:80]})" if d.get("topic") else "") + ". 'Bu kanal' aktif projedir; guncel durum icin arac cagir." + _yayin_line(cid) + "\n")
    except Exception as exc:  # noqa: BLE001
        log.info("proje satiri yok: %s", type(exc).__name__)
        return ""


# ---------------------------------------------------------------- sesli arac
def tool(action: str = "status", name: str = "", number: int = 0, topic: str = "", language: str = "", audience: str = "", **_) -> str:
    a = (action or "status").lower()
    if a == "list":
        ps, act = all_projects(), active()
        if not ps:
            return "Henüz kanal projesi yok."
        return "Kanal projeleri: " + " ".join(f"{i}. {p['title']}{' (aktif)' if p['id'] == act else ''}{'' if p['connected'] else ' (YouTube bağlantısı yok)'}."
                                              for i, p in enumerate(ps, 1))
    if a == "switch":
        p, err = find(name, number)
        return err or switch(p["id"])
    cid = active()
    if name or number:
        if a not in ("link",):
            p, err = find(name, number)
            if err:
                return err
            cid = p["id"]
    if not cid:
        return "Aktif kanal projesi yok; önce kanalını bağlayalım."
    if a == "status":
        return status_text(cid)
    if a == "set":
        kw = {k: v.strip()[:300] for k, v in (("topic", topic), ("language", language), ("audience", audience)) if v and v.strip()}
        if not kw:
            return "Ne kaydedeyim: konu, dil ya da hedef kitle?"
        update(cid, **kw)
        tr = {"topic": "konu", "language": "dil", "audience": "hedef kitle"}
        return f"{title(cid)} projesine yazdım: " + ", ".join(f"{tr[k]}: {v}" for k, v in kw.items()) + "."
    if a == "folder":
        try:
            os.startfile(str(folder(cid)))  # type: ignore[attr-defined]
        except OSError:
            return f"Klasör açılamadı: {folder(cid)}"
        return f"{title(cid)} klasörünü açtım: {folder(cid)}"
    if a == "link":                                      # kullanicinin acik beyani
        us = unbound()
        q = _norm(name)
        hit = [u for u in us if q and q in _norm(Path(u["folder"]).name)] if q else ([us[number - 1]] if 1 <= int(number or 0) <= len(us) else [])
        if len(hit) != 1:
            if not us:
                return "Bağlanmamış eski paket yok."
            return "Hangi paketi bağlayayım? " + " ".join(f"{i}. {u['title']} ({u['created']}, {len(u['drafts'])} video)." for i, u in enumerate(us[:8], 1))
        link(cid, hit[0]["folder"], "kullanıcı söyledi")
        return f"'{hit[0]['title']}' paketini {title(cid)} projesine bağladım (dosyalar yerinde duruyor)."
    return "İşlem: list, switch, status, set, folder ya da link."


_S = {"type": "STRING"}
DECLARATIONS = [
    {"name": "yt_proje", "description": "YouTube kanal projeleri. switch: kanala geç ('ikinci kanala geç' number=2, 'Garage Reset'e geç' name); list; "
     "status: 'nerede kalmıştık?'; set: kanalın konu/dil/hedef kitlesini kaydet; folder: proje klasörünü aç; link: eski paketi aktif projeye bağla "
     "(yalnız kullanıcı söyleyince). switch sonucunu aynen sesli söyle.",
     "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING", "enum": ["list", "switch", "status", "set", "folder", "link"]},
                    "name": _S, "number": {"type": "INTEGER"}, "topic": _S, "language": _S, "audience": _S}, "required": ["action"]}},
]
HANDLERS = {"yt_proje": tool}
