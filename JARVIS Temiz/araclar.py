"""JARVIS araclari: Gemini'nin cagirabildigi bilgisayar islemleri.

Su an: program acma ve site acma. Her arac kucuk, tek isi yapar ve sonucu
Turkce bir cumleyle dondurur; Gemini bu cumleye bakarak kullaniciya cevap verir.
Yeni arac eklemek: DECLARATIONS'a tanim, HANDLERS'a fonksiyon ekle.
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import hafiza
import reels
import shorts

log = logging.getLogger("jarvis.araclar")


def _optional(name: str):
    """Yeni/opsiyonel ozellik modulleri: yuklenemezse JARVIS yine acilir, yalnizca o ozellik devre disi kalir."""
    import importlib
    try:                                       # kontrol paneli "Modul Yoneticisi": kapatilan moduller yuklenmez
        cfg = json.loads((Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "ayarlar.json")
                         .read_text(encoding="utf-8"))
        if name in (cfg.get("disabled_modules") or []):
            log.info("modul kullanici tarafindan kapatilmis: %s", name)
            return None
    except Exception:  # noqa: BLE001
        pass
    try:
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001
        log.exception("opsiyonel modul yuklenemedi, ozellik devre disi: %s", name)
        return None


studio_voice = _optional("studio.voice")   # AI Shorts Studio (sesli komutlar)
bellek = _optional("bellek")               # kalici SQLite hafiza (memory_*, task_manage, project_update)
pc = _optional("pc")                       # Windows bilgisayar kontrolu (pc_*), izin/onay politikali
router = _optional("router")               # arac yonlendirici: hata yalitimi, performans, izin kapisi
panel_arac = _optional("panel_arac")       # sesle panel ac/kapat + internet arastirmasi
haber = _optional("haber")                 # haber basliklari + doviz kurlari (salt okunur, anahtarsiz)
ozet = _optional("ozet")                   # gunluk ozet (mevcut salt-okunur araclari toplar)
viral = _optional("viral")                 # viral kisa video analizi (internet arastirmasi + oyun kitabi), salt okunur
yt_kanal = _optional("yt_kanal")           # kendi YouTube kanalin: salt okunur analitik + ONAYLI ozel taslak yukleme/altyazi (OAuth, DPAPI)
yt_yayin = _optional("yt_yayin")           # gunun videosunu onayli yayinlama (STRICT: duyulan 'onaylıyorum, yayınla' / 'özel yükle')
yt_yonet = _optional("yt_yonet")           # kanal yazma islemleri (duzenle/planla/kapak/liste/sil): hepsi STRICT onayli
proje = _optional("proje")                 # her YouTube kanali ayri yerel proje (sabit kanal kimligi)
yt_envanter = _optional("yt_envanter")     # gercek envanter + yerel taslak karsilastirma + kanal gorselleri
yt_ekran = _optional("yt_ekran")           # YouTube Studio sayfalari: ac, pencereye bak, guvenli tikla
finans = _optional("finans")               # hisse (Finnhub) + altin/gumus (Alpha Vantage); API sekmesi anahtarlari, salt okunur
neural_ses = _optional("neural.ses")       # Neural System V9: ajan ekibine gorev, durum, kontrol (onaylar STRICT)
dizi_voice = _optional("dizi.voice")       # AI film stüdyosu: özgün animasyon dizisi (hikâye motoru + yerel animasyon), yayın onaylı
isdefteri = _optional("isdefteri")         # is defteri: yapilan islerin dogrulanmis kaydi (job_history)
rakip = _optional("rakip")                 # rakip YouTube kanallari: gercek veri (yt-dlp, salt okunur)
zaman = _optional("zaman")                 # yerel tarih/saat (get_time; model saati tahmin edip UTC diyordu)
gelisim_rapor = _optional("gelisim_rapor")  # "bugun ne yaptin": gelistirme raporu (salt okunur)
niyet = _optional("niyet")                 # niyet ayrimi: selamda is baslatma engeli + niyet gunlugu
openjarvis_entegrasyon = _optional("openjarvis_entegrasyon")  # OpenJarvis uyumluluk/status katmani (salt okunur)
genesis_ses = _optional("genesis.ses")     # Fluid Genesis: sesle uyku modu
otonom_ses = _optional("otonom.ses")       # Otonom cekirdek: durum, saglik, firsat, durdurma (devam ettirme yalniz kullanicidan)
IS_WIN = sys.platform == "win32"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ================================================================ tanimlar (Gemini'ye gider)

DECLARATIONS = [
    {
        "name": "open_app",
        "description": ("Bilgisayarda yuklu bir programi acar (Spotify, Discord, Steam, Chrome, Word, "
                        "hesap makinesi, not defteri, dosya gezgini, ayarlar, CapCut vb.). "
                        "Kullanici bir programi acmani istediginde kullan."),
        "parameters": {"type": "OBJECT", "properties": {
            "name": {"type": "STRING", "description": "Programin adi, kullanicinin soyledigi gibi"}},
            "required": ["name"]},
    },
    {
        "name": "open_website",
        "description": ("Varsayilan tarayicida bir web sitesi acar. 'YouTube'u ac', 'Instagram'a gir', "
                        "'YouTube'da lofi muzik ac/ara', 'Google'da ... ara' gibi isteklerde kullan. "
                        "Arama istenirse query alanini doldur."),
        "parameters": {"type": "OBJECT", "properties": {
            "site": {"type": "STRING", "description": "Site adi ya da adresi (youtube, instagram, google, gmail, ornek.com ...)"},
            "query": {"type": "STRING", "description": "Sitede aranacak sey (istege bagli)"}},
            "required": ["site"]},
    },
]

# ================================================================ program acma

ALIASES = {
    "hesap makinesi": "calc.exe", "hesap makinası": "calc.exe", "calculator": "calc.exe",
    "not defteri": "notepad.exe", "notepad": "notepad.exe", "paint": "mspaint.exe",
    "dosya gezgini": "explorer.exe", "gezgin": "explorer.exe", "dosyalar": "explorer.exe",
    "görev yöneticisi": "taskmgr.exe", "gorev yoneticisi": "taskmgr.exe",
    "ayarlar": "ms-settings:", "windows ayarları": "ms-settings:",
    "komut istemi": "cmd.exe", "cmd": "cmd.exe", "terminal": "wt.exe",
    "denetim masası": "control.exe", "kamera": "microsoft.windows.camera:",
}

_apps: dict[str, str] = {}      # gorunen ad (kucuk harf) -> acma hedefi
_apps_ready = threading.Event()


def _norm(s: str) -> str:
    s = s.replace("I", "ı").replace("İ", "i").lower()
    s = s.translate(str.maketrans("çğıöşüâ", "cgiosua"))
    s = re.sub(r"['’`]\w*", "", s)               # "Spotify'ı" -> "spotify"
    s = re.sub(r"\b(programını|programı|programi|uygulamasını|uygulamasi|uygulaması|uygulamayı|"
               r"uygulamayi|programini|uygulamasini|app|exe)\b", "", s)
    return re.sub(r"[^a-z0-9+ ]+", " ", s).strip()


def _scan_apps() -> None:
    """Baslat menusu kisayollari + magaza uygulamalari (Spotify, WhatsApp...) listesini bir kez cikarir."""
    found: dict[str, str] = {}
    if IS_WIN:
        roots = [Path(os.environ.get("ProgramData", "")) / r"Microsoft\Windows\Start Menu\Programs",
                 Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
                 Path.home() / "Desktop", Path.home() / "OneDrive" / "Desktop",
                 Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
        for root in roots:
            try:
                for p in root.rglob("*.lnk"):
                    name = p.stem.lower()
                    if any(x in name for x in ("uninstall", "kaldır", "readme", "help", "yardım")):
                        continue
                    found.setdefault(name, str(p))
            except OSError:
                pass
        try:  # Get-StartApps magaza uygulamalarini da verir (AppsFolder ile acilir)
            ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
            res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                                 capture_output=True, stdin=subprocess.DEVNULL, timeout=30,
                                 creationflags=NO_WINDOW)
            out = res.stdout.decode("utf-8", "replace").strip()
            if not out:
                log.warning("Get-StartApps bos dondu: %s", res.stderr.decode("utf-8", "replace")[:300])
            items = json.loads(out or "[]")
            if isinstance(items, dict):
                items = [items]
            for it in items:
                n, aid = (it.get("Name") or "").strip(), (it.get("AppID") or "").strip()
                if n and aid and n.lower() not in found:
                    found[n.lower()] = "shell:AppsFolder\\" + aid
        except Exception as exc:  # noqa: BLE001
            log.warning("Get-StartApps calismadi: %s", exc)
    _apps.clear()
    _apps.update(found)
    _apps_ready.set()
    log.info("%d program bulundu (magaza uygulamalari dahil: %s)", len(found),
             ", ".join(k for k in found if found[k].startswith("shell:"))[:400] or "yok")


def warm_up() -> None:
    """Program listesini arka planda hazirlar (ilk 'ac' komutu beklemesin)."""
    threading.Thread(target=_scan_apps, daemon=True).start()


def find_app(name: str) -> tuple[str, str] | None:
    """Kullanicinin soyledigi ada en yakin programi bulur: (gorunen ad, hedef)."""
    q = _norm(name)
    if not q:
        return None
    for k, v in ALIASES.items():
        if _norm(k) == q:
            return k, v
    _apps_ready.wait(25)
    normed = {_norm(k): k for k in _apps}
    if q in normed:
        k = normed[q]
        return k, _apps[k]
    # icerme: "spotify" -> "spotify premium"; en kisa eslesme en dogrusudur
    cands = [nk for nk in normed if q in nk.split() or nk.startswith(q) or q in nk]
    if cands:
        k = normed[min(cands, key=len)]
        return k, _apps[k]
    close = difflib.get_close_matches(q, list(normed), n=1, cutoff=0.72)
    if close:
        k = normed[close[0]]
        return k, _apps[k]
    for k, v in ALIASES.items():  # kismi takma ad ("hesap" -> hesap makinesi)
        if q in _norm(k):
            return k, v
    return None


# Listede bulunamazsa uygulamanin kendi adres semasiyla dene (Spotify, Discord... bunu kaydeder).
PROTOCOLS = {
    "spotify": "spotify:", "discord": "discord://", "steam": "steam://open/main", "whatsapp": "whatsapp:",
    "telegram": "tg://", "zoom": "zoommtg://", "teams": "msteams:", "microsoft teams": "msteams:",
    "xbox": "xbox:", "microsoft store": "ms-windows-store:", "store": "ms-windows-store:",
    "epic games": "com.epicgames.launcher://", "epic": "com.epicgames.launcher://",
    "hesap makinesi": "calculator:", "ayarlar": "ms-settings:", "fotograflar": "ms-photos:",
    "saat": "ms-clock:", "alarm": "ms-clock:", "takvim": "outlookcal:", "posta": "outlookmail:",
}


def _launch(target: str) -> None:
    if target.startswith("shell:AppsFolder"):
        subprocess.Popen(["explorer.exe", target], creationflags=NO_WINDOW)
    elif IS_WIN:
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", target])


def open_app(name: str = "", **_) -> str:
    hit = find_app(name or "")
    if hit is None and IS_WIN:
        proto = PROTOCOLS.get(_norm(name or ""))
        if proto:
            try:
                os.startfile(proto)  # type: ignore[attr-defined]
                log.info("protokolle acildi: %s -> %s", name, proto)
                return f"{name} açıldı."
            except OSError as exc:
                log.warning("protokol acilamadi %s: %s", proto, exc)
    if hit is None:
        return f"'{name}' adında yüklü bir program bulamadım. İşlem yapılmadı."
    shown, target = hit
    try:
        _launch(target)
    except Exception as exc:  # noqa: BLE001
        log.warning("acilamadi %s: %s", target, exc)
        return f"{shown} bulundu ama açılamadı."
    log.info("acildi: %s -> %s", name, target)
    return f"{shown} açıldı."


# ================================================================ site acma

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "instagram": "https://www.instagram.com", "twitter": "https://x.com", "x": "https://x.com",
    "facebook": "https://www.facebook.com", "tiktok": "https://www.tiktok.com",
    "whatsapp": "https://web.whatsapp.com", "gmail": "https://mail.google.com",
    "mail": "https://mail.google.com", "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com", "github": "https://github.com",
    "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "reddit": "https://www.reddit.com",
    "twitch": "https://www.twitch.tv", "linkedin": "https://www.linkedin.com",
    "haritalar": "https://maps.google.com", "harita": "https://maps.google.com",
    "google haritalar": "https://maps.google.com", "çeviri": "https://translate.google.com",
    "google çeviri": "https://translate.google.com", "drive": "https://drive.google.com",
    "trendyol": "https://www.trendyol.com", "hepsiburada": "https://www.hepsiburada.com",
    "sahibinden": "https://www.sahibinden.com", "eksi sozluk": "https://eksisozluk.com",
    "ekşi sözlük": "https://eksisozluk.com", "youtube studio": "https://studio.youtube.com",
    "ai studio": "https://aistudio.google.com",
}
SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "google": "https://www.google.com/search?q={}",
    "spotify": "https://open.spotify.com/search/{}",
    "trendyol": "https://www.trendyol.com/sr?q={}",
    "hepsiburada": "https://www.hepsiburada.com/ara?q={}",
    "haritalar": "https://www.google.com/maps/search/{}",
    "harita": "https://www.google.com/maps/search/{}",
    "google haritalar": "https://www.google.com/maps/search/{}",
}


def _key(s: str) -> str:
    """Marka adlari icin: 'Instagram' -> 'instagram', 'Ekşi Sözlük' -> 'eksi sozluk'."""
    s = s.replace("İ", "i").replace("I", "i").lower()
    return s.translate(str.maketrans("çğıöşü", "cgiosu")).strip()


def site_url(site: str, query: str = "") -> str:
    s = re.sub(r"['’`]\w*", "", (site or "").strip()).strip().rstrip(".")
    sites = {_key(k): v for k, v in SITES.items()}
    search = {_key(k): v for k, v in SEARCH.items()}
    key = _key(s)
    if key not in sites:
        key = re.sub(r"\.(com\.tr|com|net|org|tv)$", "", key)
    q = (query or "").strip()
    if q:
        tpl = search.get(key)
        if tpl:
            return tpl.format(urllib.parse.quote_plus(q))
        return SEARCH["google"].format(urllib.parse.quote_plus(f"{s} {q}"))
    if key in sites:
        return sites[key]
    if re.match(r"^https?://", s):
        return s
    if re.match(r"^[\w.-]+\.[a-z]{2,}(/.*)?$", s, re.I):
        return "https://" + s
    return SEARCH["google"].format(urllib.parse.quote_plus(s))  # bilinmeyen site: Google'da ara


def open_website(site: str = "", query: str = "", **_) -> str:
    if not (site or query):
        return "Hangi siteyi açacağımı anlamadım. İşlem yapılmadı."
    url = site_url(site or "google", query)
    try:
        webbrowser.open(url, new=2)
    except Exception as exc:  # noqa: BLE001
        log.warning("site acilamadi %s: %s", url, exc)
        return "Tarayıcı açılamadı."
    log.info("site acildi: %s", url)
    return f"Tarayıcıda açıldı: {url}"


def open_map(query: str = "", directions: bool = False, **_) -> str:
    """Google Haritalar'da yer arar ya da yol tarifi acar (API anahtari gerektirmez)."""
    from urllib.parse import quote
    query = (query or "").strip()
    if not query:
        return "Hangi yeri arayacağımı anlamadım. İşlem yapılmadı."
    if directions:
        url = "https://www.google.com/maps/dir/?api=1&destination=" + quote(query)
    else:
        url = "https://www.google.com/maps/search/?api=1&query=" + quote(query)
    try:
        webbrowser.open(url, new=2)
    except Exception as exc:  # noqa: BLE001
        log.warning("harita acilamadi %s: %s", url, exc)
        return "Harita açılamadı."
    log.info("harita acildi: %s", url)
    return f"Google Haritalar'da açıldı: {query}"


