"""Internet arastirmasi (ucretsiz): web aramasi -> sayfa metinleri -> Gemini ile KAYNAKLARA DAYALI ozet/rapor.

Neden Google arama dayanagi (grounding) degil: ucretsiz anahtarda kotasiz (429). Bu hat anahtarsiz arama
(DuckDuckGo, yedek: Vikipedi), sayfa metni cekme ve duz Gemini cagrisi kullanir. Cevap yalnizca cekilen kaynaklara
dayanir ve [1], [2] gibi atif verir. Her adim iptal edilebilir (cancel Event) ve ilerleme bildirir.
"""
from __future__ import annotations

import datetime as dt
import html as _html
import ipaddress
import logging
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.arastirma")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
# Vikipedi sahte tarayici kimligini bot sayip 429 veriyor (2026-11-28 olculdu: ayni sorgu durust kimlikle 200). Iletisim bilgisi YOK (gizlilik).
WIKI_UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan; python-urllib)"
DDG_REST = 90.0          # DuckDuckGo bot sayfasi (202 + 'anomaly') verince bu kadar sn ona istek atilmaz
_ddg_block = {"until": 0.0}
_STOP = {"ve", "ile", "bir", "bu", "su", "şu", "o", "da", "de", "mi", "mı", "ne", "nasil", "nasıl", "hakkinda", "hakkında", "icin", "için",
         "en", "cok", "çok", "son", "olan", "gibi", "kadar", "daha", "the", "of", "in", "and", "a", "an", "to", "for", "on", "about"}
MAX_PAGE_BYTES = 700_000
PAGE_CHARS = 5000


class Cancelled(Exception):
    pass


Progress = Callable[[str, float], None]


def _check(cancel: Optional[threading.Event]) -> None:
    if cancel is not None and cancel.is_set():
        raise Cancelled()


def _cancellable(fn, cancel: Optional[threading.Event], poll: float = 0.15):
    """fn'i arka planda calistirir; cancel set edilirse Cancelled firlatir (istek arkada biter, sonucu atilir)."""
    box: dict = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as exc:  # noqa: BLE001
            box["e"] = exc

    th = threading.Thread(target=run, daemon=True)
    th.start()
    while th.is_alive():
        th.join(poll)
        _check(cancel)
    if "e" in box:
        raise box["e"]
    return box.get("v")


# ---------------------------------------------------------------- arama

