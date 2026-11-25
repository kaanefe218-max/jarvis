"""Kanal kurulum akisi: ad, @kullaniciadi, aciklama, profil resmi, banner -> onizleme -> onayla uygula.

Resmi API (2026-11-24): channels.update kanal ADINI degistirmez (channelTitleUpdateForbidden), @kullaniciadi ve profil resmi alani yoktur.
Bunlar icin YouTube Studio ekrani acilir. Aciklama (brandingSettings) ve banner (channelBanners.insert, 16:9, >=2048x1152, <=6 MB) API ile uygulanir.
Kanal OLUSTURMA icin API yoktur: design() anlatimdan kimligi hazirlar, create() resmi ekrani acar ve metinleri sirayla panoya koyar;
olusturma dugmesine (ve Google kosullarina) kullanici kendisi basar. JARVIS Google hesabinda tiklama/yazma yapmaz.
Dikkat: channels.update verilmeyen alanlari SILER; once mevcut brandingSettings okunup birlestirilir.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import webbrowser
from pathlib import Path

log = logging.getLogger("jarvis.yt_kurulum")
W, H = 2560, 1440
CYAN = (93, 221, 239)
SAFE = (1546, 423)                    # her cihazda gorunen orta alan
CREATE_URL = "https://www.youtube.com/channel_switcher"


def out_dir() -> Path:
    return Path(os.environ.get("JARVIS_YT_KURULUM") or (Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "kanal_kurulum"))


def _font(size: int):
    from PIL import ImageFont
    for f in ("segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def color(hexa: str) -> tuple:
    """'#rrggbb' -> koyu zeminde okunacak kadar acik ton; gecersizse varsayilan."""
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(hexa or "").strip())
    if not m:
        return CYAN
    c = [int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)]
    while 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] < 140:
        c = [min(255, int(v + (255 - v) * 0.15) + 1) for v in c]
    return tuple(c)


def _bg(w: int, h: int, col: tuple = CYAN):
    import numpy as np
    from PIL import Image
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.clip(1 - np.hypot((x - w / 2) / w, (y - h / 2) / h) * 1.5, 0, 1)
    return Image.fromarray(np.stack([8 + col[0] * .06 + col[0] * .30 * d, 12 + col[1] * .04 + col[1] * .30 * d, 16 + col[2] * .05 + col[2] * .30 * d], -1).astype(np.uint8), "RGB")


def banner(name: str, tagline: str, path: Path, col: tuple = CYAN) -> dict:
    """Ad guvenli alana sigacak EN BUYUK boyutta yazilir. {'box','size'} (testte okunurluk denetimi)."""
    from PIL import ImageDraw
    im = _bg(W, H, col)
    d = ImageDraw.Draw(im)
    size = 260
    while size > 40:
        f = _font(size)
        b = d.textbbox((0, 0), name, font=f, stroke_width=4)
        if b[2] - b[0] <= SAFE[0] - 60 and b[3] - b[1] <= 250:
            break
        size -= 6
    tw, th = b[2] - b[0], b[3] - b[1]
    x, y = (W - tw) // 2 - b[0], H // 2 - th // 2 - b[1] - (45 if tagline else 0)
    d.text((x, y), name, font=f, fill="white", stroke_width=4, stroke_fill=(2, 8, 14))
    box = d.textbbox((x, y), name, font=f, stroke_width=4)
    if tagline:
        s2 = 64
        while s2 > 26 and d.textlength(tagline, font=_font(s2)) > SAFE[0] - 80:
            s2 -= 2
        d.text((W // 2, box[3] + 50), tagline, font=_font(s2), fill=col, anchor="mm")
    im.save(path, "JPEG", quality=92)
    return {"box": box, "size": size}


def avatar(name: str, path: Path, col: tuple = CYAN) -> None:
    from PIL import ImageDraw
    im = _bg(800, 800, col)
    d = ImageDraw.Draw(im)
    ini = "".join(w[0] for w in re.findall(r"\w+", name)[:2]).upper() or "?"
    d.ellipse((60, 60, 740, 740), outline=col, width=18)
    d.text((400, 400), ini, font=_font(330 if len(ini) == 1 else 270), fill="white", anchor="mm")
    im.save(path, "PNG")


def prepare(name: str, handle: str = "", description: str = "", tagline: str = "", accent: str = "") -> dict:
    name = re.sub(r"[<>]", "", name).strip()[:100]
    if not name:
        raise ValueError("Kanal adı boş.")
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    h = re.sub(r"[^A-Za-z0-9._-]", "", (handle or name).translate(tr)).strip("._-")[:30]
    d = out_dir()
    d.mkdir(parents=True, exist_ok=True)
    tagline = (tagline or "").strip()[:80]
    for f in (*d.glob("banner*.jpg"), *d.glob("profil*.png")):   # goruntuleyicide acik dosya kilitli olabilir: her taslak yeni ad alir
        try:
            f.unlink()
        except OSError:
            pass
    v = time.strftime("%H%M%S") + f"{time.time_ns() // 1000 % 1000000:06d}"
    bp, ap = d / f"banner_{v}.jpg", d / f"profil_{v}.png"
    info = banner(name, tagline, bp, color(accent))
    avatar(name, ap, color(accent))
    k = {"name": name, "handle": "@" + h if len(h) >= 3 else "", "description": (description or "").strip()[:1000], "banner": str(bp),
         "avatar": str(ap), "font": info["size"],
         "tagline": tagline, "accent": accent}
    old = load()
    for key in ("brief", "names"):                       # anlatim ve ad secenekleri ad degisince kaybolmasin
        if old.get(key):
            k[key] = old[key]
    (d / "kurulum.json").write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    return k


def load() -> dict:
    try:
        return json.loads((out_dir() / "kurulum.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def studio_url() -> str:
    import yt_kanal as yk
    ch = yk.channel() if yk.level() else {}
    return f"https://studio.youtube.com/channel/{ch['id']}/editing/details" if ch.get("id") else CREATE_URL


def _clean(v, n: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[<>]", "", str(v or ""))).strip()[:n]


def design(brief: str) -> dict:
    """Kullanicinin anlatimi -> kimlik: {'names':[3], 'handle','description','tagline','accent'} ya da {}. Arac kullanmayan ayri Gemini cagrisi."""
    import yt_kanal as yk
    j = yk._ask("Kullanıcı açmak istediği YouTube kanalını anlattı. Kanal kimliği hazırla. Kanal metinleri İNGİLİZCE olsun, kullanıcı başka dil söylediyse o dilde. "
                "Kullanıcı bir ad söylediyse adlar listesinin İLKİ aynen o olsun. Var olan bir markanın, kişinin ya da kanalın adını taklit etme. "
                "Anlatılmayan iddia ekleme (yıl, ödül, abone sayısı, yayın günü yok). JSON: {\"adlar\":[\"3 kısa farklı ad\"],\"kullanici_adi\":\"harf/rakam\","
                "\"aciklama\":\"2-4 cümle\",\"slogan\":\"en çok 6 kelime\",\"renk\":\"#rrggbb\"}.\nAnlatım: " + json.dumps(brief[:1500], ensure_ascii=False))
    if not isinstance(j, dict):
        return {}
    names = []
    for n in j.get("adlar") if isinstance(j.get("adlar"), list) else []:
        n = _clean(n, 50)
        if n and n.lower() not in [x.lower() for x in names]:
            names.append(n)
    if not names:
        return {}
    return {"names": names[:3], "handle": _clean(j.get("kullanici_adi"), 30), "description": _clean(j.get("aciklama"), 900),
            "tagline": _clean(j.get("slogan"), 60).rstrip("."), "accent": _clean(j.get("renk"), 7)}


def _remember(**kw) -> dict:
    k = {**load(), **kw}
    (out_dir() / "kurulum.json").write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    return k


def tool(name: str = "", handle: str = "", description: str = "", tagline: str = "", brief: str = "", choice: int = 0, change: str = "") -> str:
    """brief: kanalin anlatimi (yeni kimlik) · change: mevcut taslaga duzeltme · choice: ad secenegi 1-3 · digerleri dogrudan deger."""
    cur = load()
    note = ""
    if change and not brief:
        if not cur.get("brief"):
            brief = change
        else:
            brief = f"{cur['brief']}\nŞu anki ad: {cur['name']}. Kullanıcının düzeltmesi (öncelikli): {change}"
    if brief:
        g = design(brief)
        if not g:
            return "Kanal kimliğini şu an hazırlayamadım (Gemini yanıt vermedi). Birazdan tekrar dene ya da kanal adını kendin söyle."
        k = prepare(name or g["names"][0], handle or g["handle"], description or g["description"], tagline or g["tagline"], g["accent"])
        k = _remember(brief=brief[-1500:], names=g["names"])
        if len(g["names"]) > 1:
            note = " Diğer adlar: " + ", ".join(f"{i}. {n}" for i, n in enumerate(g["names"], 1) if n != k["name"]) + "."
    elif choice or name or handle or description or tagline:
        names = cur.get("names") or []
        if choice and not name:
            if not 1 <= int(choice) <= len(names):
                return "Öyle bir ad seçeneği yok. " + ("Seçenekler: " + ", ".join(names) if names else "Önce kanalını anlat.")
            name = names[int(choice) - 1]
        if not name and not cur.get("name"):
            return "Önce kanalını anlat ya da bir kanal adı söyle."
        new = bool(name) and name != cur.get("name")     # ad degisince eski kullanici adi tasinmaz
        k = prepare(name or cur["name"], handle or ("" if new else cur.get("handle", "")), description or cur.get("description", ""),
                    tagline or cur.get("tagline", ""), cur.get("accent", ""))
    else:
        return "Nasıl bir kanal istediğini anlat: konusu, kimin için olduğu ve aklında ad varsa adı. Gerisini ben hazırlarım."
    for f in (k["banner"], k["avatar"]):
        try:
            os.startfile(f)  # type: ignore[attr-defined]
        except OSError:
            pass
    return (f"Taslak hazır, banner ve profil resmi açıldı. Ad: {k['name']}. Kullanıcı adı: {k['handle'] or 'yok'} (boşta olup olmadığı bilinmiyor). "
            f"Slogan: {k['tagline'] or 'yok'}. Açıklama: {k['description'] or 'yok'}.{note} Hiçbir şey oluşturulmadı. "
            "Beğenirse yt_kanal_olustur; değişiklik isterse change ile düzelt.")


_watch = threading.Event()


def _wait_channel(secs: float = 900, every: float = 15) -> None:
    """Bagli hesapta kanal yoksa olusmasini bekler (yalniz okuma), olunca sesli haber verir. Uygulama yine ayrica onay ister."""
    import yt_kanal as yk
    try:
        end = time.monotonic() + secs
        while time.monotonic() < end:
            ch = yk.channel(refresh=True)
            if ch.get("id"):
                from studio.pipeline import STUDIO
                STUDIO.notify(f"Kanalın oluşmuş: {ch['title']}. Banner ve açıklamayı uygulayayım mı?")
                return
            time.sleep(every)
    except Exception as exc:  # noqa: BLE001
        log.info("kanal beklenirken: %s", type(exc).__name__)
    finally:
        _watch.clear()


STEPS = {"handle": ("handle", "Kullanıcı adı"), "description": ("description", "Açıklama"), "name": ("name", "Kanal adı")}


def create(step: str = "start") -> str:
    """Resmi ekrani acar, siradaki metni panoya koyar. Olusturma dugmesine kullanici basar."""
    import pc
    import yt_kanal as yk
    k = load()
    if not k.get("name"):
        return "Önce kanalını anlat; taslağı hazırlayayım."
    if step == "photo":
        try:
            os.startfile(str(out_dir()))  # type: ignore[attr-defined]
        except OSError:
            return "Klasör açılamadı."
        return "Profil resmi ve banner'ın klasörünü açtım; resmi sayfada adı 'profil' ile başlayan dosyayı seç."
    if step in ("handle", "description", "name"):
        field, label = STEPS[step]
        v = k.get(field, "").lstrip("@") if field == "handle" else k.get(field, "")
        if not v:
            return label + " taslakta yok."
        pc._clip_set(v)
        return label + " panoda; kutuya Ctrl+V ile yapıştır."
    pc._clip_set(k["name"])
    webbrowser.open(CREATE_URL)
    extra = ""
    if yk.level():
        ch = yk.channel(refresh=True)
        if ch.get("id"):
            extra = (f" Dikkat: bağlı hesapta zaten '{ch['title']}' var; yeni açacağın kanalı yönetmem için sonra 'kanalı yeniden bağla' demelisin.")
        elif not _watch.is_set():
            _watch.set()
            threading.Thread(target=_wait_channel, daemon=True, name="yt-kanal-bekle").start()
            extra = " Oluşunca kendim fark edip haber vereceğim."
    else:
        extra = " Oluşturduktan sonra YouTube kanalını bağlarsan banner ve açıklamayı onayınla uygularım."
    return (f"YouTube'un resmi kanal ekranını açtım, '{k['name']}' adı panoda. 'Kanal oluştur'a bas, adı yapıştır ve oluşturmayı SEN onayla; "
            "YouTube bunu uygulamalara kapalı tutuyor. Panoda şu an YALNIZ ad var; kullanıcı adı istenirse step=handle, açıklama için step=description, resim için step=photo ile bu aracı yeniden çağır." + extra)


def apply(confirmed: bool = False) -> str:
    import yt_kanal as yk
    err = yk._need("tam")
    if err:
        return err
    k = load()
    if not k:
        return "Önce önizleme hazırlayalım (kanal adını söyle)."
    ch = yk.channel(refresh=True)
    if ch.get("error"):
        return ch["error"]
    if not confirmed:
        import onay
        what = "banner" + (" ve açıklama" if k["description"] else "")
        return onay.request("yt_kanal_uygula", {}, f"'{ch['title']}' kanalına önizlediğin {what} uygulansın mı?"
                            + (f" Yeni açıklama: \"{k['description'][:160]}\"" if k["description"] else ""))
    cur = yk._get("channels", {"part": "brandingSettings", "mine": "true"})
    it = (cur.get("items") or [None])[0]
    if cur.get("error") or not it:
        return "Mevcut kanal ayarları okunamadı; ezmemek için durdum. " + str(cur.get("error", ""))
    b = dict(it.get("brandingSettings") or {})           # verilmeyen alanlar silinir: TUM mevcut ayarlari geri gonder
    data = Path(k["banner"]).read_bytes()
    if len(data) > 6 * 1024 * 1024:
        return "Banner 6 MB sınırını aşıyor."
    tok = yk._access_token()
    try:
        st, _h, body = yk._http("POST", "https://www.googleapis.com/upload/youtube/v3/channelBanners/insert?uploadType=media",
                                yk._auth(tok, {"Content-Type": "image/jpeg", "Content-Length": str(len(data))}), data, timeout=60)
        if st != 200:
            return "Banner yüklenemedi: " + yk._api_error(st, body)
        b["image"] = {**(b.get("image") or {}), "bannerExternalUrl": yk._json(body).get("url", "")}
        if k["description"]:
            b["channel"] = {**(b.get("channel") or {}), "description": k["description"]}
        st, _h, body = yk._http("PUT", "https://www.googleapis.com/youtube/v3/channels?part=brandingSettings",
                                yk._auth(tok, {"Content-Type": "application/json"}), json.dumps({"id": it["id"], "brandingSettings": b}).encode())
    except Exception as exc:  # noqa: BLE001
        return "Sonuç belirsiz (" + type(exc).__name__ + "); kanaldan kontrol et."
    if st != 200:
        return "Kanal güncellenemedi: " + yk._api_error(st, body)
    webbrowser.open(studio_url())
    return "Banner" + (" ve açıklama" if k["description"] else "") + " uygulandı. Ad, kullanıcı adı ve profil resmi için Studio ekranını açtım."