MAP_DECLARATIONS = [
    {
        "name": "where_am_i",
        "description": ("Kullanicinin bulundugu yeri soyler ve haritayi ekranin ortasinda buyutur. "
                        "'ben neredeyim', 'konumum nerede', 'neredeyim' gibi isteklerde kullan."),
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "crypto_lookup",
        "description": ("Kripto paralarin guncel verisini (fiyat, 24 saatlik degisim, piyasa degeri, hacim, "
                        "tum zamanlarin en yuksegi) JARVIS'in kendi panelinde sekmeler halinde gosterir. "
                        "Sadece veri gosterir; hangisinin alinmasi gerektigi ya da firsat olup olmadigi hakkinda "
                        "yorum yapma. 'coinleri arastir', 'bitcoin nasil' gibi isteklerde kullan."),
        "parameters": {"type": "OBJECT", "properties": {
            "coins": {"type": "STRING", "description": "Virgulle ayrilmis coin adlari, ör. 'bitcoin, ethereum' (en fazla 4)"}},
            "required": ["coins"]},
    },
    {
        "name": "center_map",
        "description": ("Haritayi ekranin ortasina alir ve buyutulmus olarak gosterir. "
                        "'haritayi ortaya al', 'haritayi ortala', 'haritayi goster' gibi isteklerde kullan."),
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "zoom_map",
        "description": ("Haritayi buyutur (direction=in) ya da kucultur (direction=out). "
                        "'haritayi buyut', 'biraz daha buyut', 'kucult', 'uzaklastir' gibi isteklerde kullan."),
        "parameters": {"type": "OBJECT", "properties": {
            "direction": {"type": "STRING", "description": "in = buyut, out = kucult"},
            "steps": {"type": "INTEGER", "description": "Kac kademe (1-10). 'biraz' icin 1, 'daha fazla'/'cok' icin 3-5, 'dunyayi goster' icin 10"}},
            "required": ["direction"]},
    },
    {
        "name": "open_map",
        "description": ("Google Haritalar'da bir yer arar ya da oraya yol tarifi açar. "
                        "'... nerede', 'yakınımdaki benzinlik', 'Kadıköy'e nasıl giderim' gibi isteklerde kullan. "
                        "Yol tarifi istenirse directions=true yap."),
        "parameters": {"type": "OBJECT", "properties": {
            "query": {"type": "STRING", "description": "Aranacak yer ya da hedef (ör. 'Kadıköy', 'en yakın eczane')"},
            "directions": {"type": "BOOLEAN", "description": "true ise yol tarifi, false ise yer arama"}},
            "required": ["query"]},
    },
]