def _clean(s: str) -> str:
    return _html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def ddg_search(query: str, n: int = 8) -> list[dict]:
    if time.monotonic() < _ddg_block["until"]:
        raise RuntimeError("duckduckgo dinleniyor (bot sayfasi)")
    req = urllib.request.Request("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, "kl": "tr-tr"}),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        page = r.read().decode("utf-8", "replace")
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        href, title = m.groups()
        u = re.search(r"uddg=([^&]+)", href)
        url = urllib.parse.unquote(u.group(1)) if u else href
        if url.startswith("//"):
            url = "https:" + url
        if url.startswith("http") and "duckduckgo.com/y.js" not in url:
            out.append({"title": _clean(title) or url, "uri": url})
    if not out and "anomaly" in page.lower():
        # Art arda aramada DDG 202 + bot dogrulama sayfasi veriyor (2026-11-28): sonuc yok sanilip 'internet yok' deniyordu.
        _ddg_block["until"] = time.monotonic() + DDG_REST
        log.info("duckduckgo bot sayfasi verdi; %d sn dinlendiriliyor", DDG_REST)
        raise RuntimeError("duckduckgo istekleri sinirliyor")
    return out[:n]


def keywords(query: str, k: int = 4) -> str:
    """Uzun Turkce cumleden arama kelimeleri: kesme ekli sozcuk koku ('YouTube'da' -> 'YouTube'), dolgu kelimeleri atilir."""
    words = []
    for w in re.findall(r"[\w'’]+", query or ""):
        w = re.split(r"['’]", w)[0]
        if len(w) > 2 and w.lower() not in _STOP and w.lower() not in (x.lower() for x in words):
            words.append(w)
    return " ".join(words[:k])


def wiki_search(query: str, n: int = 5) -> list[dict]:
    """Yedek: Vikipedi (tr, sonra en) arama sonuclari. Uzun cumle sonuc vermezse anahtar kelimelerle yeniden dener."""
    import json
    out = []
    short = keywords(query)
    for lang in ("tr", "en"):
        for q in dict.fromkeys([query, short]):
            if not q:
                continue
            url = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": n})
            try:
                req = urllib.request.Request(url, headers={"User-Agent": WIKI_UA})
                with urllib.request.urlopen(req, timeout=8) as r:
                    for it in json.loads(r.read().decode())["query"]["search"]:
                        out.append({"title": it["title"] + f" (Vikipedi {lang})",
                                    "uri": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(it["title"].replace(" ", "_"))})
            except Exception as exc:  # noqa: BLE001
                log.info("vikipedi aramasi olmadi (%s): %s", lang, exc)
                continue
            if out:
                return out[:n]
    return out[:n]


def web_search(query: str, n: int = 8) -> list[dict]:
    try:
        res = ddg_search(query, n)
        if res:
            return res
    except Exception as exc:  # noqa: BLE001
        log.info("ddg basarisiz: %s", exc)
    return wiki_search(query, n)


def search_blocked() -> bool:
    """Arama motoru su an bizi sinirliyor mu (kullaniciya 'internet yok' yerine dogru sebep soylemek icin)."""
    return time.monotonic() < _ddg_block["until"]


# ---------------------------------------------------------------- sayfa metni

class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def is_public_url(url: str) -> bool:
    """Yalnizca genel http(s) adresleri (yerel/ozel ag adresleri cekilmez)."""
    try:
        p = urllib.parse.urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            return False
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        return True
    except Exception:  # noqa: BLE001
        return False


def fetch_text(url: str, max_chars: int = PAGE_CHARS) -> str:
    if not is_public_url(url):
        return ""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,text/plain;q=0.9"})
    with urllib.request.urlopen(req, timeout=8) as r:
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "html" not in ctype and "text" not in ctype:
            return ""
        raw = r.read(MAX_PAGE_BYTES)
        enc = re.search(r"charset=([\w-]+)", ctype)
    text = raw.decode(enc.group(1) if enc else "utf-8", "replace")
    p = _Text()
    try:
        p.feed(text)
    except Exception:  # noqa: BLE001
        pass
    body = re.sub(r"\s+", " ", " ".join(p.parts))
    return body[:max_chars]


def gather(query: str, cancel: Optional[threading.Event], progress: Optional[Progress], k: int = 4) -> list[dict]:
    """Arar, ilk k sayfanin metnini paralel ceker. [{'title','uri','text'}] (metni bos olanlar elenir)."""
    if progress:
        progress("web'de aranıyor", 8)
    found = _cancellable(lambda: web_search(query, 8), cancel)
    if not found:
        raise RuntimeError("Arama motoru şu an istekleri sınırlıyor; birkaç dakika sonra tekrar dene." if search_blocked()
                           else "Arama sonucu bulunamadı (internet bağlantısını kontrol et).")
    _check(cancel)
    cands = found[: k + 3]
    out: list[dict] = []

    def one(src: dict) -> Optional[dict]:
        try:
            t = fetch_text(src["uri"])
            return {**src, "text": t} if len(t) > 200 else None
        except Exception:  # noqa: BLE001
            return None

    if progress:
        progress("kaynak sayfalar okunuyor", 25)
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(one, c) for c in cands]
        for i, f in enumerate(futs):
            while not f.done():
                time.sleep(0.1)
                _check(cancel)
            r = f.result()
            if r and len(out) < k:
                out.append(r)
            if progress:
                progress("kaynak sayfalar okunuyor", 25 + 30 * (i + 1) / len(futs))
    if not out:                                   # sayfalar okunamadiysa basliklarla devam (uyari ile)
        out = [{**c, "text": ""} for c in found[:k]]
    return out


