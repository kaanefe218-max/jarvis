"""API anahtarlari: hangi servise ne gerekiyor + anahtarlari guvenle saklama.

- Gemini anahtari eskisi gibi `anahtar.dpapi` dosyasinda (jarvis.py yonetir); burada yalnizca DURUMU okunur.
- Diger servisler icin `anahtarlar.dpapi`: tek sifreli JSON (Windows DPAPI: yalnizca bu Windows kullanicisi cozer).
- Ortam degiskeni her zaman onceliklidir. Anahtar degerleri ASLA kayda yazilmaz, mesaja konmaz, yedeklenmez.
- Henuz hicbir ozellik "yer ayrilmis" servisleri kullanmiyor: bunlar akşam yuklenip ileride baglanacak anahtarlar icindir.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import threading
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
GEMINI_FILE = Path(os.environ.get("JARVIS_GEMINI_KEY_FILE") or (APP_DIR / "anahtar.dpapi"))
STORE = Path(os.environ.get("JARVIS_ANAHTAR_FILE") or (APP_DIR / "anahtarlar.dpapi"))
DURUM_FILE = Path(os.environ.get("JARVIS_ANAHTAR_DURUM_FILE") or (APP_DIR / "anahtar_durum.json"))   # gizli DEGIL
_lock = threading.Lock()

GROUPS = ["Zorunlu", "Finans ve piyasa", "Haber ve arama", "Hava, konum ve yol", "Ses, müzik ve görüntü",
          "Mesajlaşma ve hesaplar", "Eğlence ve günlük hayat"]
FREE = "Ücretsiz katman (sınırlı)"


def _s(sid, name, env, url, use, group, required=False, used=False, free=FREE):
    return {"id": sid, "name": name, "env": env, "required": required, "url": url, "free": free, "use": use,
            "group": group, "used": used}


# Yalnizca ucretsiz katmani olan servisler. Hepsi tek deger (anahtar/jeton); Spotify iki ayri kayit.
# Bilerek YOK: baska LLM'ler (OpenAI/Groq/...): karar geregi JARVIS'in beyni yalnizca Gemini.
CATALOG = [
    _s("gemini", "Gemini (Google AI Studio)", "GEMINI_API_KEY", "https://aistudio.google.com/apikey",
       "Sesli sohbet, hafıza, ekran okuma, araştırma, Shorts Stüdyosu, Reels", "Zorunlu", True, True,
       "Ücretsiz katmanı var"),
    # --- finans
    _s("finnhub", "Finnhub (hisse senedi)", "FINNHUB_API_KEY", "https://finnhub.io/register",
       "Hisse fiyatı (yalnız ABD): 'Apple hissesi kaç dolar?' → get_stock aracı", "Finans ve piyasa", used=True),
    _s("alphavantage", "Alpha Vantage (altın, gümüş)", "ALPHAVANTAGE_API_KEY",
       "https://www.alphavantage.co/support/#api-key",
       "Altın/gümüş fiyatı: 'gram altın kaç lira?' → get_gold aracı (günde 25 istek; dolunca anahtarsız yedek)",
       "Finans ve piyasa", used=True),
    _s("coingecko", "CoinGecko Demo (kripto)", "COINGECKO_API_KEY", "https://www.coingecko.com/en/api/pricing",
       "Kripto verisinde daha yüksek kota (anahtarsız hali zaten çalışıyor)", "Finans ve piyasa"),
    # --- haber / arama
    _s("gnews", "GNews (haber)", "GNEWS_API_KEY", "https://gnews.io/",
       "Haber yedeği: Google Haberler çalışmazsa kullanılır (ücretsiz planda haberler birkaç gün gecikmeli)",
       "Haber ve arama", used=True),
    _s("tavily", "Tavily (yapay zekâ için web araması)", "TAVILY_API_KEY", "https://app.tavily.com/",
       "Sesli sohbette internet araması: önce Tavily (kısa hazır cevap), olmazsa DuckDuckGo", "Haber ve arama",
       used=True),
    # --- hava / konum
    _s("openweather", "OpenWeatherMap (hava)", "OPENWEATHER_API_KEY",
       "https://home.openweathermap.org/users/sign_up", "Ayrıntılı hava durumu ve tahmin", "Hava, konum ve yol"),
    _s("openroute", "OpenRouteService (yol tarifi)", "OPENROUTESERVICE_API_KEY",
       "https://openrouteservice.org/dev/#/signup", "Mesafe, süre ve yol tarifi: 'Eve kaç dakika?'",
       "Hava, konum ve yol"),
    _s("aviationstack", "AviationStack (uçuş takibi)", "AVIATIONSTACK_API_KEY",
       "https://aviationstack.com/signup/free", "Uçuş durumu: 'TK1 uçuşu nerede?'", "Hava, konum ve yol"),
    _s("track17", "17TRACK (kargo takibi)", "TRACK17_API_KEY", "https://api.17track.net/",
       "Kargo takip numarası sorgulama", "Hava, konum ve yol"),
    # --- ses / muzik / goruntu
    _s("elevenlabs", "ElevenLabs (doğal ses)", "ELEVENLABS_API_KEY", "https://elevenlabs.io/app/settings/api-keys",
       "Reels seslendirmesi için daha doğal ses (aylık karakter sınırı düşüktür)", "Ses, müzik ve görüntü"),
    _s("spotify_id", "Spotify · Client ID", "SPOTIFY_CLIENT_ID", "https://developer.spotify.com/dashboard",
       "Müzik arama/çalma listesi (Client Secret ile birlikte gerekir)", "Ses, müzik ve görüntü"),
    _s("spotify_secret", "Spotify · Client Secret", "SPOTIFY_CLIENT_SECRET",
       "https://developer.spotify.com/dashboard", "Yukarıdaki Client ID'nin eşi", "Ses, müzik ve görüntü"),
    _s("pexels", "Pexels (stok video/görsel)", "PEXELS_API_KEY", "https://www.pexels.com/api/",
       "Reels fotoğrafları: Wikimedia Commons'tan önce denenir, çok daha isabetli", "Ses, müzik ve görüntü",
       used=True, free="Ücretsiz"),
    _s("pixabay", "Pixabay (stok görsel/video)", "PIXABAY_API_KEY", "https://pixabay.com/api/docs/",
       "Reels fotoğrafları: Pexels'ten sonra, Wikimedia Commons'tan önce denenir", "Ses, müzik ve görüntü",
       used=True, free="Ücretsiz"),
    _s("youtube", "YouTube Data API", "YOUTUBE_API_KEY", "https://console.cloud.google.com/apis/credentials",
       "Video bilgisi / trend araştırması. Yükleme için ayrıca hesap girişi gerekir", "Ses, müzik ve görüntü"),
    # --- mesajlasma / hesaplar
    _s("telegram", "Telegram bot jetonu", "TELEGRAM_BOT_TOKEN", "https://t.me/BotFather",
       "Telefondan JARVIS'e mesaj / bildirim (mesaj göndermek onay gerektirir)", "Mesajlaşma ve hesaplar",
       free="Ücretsiz"),
    _s("github", "GitHub kişisel erişim jetonu", "GITHUB_TOKEN", "https://github.com/settings/tokens",
       "Depo, issue ve PR bilgisi (yalnızca okuma yetkisi ver)", "Mesajlaşma ve hesaplar", free="Ücretsiz"),
    # --- eglence / gunluk
    _s("nasa", "NASA Açık API", "NASA_API_KEY", "https://api.nasa.gov/", "Günün uzay fotoğrafı ve uzay verileri",
       "Eğlence ve günlük hayat", free="Ücretsiz"),
    _s("tmdb", "TMDB (film ve dizi)", "TMDB_API_KEY", "https://www.themoviedb.org/settings/api",
       "Film/dizi öner, puan ve özet getir", "Eğlence ve günlük hayat", free="Ücretsiz (ticari olmayan)"),
    _s("footballdata", "football-data.org (futbol)", "FOOTBALL_DATA_API_KEY",
       "https://www.football-data.org/client/register", "Maç sonuçları ve puan durumu", "Eğlence ve günlük hayat"),
]

# Anahtar gerektirmeyen, zaten calisan servisler (bilgi amacli)
KEYLESS = [
    ("Hava durumu", "wttr.in"),
    ("Kripto fiyatları", "CoinGecko"),
    ("Haberler", "Google Haberler RSS"),
    ("Döviz kurları", "Frankfurter (AB Merkez Bankası)"),
    ("İnternet araması", "DuckDuckGo"),
    ("Konum", "ipapi.co"),
    ("Reels sesi", "Microsoft Edge TTS"),
]

_BY_ID = {c["id"]: c for c in CATALOG}


class KeyError_(ValueError):
    pass


# ---------------------------------------------------------------- DPAPI
class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, decrypt: bool) -> bytes:
    from ctypes import wintypes
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    dst = _Blob()
    lib = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p if decrypt else wintypes.LPCWSTR, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        kfree = ctypes.WinDLL("kernel32").LocalFree
        kfree.argtypes = [ctypes.c_void_p]
        kfree(dst.data)


def _load() -> dict:
    try:
        raw = STORE.read_bytes()
    except OSError:
        return {}
    try:
        data = json.loads(_dpapi(raw, decrypt=True).decode("utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001  (bozuk/baska kullanicinin dosyasi: bos say, ustune yazilabilir)
        return {}


def _save(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_bytes(_dpapi(json.dumps(data).encode("utf-8"), decrypt=False))
    os.replace(tmp, STORE)


# ---------------------------------------------------------------- acik arayuz
def services() -> list[dict]:
    return [dict(c) for c in CATALOG]


def clean(value: str) -> str:
    """Yapistirilan anahtari dogrular: bosluk/satir sonu temizlenir, tirnak ve ic bosluk reddedilir."""
    v = (value or "").strip().strip("\"'")
    if not v:
        raise KeyError_("Anahtar boş.")
    if re.search(r"\s", v):
        raise KeyError_("Anahtarın içinde boşluk var; yalnızca anahtarı yapıştır.")
    if not 8 <= len(v) <= 400:
        raise KeyError_("Anahtar çok kısa ya da çok uzun görünüyor.")
    if not v.isascii():
        raise KeyError_("Anahtar yalnızca ASCII karakterler içerir; yanlış metin yapıştırılmış olabilir.")
    return v


def _spec(sid: str) -> dict:
    if sid not in _BY_ID:
        raise KeyError_("Bilinmeyen servis.")
    return _BY_ID[sid]


def source(sid: str) -> str:
    """'env' (ortam degiskeni), 'kayit' (sifreli dosya) ya da 'yok'. Degeri DONDURMEZ."""
    spec = _spec(sid)
    if os.environ.get(spec["env"], "").strip():
        return "env"
    if sid == "gemini":
        try:
            return "kayit" if GEMINI_FILE.stat().st_size > 0 else "yok"
        except OSError:
            return "yok"
    with _lock:
        return "kayit" if _load().get(sid) else "yok"


def has(sid: str) -> bool:
    return source(sid) != "yok"


def get(sid: str) -> str:
    """Diger moduller icin: anahtari verir (ortam degiskeni oncelikli). Gemini'yi jarvis.load_key yonetir."""
    spec = _spec(sid)
    env = os.environ.get(spec["env"], "").strip()
    if env:
        return env
    if sid == "gemini":
        try:
            return _dpapi(GEMINI_FILE.read_bytes(), decrypt=True).decode().strip()
        except Exception:  # noqa: BLE001
            return ""
    with _lock:
        return _load().get(sid, "")