DECLARATIONS += MAP_DECLARATIONS
# screen_look Core icinde ozel islenir (canli oturuma ekran karesi gonderir); HANDLERS'ta karsiligi yoktur.
DECLARATIONS.append({"name": "screen_look",
                     "description": ("Kullanıcının ekranına bakıp ne olduğunu metinle döndürür. 'Ekranıma bak', 'bu ne yazıyor', "
                                     "'ekranda ne var', 'bu hatayı oku' denince çağır; dönen metni kısaca anlat. Yalnızca "
                                     "kullanıcı isterse."),
                     "parameters": {"type": "OBJECT", "properties": {
                         "question": {"type": "STRING", "description": "Kullanıcının ekranla ilgili sorusu (varsa)"}}}})
DECLARATIONS += hafiza.DECLARATIONS + reels.DECLARATIONS
import hava  # noqa: E402  (V3'ten uyarlandi, bkz. hava.py telif notu)
import notlar  # noqa: E402  (V3'ten uyarlandi, bkz. notlar.py telif notu)
import onay  # noqa: E402
import sistem  # noqa: E402  (V3'ten uyarlandi, bkz. sistem.py telif notu)
DECLARATIONS += sistem.DECLARATIONS
DECLARATIONS += hava.DECLARATIONS
DECLARATIONS += notlar.DECLARATIONS + onay.DECLARATIONS
DECLARATIONS += shorts.DECLARATIONS
HANDLERS = {"open_app": open_app, "open_website": open_website, "open_map": open_map,
            **hafiza.HANDLERS, **reels.HANDLERS, **hava.HANDLERS, **notlar.HANDLERS,
            **sistem.HANDLERS, **shorts.HANDLERS, "confirm_action": onay.confirm}
