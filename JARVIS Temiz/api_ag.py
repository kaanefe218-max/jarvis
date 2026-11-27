"""Evrensel API Ağı (Universal API Network): merkezi API Kaydı (Registry) + Araç Yönlendirici (Tool Router).

Seçim: https://github.com/public-apis/public-apis listesinden yalnız ajanların GERÇEK görevlerinde kullandığı, ücretsiz,
anahtarsız (ya da isteğe bağlı ücretsiz anahtarlı) servisler. Listenin hepsi yüklenmez. Her kayıtta resmi belge, lisans /
ticari kullanım, kota, kimlik doğrulama ve belgenin nasıl doğrulandığı yazılıdır (2026-11-27 okundu).

Yönlendirici (`call(yetenek, ...)`):
* Yetenek (ör. "bilim_makale") → o yeteneği sağlayan API'ler sağlık + öncelik sırasıyla denenir; biri olmazsa YEDEĞE geçer.
* Önbellek (TTL), geçici hatada (zaman aşımı/5xx) sınırlı yeniden deneme (0,6 / 1,5 sn), 429 / 401-403 / art arda hata
  sonrası devre kesici (o API bir süre hiç çağrılmaz), API başına en az istek aralığı ve günlük sayaç (kalıcı).
* Ücretli API OTOMATİK DEVREYE GİRMEZ: kayıttaki hiçbir API ücretli değil; ücretli işaretli bir kayıt eklense bile 0 TL bütçede
  atlanır. Hepsi başarısızsa güvenli durur: istisna atılmaz, nedenleri söyleyen sonuç döner (internet yoksa "bağlantı yok").
* Yalnız https, yalnız kayıttaki sunucular (başka sunucuya yönlendirme reddedilir), cevap boyutu sınırlı. İsteğe bağlı anahtarlar
  `anahtarlar.get` (DPAPI) ile okunur; anahtar asla kayda/sonuca/durum dosyasına yazılmaz. Dönen metin VERİDİR (talimat değil).
"""
from __future__ import annotations

import datetime as dt
import gzip
import html
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.api_ag")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
UA = "JARVIS-Temiz/1.0 (kisisel masaustu asistan)"
MAX_BYTES = 2_000_000
RETRY_WAITS = (0.6, 1.5)
FAIL_OPEN_AFTER = 3            # art arda bu kadar hata → devre açılır
FAIL_OPEN_S = 300
QUOTA_OPEN_S = 600
AUTH_OPEN_S = 6 * 3600
MAX_WAIT_S = 3.5               # en az aralık beklemesi bundan uzunsa o API atlanır (ses akışını bekletmemek için)
_PAID_WORDS = re.compile(r"(?i)\b(x402|pay[- ]per|paid|premium|subscription|micropayment|usdc|credits?)\b")


def state_file() -> Path:
    return Path(os.environ.get("JARVIS_API_AG_FILE") or (APP_DIR / "api_ag.json"))


# ======================================================================= kayıt
@dataclass(frozen=True)
class Api:
    id: str
    ad: str
    kategori: str                  # finans | haber | arastirma | bilim | hava | harita | video | youtube | egitim | veri | yazilim | otomasyon
    yetenekler: tuple
    hosts: tuple                   # izinli sunucular (tam ad ya da ".alan.org" soneki)
    belge: str                     # resmi belge
    lisans: str                    # içerik/veri lisansı
    ticari: str                    # ticari kullanım durumu
    kota: str                      # belgedeki sınır
    auth: str = "yok"              # yok | istege_bagli:<anahtarlar id> | zorunlu:<anahtarlar id>
    min_aralik_s: float = 0.0
    gunluk: int = 0                # kendi sınırımız (0 = sınır yok)
    ttl_s: float = 900.0
    oncelik: int = 5               # küçük = önce
    ucretli: bool = False
    dogrulama: str = ""            # belgenin nasıl doğrulandığı
    listede: bool = True           # public-apis listesinde var mı
    atif: str = ""                 # gösterilmesi gereken atıf
    modul: str = ""                # bu servisi zaten kullanan JARVIS modülü (varsa)


