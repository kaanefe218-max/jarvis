"""Reels icin GERCEK fotograf bulucu: sahne basina arama ifadesi -> indir -> dogrula -> kaynak/lisans notu.

Kaynak sirasi: Pexels (anahtar varsa) -> Pixabay (anahtar varsa) -> Wikimedia Commons (anahtarsiz, her zaman).
Anahtarlar API sekmesinden (`anahtarlar.get("pexels" / "pixabay")`) okunur; yoksa Commons kullanilir.
Guvenlik: yalniz https + bilinen sunucular (wikimedia/pexels/pixabay); indirilen bayt Pillow ile dogrulanip YENIDEN
kodlanir (JPEG), 15 MB sinir, hicbir sey calistirilmaz. Commons'ta yalniz CC0/Kamu malı/CC BY/CC BY-SA kabul edilir
(NC/ND/GFDL elenir); kaynak gosterimi metin.txt'ye yazilir. Hata/ag yoksa sahne emoji animasyonuna doner.
"""
from __future__ import annotations

import io
import json
import logging
import re
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.reels")

UA = "JARVIS-Reels/1.0 (personal desktop voice assistant; non-commercial, low volume)"
ALLOWED_HOSTS = ("wikimedia.org", "pexels.com", "pixabay.com")
MAX_BYTES = 15 * 1024 * 1024
MIN_SIDE = 900
TIMEOUT = 15
MAX_SIDE = 3200
MAX_ORIGINAL_BYTES = 8_000_000    # bundan kucuk orijinaller dogrudan indirilir (yeniden boyutlandirma istegi yok)
MIN_SHARP = 6.0                 # Laplace varyansi: bunun altindaki fotograflar bulanik sayilir
_BAD_TITLE = re.compile(r"\b(map|maps|diagram|logo|flag|icon|chart|poster|screenshot|coat of arms|banner|scheme|graph|"
                        r"stamp|signature|cover|sketch|drawing|painting|illustration|portrait of|statue)\b", re.I)


# ---------------------------------------------------------------- yardimcilar

def host_ok(url: str) -> bool:
    try:
        p = urllib.parse.urlparse(url)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    return p.scheme == "https" and any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def strip_html(s: str) -> str:
    s = re.sub(r"<[^>]*>", " ", s or "")
    s = s.replace("&amp;", "&").replace("&quot;", '"').replace("&#039;", "'").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", s).strip()


def license_rank(name: str) -> Optional[int]:
    """0 = CC0/Kamu malı, 1 = CC BY, 2 = CC BY-SA, None = kullanma (NC/ND/GFDL/bilinmeyen)."""
    n = (name or "").lower()
    if not n or re.search(r"\bnc\b|non.?commercial|\bnd\b|no.?deriv|gfdl|fair use|copyright|all rights", n):
        return None
    if "cc0" in n or "public domain" in n or re.search(r"\bpd\b", n):
        return 0
    if "by-sa" in n or "by sa" in n:
        return 2
    if re.search(r"cc[ -]by", n):
        return 1
    return None


_throttle_lock = threading.Lock()
_last_req = [0.0]
BLOCK_S = 120
MIN_GAP_S = 0.45                 # Wikimedia'ya art arda istek atilmasin (429 'cok istek' veriyordu)


def _throttle(url: str) -> None:
    import time

    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if not host.endswith("wikimedia.org"):
        return
    with _throttle_lock:
        wait = _last_req[0] + MIN_GAP_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_req[0] = time.monotonic()


def _open(url: str, headers: Optional[dict] = None):
    if not host_ok(url):
        raise ValueError("izin verilmeyen adres")
    _throttle(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def _retry(fn, tries: int = 2):
    """429/503 (sunucu 'cok istek' dedi) icin kisa beklemeyle yeniden dene."""
    import time
    import urllib.error

    for k in range(tries):
        try:
            return fn()
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 503) or k == tries - 1:
                raise
            time.sleep(2.5 * (k + 1))


_blocked_until = [0.0]           # Wikimedia 'cok istek' (429) dedikten sonra bir sure ona hic istek atma


def commons_blocked() -> bool:
    import time

    return time.monotonic() < _blocked_until[0]


def _note_429(url: str, exc: Exception) -> None:
    import time
    import urllib.error

    if isinstance(exc, urllib.error.HTTPError) and exc.code == 429 and             (urllib.parse.urlparse(url).hostname or "").lower().endswith("wikimedia.org"):
        _blocked_until[0] = time.monotonic() + BLOCK_S
        log.info("Wikimedia 'cok istek' dedi: %d sn dinleniyor, fotograflar atlanacak", BLOCK_S)