for _m in (studio_voice, bellek, pc, panel_arac, haber, ozet, finans, viral, yt_kanal, yt_yonet, yt_yayin, proje, yt_envanter, yt_ekran,
           neural_ses, dizi_voice, isdefteri, rakip, zaman, gelisim_rapor, openjarvis_entegrasyon, genesis_ses, otonom_ses):      # opsiyonel moduller yuklenebildiyse eklenir
    if _m is not None:
        DECLARATIONS += _m.DECLARATIONS
        HANDLERS.update(_m.HANDLERS)


def web_lookup(query: str = "", **_) -> str:
    import arastirma
    return arastirma.lookup(query)


HANDLERS["web_lookup"] = web_lookup
# Canli modelde yerlesik Google aramasi (kota) yoksa jarvis.live_config bu bildirimi arac listesine ekler.
WEB_DECLARATION = {"name": "web_lookup",
                   "description": ("İnternetten güncel bilgi getirir (haber, skor, fiyat, hava dışı gerçekler). Güncel/bilmediğin bir şey "
                                   "sorulunca çağır; dönen kaynak alıntılarından kısaca cevapla."),
                   "parameters": {"type": "OBJECT", "properties": {
                       "query": {"type": "STRING", "description": "Arama sorgusu"}}, "required": ["query"]}}