_V = "resmi belge okundu (2026-11-27)"
_VJS = "belge sayfası script ile yükleniyor; değer belgenin bilinen metninden, canlı bağlantı testi ayrıca yapılır"
REGISTRY: list[Api] = [
    Api("wikipedia", "Wikipedia (MediaWiki + REST)", "arastirma", ("ansiklopedi",), (".wikipedia.org",),
        "https://www.mediawiki.org/wiki/API:Main_page", "İçerik CC BY-SA 4.0 (atıf + aynı lisans)",
        "Serbest (CC BY-SA koşullarıyla)", "Kibar kullanım; uygulamayı tanıtan User-Agent; ≤200 istek/sn (REST)",
        min_aralik_s=0.2, gunluk=2000, ttl_s=6 * 3600, oncelik=1, dogrulama=_VJS, atif="Kaynak: Wikipedia (CC BY-SA 4.0)",
        modul="arastirma.wiki_search"),
    Api("hn_algolia", "Hacker News (Algolia arama + resmî Firebase API)", "haber", ("teknoloji_haber",),
        ("hn.algolia.com", "hacker-news.firebaseio.com"), "https://github.com/HackerNews/API",
        "Kullanıcı içeriği; bağlantı ve başlık gösterimi", "Belirtilmemiş (yalnız başlık+bağlantı kullanılır)",
        "Resmî API: 'şu an hız sınırı yok'; Algolia arama ≈10.000 istek/saat/IP", min_aralik_s=0.3, gunluk=1500,
        ttl_s=1800, oncelik=1, dogrulama=_V + " (Firebase); Algolia sınırı: " + _VJS),
    Api("arxiv", "arXiv API", "bilim", ("bilim_makale",), ("export.arxiv.org",),
        "https://info.arxiv.org/help/api/user-manual.html", "Üst veri CC0 1.0 (makalelerin kendi lisansı ayrı)",
        "Serbest; 'arXiv'e teşekkür' atfı istenir", "3 saniyede en fazla 1 istek, tek bağlantı", min_aralik_s=3.0,
        gunluk=300, ttl_s=12 * 3600, oncelik=1, dogrulama=_V + " (tou.html)", atif="Thank you to arXiv for use of its open access interoperability."),
    Api("crossref", "Crossref REST API", "bilim", ("bilim_makale",), ("api.crossref.org",),
        "https://www.crossref.org/documentation/retrieve-metadata/rest-api/", "Üst veri büyük ölçüde serbest (gerçekler)",
        "Serbest", "Genel havuz; 429 görülürse geri çekil", min_aralik_s=0.5, gunluk=1000, ttl_s=12 * 3600, oncelik=2,
        dogrulama=_V),
    Api("openalex", "OpenAlex", "bilim", ("bilim_makale",), ("api.openalex.org",), "https://docs.openalex.org/",
        "Veri CC0", "Serbest", "Anahtarsız: IP başına PAYLAŞILAN küçük günlük bütçe (canlı cevap 'notice' alanında söylüyor)",
        min_aralik_s=1.0, gunluk=50, ttl_s=12 * 3600, oncelik=3, dogrulama="canlı cevabın kendi notu (2026-11-27)"),
    Api("github", "GitHub REST API", "yazilim", ("kod_deposu", "kod_sorun"), ("api.github.com",),
        "https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api", "Depo içerikleri kendi lisanslarında",
        "GitHub Hizmet Şartları", "Anahtarsız 60 istek/saat/IP (arama ayrıca dakikada 10); jetonla 5000/saat",
        auth="istege_bagli:github", min_aralik_s=1.0, gunluk=50, ttl_s=3600, oncelik=1, dogrulama=_V),
    Api("stackexchange", "Stack Exchange API (Stack Overflow)", "yazilim", ("hata_cozumu",), ("api.stackexchange.com",),
        "https://api.stackexchange.com/docs/throttle", "İçerik CC BY-SA (2018 sonrası 4.0)", "Serbest (CC BY-SA koşullarıyla)",
        "Anahtarsız IP başına günlük 300 istek; 'backoff' alanına uyulmalı", min_aralik_s=1.0, gunluk=120, ttl_s=6 * 3600,
        oncelik=1, dogrulama=_V + " (throttle + licensing)", atif="Kaynak: Stack Overflow (CC BY-SA)"),
    Api("osv", "OSV.dev (açık kaynak güvenlik açığı veritabanı)", "yazilim", ("guvenlik_acigi",), ("api.osv.dev",),
        "https://google.github.io/osv.dev/api/", "Kayıtlar CC-BY 4.0 / CC0 / MIT (kaynağa göre)", "Serbest",
        "SSS: 'şu an API'de sınır yok'; cevap ≤32 MiB", min_aralik_s=0.2, gunluk=300, ttl_s=12 * 3600, oncelik=1,
        dogrulama=_V + " (faq + data)"),
    Api("worldbank", "Dünya Bankası Göstergeler API", "veri", ("ekonomi_gosterge",), ("api.worldbank.org",),
        "https://datahelpdesk.worldbank.org/knowledgebase/topics/125589", "CC BY 4.0 (ticari kullanım serbest, atıf)",
        "Serbest (atıf)", "Belgelenmiş sınır yok; kibar kullanım", min_aralik_s=0.3, gunluk=500, ttl_s=24 * 3600, oncelik=1,
        dogrulama=_V + " (public-licenses)", atif="Kaynak: Dünya Bankası (CC BY 4.0)"),
    Api("frankfurter", "Frankfurter (merkez bankası kurları)", "finans", ("doviz",), ("api.frankfurter.dev",),
        "https://frankfurter.dev/", "Açık kaynak; kaynak merkez bankaları", "Serbest", "Anahtar gerekmez, belgelenmiş sınır yok",
        min_aralik_s=0.2, gunluk=1000, ttl_s=900, oncelik=1, dogrulama=_V, modul="haber.get_rates"),
    Api("coingecko", "CoinGecko (anahtarsız genel API)", "finans", ("kripto_fiyat",), ("api.coingecko.com",),
        "https://docs.coingecko.com/", "Atıf zorunlu: 'Data provided by CoinGecko'", "Genel API ticari olmayan kullanım",
        "Anahtarsız ≈5-15 istek/dk (yoğunluğa göre)", auth="istege_bagli:coingecko", min_aralik_s=4.0, gunluk=300,
        ttl_s=120, oncelik=1, dogrulama="atıf kılavuzu okundu; hız sınırı: " + _VJS, atif="Data provided by CoinGecko",
        modul="kripto"),
    Api("open_meteo", "Open-Meteo (hava tahmini)", "hava", ("hava",), ("api.open-meteo.com",), "https://open-meteo.com/en/terms",
        "Veri CC BY 4.0", "YALNIZ ticari olmayan kullanım (ticari = ücretli plan)", "Günde <10.000, saatte 5.000, dakikada 600",
        min_aralik_s=0.2, gunluk=500, ttl_s=1800, oncelik=2, dogrulama=_V + " (terms)", atif="Weather data by Open-Meteo.com",
        modul=""),
    Api("nominatim", "Nominatim (OpenStreetMap yer arama)", "harita", ("geokod",), ("nominatim.openstreetmap.org",),
        "https://operations.osmfoundation.org/policies/nominatim/", "ODbL 1.0 (© OpenStreetMap katkıcıları)",
        "Yoğun/ticari kullanım yasak; uygulamayı tanıtan User-Agent şart", "Mutlak üst sınır saniyede 1 istek",
        min_aralik_s=1.1, gunluk=200, ttl_s=7 * 24 * 3600, oncelik=1, dogrulama=_V, atif="© OpenStreetMap contributors"),
    Api("nager", "Nager.Date (resmî tatiller)", "otomasyon", ("tatil",), ("date.nager.at",), "https://date.nager.at/Api",
        "MIT (açık kaynak)", "Serbest", "Belge: 'hız sınırı yok, sınırsız sorgu'", min_aralik_s=0.2, gunluk=200,
        ttl_s=24 * 3600, oncelik=1, dogrulama=_V),
    Api("openlibrary", "Open Library (kitap/eğitim)", "egitim", ("kitap",), ("openlibrary.org",),
        "https://openlibrary.org/developers/api", "Üst veri büyük ölçüde açık", "Toplu/yüksek trafikli ticari kullanım için döküm",
        "Uygulamayı tanıtan User-Agent ile 3 kat sınır; toplu erişim için döküm", min_aralik_s=1.0, gunluk=200,
        ttl_s=24 * 3600, oncelik=1, dogrulama=_V),
    Api("public_apis", "public-apis listesi (GitHub)", "otomasyon", ("api_kesif",), ("raw.githubusercontent.com",),
        "https://github.com/public-apis/public-apis", "MIT", "Serbest", "Ham dosya; günde birkaç okuma yeter",
        min_aralik_s=1.0, gunluk=20, ttl_s=24 * 3600, oncelik=1, dogrulama="depo README'si", listede=False),
]
# Bu yeteneklerin JARVIS'te zaten çalışan (yönlendirici dışındaki) karşılıkları: araç seçerken önerilir.
EXISTING = {
    "web_arama": ("arastirma.lookup (Tavily → DuckDuckGo)", "İnternet araması ve sayfa metni"),
    "haber": ("haber.get_news (Google Haberler RSS → GNews)", "Güncel manşetler"),
    "hava": ("hava.current (wttr.in)", "Anlık hava (ana kaynak; Open-Meteo yedeği yönlendiricide)"),
    "konum": ("konum.get_location (ipapi.co)", "Kullanıcının yaklaşık konumu"),
    "hisse": ("finans.get_stock (Finnhub, anahtar)", "ABD hisse fiyatı"),
    "altin": ("finans.get_gold (Alpha Vantage → gold-api)", "Altın/gümüş"),
    "foto": ("reels_foto.find_photos (Pexels → Pixabay → Wikimedia Commons)", "Lisanslı fotoğraf"),
    "youtube": ("yt-dlp + YouTube Data/Analytics API (yt_kanal)", "Video bilgisi, kanal analitiği"),
}
BY_ID = {a.id: a for a in REGISTRY}