def http_json(url: str, headers: Optional[dict] = None) -> dict:
    def go():
        with _open(url, headers) as r:
            return json.loads(r.read(2_000_000).decode("utf-8", "replace"))
    try:
        return _retry(go)
    except Exception as exc:
        _note_429(url, exc)
        raise


def download(url: str) -> bytes:
    def go():
        with _open(url) as r:
            return r.read(MAX_BYTES + 1)
    try:
        data = _retry(go)
    except Exception as exc:
        _note_429(url, exc)
        raise
    if len(data) > MAX_BYTES:
        raise ValueError("dosya cok buyuk")
    return data


def sharpness(im) -> float:
    """Keskinlik olcusu: 640 px gri kopyada Laplace varyansi (bulanik/dusuk detay = kucuk)."""
    import numpy as np

    g = im.convert("L")
    g.thumbnail((640, 640))
    a = np.asarray(g, dtype=np.float32)
    lap = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    return float(lap.var())


def save_image(data: bytes, dest: Path, preview: bool = False) -> bool:
    """Bayti Pillow ile ac, dogrula, kucult, JPEG olarak yeniden yaz. Resim degilse/kucukse False.
    preview=True: Gemini'ye gosterilecek kucuk onizleme (boyut/keskinlik siniri uygulanmaz)."""
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(data))
        im.load()
        if min(im.size) < (200 if preview else MIN_SIDE * 0.7):
            return False
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            base = Image.new("RGB", rgba.size, (0, 0, 0))
            base.paste(rgba, mask=rgba.getchannel("A"))
            im = base
        else:
            im = im.convert("RGB")
        if not preview and sharpness(im) < MIN_SHARP:
            log.info("foto cok bulanik, elendi")
            return False
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=90)
        return True
    except Exception as exc:  # noqa: BLE001 - bozuk/zararli dosya: sessizce ele
        log.info("foto dogrulanamadi: %s", str(exc)[:100])
        return False


def _key(sid: str) -> str:
    try:
        import anahtarlar

        return anahtarlar.get(sid) or ""
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- kaynaklar (her biri aday listesi dondurur)

def commons_candidates(query: str) -> list[dict]:
    p = {"action": "query", "generator": "search", "gsrsearch": query + " filetype:bitmap", "gsrnamespace": 6,
         "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 500,
         "format": "json"}
    d = http_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(p))
    return rank_commons((d.get("query", {}) or {}).get("pages", {}) or {})


def rank_commons(pages: dict) -> list[dict]:
    out = []
    for pg in pages.values():
        ii = (pg.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {}) or {}
        w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
        title = str(pg.get("title") or "")
        lic = strip_html(str((md.get("LicenseShortName") or {}).get("value") or ""))
        rank = license_rank(lic)
        small = ii.get("thumburl") or ii.get("url") or ""            # 500 px onizleme (standart boyut: onbellekte hazir)
        orig = ii.get("url") or ""
        # Tam boyut: orijinal dosya (sunucuda hazir, kucuk resize isteği yok); cok buyukse standart 1920 px kucuk kopya
        if orig and int(ii.get("size") or 0) <= MAX_ORIGINAL_BYTES:
            url = orig
        else:
            url = re.sub(r"/\d+px-([^/]+)$", r"/1920px-\1", small)
        if (ii.get("mime") not in ("image/jpeg", "image/png") or min(w, h) < MIN_SIDE or rank is None
                or _BAD_TITLE.search(title) or not host_ok(url) or not host_ok(small)):
            continue
        artist = strip_html(str((md.get("Artist") or {}).get("value") or "")) or "bilinmeyen"
        score = int(pg.get("index") or 99) + 3 * rank + (0 if h >= w else 1.5) - (1.0 if min(w, h) >= 2000 else 0.0)
        out.append({"url": url, "small": small, "score": score, "source": "commons",
                    "license": lic,
                    "credit": f"{artist[:80]}, {lic}, Wikimedia Commons ({title.replace('File:', '')[:70]})"})
    return sorted(out, key=lambda c: c["score"])


def pexels_candidates(query: str, key: str) -> list[dict]:
    d = http_json("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": query, "orientation": "portrait", "per_page": 6, "size": "large"}), {"Authorization": key})
    out = []
    for i, ph in enumerate(d.get("photos") or []):
        src = ph.get("src") or {}
        url = src.get("large2x") or src.get("large") or ""
        if host_ok(url):
            out.append({"url": url, "small": src.get("medium") or url, "score": i, "source": "pexels",
                        "license": "Pexels Lisansı",
                        "credit": f"Foto: {str(ph.get('photographer') or '')[:60]} (Pexels)"})
    return out