def set_key(sid: str, value: str) -> None:
    _spec(sid)
    if sid == "gemini":
        raise KeyError_("Gemini anahtarı 'Değiştir' düğmesiyle kaydedilir.")
    v = clean(value)
    with _lock:
        data = _load()
        data[sid] = v
        _save(data)
    _forget_status(sid)          # yeni anahtar: eski dogrulama sonucu gecersiz
    if sid in ("spotify_id", "spotify_secret"):
        _forget_status("spotify_id" if sid == "spotify_secret" else "spotify_secret")


def delete_key(sid: str) -> bool:
    _spec(sid)
    if sid == "gemini":
        raise KeyError_("Gemini anahtarı buradan silinmez.")
    with _lock:
        data = _load()
        if sid not in data:
            return False
        del data[sid]
        _save(data)
    _forget_status(sid)
    return True


# ---------------------------------------------------------------- dogrulama durumu (anahtar DEGIL, yalniz sonuc)
STATE_TEXT = {"gecerli": "Doğrulandı", "gecersiz": "GEÇERSİZ", "dogrulanamadi": "Doğrulanamadı"}


def _status_all() -> dict:
    try:
        d = json.loads(DURUM_FILE.read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict) and v.get("state") in STATE_TEXT} \
            if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_status(data: dict) -> None:
    try:
        DURUM_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DURUM_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, DURUM_FILE)
    except OSError:
        pass