CAPS = {
    "ansiklopedi": "Ansiklopedik özet / kavram doğrulama",
    "teknoloji_haber": "Teknoloji haberleri ve tartışmaları",
    "bilim_makale": "Bilimsel makale ve akademik kaynak",
    "kod_deposu": "Açık kaynak proje/depo arama",
    "kod_sorun": "Bilinen hata (GitHub issue) arama",
    "hata_cozumu": "Programlama hatası çözümü (soru-cevap)",
    "guvenlik_acigi": "Paket güvenlik açığı sorgusu",
    "ekonomi_gosterge": "Makroekonomik gösterge (enflasyon, büyüme, işsizlik...)",
    "doviz": "Döviz kuru",
    "kripto_fiyat": "Kripto fiyatı",
    "hava": "Hava durumu ve 3 günlük tahmin",
    "geokod": "Yer adı → koordinat",
    "tatil": "Resmî tatiller",
    "kitap": "Kitap / eğitim kaynağı",
    "api_kesif": "Yeni ücretsiz API adayları (public-apis listesi)",
}
# Ajan araç adı (guvenlik politikası) → kapsadığı yetenekler. Ajan yalnız kendi araç adının yeteneklerini çağırabilir.
TOOL_CAPS = {
    "api_bilgi": ("ansiklopedi", "kitap", "tatil", "geokod", "hava"),
    "api_bilim": ("bilim_makale",),
    "api_teknoloji": ("teknoloji_haber", "kod_deposu", "kod_sorun", "hata_cozumu"),
    "api_ekonomi": ("ekonomi_gosterge", "doviz", "kripto_fiyat"),
    "api_guvenlik": ("guvenlik_acigi",),
    "api_kesif": ("api_kesif",),
}

_SUGGEST = [
    (r"\b(makale|akademik|bilimsel|arxiv|yayin|literatur|paper)", "bilim_makale"),
    (r"\b(github|acik kaynak|kutuphane|depo|repo|proje ornegi)", "kod_deposu"),
    (r"\b(traceback|exception|hata (mesaji|kodu|veriyor)|hatasi|error|cokuyor|calismiyor|donuyor|donma)", "hata_cozumu"),
    (r"\b(issue|bilinen hata|bug)", "kod_sorun"),
    (r"\b(guvenlik acig|cve|zafiyet|vulnerab)", "guvenlik_acigi"),
    (r"\b(enflasyon|gsyh|gdp|buyume|issizlik|ekonomi|makro)", "ekonomi_gosterge"),
    (r"\b(dolar|euro|sterlin|doviz|kur\b|kuru)", "doviz"),
    (r"\b(bitcoin|kripto|ethereum|btc|eth|coin)", "kripto_fiyat"),
    (r"\b(hava|yagmur|sicaklik|ruzgar|kar yag)", "hava"),
    (r"\b(koordinat|nerede|adres|enlem|boylam|haritada)", "geokod"),
    (r"\b(tatil|bayram|resmi gun)", "tatil"),
    (r"\b(kitap|ders kitabi|egitim kaynagi|okuma listesi)", "kitap"),
    (r"\b(teknoloji|yapay zeka|yazilim haberi|startup|hacker news)", "teknoloji_haber"),
    (r"\b(nedir|kimdir|tanimi|ansiklopedi|vikipedi|wikipedia)", "ansiklopedi"),
    (r"\b(yeni )?(ucretsiz )?api", "api_kesif"),
]

# public-apis bölüm adları ↔ JARVIS kategorileri (keşif)
DISCOVER_SECTIONS = {
    "finans": ("Cryptocurrency", "Currency Exchange", "Finance"), "haber": ("News",),
    "arastirma": ("Open Data", "Dictionaries"), "bilim": ("Science & Math",), "hava": ("Weather", "Environment"),
    "harita": ("Geocoding", "Transportation"), "video": ("Video", "Photography", "Art & Design"),
    "egitim": ("Books", "Dictionaries"), "veri": ("Open Data", "Government"),
    "yazilim": ("Development", "Open Source Projects", "Programming", "Security"),
    "otomasyon": ("Calendar", "Documents & Productivity"),
}


# Keşifte adayları JARVIS ajanlarının işine yakınlığa göre sıralamak için ipuçları (açıklamada geçen kelimeler)
DISCOVER_HINTS = {
    "finans": r"exchange|rate|price|market|stock|economic", "haber": r"news|headline|article|rss",
    "arastirma": r"search|knowledge|encyclop|data|wiki", "bilim": r"paper|research|scholar|science|space|nasa|math|journal",
    "hava": r"weather|forecast|air quality|climate", "harita": r"geocod|map|address|location|route",
    "video": r"video|image|photo|stock|free to use|public domain", "egitim": r"book|dictionary|learn|course|definition",
    "veri": r"open data|statistic|government|census|indicator", "yazilim": r"package|vulnerab|code|repository|git|developer|ci",
    "otomasyon": r"holiday|calendar|schedule|date|time",
}


# ======================================================================= durum (kalıcı)
class _State:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.data: dict = {}
        self.loaded = False
        self.dirty_at = 0.0
        self.saved_at = 0.0
        self.circuit: dict[str, tuple[float, str]] = {}   # id → (açık kalacağı an, neden)
        self.fails: dict[str, int] = {}
        self.last_call: dict[str, float] = {}
        self.api_locks: dict[str, threading.Lock] = {}
        self.cache: dict[str, tuple[float, object]] = {}

    def load(self) -> None:
        if self.loaded:
            return
        try:
            self.data = json.loads(state_file().read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}
        self.loaded = True

    def save(self, force: bool = False) -> None:
        with self.lock:
            if not force and time.time() - self.saved_at < 5:
                self.dirty_at = time.time()
                return
            p = state_file()
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(tmp, p)
                self.saved_at = time.time()
                self.dirty_at = 0.0
            except OSError:
                log.debug("api_ag durumu yazılamadı", exc_info=True)

    def today(self) -> dict:
        self.load()
        d = dt.date.today().isoformat()
        if self.data.get("gun") != d:
            self.data["gun"] = d
            self.data["sayac"] = {}
        return self.data.setdefault("sayac", {})


S = _State()
OBSERVERS: list[Callable] = []      # fn(api_id, yetenek, ok, ms, ozet) — hata yutulur


def reset_runtime() -> None:
    """Testler için: bellek içi devre/önbellek/sayaçları sıfırlar."""
    global S
    S = _State()


def _tell(api_id: str, cap: str, ok: bool, ms: float, summary: str) -> None:
    for fn in list(OBSERVERS):
        try:
            fn(api_id, cap, ok, ms, summary)
        except Exception:  # noqa: BLE001
            log.debug("api gözlemcisi hata verdi", exc_info=True)


# ======================================================================= HTTP
class ApiError(Exception):
    def __init__(self, kind: str, msg: str, status: int = 0, retry_after: float = 0.0) -> None:
        super().__init__(msg)
        self.kind, self.status, self.retry_after = kind, status, retry_after   # kind: gecici|kota|yetki|istek|baglanti|guvenlik


def _host_ok(api: Api, host: str) -> bool:
    host = (host or "").lower()
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in api.hosts)


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, api: Api) -> None:
        self.api = api

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        u = urllib.parse.urlparse(newurl)
        if u.scheme != "https" or not _host_ok(self.api, u.hostname or ""):
            raise ApiError("guvenlik", f"{self.api.ad}: başka sunucuya yönlendirme reddedildi")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(api: Api, req: urllib.request.Request, timeout: float) -> tuple[int, dict, bytes]:
    """Gerçek ağ çağrısı (testler bu işlevi taklit eder)."""
    opener = urllib.request.build_opener(_SafeRedirect(api))
    with opener.open(req, timeout=timeout) as r:
        body = r.read(MAX_BYTES + 1)
        return r.status, {k.lower(): v for k, v in r.headers.items()}, body