# ---------------------------------------------------------------- Gemini

def _generate(prompt: str, cancel: Optional[threading.Event], timeout_ms: int = 60_000) -> tuple[str, str]:
    from google import genai
    from google.genai import types
    from studio import llm

    key = llm._KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Gemini anahtarı yok.")
    try:
        opts = types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:  # noqa: BLE001
        opts = types.HttpOptions(timeout=timeout_ms)
    client = genai.Client(api_key=key, http_options=opts)
    errors = []
    import modeller
    for model in modeller.text_models():
        _check(cancel)
        try:
            client = genai.Client(api_key=key, http_options=llm._opts(types, modeller.attempt_timeout(model, timeout_ms)))
            r = _cancellable(lambda m=model: client.models.generate_content(
                model=m, contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.3,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))), cancel)
            text = (getattr(r, "text", "") or "").strip()
            if text:
                modeller.mark_ok(model)
                return text, model
            errors.append(f"{model}: boş")
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            modeller.mark_failed(model, exc)
            errors.append(f"{model}: {str(exc)[:60]}")
    raise RuntimeError("Gemini cevap vermedi (kota dolmuş olabilir): " + "; ".join(errors[:2]))


def lookup(query: str, k: int = 3) -> str:
    """Canli sesli oturum icin hizli web bilgisi (ek Gemini cagrisi yok): ilk sayfalardan kisa alintilar dondurur.
    Yeni Gemini canli modelleri ucretsiz anahtarda yerlesik Google aramasini (kota) kullanamadigi icin onun yerine kullanilir."""
    query = (query or "").strip()
    if len(query) < 2:
        return "Ne aranacağını söyle."
    try:                                                 # Tavily anahtari varsa once o (temiz sonuc + kisa cevap), yoksa DuckDuckGo
        import tavily_ara

        text = tavily_ara.lookup_text(query)
        if text:
            return text
    except Exception as exc:  # noqa: BLE001
        log.info("tavily atlandi: %s", type(exc).__name__)
    try:
        found = web_search(query, 6)
    except Exception as exc:  # noqa: BLE001
        log.info("web_lookup basarisiz: %s", exc)
        return "İnternete şu an ulaşamadım."
    if not found:
        if search_blocked():
            return "Arama motoru şu an istekleri sınırlıyor; sonuç alamadım. Uydurma, kullanıcıya biraz sonra tekrar denemeyi söyle."
        return "Bu konuda web'de bir sonuç bulamadım."
    # Sesli sohbette bekleme kisa olmali: ilk sayfalar paralel cekilir, en fazla ~4 sn beklenir, yetisenler kullanilir.
    ex = ThreadPoolExecutor(max_workers=4)
    futs = {ex.submit(fetch_text, f["uri"], 1200): f for f in found[:4]}
    from concurrent.futures import wait
    done, _ = wait(futs, timeout=4.0)
    ex.shutdown(wait=False, cancel_futures=True)
    srcs = []
    for fu in futs:                                      # arama sirasini koru
        if fu in done:
            try:
                t = fu.result()
            except Exception:  # noqa: BLE001
                continue
            if len(t) > 200:
                srcs.append({**futs[fu], "text": t})
    if not srcs:                                         # sayfalar okunamadiysa basliklarla dur
        srcs = [{**f, "text": ""} for f in found[:k]]
    parts = []
    for s in srcs[:k]:
        host = urllib.parse.urlparse(s["uri"]).netloc.removeprefix("www.")
        parts.append(f"[{host}] {s['title']}: {(s.get('text') or '')[:900]}")
    return ("Web sonuçları (kısaca özetle, kaynağı söyle, bilgi yoksa uydurma):\n" + "\n".join(parts))[:3200]