# Canli sesli oturum yolu (Core.run True yapar). Niyet kapisi ve tekrar korumasi YALNIZ canli konusmada calisir;
# ic cagrilar (ajan motoru, panel, testler) etkilenmez.
LIVE = False
_calls: list = []           # [(zaman, imza, sonuc_ozeti)] son canli arac cagrilari (kontrolsuz tekrar korumasi)
REPEAT_MAX, REPEAT_WINDOW = 3, 60.0
_REPEAT_FREE = {"confirm_action", "pc_volume", "pc_browser", "pc_input", "pc_window", "control_media", "zoom_map", "center_map"}


def _sig(name: str, args: dict) -> str:
    try:
        return name + json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:  # noqa: BLE001
        return ""


def _repeat_guard(name: str, args: dict) -> str:
    """Ayni arac + ayni argumanlar 60 sn icinde 3 kez AYNI sonucu verdiyse (ilerleme yok = dongu) 4.'yu calistirmaz.
    Sonucu degisen (durum ilerleyen) cagrilar engellenmez. Bos metin = devam."""
    if name in _REPEAT_FREE or not (sig := _sig(name, args)):
        return ""
    now = time.monotonic()
    _calls[:] = [c for c in _calls if now - c[0] < REPEAT_WINDOW][-50:]
    same = [c for c in _calls if c[1] == sig]
    if len(same) >= REPEAT_MAX and len({c[2] for c in same[-REPEAT_MAX:]}) == 1:
        log.warning("tekrar korumasi: %s %d kez/60 sn ayni sonuc", name, len(same) + 1)
        return ("ARAÇ ÇALIŞTIRILMADI: aynı işlem son 1 dakikada " + str(len(same)) + " kez aynı sonucu verdi. Tekrar deneme; "
                "son sonucu kullanıcıya dürüstçe söyle ve ne yapmak istediğini sor.")
    return ""