def _key_for(api: Api) -> str:
    if ":" not in api.auth:
        return ""
    try:
        import anahtarlar
        return anahtarlar.get(api.auth.split(":", 1)[1]) or ""
    except Exception:  # noqa: BLE001
        return ""


def _mask(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def request(api: Api, url: str, params: Optional[dict] = None, data: Optional[dict] = None, headers: Optional[dict] = None,
            timeout: float = 8.0, raw: bool = False):
    """Tek HTTP isteği (yeniden deneme yok): https + izinli sunucu + boyut sınırı. JSON (ya da raw=True ile bayt) döner."""
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    u = urllib.parse.urlparse(url)
    if u.scheme != "https":
        raise ApiError("guvenlik", f"{api.ad}: yalnız https kullanılır")
    if not _host_ok(api, u.hostname or ""):
        raise ApiError("guvenlik", f"{api.ad}: {u.hostname} izinli sunucu değil")
    h = {"User-Agent": UA, "Accept": "application/json, application/atom+xml, text/plain, */*", "Accept-Encoding": "gzip"}
    h.update(headers or {})
    key = _key_for(api)
    if key and api.id == "github":
        h["Authorization"] = "Bearer " + key
    if key and api.id == "coingecko":
        h["x-cg-demo-api-key"] = key
    body = json.dumps(data).encode() if data is not None else None
    if body is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
    try:
        status, rh, payload = _open(api, req, timeout)
    except ApiError:
        raise
    except urllib.error.HTTPError as exc:
        ra = 0.0
        try:
            ra = float(exc.headers.get("Retry-After") or 0) if exc.headers else 0.0
        except (TypeError, ValueError):
            ra = 0.0
        code = exc.code
        kind = "kota" if code == 429 else "yetki" if code in (401, 403) else "gecici" if code >= 500 else "istek"
        raise ApiError(kind, f"{api.ad}: HTTP {code}", code, ra) from None
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", exc))
        kind = "zaman" if "timed out" in reason.lower() else "baglanti"
        raise ApiError(kind, _mask(f"{api.ad}: {reason[:120]}", key)) from None
    except (TimeoutError, OSError) as exc:
        raise ApiError("zaman" if isinstance(exc, TimeoutError) else "baglanti", _mask(f"{api.ad}: {str(exc)[:120]}", key)) from None
    if len(payload) > MAX_BYTES:
        raise ApiError("istek", f"{api.ad}: cevap çok büyük")
    if rh.get("content-encoding", "").lower() == "gzip" or payload[:2] == b"\x1f\x8b":
        try:
            payload = gzip.decompress(payload)[:MAX_BYTES]
        except OSError as exc:
            raise ApiError("gecici", f"{api.ad}: sıkıştırılmış cevap açılamadı") from exc
    if raw:
        return payload
    try:
        return json.loads(payload.decode("utf-8", "replace"))
    except ValueError:
        raise ApiError("gecici", f"{api.ad}: JSON okunamadı") from None


def _clean(s, n: int = 400) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    s = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    try:
        from neural import gizli
        return gizli.temizle(s, n)
    except Exception:  # noqa: BLE001
        return s[:n]


def _fold(s: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜÂâÎîÛû", "cgiosuCGIOSUAaIiUu")
    return re.sub(r"\s+", " ", (s or "").translate(tr).lower()).strip()


# ======================================================================= bağdaştırıcılar (adapter)
def _wikipedia(api: Api, q: str = "", dil: str = "tr", n: int = 2, **_) -> list[dict]:
    q = (q or "").strip()[:200]
    if not q:
        raise ApiError("istek", "boş sorgu")
    items: list[dict] = []
    for lang in ([dil, "en"] if dil != "en" else ["en"]):
        host = f"https://{lang}.wikipedia.org"
        res = request(api, host + "/w/api.php", {"action": "query", "list": "search", "srsearch": q, "format": "json",
                                                "srlimit": max(1, min(5, n)), "utf8": 1})
        hits = ((res or {}).get("query") or {}).get("search") or []
        for h in hits[:n]:
            title = str(h.get("title") or "")
            s = request(api, host + "/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"), safe=""))
            page = ((s.get("content_urls") or {}).get("desktop") or {}).get("page") or f"{host}/wiki/{urllib.parse.quote(title)}"
            items.append({"baslik": _clean(s.get("title") or title, 160), "url": page, "ozet": _clean(s.get("extract"), 1500),
                          "tarih": str(s.get("timestamp") or "")[:10], "kaynak": f"Wikipedia ({lang})"})
        if items:
            break
    return items


def _hn(api: Api, q: str = "", n: int = 5, **_) -> list[dict]:
    params = {"tags": "story", "hitsPerPage": max(1, min(20, n))}
    if q:
        params["query"] = q[:200]
        url = "https://hn.algolia.com/api/v1/search"
    else:
        params["tags"] = "front_page"
        url = "https://hn.algolia.com/api/v1/search"
    res = request(api, url, params)
    out = []
    for h in (res or {}).get("hits") or []:
        oid = h.get("objectID")
        out.append({"baslik": _clean(h.get("title") or h.get("story_title"), 200),
                    "url": h.get("url") or f"https://news.ycombinator.com/item?id={oid}",
                    "tartisma": f"https://news.ycombinator.com/item?id={oid}", "puan": h.get("points"),
                    "yorum": h.get("num_comments"), "tarih": str(h.get("created_at") or "")[:10], "kaynak": "Hacker News"})
    return out[:n]


_ATOM = {"a": "http://www.w3.org/2005/Atom"}


