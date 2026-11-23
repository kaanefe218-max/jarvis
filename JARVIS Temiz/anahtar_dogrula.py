"""API anahtarlarini canli dogrula: her servise ucuz, salt okunur bir istek atip yaniti yorumlar.

Sonuc uc durumdan biri:
  gecerli        servis anahtari kabul etti
  gecersiz       servis anahtari acikca reddetti (401/403/'invalid key'...)
  dogrulanamadi  karar verilemedi: ag yok, servis yanit vermedi, kota doldu (429), 5xx ya da beklenmeyen yanit
Anahtar ASLA kayda yazilmaz, hata/ayrinti metninden de temizlenir. Hicbir istek veri degistirmez (yalniz okuma;
tek POST'lar Spotify/17TRACK token/kota sorgulari). Yanit gövdesi 4 KB ile sinirlidir.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Optional

log = logging.getLogger("jarvis.anahtar")

GECERLI, GECERSIZ, BELIRSIZ = "gecerli", "gecersiz", "dogrulanamadi"
TIMEOUT = 12
UA = "JARVIS-Anahtar-Kontrol/1.0"


def _http(method: str, url: str, headers: Optional[dict] = None, data: Optional[bytes] = None,
          timeout: int = TIMEOUT) -> tuple[int, dict, str]:
    """(durum, basliklar, govde). HTTP hata kodlari da bu sekilde doner; ag hatasi OSError olarak yukselir."""
    req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(4096).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(4096).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            body = ""
        return exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, body


def _scrub(text: str, *secrets: str) -> str:
    for s in secrets:
        if s and len(s) >= 4:
            text = text.replace(s, "***")
    return re.sub(r"\s+", " ", text).strip()[:160]


def _json(body: str):
    try:
        return json.loads(body)
    except ValueError:
        return None


def _low(body: str) -> str:
    return (body or "").lower()


# ---- karar yardimcilari ---------------------------------------------------------------------------------------

def generic(status: int, body: str, bad=(401, 403), also_ok=()) -> tuple[str, str]:
    if status == 200 or status in also_ok:
        return GECERLI, ""
    if status in bad:
        return GECERSIZ, f"Servis anahtarı reddetti (HTTP {status})"
    if status == 429:
        return BELIRSIZ, "Servis kota/hız sınırına takıldı, sonra tekrar dene"
    if status >= 500:
        return BELIRSIZ, f"Servis şu an yanıt vermiyor (HTTP {status})"
    return BELIRSIZ, f"Beklenmeyen yanıt (HTTP {status})"


def _google(status: int, body: str, enable_hint: str = "") -> tuple[str, str]:
    """Google API'leri: gecersiz anahtar 400 API_KEY_INVALID; API etkin degilse 403 SERVICE_DISABLED."""
    if status == 200:
        return GECERLI, ""
    low = _low(body)
    if "api key not valid" in low or "api_key_invalid" in low or "api key expired" in low:
        return GECERSIZ, "Google anahtarı geçersiz"
    if status == 403 and ("service_disabled" in low or "has not been used" in low or "accessnotconfigured" in low
                          or "disabled" in low):
        return BELIRSIZ, ("Anahtar tanınıyor ama bu API projede etkin değil" + (f": {enable_hint}" if enable_hint else ""))
    if status in (400, 401, 403):
        return GECERSIZ, f"Google anahtarı reddetti (HTTP {status})"
    return generic(status, body)


# ---- servis tanimlari: (url, basliklar, yontem, govde, karar) ---------------------------------------------------

def _req_gemini(k):
    return ("GET", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", {"x-goog-api-key": k}, None,
            lambda s, h, b: _google(s, b))


def _req_finnhub(k):
    return ("GET", "https://finnhub.io/api/v1/quote?symbol=AAPL", {"X-Finnhub-Token": k}, None,
            lambda s, h, b: generic(s, b, bad=(401, 403)))


def _judge_alpha(s, h, b):
    j = _json(b) or {}
    low = _low(b)
    if s == 200 and "Global Quote" in j:
        return GECERLI, ""
    if "apikey is invalid" in low or "invalid api key" in low or "invalid api-key" in low:
        return GECERSIZ, "Alpha Vantage anahtarı geçersiz"
    if "rate limit" in low or "call frequency" in low or "premium" in low:
        return BELIRSIZ, "Günlük/dakikalık kota dolmuş, sonra tekrar dene"
    return generic(s, b) if s != 200 else (BELIRSIZ, "Beklenmeyen yanıt")


