"""Kendi YouTube kanalin icin: salt okunur analitik (A), ONAYLI ozel taslak yukleme (B), altyazi yukleme (C).

Ilke: JARVIS yayin yapmaz, yorum yazmaz, silmez, kanal ayari degistirmez. Yukleme HER ZAMAN `private` (yalniz sen gorursun; yayina sen
alirsin) ve her yukleme/altyazi ONCE sesli/yazili onay ister (`onay.request`). Dis bagimlilik YOK (yalniz standart kutuphane).
Giris: Google OAuth (masaustu istemcisi, PKCE, 127.0.0.1 donus adresi). Istemci kimligi + yenileme jetonu Windows DPAPI ile sifreli
`%APPDATA%\\JARVIS Temiz\\youtube_kanal.dpapi` dosyasinda; kayda/mesaja/yedege YAZILMAZ. Izin seviyeleri:
  okuma  : yt-analytics.readonly + youtube.readonly            (analitik)
  yukleme: + youtube.upload                                      (ozel taslak yukleme)
  tam    : + youtube.force-ssl                                   (altyazi yukleme; bu izin Google'da genis kapsamlidir)
Dikkat: dogrulanmamis Google Cloud projeleriyle yuklenen videolari Google zaten `private` tutar; bu bizim istedigimizle uyumludur.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import mimetypes
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.ytkanal")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"


def _store() -> Path:          # yollar CAGRI ANINDA cozulur (modul iceri alinirken sabitlenmez): testlerde gercek AppData'ya yazilmaz
    return Path(os.environ.get("JARVIS_YT_FILE") or (APP_DIR / "youtube_kanal.dpapi"))


def _analiz() -> Path:
    return Path(os.environ.get("JARVIS_YT_ANALIZ_FILE") or (APP_DIR / "yt_analitik.json"))


AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
TIMEOUT = 20.0
SC_READ = ["https://www.googleapis.com/auth/yt-analytics.readonly", "https://www.googleapis.com/auth/youtube.readonly"]
SC_UP = "https://www.googleapis.com/auth/youtube.upload"
SC_CAP = "https://www.googleapis.com/auth/youtube.force-ssl"
LEVELS = {"okuma": SC_READ, "yukleme": SC_READ + [SC_UP], "tam": SC_READ + [SC_UP, SC_CAP]}
MAX_UPLOAD = 512 * 1024 * 1024
CHUNK = 8 * 256 * 1024                 # 2 MB (256 KB'nin kati olmak zorunda)
ALLOWED_HOSTS = ("googleapis.com", "accounts.google.com")

_lock = threading.Lock()
_conn = {"state": "yok", "detail": ""}          # baglanti sureci: yok / bekliyor / tamam / hata
_tok = {"access": "", "exp": 0.0}


# ---------------------------------------------------------------- sifreli depo (DPAPI)
def _dpapi(data: bytes, decrypt: bool) -> bytes:
    import anahtarlar
    return anahtarlar._dpapi(data, decrypt)


def _load() -> dict:
    try:
        raw = _store().read_bytes()
        d = json.loads(_dpapi(raw, True).decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save(d: dict) -> None:
    st = _store()
    st.parent.mkdir(parents=True, exist_ok=True)
    tmp = st.with_suffix(".tmp")
    tmp.write_bytes(_dpapi(json.dumps(d).encode("utf-8"), False))
    os.replace(tmp, st)


def level() -> str:
    d = _load()
    return d.get("level", "") if d.get("refresh_token") else ""


def has_client() -> bool:
    d = _load()
    return bool(d.get("client_id") and d.get("client_secret"))


def import_client(path: str) -> str:
    """Google Cloud'dan indirilen client_secret.json'u okur, kimligi sifreli depoya yazar. Dosyanin kendisini silmen onerilir."""
    p = Path(os.path.expandvars(os.path.expanduser(str(path or "").strip().strip('"'))))
    if not p.is_file() or p.stat().st_size > 20_000:
        return "client_secret.json dosyası bulunamadı (yolu kontrol et)."
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        c = raw.get("installed")
        if not isinstance(c, dict):
            return "Bu dosya bir 'Masaüstü uygulaması' OAuth istemcisi değil (içinde 'installed' bölümü yok)."
        cid, sec = str(c.get("client_id") or ""), str(c.get("client_secret") or "")
        if not cid.endswith(".apps.googleusercontent.com") or not sec:
            return "client_secret.json beklenen biçimde değil."
        if urllib.parse.urlparse(str(c.get("token_uri") or TOKEN_URL)).hostname != "oauth2.googleapis.com":
            return "Dosyadaki token adresi Google'a ait değil; reddettim."
    except Exception:  # noqa: BLE001
        return "client_secret.json okunamadı (geçerli bir JSON değil)."
    with _lock:
        d = _load()
        d.update({"client_id": cid, "client_secret": sec})
        d.pop("refresh_token", None)
        d.pop("level", None)
        _save(d)
        _tok.update(access="", exp=0.0)
    return ("İstemci kimliğini şifreli olarak kaydettim. Güvenlik için indirdiğin client_secret.json dosyasını silebilirsin. "
            "Şimdi yt_baglan ile Google izin ekranını aç.")


# ---------------------------------------------------------------- HTTP
def _host_ok(url: str) -> bool:
    u = urllib.parse.urlparse(url)
    h = (u.hostname or "").lower()
    return u.scheme == "https" and any(h == a or h.endswith("." + a) for a in ALLOWED_HOSTS)


def _http(method: str, url: str, headers: Optional[dict] = None, data: Optional[bytes] = None, timeout: float = TIMEOUT):
    """(durum, basliklar, govde baytlari). Yalniz https + Google sunuculari; hata kodlari firlatilmaz, kod olarak doner."""
    if not _host_ok(url):
        raise ValueError("izin verilmeyen adres")
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), (e.read() or b"")


def _json(body: bytes) -> dict:
    try:
        d = json.loads(body.decode("utf-8", "replace"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _api_error(status: int, body: bytes) -> str:
    err = (_json(body).get("error") or {})
    msg = err.get("message") if isinstance(err, dict) else str(err)
    reason = ""
    if isinstance(err, dict) and err.get("errors"):
        reason = str(err["errors"][0].get("reason", ""))
    txt = f"Google {status}: {(msg or '')[:160]}"
    if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
        return "YouTube günlük kotası doldu (yarın yenilenir)."
    if status in (401, 403) and "insufficient" in (msg or "").lower():
        return "Bu işlem için izin verilmemiş. yt_baglan ile daha geniş izin seviyesiyle yeniden bağlan."
    return txt


def _access_token() -> str:
    """Yenileme jetonundan kisa omurlu erisim jetonu. Yoksa/gecersizse bos doner (baglan mesaji arac tarafinda)."""
    now = time.time()
    with _lock:
        if _tok["access"] and _tok["exp"] - 60 > now:
            return _tok["access"]
        d = _load()
    if not d.get("refresh_token") or not d.get("client_id"):
        return ""
    form = urllib.parse.urlencode({"client_id": d["client_id"], "client_secret": d["client_secret"],
                                   "refresh_token": d["refresh_token"], "grant_type": "refresh_token"}).encode()
    try:
        st, _h, body = _http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form)
    except Exception as exc:  # noqa: BLE001
        log.info("youtube jetonu yenilenemedi: %s", type(exc).__name__)
        return ""
    j = _json(body)
    if st == 200 and j.get("access_token"):
        with _lock:
            _tok.update(access=j["access_token"], exp=now + float(j.get("expires_in", 3000)))
        return j["access_token"]
    if j.get("error") == "invalid_grant":            # kullanici izni geri cekti / jeton suresi doldu
        with _lock:
            dd = _load()
            dd.pop("refresh_token", None)
            dd.pop("level", None)
            _save(dd)
    return ""


def _auth(tok: str, extra: Optional[dict] = None) -> dict:
    h = {"Authorization": "Bearer " + tok}
    h.update(extra or {})
    return h


# ---------------------------------------------------------------- baglanma (OAuth PKCE)
def _pkce() -> tuple[str, str]:
    v = secrets.token_urlsafe(64)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def auth_url(client_id: str, redirect: str, scopes: list[str], challenge: str, state: str) -> str:
    q = urllib.parse.urlencode({"client_id": client_id, "redirect_uri": redirect, "response_type": "code",
                                "scope": " ".join(scopes), "code_challenge": challenge, "code_challenge_method": "S256",
                                "state": state, "access_type": "offline", "prompt": "consent"})
    return f"{AUTH_URL}?{q}"


def _connect_job(lvl: str, wait_s: float, open_browser: bool) -> None:
    d = _load()
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(16)
    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state and ("code" in q or "error" in q):
                got.update({k: v[0] for k, v in q.items()})
            body = "JARVIS: izin alındı, bu sekmeyi kapatabilirsin.".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):  # noqa: D401
            pass

    try:
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    except OSError:
        _conn.update(state="hata", detail="Yerel dönüş adresi açılamadı.")
        return
    srv.timeout = 1.0
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = auth_url(d["client_id"], redirect, LEVELS[lvl], challenge, state)
    _conn.update(state="bekliyor", detail="Google izin ekranı açıldı; onayını bekliyorum.")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    end = time.time() + wait_s
    while time.time() < end and not got:
        srv.handle_request()
    srv.server_close()
    if "code" not in got:
        _conn.update(state="hata", detail="İzin verilmedi ya da süre doldu." if not got else f"Google: {got.get('error')}")
        return
    form = urllib.parse.urlencode({"code": got["code"], "client_id": d["client_id"], "client_secret": d["client_secret"],
                                   "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier}).encode()
    try:
        st, _h, body = _http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, form)
    except Exception as exc:  # noqa: BLE001
        _conn.update(state="hata", detail="Google'a ulaşılamadı: " + type(exc).__name__)
        return
    j = _json(body)
    if st != 200 or not j.get("refresh_token"):
        _conn.update(state="hata", detail="Google jeton vermedi (" + str(j.get("error", st)) + ").")
        return
    granted = set((j.get("scope") or "").split())
    real = "tam" if SC_CAP in granted else "yukleme" if SC_UP in granted else "okuma"
    with _lock:
        dd = _load()
        dd.update({"refresh_token": j["refresh_token"], "level": real})
        _save(dd)
        _tok.update(access=j.get("access_token", ""), exp=time.time() + float(j.get("expires_in", 3000)))
    _conn.update(state="tamam", detail=f"Bağlandı (izin seviyesi: {real}).")


def connect(lvl: str = "okuma", wait_s: float = 240.0, open_browser: bool = True, block: bool = False) -> str:
    lvl = (lvl or "okuma").lower()
    if lvl not in LEVELS:
        return "İzin seviyesi okuma, yukleme ya da tam olmalı."
    if not has_client():
        return ("Önce Google Cloud'da bir 'Masaüstü uygulaması' OAuth istemcisi oluşturup client_secret.json dosyasını indir; "
                "dosya yolunu söyle (yt_baglan client_secret_path).")
    if _conn["state"] == "bekliyor":
        return "Google izin ekranı zaten açık; orada onay vermeni bekliyorum."
    t = threading.Thread(target=_connect_job, args=(lvl, wait_s, open_browser), daemon=True, name="yt-oauth")
    t.start()
    if block:
        t.join(wait_s + 5)
        return _conn["detail"]
    return ("Tarayıcıda Google izin ekranı açılıyor. Girişi ve onayı SEN yaparsın (JARVIS parola girmez). "
            f"İstenen izin: {lvl}. Bitince yt_kanal_durum ile kontrol et.")


def disconnect() -> str:
    with _lock:
        d = _load()
        d.pop("refresh_token", None)
        d.pop("level", None)
        _save(d)
        _tok.update(access="", exp=0.0)
    return "YouTube bağlantısı kaldırıldı (istemci kimliği duruyor). Google'da erişimi tamamen kesmek için hesap izinlerinden de kaldır."


def status() -> str:
    lv = level()
    parts = []
    if lv:
        parts.append(f"YouTube bağlı (izin: {lv}). " + {"okuma": "Yalnız analitik okunur.",
                                                         "yukleme": "Onayınla özel taslak yüklenebilir.",
                                                         "tam": "Onayınla özel taslak ve altyazı yüklenebilir."}[lv])
    elif has_client():
        parts.append("İstemci kimliği kayıtlı ama YouTube'a bağlı değil (yt_baglan).")
    else:
        parts.append("YouTube kurulmamış: Google Cloud OAuth istemcisi (client_secret.json) gerekiyor.")
    if _conn["state"] in ("bekliyor", "hata"):
        parts.append(_conn["detail"])
    return " ".join(parts)


# ---------------------------------------------------------------- A: salt okunur analitik
def _need(lv_min: str) -> Optional[str]:
    order = ["", "okuma", "yukleme", "tam"]
    cur = level()
    if not cur:
        return "YouTube'a bağlı değilim. " + status()
    if order.index(cur) < order.index(lv_min):
        return f"Bu işlem için '{lv_min}' izni gerekiyor (şu an: {cur}). yt_baglan ile daha geniş izinle yeniden bağlan."
    return None


def _iso_secs(d: str) -> int:
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def analyze(days: int = 28, top: int = 5) -> dict:
    """Kendi kanalinin son N gunu: en cok izlenenler + ortalama izlenme yuzdesi + yalin dersler. Ag hatasinda {'error': ...}."""
    err = _need("okuma")
    if err:
        return {"error": err}
    tok = _access_token()
    if not tok:
        return {"error": "Google oturumu yenilenemedi; yt_baglan ile yeniden bağlan."}
    days = max(1, min(365, int(days or 28)))
    top = max(1, min(10, int(top or 5)))
    end = time.strftime("%Y-%m-%d")
    start = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    q = urllib.parse.urlencode({"ids": "channel==MINE", "startDate": start, "endDate": end, "dimensions": "video",
                                "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,shares,subscribersGained",
                                "sort": "-views", "maxResults": 25})
    try:
        st, _h, body = _http("GET", "https://youtubeanalytics.googleapis.com/v2/reports?" + q, _auth(tok))
    except Exception as exc:  # noqa: BLE001
        return {"error": "YouTube'a ulaşılamadı: " + type(exc).__name__}
    if st != 200:
        return {"error": _api_error(st, body)}
    rows = _json(body).get("rows") or []
    if not rows:
        return {"days": days, "videos": [], "lessons": ["Bu aralıkta izlenme verisi yok (video yoksa ya da veri henüz oluşmadıysa)."]}
    ids = [r[0] for r in rows[:25]]
    meta: dict = {}
    try:
        st2, _h2, b2 = _http("GET", "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(
            {"part": "snippet,contentDetails", "id": ",".join(ids), "maxResults": 25}), _auth(tok))
        if st2 == 200:
            for it in _json(b2).get("items", []):
                meta[it.get("id")] = {"title": (it.get("snippet") or {}).get("title", ""),
                                      "secs": _iso_secs((it.get("contentDetails") or {}).get("duration", ""))}
    except Exception:  # noqa: BLE001 - basliklar yoksa kimlikle devam
        pass
    vids = []
    for r in rows:
        m = meta.get(r[0], {})
        vids.append({"id": r[0], "title": m.get("title") or r[0], "secs": m.get("secs", 0), "views": int(r[1]), "minutes": float(r[2]),
                     "avg_secs": float(r[3]), "avg_pct": float(r[4]), "likes": int(r[5]), "shares": int(r[6]), "subs": int(r[7])})
    out = {"days": days, "videos": vids, "top": vids[:top], "lessons": lessons(vids), "created": time.strftime("%Y-%m-%d %H:%M")}
    try:
        af = _analiz()
        af.parent.mkdir(parents=True, exist_ok=True)
        af.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return out


def lessons(vids: list[dict]) -> list[str]:
    """Gercek verilerden yalin, TEMKINLI gozlemler (kucuk orneklem: nedensellik iddia edilmez)."""
    out: list[str] = []
    known = [v for v in vids if v.get("secs")]
    if len(vids) < 4:
        return ["Karşılaştırma için az video var; en az 4-5 videodan sonra daha anlamlı olur."]
    best = max(vids, key=lambda v: v["avg_pct"])
    worst = min(vids, key=lambda v: v["avg_pct"])
    out.append(f"En iyi izlenme yüzdesi: '{best['title'][:50]}' (%{best['avg_pct']:.0f}); en düşük: '{worst['title'][:50]}' (%{worst['avg_pct']:.0f}).")
    shorts = [v for v in known if v["secs"] <= 60]
    longer = [v for v in known if v["secs"] > 60]
    if len(shorts) >= 2 and len(longer) >= 2:
        a = sum(v["avg_pct"] for v in shorts) / len(shorts)
        b = sum(v["avg_pct"] for v in longer) / len(longer)
        out.append(f"Ortalama izlenme yüzdesi: 60 sn altı %{a:.0f}, daha uzunlar %{b:.0f}.")
    sh = max(vids, key=lambda v: v["shares"])
    if sh["shares"] > 0:
        out.append(f"En çok paylaşılan: '{sh['title'][:50]}' ({sh['shares']} paylaşım).")
    out.append("Bu veriler küçük bir örnekten gelir; neden-sonuç değil, eğilim gösterir.")
    return out


def analyze_text(days: int = 28, top: int = 5) -> str:
    r = analyze(days, top)
    if r.get("error"):
        return r["error"]
    if not r.get("videos"):
        return r["lessons"][0]
    lines = [f"Son {r['days']} günde en çok izlenenler:"]
    for i, v in enumerate(r["top"], 1):
        d = f" ({v['secs']} sn)" if v["secs"] else ""
        lines.append(f"{i}. {v['title'][:55]}{d}: {v['views']} izlenme, ortalama %{v['avg_pct']:.0f} izlendi, {v['likes']} beğeni, {v['shares']} paylaşım.")
    lines += r["lessons"]
    return "\n".join(lines)


# ---------------------------------------------------------------- B: onayli ozel taslak yukleme
def _clean(s: str, n: int) -> str:
    return re.sub(r"[<>]", "", re.sub(r"\s+", " ", s or "")).strip()[:n]


def latest_shorts() -> Optional[dict]:
    """En son uretilen Shorts paketinin (bes_shorts.json) icerigi + klasoru; yoksa None."""
    try:
        from studio import pipeline
        root = pipeline.out_root()
    except Exception:  # noqa: BLE001
        return None
    cands = sorted(root.glob("*/bes_shorts.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in cands:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d["_dir"] = str(p.parent)
            return d
        except Exception:  # noqa: BLE001
            continue
    return None


def short_info(number: int) -> Optional[dict]:
    pk = latest_shorts()
    if not pk:
        return None
    for s in pk.get("shorts", []):
        if int(s.get("n", 0)) == int(number):
            f = Path(pk["_dir"]) / s["file"]
            attrib = [x.get("attribution") for x in s.get("sources", []) if x.get("attribution")]
            desc = _clean(s.get("title", ""), 100) + "\n\n" + ("Kaynak: " + " | ".join(attrib) + "\n\n" if attrib else "") + "#Shorts"
            return {"path": str(f), "title": _clean(s.get("title", ""), 100), "description": desc[:4900]}
    return None


def check_video_file(path: str) -> Optional[str]:
    p = Path(str(path or ""))
    if not p.is_file():
        return "Video dosyası bulunamadı."
    if p.suffix.lower() not in (".mp4", ".mov", ".webm", ".mkv"):
        return "Yalnız video dosyaları (mp4, mov, webm, mkv) yüklenir."
    if p.stat().st_size > MAX_UPLOAD:
        return "Dosya 512 MB sınırından büyük."
    return None


def upload_private(path: str, title: str, description: str = "", tags: Optional[list] = None, token: str = "") -> dict:
    """Resumable yukleme. privacyStatus SABIT 'private' (parametre degil). Dondurur {'id','url'} ya da {'error'}."""
    tok = token or _access_token()
    if not tok:
        return {"error": "Google oturumu yok/yenilenemedi; yt_baglan ile yeniden bağlan."}
    p = Path(path)
    size = p.stat().st_size
    meta = {"snippet": {"title": _clean(title, 100) or p.stem[:100], "description": (description or "")[:4900], "categoryId": "22",
                        "tags": [_clean(t, 30) for t in (tags or []) if _clean(t, 30)][:15]},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "embeddable": True}}
    ctype = mimetypes.guess_type(str(p))[0] or "video/mp4"
    try:
        st, hd, body = _http("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                             _auth(tok, {"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(size),
                                         "X-Upload-Content-Type": ctype}), json.dumps(meta).encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"error": "YouTube'a ulaşılamadı: " + type(exc).__name__}
    loc = next((v for k, v in hd.items() if k.lower() == "location"), "")
    if st != 200 or not loc or not _host_ok(loc):
        return {"error": _api_error(st, body)}
    sent = 0
    with open(p, "rb") as f:
        while sent < size:
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            try:
                st, hd, body = _http("PUT", loc, {"Content-Length": str(len(chunk)), "Content-Type": ctype,
                                                  "Content-Range": f"bytes {sent}-{end}/{size}"}, chunk, timeout=120)
            except Exception as exc:  # noqa: BLE001
                return {"error": "Yükleme kesildi: " + type(exc).__name__}
            if st in (200, 201):
                j = _json(body)
                vid = j.get("id", "")
                return {"id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "privacy": (j.get("status") or {}).get("privacyStatus", "private")}
            if st != 308:
                return {"error": _api_error(st, body)}
            sent += len(chunk)
    return {"error": "Yükleme tamamlanmadı."}


def upload_tool(short_no: int = 0, path: str = "", title: str = "", description: str = "", confirmed: bool = False, **_) -> str:
    err = _need("yukleme")
    if err:
        return err
    info = None
    if short_no:
        info = short_info(int(short_no))
        if not info:
            return f"{short_no}. Short bulunamadı (önce Studio'da Shorts üret)."
        path = info["path"]
        title = title or info["title"]
        description = description or info["description"]
    if not path:
        return "Hangi videoyu? short_no (1-5) ya da dosya yolu ver."
    bad = check_video_file(path)
    if bad:
        return bad
    title = _clean(title, 100) or Path(path).stem[:100]
    if not confirmed:
        import onay
        mb = Path(path).stat().st_size / 1e6
        return onay.request("yt_yukle", {"short_no": short_no, "path": path, "title": title, "description": description},
                            f"'{title}' ({Path(path).name}, {mb:.0f} MB) videosunu YouTube kanalına ÖZEL (private) taslak olarak yükleyeyim mi? "
                            "Yalnız sen görürsün, yayına sen alırsın; yükleme yaklaşık 1600 kota birimi harcar.")
    tags = ["shorts"]
    r = upload_private(path, title, description, tags)
    if r.get("error"):
        log.info("youtube yukleme basarisiz")
        return "Yükleme olmadı: " + r["error"]
    log.info("youtube ozel taslak yuklendi: %s", r.get("id"))
    return (f"Yüklendi (ÖZEL taslak): {r['url']} . YouTube Studio'dan kontrol edip istersen yayına sen al. "
            "Videoda başka birinin görüntüsü varsa açıklamadaki kaynak/atıf satırını silme.")


# ---------------------------------------------------------------- C: altyazi yukleme
def _multipart(meta: dict, media: bytes, mtype: str) -> tuple[bytes, str]:
    b = "jarvis" + secrets.token_hex(8)
    body = (f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n--{b}\r\nContent-Type: {mtype}\r\n\r\n").encode() \
        + media + f"\r\n--{b}--\r\n".encode()
    return body, f"multipart/related; boundary={b}"


def caption_tool(video_id: str = "", srt_path: str = "", language: str = "tr", confirmed: bool = False, **_) -> str:
    err = _need("tam")
    if err:
        return err
    vid = (video_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
        return "Geçerli bir video kimliği ver (youtube.com/watch?v= sonrasındaki kod)."
    p = Path(str(srt_path or "").strip().strip('"'))
    if not p.is_file() or p.suffix.lower() not in (".srt", ".vtt") or p.stat().st_size > 2_000_000:
        return "Altyazı dosyası bulunamadı ya da .srt/.vtt değil."
    lang = re.sub(r"[^A-Za-z-]", "", language or "tr")[:10] or "tr"
    if not confirmed:
        import onay
        return onay.request("yt_altyazi_yukle", {"video_id": vid, "srt_path": str(p), "language": lang},
                            f"{p.name} altyazısını {vid} videosuna ({lang}) yükleyeyim mi? Yalnız senin kanalındaki bir videoya eklenir.")
    tok = _access_token()
    if not tok:
        return "Google oturumu yenilenemedi; yt_baglan ile yeniden bağlan."
    meta = {"snippet": {"videoId": vid, "language": lang, "name": "JARVIS", "isDraft": False}}
    body, ctype = _multipart(meta, p.read_bytes(), "application/octet-stream")
    try:
        st, _h, b = _http("POST", "https://www.googleapis.com/upload/youtube/v3/captions?uploadType=multipart&part=snippet",
                          _auth(tok, {"Content-Type": ctype, "Content-Length": str(len(body))}), body, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return "YouTube'a ulaşılamadı: " + type(exc).__name__
    if st not in (200, 201):
        return "Altyazı yüklenemedi: " + _api_error(st, b)
    return f"Altyazı yüklendi ({lang})."


# ---------------------------------------------------------------- sesli araclar
def tool_status(**_) -> str:
    return status()


def tool_connect(level: str = "okuma", client_secret_path: str = "", disconnect_account: bool = False, **_) -> str:
    if disconnect_account:
        return disconnect()
    if client_secret_path:
        r = import_client(client_secret_path)
        if not has_client():
            return r
        return r + " " + connect(level)
    return connect(level)


def tool_analytics(days: int = 28, top: int = 5, **_) -> str:
    return analyze_text(days, top)


DECLARATIONS = [
    {"name": "yt_kanal_durum",
     "description": "Kendi YouTube kanalına bağlantı durumu ve izin seviyesi. Yalnızca YouTube kanal bağlantısı sorulunca.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "yt_baglan",
     "description": ("Kendi YouTube kanalını bağlar (Google izin ekranı açılır, girişi kullanıcı yapar). level: okuma (analitik), yukleme "
                     "(+özel taslak yükleme), tam (+altyazı). İlk kurulumda client_secret_path (Google Cloud OAuth masaüstü istemcisi). "
                     "Yalnız kullanıcı isteyince; sohbette ASLA."),
     "parameters": {"type": "OBJECT", "properties": {
         "level": {"type": "STRING", "description": "okuma | yukleme | tam"},
         "client_secret_path": {"type": "STRING", "description": "client_secret.json dosya yolu (yalnız ilk kurulumda)"},
         "disconnect_account": {"type": "BOOLEAN", "description": "true = bağlantıyı kaldır"}}}},
    {"name": "yt_analitik",
     "description": ("Kendi kanalının son günlerdeki en çok izlenen videoları ve izlenme yüzdesi (salt okunur). 'Videolarım nasıl gidiyor', "
                     "'hangi Short tuttu'. Yalnız açık istekte."),
     "parameters": {"type": "OBJECT", "properties": {
         "days": {"type": "INTEGER", "description": "kaç gün (varsayılan 28)"}, "top": {"type": "INTEGER", "description": "kaç video (1-10)"}}}},
    {"name": "yt_yukle",
     "description": ("Bir videoyu kendi YouTube kanalına ÖZEL (private) taslak olarak yükler; ASLA doğrudan yayınlamaz. short_no: son Shorts "
                     "paketinden 1-5, ya da path. Önce kullanıcıdan onay istenir. Yalnız açıkça 'YouTube'a yükle' denince."),
     "parameters": {"type": "OBJECT", "properties": {
         "short_no": {"type": "INTEGER", "description": "Studio'daki Short numarası 1-5"},
         "path": {"type": "STRING", "description": "video dosya yolu"}, "title": {"type": "STRING", "description": "başlık (opsiyonel)"}}}},
    {"name": "yt_altyazi_yukle",
     "description": "Kendi kanalındaki bir videoya .srt altyazı yükler (önce onay ister). Yalnız açık istekte.",
     "parameters": {"type": "OBJECT", "properties": {
         "video_id": {"type": "STRING", "description": "YouTube video kimliği"}, "srt_path": {"type": "STRING", "description": ".srt yolu"},
         "language": {"type": "STRING", "description": "dil kodu, varsayılan tr"}}, "required": ["video_id", "srt_path"]}},
]
HANDLERS = {"yt_kanal_durum": tool_status, "yt_baglan": tool_connect, "yt_analitik": tool_analytics,
            "yt_yukle": upload_tool, "yt_altyazi_yukle": caption_tool}