def _sources_block(srcs: list[dict]) -> str:
    return "\n\n".join(f"[{i}] {s['title']} ({s['uri']})\n{s['text'] or '(sayfa metni okunamadı; yalnızca başlık)'}"
                       for i, s in enumerate(srcs, 1))


def search(query: str, cancel: Optional[threading.Event] = None, progress: Optional[Progress] = None) -> dict:
    """{'answer', 'sources':[{'title','uri'}], 'model'}"""
    query = (query or "").strip()
    if len(query) < 3:
        raise ValueError("Ne araştıracağımı yaz (en az 3 harf).")
    srcs = gather(query, cancel, progress)
    if progress:
        progress("kaynaklar yorumlanıyor", 65)
    text, model = _generate(
        "Aşağıdaki KAYNAKLARA dayanarak soruyu Türkçe, net ve en fazla 8 cümlede cevapla. Yalnızca kaynaklarda olan bilgiyi "
        "kullan; cümle sonlarında [1], [2] gibi atıf ver. Kaynaklarda cevap yoksa 'kaynaklarda bulunamadı' de. Uydurma.\n\n"
        f"SORU: {query}\n\nKAYNAKLAR:\n{_sources_block(srcs)}", cancel)
    if progress:
        progress("tamam", 100)
    return {"answer": text, "sources": [{"title": s["title"], "uri": s["uri"]} for s in srcs], "model": model}


def report_dir() -> Path:
    home = Path.home()
    od = os.environ.get("OneDrive")
    cands = ([Path(od) / "Masaüstü", Path(od) / "Desktop"] if od else []) + [home / "Desktop", home / "Masaüstü"]
    base = next((p for p in cands if p.is_dir()), home)
    d = base / "JARVIS Araştırma"
    d.mkdir(parents=True, exist_ok=True)
    return d


def report(query: str, cancel: Optional[threading.Event] = None, progress: Optional[Progress] = None,
           save: bool = True) -> dict:
    """Bolumlu Markdown raporu. {'markdown', 'sources', 'path', 'model'}"""
    query = (query or "").strip()
    if len(query) < 3:
        raise ValueError("Ne araştıracağımı yaz (en az 3 harf).")
    srcs = gather(query, cancel, progress, k=5)
    if progress:
        progress("rapor yazılıyor", 65)
    text, model = _generate(
        "Aşağıdaki KAYNAKLARA dayanarak Türkçe bir RAPOR yaz. Markdown kullan. Bölümler: '## Özet' (3-4 cümle), "
        "'## Ana bulgular' (madde madde, somut bilgi/rakam), '## Farklı görüşler ve belirsizlikler', '## Sonuç'. "
        "Yalnızca kaynaklardaki bilgiyi kullan, cümle sonlarında [1], [2] gibi atıf ver, uydurma. Kaynak listesini yazma "
        f"(ayrıca eklenecek).\n\nKONU: {query}\n\nKAYNAKLAR:\n{_sources_block(srcs)}", cancel, timeout_ms=90_000)
    md = f"# {query}\n\n_Araştırma tarihi: {dt.datetime.now():%d.%m.%Y %H:%M} · JARVIS · model: {model}_\n\n{text}\n"
    md += "\n## Kaynaklar\n" + "\n".join(f"{i}. [{s['title']}]({s['uri']})" for i, s in enumerate(srcs, 1)) + "\n"
    md += "\n---\nBu rapor yapay zekâ ile otomatik hazırlandı; önemli kararlardan önce kaynakları kendin doğrula.\n"
    path = ""
    if save:
        name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", query).strip(" .")[:50] or "arastirma"
        p = report_dir() / f"{dt.datetime.now():%Y-%m-%d_%H-%M} - {name}.md"
        p.write_text(md, encoding="utf-8")
        path = str(p)
    if progress:
        progress("tamam", 100)
    return {"markdown": md, "sources": [{"title": s["title"], "uri": s["uri"]} for s in srcs], "path": path,
            "model": model}