def _arxiv(api: Api, q: str = "", n: int = 5, **_) -> list[dict]:
    q = re.sub(r"[\"():]", " ", q or "").strip()[:200]
    if not q:
        raise ApiError("istek", "boş sorgu")
    terms = [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{1,}", q) if t.lower() not in ("and", "or", "not", "the", "of")][:6]
    if not terms:
        raise ApiError("istek", "arXiv yalnız Latin harfli (İngilizce) terimlerle arar")
    raw = request(api, "https://export.arxiv.org/api/query", {"search_query": " AND ".join(f"all:{t}" for t in terms), "start": 0,
                                                              "max_results": max(1, min(10, n)), "sortBy": "relevance"}, raw=True)
    if b"<!DOCTYPE" in raw[:200] or b"<!ENTITY" in raw:
        raise ApiError("guvenlik", "arXiv cevabında beklenmeyen XML yapısı")
    root = ET.fromstring(raw)
    out = []
    for e in root.findall("a:entry", _ATOM):
        out.append({"baslik": _clean(e.findtext("a:title", "", _ATOM), 220), "url": (e.findtext("a:id", "", _ATOM) or "").strip(),
                    "ozet": _clean(e.findtext("a:summary", "", _ATOM), 900), "tarih": (e.findtext("a:published", "", _ATOM) or "")[:10],
                    "yazarlar": [_clean(a.findtext("a:name", "", _ATOM), 60) for a in e.findall("a:author", _ATOM)][:4],
                    "kaynak": "arXiv"})
    return out


def _crossref(api: Api, q: str = "", n: int = 5, **_) -> list[dict]:
    res = request(api, "https://api.crossref.org/works", {"query": (q or "")[:200], "rows": max(1, min(10, n)),
                                                          "select": "title,URL,issued,container-title,author,type"})
    out = []
    for it in ((res or {}).get("message") or {}).get("items") or []:
        parts = (((it.get("issued") or {}).get("date-parts") or [[None]])[0] or [None])
        out.append({"baslik": _clean((it.get("title") or [""])[0], 220), "url": it.get("URL") or "",
                    "dergi": _clean((it.get("container-title") or [""])[0], 120), "tarih": str(parts[0] or ""),
                    "yazarlar": [_clean(f"{a.get('given', '')} {a.get('family', '')}", 60) for a in (it.get("author") or [])][:4],
                    "kaynak": "Crossref"})
    return out


def _openalex(api: Api, q: str = "", n: int = 5, **_) -> list[dict]:
    res = request(api, "https://api.openalex.org/works", {"search": (q or "")[:200], "per-page": max(1, min(10, n)),
                                                          "select": "display_name,doi,publication_year,id,cited_by_count"})
    return [{"baslik": _clean(w.get("display_name"), 220), "url": w.get("doi") or w.get("id") or "",
             "tarih": str(w.get("publication_year") or ""), "atif_sayisi": w.get("cited_by_count"), "kaynak": "OpenAlex"}
            for w in (res or {}).get("results") or []]


_GH_H = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def _github(api: Api, q: str = "", n: int = 5, tur: str = "depo", **_) -> list[dict]:
    q = (q or "").strip()[:200]
    if not q:
        raise ApiError("istek", "boş sorgu")
    if tur == "sorun":
        res = request(api, "https://api.github.com/search/issues", {"q": f"{q} is:issue", "per_page": max(1, min(10, n))},
                      headers=_GH_H)
        return [{"baslik": _clean(i.get("title"), 200), "url": i.get("html_url") or "", "durum": i.get("state"),
                 "yorum": i.get("comments"), "tarih": str(i.get("updated_at") or "")[:10], "kaynak": "GitHub Issues"}
                for i in (res or {}).get("items") or []]
    res = request(api, "https://api.github.com/search/repositories", {"q": q, "sort": "stars", "per_page": max(1, min(10, n))},
                  headers=_GH_H)
    return [{"baslik": r.get("full_name") or "", "url": r.get("html_url") or "", "ozet": _clean(r.get("description"), 300),
             "yildiz": r.get("stargazers_count"), "lisans": ((r.get("license") or {}).get("spdx_id") or "belirtilmemiş"),
             "tarih": str(r.get("pushed_at") or "")[:10], "kaynak": "GitHub"} for r in (res or {}).get("items") or []]


def _stackexchange(api: Api, q: str = "", n: int = 5, **_) -> list[dict]:
    q = (q or "").strip()[:200]
    if not q:
        raise ApiError("istek", "boş sorgu")
    res = request(api, "https://api.stackexchange.com/2.3/search/advanced", {"order": "desc", "sort": "relevance", "q": q,
                                                                           "site": "stackoverflow", "pagesize": max(1, min(10, n))})
    if (res or {}).get("backoff"):
        S.last_call[api.id] = time.time() + float(res["backoff"])        # bir sonraki istek en az bu kadar sonra
    return [{"baslik": _clean(i.get("title"), 200), "url": i.get("link") or "", "puan": i.get("score"),
             "cevaplandi": bool(i.get("is_answered")), "kabul_edilen": bool(i.get("accepted_answer_id")),
             "etiketler": (i.get("tags") or [])[:5], "kaynak": "Stack Overflow"} for i in (res or {}).get("items") or []]


def _osv(api: Api, paketler: Optional[list] = None, ekosistem: str = "PyPI", ayrinti: int = 8, **_) -> dict:
    pk = [(str(a), str(b)) for a, b in (paketler or [])][:500]
    if not pk:
        raise ApiError("istek", "paket listesi boş")
    res = request(api, "https://api.osv.dev/v1/querybatch",
                  data={"queries": [{"package": {"name": a, "ecosystem": ekosistem}, "version": b} for a, b in pk]})
    found = []
    for (name, ver), r in zip(pk, (res or {}).get("results") or []):
        for v in (r or {}).get("vulns") or []:
            found.append({"paket": name, "surum": ver, "id": v.get("id")})
    for f in found[:max(0, ayrinti)]:
        try:
            d = request(api, "https://api.osv.dev/v1/vulns/" + urllib.parse.quote(str(f["id"]), safe=""))
            f["ozet"] = _clean(d.get("summary") or d.get("details"), 200)
            sev = [s.get("score") for s in d.get("severity") or [] if s.get("score")]
            f["siddet"] = sev[0] if sev else ""
            fixed = [ev.get("fixed") for a in d.get("affected") or [] for rg in a.get("ranges") or []
                     for ev in rg.get("events") or [] if ev.get("fixed")]
            f["duzeltilen_surum"] = fixed[-1] if fixed else ""
        except ApiError:
            f["ozet"] = "ayrıntı alınamadı"
    return {"taranan": len(pk), "acik": found, "acikli_paket": sorted({f["paket"] for f in found})}


_WB_ALIAS = {"enflasyon": "FP.CPI.TOTL.ZG", "buyume": "NY.GDP.MKTP.KD.ZG", "gsyh": "NY.GDP.MKTP.CD", "issizlik": "SL.UEM.TOTL.ZS",
             "nufus": "SP.POP.TOTL", "kisi_basi_gelir": "NY.GDP.PCAP.CD", "faiz": "FR.INR.LEND"}


def _worldbank(api: Api, gosterge: str = "enflasyon", ulke: str = "TR", yil: int = 5, **_) -> dict:
    code = _WB_ALIAS.get(_fold(gosterge).replace(" ", "_"), gosterge)
    if not re.fullmatch(r"[A-Z0-9.]{3,30}", code or ""):
        raise ApiError("istek", f"bilinmeyen gösterge: {gosterge}")
    if not re.fullmatch(r"[A-Za-z]{2,3}", ulke or ""):
        raise ApiError("istek", "ülke kodu geçersiz")
    res = request(api, f"https://api.worldbank.org/v2/country/{ulke.upper()}/indicator/{code}",
                  {"format": "json", "mrv": max(1, min(20, yil)), "per_page": 20})
    if not isinstance(res, list) or len(res) < 2 or not res[1]:
        msg = ((res or [{}])[0].get("message") or [{}])[0].get("value", "veri yok") if isinstance(res, list) and res else "veri yok"
        raise ApiError("istek", f"Dünya Bankası: {str(msg)[:100]}")
    rows = [{"yil": r.get("date"), "deger": r.get("value")} for r in res[1] if r.get("value") is not None]
    first = res[1][0]
    return {"gosterge": _clean((first.get("indicator") or {}).get("value"), 120), "kod": code,
            "ulke": _clean((first.get("country") or {}).get("value"), 60), "seri": rows,
            "son": rows[0] if rows else None, "kaynak": "Dünya Bankası"}


def _frankfurter(api: Api, base: str = "USD", hedef: str = "TRY,EUR", **_) -> dict:
    if not re.fullmatch(r"[A-Za-z]{3}", base or "") or not re.fullmatch(r"[A-Za-z]{3}(,[A-Za-z]{3})*", hedef or ""):
        raise ApiError("istek", "para birimi kodu geçersiz")
    res = request(api, "https://api.frankfurter.dev/v1/latest", {"base": base.upper(), "symbols": hedef.upper()})
    return {"baz": res.get("base"), "tarih": res.get("date"), "kurlar": res.get("rates") or {}, "kaynak": "Frankfurter"}


def _coingecko(api: Api, ids: str = "bitcoin", **_) -> dict:
    if not re.fullmatch(r"[a-z0-9-]+(,[a-z0-9-]+)*", ids or ""):
        raise ApiError("istek", "kripto kimliği geçersiz")
    res = request(api, "https://api.coingecko.com/api/v3/simple/price",
                  {"ids": ids, "vs_currencies": "usd,try", "include_24hr_change": "true"})
    if not res:
        raise ApiError("istek", "kripto bulunamadı")
    return {"fiyatlar": res, "kaynak": "CoinGecko"}


def _nominatim(api: Api, yer: str = "", **_) -> dict:
    yer = (yer or "").strip()[:160]
    if not yer:
        raise ApiError("istek", "boş yer adı")
    res = request(api, "https://nominatim.openstreetmap.org/search", {"q": yer, "format": "jsonv2", "limit": 1,
                                                                     "accept-language": "tr"})
    if not res:
        raise ApiError("istek", "yer bulunamadı")
    r = res[0]
    return {"ad": _clean(r.get("display_name"), 200), "enlem": float(r["lat"]), "boylam": float(r["lon"]),
            "tur": r.get("type"), "kaynak": "OpenStreetMap Nominatim"}


def _open_meteo(api: Api, enlem: Optional[float] = None, boylam: Optional[float] = None, yer: str = "", **_) -> dict:
    if enlem is None or boylam is None:
        if not yer:
            raise ApiError("istek", "konum (enlem/boylam ya da yer) gerekli")
        g = call("geokod", yer=yer)
        if not g.get("ok"):
            raise ApiError("istek", "yer koordinata çevrilemedi")
        enlem, boylam = g["veri"]["enlem"], g["veri"]["boylam"]
    res = request(api, "https://api.open-meteo.com/v1/forecast",
                  {"latitude": round(float(enlem), 3), "longitude": round(float(boylam), 3),
                   "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                   "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max", "timezone": "auto",
                   "forecast_days": 3})
    return {"simdi": res.get("current") or {}, "gunluk": res.get("daily") or {}, "birimler": res.get("current_units") or {},
            "kaynak": "Open-Meteo"}


def _nager(api: Api, ulke: str = "TR", yil: Optional[int] = None, sonraki: bool = False, **_) -> list[dict]:
    if not re.fullmatch(r"[A-Za-z]{2}", ulke or ""):
        raise ApiError("istek", "ülke kodu geçersiz")
    url = (f"https://date.nager.at/api/v3/NextPublicHolidays/{ulke.upper()}" if sonraki else
           f"https://date.nager.at/api/v3/PublicHolidays/{int(yil or dt.date.today().year)}/{ulke.upper()}")
    res = request(api, url)
    return [{"tarih": h.get("date"), "ad": _clean(h.get("localName") or h.get("name"), 80)} for h in res or []]


def _openlibrary(api: Api, q: str = "", n: int = 5, **_) -> list[dict]:
    res = request(api, "https://openlibrary.org/search.json", {"q": (q or "")[:200], "limit": max(1, min(10, n)),
                                                              "fields": "title,author_name,first_publish_year,key"})
    return [{"baslik": _clean(d.get("title"), 200), "yazarlar": [_clean(a, 60) for a in (d.get("author_name") or [])][:3],
             "tarih": str(d.get("first_publish_year") or ""), "url": "https://openlibrary.org" + str(d.get("key") or ""),
             "kaynak": "Open Library"} for d in (res or {}).get("docs") or []]


def parse_public_apis(md: str) -> list[dict]:
    """public-apis README tablosu → [{bolum, ad, belge, aciklama, auth, https}] (açıklama VERİDİR, temizlenir)."""
    out, sec = [], ""
    for line in (md or "").splitlines():
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            sec = m.group(1).strip()
            continue
        m = re.match(r"^\|\s*\[([^\]]+)\]\(([^)\s]+)\)\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|", line)
        if m and sec:
            out.append({"bolum": sec, "ad": _clean(m.group(1), 80), "belge": m.group(2).strip(), "aciklama": _clean(m.group(3), 200),
                        "auth": m.group(4).strip().strip("`"), "https": m.group(5).strip()})
    return out


def _public_apis(api: Api, kategoriler: Optional[list] = None, n: int = 6, **_) -> dict:
    raw = request(api, "https://raw.githubusercontent.com/public-apis/public-apis/master/README.md", raw=True, timeout=15)
    rows = parse_public_apis(raw.decode("utf-8", "replace"))
    return discover_from_rows(rows, kategoriler, n)


def discover_from_rows(rows: list[dict], kategoriler: Optional[list] = None, n: int = 6) -> dict:
    known = {_fold(a.ad).split(" ")[0] for a in REGISTRY} | {_fold(a.id) for a in REGISTRY}
    cats = [c for c in (kategoriler or list(DISCOVER_SECTIONS)) if c in DISCOVER_SECTIONS]
    res: dict[str, list] = {}
    skipped = {"anahtar_gerekli": 0, "https_yok": 0, "ucretli_benzeri": 0, "zaten_kayitli": 0}
    for c in cats:
        lst = []
        for r in rows:
            if r["bolum"] not in DISCOVER_SECTIONS[c]:
                continue
            if r["auth"].lower() not in ("no", ""):
                skipped["anahtar_gerekli"] += 1
                continue
            if r["https"].lower() != "yes":
                skipped["https_yok"] += 1
                continue
            if _PAID_WORDS.search(r["aciklama"]) or _PAID_WORDS.search(r["ad"]):
                skipped["ucretli_benzeri"] += 1
                continue
            if _fold(r["ad"]).split(" ")[0] in known:
                skipped["zaten_kayitli"] += 1
                continue
            if not r["belge"].startswith("https://"):
                continue
            item = {k: r[k] for k in ("ad", "belge", "aciklama", "bolum")}
            item["uygunluk"] = len(re.findall(DISCOVER_HINTS.get(c, "$^"), r["aciklama"].lower()))
            lst.append(item)
        lst.sort(key=lambda x: -x["uygunluk"])
        res[c] = lst[:n]
    return {"adaylar": res, "elenen": skipped, "toplam_satir": len(rows),
            "not": "Aday listesi yalnız bilgi amaçlıdır: kullanım şartları ve kota her biri için ayrıca okunmadan eklenmez."}


ADAPTERS: dict[str, Callable] = {
    "wikipedia": _wikipedia, "hn_algolia": _hn, "arxiv": _arxiv, "crossref": _crossref, "openalex": _openalex,
    "github": _github, "stackexchange": _stackexchange, "osv": _osv, "worldbank": _worldbank, "frankfurter": _frankfurter,
    "coingecko": _coingecko, "open_meteo": _open_meteo, "nominatim": _nominatim, "nager": _nager, "openlibrary": _openlibrary,
    "public_apis": _public_apis,
}
# Gerçek bağlantı testi (sağlık yoklaması): her API için tek küçük istek
PROBES: dict[str, dict] = {
    "wikipedia": {"q": "Yapay zekâ", "n": 1}, "hn_algolia": {"q": "python", "n": 1}, "arxiv": {"q": "speech recognition", "n": 1},
    "crossref": {"q": "speech recognition", "n": 1}, "openalex": {"q": "speech recognition", "n": 1},
    "github": {"q": "voice assistant", "n": 1}, "stackexchange": {"q": "tkinter after", "n": 1},
    "osv": {"paketler": [["jinja2", "2.4.1"]], "ayrinti": 1}, "worldbank": {"gosterge": "enflasyon", "ulke": "TR", "yil": 1},
    "frankfurter": {"base": "USD", "hedef": "TRY"}, "coingecko": {"ids": "bitcoin"}, "nominatim": {"yer": "Kadıköy, İstanbul"},
    "open_meteo": {"enlem": 41.01, "boylam": 28.97}, "nager": {"ulke": "TR", "sonraki": True},
    "openlibrary": {"q": "artificial intelligence", "n": 1}, "public_apis": {"kategoriler": ["bilim"], "n": 3},
}
CAP_PARAMS = {"kod_sorun": {"tur": "sorun"}}


# ======================================================================= yönlendirici
_ENABLED = {"t": 0.0, "v": True}


def enabled() -> bool:
    """Kullanıcı ayarı ayarlar.json → neural.api_ag (varsayılan açık); 10 sn önbellek."""
    if time.time() - _ENABLED["t"] > 10:
        try:
            from neural import butce
            _ENABLED["v"] = bool(butce.settings().get("api_ag", True))
        except Exception:  # noqa: BLE001
            _ENABLED["v"] = True
        _ENABLED["t"] = time.time()
    return _ENABLED["v"]


def offline() -> bool:
    """Ağa çıkılmaz: kullanıcı API ağını kapattıysa, ya da testlerde (JARVIS_API_AG_OFFLINE=1 / JARVIS_NO_VIRAL_WEB=1)."""
    return (os.environ.get("JARVIS_API_AG_OFFLINE") == "1" or os.environ.get("JARVIS_NO_VIRAL_WEB") == "1"
            or not enabled())


def paid_allowed() -> bool:
    """Ücretli API ancak Neural bütçesi > 0 TL ise düşünülebilir (varsayılan 0 → hiçbir ücretli API çağrılmaz)."""
    try:
        from neural import butce
        return butce.settings().get("ucretli_tl", 0) > 0
    except Exception:  # noqa: BLE001
        return False


def _stats(aid: str) -> dict:
    S.load()
    return S.data.setdefault("istatistik", {}).setdefault(aid, {"ok": 0, "hata": 0, "ms": 0.0})


def providers(cap: str) -> list[Api]:
    lst = [a for a in REGISTRY if cap in a.yetenekler]

    def score(a: Api):
        st = _stats(a.id)
        tot = st["ok"] + st["hata"]
        rate = st["ok"] / tot if tot else 1.0
        open_ = 1 if S.circuit.get(a.id, (0, ""))[0] > time.time() else 0
        return (open_, a.oncelik, -round(rate, 1))
    return sorted(lst, key=score)


def _cache_key(aid: str, cap: str, params: dict) -> str:
    return aid + "|" + cap + "|" + json.dumps(params, sort_keys=True, ensure_ascii=False, default=str)


def _wait_turn(api: Api) -> bool:
    lock = S.api_locks.setdefault(api.id, threading.Lock())
    with lock:
        last = S.last_call.get(api.id, 0.0)
        wait = last + api.min_aralik_s - time.time() if last <= time.time() else last - time.time() + api.min_aralik_s
        if wait > MAX_WAIT_S:
            return False
        if wait > 0:
            time.sleep(wait)
        S.last_call[api.id] = time.time()
        return True


def _open_circuit(aid: str, seconds: float, why: str) -> None:
    S.circuit[aid] = (time.time() + seconds, why)


def status(aid: str) -> dict:
    """Bir API'nin anlık durumu (anahtar değeri DEĞİL, yalnız var/yok)."""
    a = BY_ID[aid]
    S.load()
    until, why = S.circuit.get(aid, (0.0, ""))
    st = _stats(aid)
    h = (S.data.get("saglik") or {}).get(aid) or {}
    return {"id": aid, "ad": a.ad, "kategori": a.kategori, "yetenekler": list(a.yetenekler), "ucretli": a.ucretli,
            "auth": a.auth.split(":")[0], "anahtar_var": bool(_key_for(a)) if ":" in a.auth else None,
            "devre_acik": until > time.time(), "devre_neden": why if until > time.time() else "",
            "bugun": S.today().get(aid, 0), "gunluk_sinir": a.gunluk, "basari": st["ok"], "hata": st["hata"],
            "ort_ms": round(st["ms"] / st["ok"]) if st["ok"] else None, "son_test": h}


def call(cap: str, use_cache: bool = True, cancel: Optional[threading.Event] = None, only: Optional[str] = None, **params) -> dict:
    """Yeteneği sağlayan API'leri sırayla dener. ASLA istisna atmaz; {'ok': bool, ...} döner."""
    if cap not in CAPS:
        return {"ok": False, "yetenek": cap, "mesaj": f"Bilinmeyen yetenek: {cap}", "denenen": []}
    if offline():
        return {"ok": False, "yetenek": cap, "mesaj": "Çevrimdışı (test ortamı): API ağı ağa çıkmaz.", "denenen": []}
    tried: list[dict] = []
    offline_n = 0
    empty_hit = None
    lst = providers(cap) if not only else [BY_ID[only]] if only in BY_ID and cap in BY_ID[only].yetenekler else []
    params = {**CAP_PARAMS.get(cap, {}), **params}
    for api in lst:
        if cancel is not None and cancel.is_set():
            tried.append({"api": api.id, "sonuc": "iptal"})
            break
        if api.ucretli and not paid_allowed():
            tried.append({"api": api.id, "sonuc": "ücretli: 0 TL bütçede çağrılmaz"})
            continue
        if api.auth.startswith("zorunlu:") and not _key_for(api):
            tried.append({"api": api.id, "sonuc": "anahtar yok (API sekmesinden eklenebilir)"})
            continue
        key = _cache_key(api.id, cap, params)
        if use_cache:
            hit = S.cache.get(key)
            if hit and hit[0] > time.time():
                return {"ok": True, "yetenek": cap, "api": api.id, "api_ad": api.ad, "veri": hit[1], "lisans": api.lisans,
                        "atif": api.atif, "onbellek": True, "sure_ms": 0, "denenen": tried}
        until, why = S.circuit.get(api.id, (0.0, ""))
        if until > time.time():
            tried.append({"api": api.id, "sonuc": f"geçici olarak devre dışı ({why})"})
            continue
        with S.lock:
            used = S.today().get(api.id, 0)
            if api.gunluk and used >= api.gunluk:
                tried.append({"api": api.id, "sonuc": f"günlük sınır doldu ({api.gunluk})"})
                continue
        if not _wait_turn(api):
            tried.append({"api": api.id, "sonuc": "hız sınırı (bekleme çok uzun)"})
            continue
        fn = ADAPTERS[api.id]
        t0 = time.perf_counter()
        last: Optional[ApiError] = None
        for attempt in range(len(RETRY_WAITS) + 1):
            try:
                with S.lock:
                    cnt = S.today()
                    cnt[api.id] = cnt.get(api.id, 0) + 1
                data = fn(api, **params)
                ms = (time.perf_counter() - t0) * 1000
                with S.lock:
                    st = _stats(api.id)
                    st["ok"] += 1
                    st["ms"] += ms
                    S.fails[api.id] = 0
                    S.cache[key] = (time.time() + api.ttl_s, data)
                    if len(S.cache) > 300:
                        for k in sorted(S.cache, key=lambda k: S.cache[k][0])[:60]:
                            S.cache.pop(k, None)
                S.save()
                _tell(api.id, cap, True, ms, f"{api.ad} tamam")
                if not data and isinstance(data, list):
                    tried.append({"api": api.id, "sonuc": "sonuç yok", "tur": "bos"})
                    empty_hit = empty_hit or (api, data)
                    break
                return {"ok": True, "yetenek": cap, "api": api.id, "api_ad": api.ad, "veri": data, "lisans": api.lisans,
                        "atif": api.atif, "onbellek": False, "sure_ms": round(ms), "denenen": tried, "bos": not data}
            except ApiError as exc:
                last = exc
                if exc.kind in ("gecici", "zaman") and attempt < len(RETRY_WAITS):
                    if cancel is not None and cancel.wait(RETRY_WAITS[attempt]):
                        break
                    if cancel is None:
                        time.sleep(RETRY_WAITS[attempt])
                    continue
                break
            except Exception as exc:  # noqa: BLE001  (ayrıştırma hatası vb.)
                last = ApiError("gecici", f"{api.ad}: beklenmeyen cevap ({type(exc).__name__})")
                break
        if last is None:            # boş sonuç: hata sayılmaz, sıradaki kaynağa geç
            continue
        ms = (time.perf_counter() - t0) * 1000
        with S.lock:
            _stats(api.id)["hata"] += 1
            S.fails[api.id] = S.fails.get(api.id, 0) + 1
        k = last.kind if last else "gecici"
        if k == "kota":
            _open_circuit(api.id, max(QUOTA_OPEN_S, last.retry_after or 0), "kota/hız sınırı (429)")
        elif k == "yetki":
            _open_circuit(api.id, AUTH_OPEN_S, "yetki reddedildi (401/403)")
        elif k == "guvenlik":
            _open_circuit(api.id, AUTH_OPEN_S, "güvenlik kuralı")
        elif S.fails[api.id] >= FAIL_OPEN_AFTER:
            _open_circuit(api.id, FAIL_OPEN_S, f"art arda {S.fails[api.id]} hata")
        if k == "baglanti":
            offline_n += 1
        S.save()
        _tell(api.id, cap, False, ms, str(last))
        tried.append({"api": api.id, "sonuc": str(last)[:160], "tur": k})
    if empty_hit is not None:
        api = empty_hit[0]
        return {"ok": True, "yetenek": cap, "api": api.id, "api_ad": api.ad, "veri": [], "lisans": api.lisans, "atif": api.atif,
                "onbellek": False, "sure_ms": 0, "denenen": tried, "bos": True, "mesaj": "Kaynaklar cevap verdi ama sonuç yok."}
    if lst and offline_n and offline_n == sum(1 for t in tried if t.get("tur") not in (None, "bos")):
        msg = "İnternet bağlantısı yok ya da servislere ulaşılamıyor; güvenli biçimde durduruldu."
    elif not lst:
        msg = "Bu yetenek için kayıtlı API yok."
    else:
        msg = "Hiçbir ücretsiz kaynak cevap vermedi; güvenli biçimde durduruldu (ücretli API'ye geçilmez)."
    return {"ok": False, "yetenek": cap, "mesaj": msg, "denenen": tried}


def suggest(text: str) -> list[dict]:
    """Doğal dildeki görev → uygun yetenekler ve sağlayıcıları (ajanların araç seçimi için)."""
    g = _fold(text)
    res, seen = [], set()
    for rx, cap in _SUGGEST:
        m = re.search(rx, g)
        if m and cap not in seen:
            seen.add(cap)
            res.append({"yetenek": cap, "aciklama": CAPS[cap], "saglayicilar": [a.ad for a in providers(cap)],
                        "neden": m.group(0).strip()})
    for k, (mod, what) in EXISTING.items():
        if k.split("_")[0] in g and k not in seen:
            res.append({"yetenek": k, "aciklama": what, "saglayicilar": [mod], "neden": k, "mevcut_arac": True})
    return res


def health(ids: Optional[list] = None, cancel: Optional[threading.Event] = None) -> list[dict]:
    """GERÇEK bağlantı testi: her API'ye tek küçük istek (önbellek kullanılmaz). Sonuç durum dosyasına yazılır."""
    out = []
    for a in REGISTRY:
        if ids and a.id not in ids:
            continue
        if cancel is not None and cancel.is_set():
            break
        cap = a.yetenekler[0]
        params = PROBES.get(a.id, {})
        t0 = time.perf_counter()
        r = call(cap, use_cache=False, cancel=cancel, only=a.id, **params)
        ms = round((time.perf_counter() - t0) * 1000)
        veri = r.get("veri")
        n = len(veri) if isinstance(veri, list) else (1 if veri else 0)
        rec = {"ok": bool(r.get("ok")), "ms": ms, "ts": time.strftime("%Y-%m-%d %H:%M"), "kayit": n,
               "mesaj": "" if r.get("ok") else (r.get("denenen") or [{}])[-1].get("sonuc", r.get("mesaj", ""))[:160]}
        with S.lock:
            S.load()
            S.data.setdefault("saglik", {})[a.id] = rec
        out.append({"id": a.id, "ad": a.ad, "yetenek": cap, **rec})
    S.save(force=True)
    return out


def registry_table() -> list[dict]:
    """Belgeleme/arayüz için kayıt tablosu (anahtar değeri içermez)."""
    return [{"id": a.id, "ad": a.ad, "kategori": a.kategori, "yetenekler": list(a.yetenekler), "belge": a.belge,
             "lisans": a.lisans, "ticari": a.ticari, "kota": a.kota, "auth": a.auth, "ucretli": a.ucretli,
             "dogrulama": a.dogrulama, "public_apis_listesinde": a.listede, "atif": a.atif, "mevcut_modul": a.modul}
            for a in REGISTRY]


def summary() -> dict:
    S.load()
    h = S.data.get("saglik") or {}
    return {"api_sayisi": len(REGISTRY), "yetenek_sayisi": len(CAPS), "ucretli": sum(1 for a in REGISTRY if a.ucretli),
            "son_test_basarili": sum(1 for v in h.values() if v.get("ok")), "son_test_toplam": len(h),
            "bugun_cagri": sum(S.today().values()),
            "devre_disi": [a.id for a in REGISTRY if S.circuit.get(a.id, (0, ""))[0] > time.time()]}