def _remember_call(name: str, args: dict, result: str) -> None:
    if (sig := _sig(name, args)):
        _calls.append((time.monotonic(), sig, (result or "")[:200]))


def run(name: str, args: dict) -> str:
    """Tum arac cagrilarinin tek girisi: hatalari yalitir (uygulama cokmez), sureyi olcer (router.dispatch).
    'confirmed' modelden KABUL EDILMEZ: onayi yalniz onay.confirm (confirm_action) verebilir."""
    args = {k: v for k, v in (args or {}).items() if k != "confirmed"}
    if LIVE and niyet is not None:                # selamda is baslatma (yalniz son soz kesin selamsa; emin degilse gecer)
        try:
            blocked = niyet.gate(name, args)
        except Exception:  # noqa: BLE001
            blocked = None
        if blocked:
            return blocked
    if LIVE and (rep := _repeat_guard(name, args)):
        return rep
    if router is not None:
        res = router.dispatch(name, args or {}, HANDLERS)
        if LIVE:
            _remember_call(name, args, res)
        return res
    fn = HANDLERS.get(name)                       # router yuklenemediyse eski, basit davranis
    if fn is None:
        return "Böyle bir araç yok. İşlem yapılmadı."
    try:
        return fn(**(args or {}))
    except Exception as exc:  # noqa: BLE001
        log.exception("arac hatasi %s", name)
        return f"İşlem sırasında hata oldu: {exc}"