def _req_alpha(k):
    return ("GET", "https://www.alphavantage.co/query?" + urllib.parse.urlencode(
        {"function": "GLOBAL_QUOTE", "symbol": "IBM", "apikey": k}), None, None, _judge_alpha)


def _req_coingecko(k):
    return ("GET", "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd",
            {"x-cg-demo-api-key": k}, None, lambda s, h, b: generic(s, b, bad=(400, 401, 403)))


def _req_gnews(k):
    return ("GET", "https://gnews.io/api/v4/top-headlines?" + urllib.parse.urlencode({"lang": "en", "max": 1, "apikey": k}),
            None, None, lambda s, h, b: generic(s, b, bad=(401, 403)))


def _req_tavily(k):
    return ("GET", "https://api.tavily.com/usage", {"Authorization": "Bearer " + k}, None,
            lambda s, h, b: generic(s, b, bad=(401, 403)))


def _judge_openweather(s, h, b):
    if s == 401:
        return GECERSIZ, "Geçersiz ya da henüz etkinleşmemiş (yeni OpenWeather anahtarları 1-2 saat sonra açılır)"
    return generic(s, b)


def _req_openweather(k):
    return ("GET", "https://api.openweathermap.org/data/2.5/weather?" + urllib.parse.urlencode({"q": "London", "appid": k}),
            None, None, _judge_openweather)


def _req_openroute(k):
    return ("GET", "https://api.openrouteservice.org/geocode/search?" + urllib.parse.urlencode(
        {"api_key": k, "text": "Berlin", "size": 1}), None, None, lambda s, h, b: generic(s, b, bad=(401, 403)))


def _judge_aviation(s, h, b):
    j = _json(b) or {}
    code = str(((j.get("error") or {}).get("code")) or "")
    if s == 200 and "data" in j:
        return GECERLI, ""
    if code in ("invalid_access_key", "missing_access_key", "inactive_user"):
        return GECERSIZ, "AviationStack anahtarı geçersiz"
    if code == "https_access_restricted":
        return BELIRSIZ, "Anahtar tanındı ama ücretsiz plan yalnızca http destekliyor; JARVIS güvenlik için https kullanır"
    if code in ("usage_limit_reached", "rate_limit_reached"):
        return BELIRSIZ, "Aylık/dakikalık kota dolmuş"
    return generic(s, b)


def _req_aviation(k):
    return ("GET", "https://api.aviationstack.com/v1/flights?" + urllib.parse.urlencode({"access_key": k, "limit": 1}),
            None, None, _judge_aviation)


def _judge_track17(s, h, b):
    j = _json(b) or {}
    if s == 200 and j.get("code") == 0:
        return GECERLI, ""
    if s in (401, 403):
        return GECERSIZ, f"17TRACK anahtarı reddetti (HTTP {s})"
    if s == 200 and "token" in _low(b):
        return GECERSIZ, "17TRACK anahtarı geçersiz"
    return generic(s, b) if s != 200 else (BELIRSIZ, "17TRACK beklenmeyen yanıt verdi")


def _req_track17(k):
    return ("POST", "https://api.17track.net/track/v2.2/getquota", {"17token": k, "Content-Type": "application/json"},
            b"{}", _judge_track17)


def _judge_eleven(s, h, b):
    if s == 401 and "missing_permissions" in _low(b):
        return GECERLI, "Anahtar geçerli (kullanıcı bilgisi izni kapalı)"
    return generic(s, b, bad=(401, 403))


def _req_eleven(k):
    return ("GET", "https://api.elevenlabs.io/v1/user", {"xi-api-key": k}, None, _judge_eleven)


def _req_pexels(k):
    return ("GET", "https://api.pexels.com/v1/curated?per_page=1", {"Authorization": k}, None,
            lambda s, h, b: generic(s, b, bad=(401, 403)))


def _req_pixabay(k):
    return ("GET", "https://pixabay.com/api/?" + urllib.parse.urlencode({"key": k, "q": "test", "per_page": 3}),
            None, None, lambda s, h, b: generic(s, b, bad=(400, 401, 403)))


def _req_youtube(k):
    return ("GET", "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(
        {"part": "id", "chart": "mostPopular", "maxResults": 1, "key": k}), None, None,
        lambda s, h, b: _google(s, b, "Google Cloud'da 'YouTube Data API v3'ü etkinleştir"))


def _req_telegram(k):
    return ("GET", f"https://api.telegram.org/bot{k}/getMe", None, None,
            lambda s, h, b: generic(s, b, bad=(401, 403, 404)))