def pixabay_candidates(query: str, key: str) -> list[dict]:
    d = http_json("https://pixabay.com/api/?" + urllib.parse.urlencode(
        {"key": key, "q": query, "image_type": "photo", "orientation": "vertical", "per_page": 6,
         "safesearch": "true"}))
    out = []
    for i, h in enumerate(d.get("hits") or []):
        url = h.get("largeImageURL") or ""
        if host_ok(url):
            out.append({"url": url, "small": h.get("webformatURL") or url, "score": i, "source": "pixabay",
                        "license": "Pixabay Lisansı",
                        "credit": f"Foto: {str(h.get('user') or '')[:60]} (Pixabay)"})
    return out


_rejected_keys: set = set()      # anahtari reddedilen (401/403) servisler: bu oturumda bir daha denenmez


def _sources(query: str):
    k = _key("pexels")
    if k and "pexels" not in _rejected_keys:
        yield "pexels", lambda: pexels_candidates(query, k)
    k = _key("pixabay")
    if k and "pixabay" not in _rejected_keys:
        yield "pixabay", lambda: pixabay_candidates(query, k)
    if not commons_blocked():
        yield "commons", lambda: commons_candidates(query)


# ---------------------------------------------------------------- ana islev

def pick_best(query: str, files: list[Path], key: str) -> tuple[int, float, float]:
    """Gemini'ye aday fotograflari gosterip aramaya EN UYGUN olanin sirasini (0 tabanli) ve ana ozne konumunu
    (yatay, dikey; 0-1) sorar. idx -1 = hicbiri uygun degil. Gemini ulasilamazsa (0, .5, .5) = ilk aday, orta.
    Yalniz kucuk onizlemeler gonderilir."""
    if not key or not files:
        return 0, 0.5, 0.5
    try:
        from google import genai
        from google.genai import types
        from PIL import Image

        import modeller

        parts: list = []
        for i, f in enumerate(files, 1):
            with Image.open(f) as raw:
                im = raw.convert("RGB")
            im.thumbnail((512, 512))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=80)
            parts += [f"Foto {i}:", types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg")]
        parts.append(f'Arama ifadesi: "{query}". Fotografin ANA ozne/konusu bu ifadedeki sey olmali (arka planda kucuk '
                     'bir ayrinti yetmez). Icinde yazi, logo, harita, cizim varsa ya da konu alakasizsa secme. '
                     'Emin degilsen ya da hicbiri uygun degilse 0 de. Sectigin fotografta ana ozne yatayda ve dikeyde '
                     'nerede (0=sol/ust, 100=sag/alt)? Dikey kadraja kirpilacak, ozne kesilmesin. '
                     'SADECE JSON yaz: {"en_iyi": <foto numarasi ya da 0>, "odak_x": <0-100>, "odak_y": <0-100>}')
        try:
            opts = types.HttpOptions(timeout=12_000, retry_options=types.HttpRetryOptions(attempts=1))
        except Exception:  # noqa: BLE001
            opts = types.HttpOptions(timeout=12_000)
        client = genai.Client(api_key=key, http_options=opts)
        # hizli/guvenilir LITE modeller (en iyi flash modeller ucretsiz katmanda sik 429/504 veriyor, 10 sn bekletiyor)
        for model in ([m for m in modeller.text_models() if m in modeller.LITE][:2] or modeller.LITE[:1]):
            try:
                r = client.models.generate_content(
                    model=model, contents=parts,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
                m = re.search(r'"en_iyi"\s*:\s*(\d+)', str(getattr(r, "text", "") or ""))
                if m:
                    modeller.mark_ok(model)
                    n = int(m.group(1))
                    text = str(getattr(r, "text", "") or "")
                    fx = re.search(r'"odak_x"\s*:\s*(\d+)', text)
                    fy = re.search(r'"odak_y"\s*:\s*(\d+)', text)
                    fxv = min(1.0, max(0.0, int(fx.group(1)) / 100)) if fx else 0.5
                    fyv = min(1.0, max(0.0, int(fy.group(1)) / 100)) if fy else 0.5
                    return (n - 1 if 1 <= n <= len(files) else -1), fxv, fyv
            except Exception as exc:  # noqa: BLE001 - siradaki model
                modeller.mark_failed(model, exc)
    except Exception as exc:  # noqa: BLE001
        log.info("foto secimi yapilamadi: %s", str(exc)[:100])
    return 0, 0.5, 0.5


def find_one(query: str, dest: Path, used: set, lock: threading.Lock, cancel=None, key: str = "") -> Optional[dict]:
    """Bir sahne icin foto bul. Adaylarin KUCUK onizlemeleri indirilip Gemini'ye gosterilir (ucuz, Wikimedia'yi
    yormaz); yalniz secilen foto tam cozunurlukte indirilir ve kalite (boyut/keskinlik) denetiminden gecirilir."""
    query = re.sub(r"[^\w\s'-]", " ", query or "", flags=re.U)
    query = re.sub(r"\s+", " ", query).strip()[:80]
    if len(query) < 3:
        return None
    tries = [query]
    words = query.split()
    if len(words) >= 3:
        tries.append(" ".join(words[:2]))
    for q in tries:
        files: list[Path] = []
        metas: list[dict] = []
        try:
            for name, fetch in _sources(q):
                if cancel is not None and cancel.is_set():
                    return None
                try:
                    cands = fetch()
                except Exception as exc:  # noqa: BLE001 - ag/kota: siradaki kaynak
                    log.info("foto kaynagi %s olmadi (%s): %s", name, q, str(exc)[:100])
                    if name != "commons" and ("401" in str(exc) or "403" in str(exc)):
                        _rejected_keys.add(name)       # yanlis/suresi dolmus anahtar: her sahnede tekrar sorma
                        log.warning("%s anahtari reddedildi; API sekmesinde kontrol et", name)
                    continue
                for c in cands[:8]:
                    if len(files) >= 4:
                        break
                    with lock:
                        if c["url"] in used:
                            continue
                        used.add(c["url"])
                    tmp = dest.with_name(f"_{dest.stem}_{len(files)}.jpg")
                    try:
                        if save_image(download(c.get("small") or c["url"]), tmp, preview=True):
                            files.append(tmp)
                            metas.append(c)
                    except Exception as exc:  # noqa: BLE001
                        log.info("foto onizlemesi inmedi (%s): %s", name, str(exc)[:100])
                if files:
                    break
            if not files:
                continue
            idx, fx, fy = pick_best(q, files, key)
            if idx < 0:
                log.info("foto adaylari uygun bulunmadi: %r", q)
                continue
            # Gemini sectiyse yalniz o; secim yapilamadiysa (anahtar yok) siradaki adaylar da denenir
            order = [idx] if key else [idx] + [k for k in range(len(files)) if k != idx]
            for k in order:
                c = metas[k]
                try:
                    if save_image(download(c["url"]), dest):
                        log.info("foto bulundu: %r -> %s (%s)", q, c["source"], c["license"])
                        return {"path": str(dest), "credit": c["credit"], "source": c["source"],
                                "license": c["license"], "query": q,
                                "focus": (round(fx, 2), round(fy, 2)) if k == idx else (0.5, 0.5)}
                except Exception as exc:  # noqa: BLE001
                    log.info("foto inmedi (%s): %s", c["source"], str(exc)[:100])
        finally:
            for f in files:
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass
    return None


def find_photos(queries: list[str], folder: Path, cancel=None, workers: int = 2,
                key: str = "") -> list[Optional[dict]]:
    """Her sahne icin (ayni sirada) {"path","credit",...} ya da None. key verilirse (Gemini) adaylardan
    aramaya en uygun olan secilir, hicbiri uymazsa o sahne fotografsiz (ikonlu animasyon) kalir."""
    used: set = set()
    lock = threading.Lock()
    folder = Path(folder) / "fotolar"

    def one(i: int, q: str):
        try:
            return find_one(q, folder / f"sahne{i + 1}.jpg", used, lock, cancel, key)
        except Exception as exc:  # noqa: BLE001
            log.info("foto arama hatasi: %s", str(exc)[:100])
            return None

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="reels-foto") as ex:
        futs = [ex.submit(one, i, q) for i, q in enumerate(queries)]
        return [f.result() for f in futs]


def credits_text(results: list[Optional[dict]]) -> str:
    lines = [f"- Sahne {i}: {r['credit']}" for i, r in enumerate(results, 1) if r]
    if not lines:
        return ""
    return ("FOTOĞRAF KAYNAKLARI (CC BY / CC BY-SA lisanslı fotoğraflarda kaynak göstermek gerekir; açıklamaya ekle):\n"
            + "\n".join(lines))