def _forget_status(sid: str) -> None:
    with _lock:
        d = _status_all()
        if d.pop(sid, None) is not None:
            _write_status(d)


def status(sid: str):
    """Son dogrulama sonucu {"state","detail","t"} ya da None (hic dogrulanmadi / anahtar degisti)."""
    _spec(sid)
    if not has(sid):
        return None
    with _lock:
        return _status_all().get(sid)


def verify(sid: str) -> dict:
    """Anahtari servise sorarak dogrular (ag istegi; arka plan is parcaciginda cagir). Sonucu saklar ve dondurur.
    Ortam degiskeninden gelen anahtar da dogrulanir. Anahtar yoksa durum 'dogrulanamadi'."""
    import time

    import anahtar_dogrula as ad

    _spec(sid)
    key = get(sid)
    other = ""
    if sid == "spotify_id":
        other = get("spotify_secret")
    elif sid == "spotify_secret":
        other = get("spotify_id")
    state, detail = ad.check(sid, key, other)
    res = {"state": state, "detail": detail, "t": time.strftime("%Y-%m-%d %H:%M")}
    if key:
        with _lock:
            d = _status_all()
            d[sid] = res
            _write_status(d)
    return res


def verify_all(only_missing: bool = False, workers: int = 4) -> dict:
    """Kayitli tum anahtarlari paralel dogrular. only_missing: yalniz hic dogrulanmamislari."""
    from concurrent.futures import ThreadPoolExecutor

    ids = [c["id"] for c in CATALOG if has(c["id"]) and not (only_missing and status(c["id"]))]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(verify, ids))
    return dict(zip(ids, results))


def mask(value: str) -> str:
    """Ekranda gosterilecek maskeli ozet: yalnizca son 4 karakter."""
    if not value:
        return ""
    return "•" * 8 + value[-4:] if len(value) > 12 else "•" * 8


def summary() -> dict:
    """Panel icin sayilar: kac servis kayitli / gerekli olan eksik mi."""
    have = [c["id"] for c in CATALOG if has(c["id"])]
    missing_required = [c["id"] for c in CATALOG if c["required"] and c["id"] not in have]
    return {"total": len(CATALOG), "have": len(have), "missing_required": missing_required,
            "optional_missing": len([c for c in CATALOG if not c["required"] and c["id"] not in have])}