def _judge_github(s, h, b):
    if s == 200:
        scopes = h.get("x-oauth-scopes", "")
        if re.search(r"\b(repo|write:|delete_repo|admin:)", scopes):
            return GECERLI, "Geçerli, ama jeton yazma yetkisi içeriyor (yalnızca okuma yetkisi öneririz)"
        return GECERLI, ""
    if s == 403 and "not accessible" in _low(b):
        return BELIRSIZ, "Jeton geçerli olabilir ama kullanıcı bilgisi izni yok"
    return generic(s, b, bad=(401,))


def _req_github(k):
    return ("GET", "https://api.github.com/user", {"Authorization": "Bearer " + k, "Accept": "application/vnd.github+json"},
            None, _judge_github)


def _req_nasa(k):
    return ("GET", "https://api.nasa.gov/planetary/apod?" + urllib.parse.urlencode({"api_key": k}), None, None,
            lambda s, h, b: generic(s, b, bad=(400, 401, 403)))


def _req_tmdb(k):
    if k.startswith("eyJ"):    # v4 okuma jetonu (JWT)
        return ("GET", "https://api.themoviedb.org/3/authentication", {"Authorization": "Bearer " + k}, None,
                lambda s, h, b: generic(s, b, bad=(401, 403)))
    return ("GET", "https://api.themoviedb.org/3/authentication?" + urllib.parse.urlencode({"api_key": k}), None, None,
            lambda s, h, b: generic(s, b, bad=(401, 403)))


def _req_football(k):
    return ("GET", "https://api.football-data.org/v4/competitions", {"X-Auth-Token": k}, None,
            lambda s, h, b: generic(s, b, bad=(400, 401, 403)))


BUILDERS: dict[str, Callable] = {
    "gemini": _req_gemini, "finnhub": _req_finnhub, "alphavantage": _req_alpha, "coingecko": _req_coingecko,
    "gnews": _req_gnews, "tavily": _req_tavily, "openweather": _req_openweather, "openroute": _req_openroute,
    "aviationstack": _req_aviation, "track17": _req_track17, "elevenlabs": _req_eleven, "pexels": _req_pexels,
    "pixabay": _req_pixabay, "youtube": _req_youtube, "telegram": _req_telegram, "github": _req_github,
    "nasa": _req_nasa, "tmdb": _req_tmdb, "footballdata": _req_football,
}


def _verify_spotify(client_id: str, secret: str) -> tuple[str, str]:
    if not client_id or not secret:
        return BELIRSIZ, "Spotify için Client ID ve Client Secret birlikte gerekir"
    auth = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    try:
        s, _h, b = _http("POST", "https://accounts.spotify.com/api/token",
                         {"Authorization": "Basic " + auth, "Content-Type": "application/x-www-form-urlencoded"},
                         b"grant_type=client_credentials")
    except OSError as exc:
        return BELIRSIZ, "Ağ hatası: " + _scrub(str(exc), client_id, secret)
    if s == 200 and "access_token" in b:
        return GECERLI, ""
    if s in (400, 401) and "invalid_client" in _low(b):
        return GECERSIZ, "Client ID veya Client Secret yanlış"
    return generic(s, b, bad=(401, 403))


def check(sid: str, key: str, other: str = "") -> tuple[str, str]:
    """Tek servis: (durum, ayrinti). `other` yalniz Spotify'da (eş anahtar). Hata firlatmaz."""
    if not key:
        return BELIRSIZ, "Anahtar kayıtlı değil"
    try:
        if sid == "spotify_id":
            return _verify_spotify(key, other)
        if sid == "spotify_secret":
            return _verify_spotify(other, key)
        build = BUILDERS.get(sid)
        if build is None:
            return BELIRSIZ, "Bu servis için doğrulama yöntemi yok"
        method, url, headers, data, judge = build(key)
        status, hdrs, body = _http(method, url, headers, data)
        state, detail = judge(status, hdrs, body)
        return state, _scrub(detail, key, other)
    except OSError as exc:      # URLError, zaman asimi, DNS... (HTTPError _http icinde kod olarak doner)
        return BELIRSIZ, "Servise ulaşılamadı: " + _scrub(str(exc), key, other)
    except Exception as exc:  # noqa: BLE001 - beklenmeyen: asla cokme, asla anahtari sizdirma
        log.info("anahtar kontrolu hata verdi (%s): %s", sid, type(exc).__name__)
        return BELIRSIZ, "Doğrulama sırasında beklenmeyen hata"
