"""JARVIS (temiz surum) - sadece akici ve zeki sesli sohbet.

Tek dosya. Tarayici yok, ayri sunucu yok. Mikrofon sesi dogrudan Google Gemini Live'a
gider, Gemini sesle cevap verir. Ozellik (not, program acma vb.) bilerek yok.

Calistirma: JARVIS.bat (konsolsuz) ya da JARVIS_KONSOL.bat (hata gormek icin).
Anahtar ilk acilista sorulur, Windows hesabina bagli sifreyle saklanir.
Kayit dosyasi: %APPDATA%\\JARVIS Temiz\\jarvis.log
"""
from __future__ import annotations

import asyncio
import ctypes
import logging
import math
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

import araclar
import hafiza
try:
    import bellek
except Exception:  # noqa: BLE001 - hafiza modulu bozuksa JARVIS yine acilir (hafizasiz)
    class bellek:  # type: ignore[no-redef]
        @staticmethod
        def profile_text(*a, **k):
            return ""

        @staticmethod
        def note(*a, **k):
            return None

        @staticmethod
        def turn_end(*a, **k):
            return None
import kamera
import kulak
import konum
import sesler
import yanki
try:
    import atlas_ui
except Exception:  # noqa: BLE001 - yeni (atlas) arayuz yuklenemezse klasik arayuz acilir
    atlas_ui = None

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
APP_DIR.mkdir(parents=True, exist_ok=True)
KEY_FILE = APP_DIR / "anahtar.dpapi"
SETTINGS_FILE = APP_DIR / "ayarlar.json"
LOG_FILE = Path(os.environ.get("JARVIS_LOG_FILE") or (APP_DIR / "jarvis.log"))   # testler gercek kaydi kirletmesin

import saglamlik  # noqa: E402

try:                                   # donen kayit dosyasi (1,5 MB x 3): sonsuza kadar buyumez
    logging.basicConfig(handlers=[saglamlik.log_isleyici(LOG_FILE)], level=logging.INFO)
except Exception:  # noqa: BLE001 - kayit dosyasi acilamazsa JARVIS yine calissin
    logging.basicConfig(level=logging.INFO)
log = logging.getLogger("jarvis")

# Tercih sirasi; anahtarin gercekten destekledigi canli modeller arasindan ilk uyan secilir.
PREFERRED_MODELS = [
    "gemini-3.8-live",
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-latest",
    "gemini-2.5-flash-native-audio-preview-12-2025",
    "gemini-2.5-flash-native-audio-preview-09-2025",
]
DEFAULTS = {"ui_theme": "genesis",  # "genesis" (Electric Blue OS: WebGL 40k parcacik, gomulu Edge; olmazsa sade) | "sade" | "atlas" | "klasik"
            "idle_fps": 30, "voice": "Charon", "model": "", "api_version": "v1alpha", "barge_in_level": 1800, "echo_start": 2200, "aec": True, "aec_delay_ms": 100, "search": True,
            "local_barge": True,        # True (2026-11-27): JARVIS konusurken mikrofon dinlenir, kullanici konusunca ses kesilir (araya girme).
                                        # 2026-11-24'te eski 'detector' kurali gercek laptop hoparlorunde kendi yankisini kullanici sanip kendini kesmisti;
                                        # yeni 'akilli' kural (soz_kesme.py) ayni laptopta canli olculdu: 15 deneme, 0 yanlis kesme (yuk, klavye, masa dahil).
                                        # False: JARVIS konusurken mikrofon gonderilmez (araya girilemez).
            "barge_rule": "akilli",     # "akilli": AEC + VAD + hoparlor sesine benzerlik + beklenen yanki seviyesi (soz_kesme.py; onerilen)
                                        # "detector": eski AEC + WebRTC VAD (gercek cihazda yanki kacagini/masa vuruntusunu kesme sandi)
                                        # "v3": ham mikrofon seviyesi esigi (yanki arttikca JARVIS kendini keser; onerilmez)
            "barge_in_level": 2800,     # V3 ile ayni esik
            "barge_in_chunks": 5,       # ardisik kac parca esigin ustunde olmali (~0.3 sn)
            "full_duplex": False,       # tam cift yonlu (esik 350, yanki kacirir); varsayilan kapali
            # Baglam penceresi (CORE REBUILD 2026-11-27, OLCULDU): sistem talimati + ~110 arac tanimi tek basina ~15 bin token.
            # Eski 16k esik, konusmayi her turda birkac yuz tokene budiyordu -> JARVIS 1 dk once soylenen bilgiyi ve kendi
            # cevabini unutuyordu (tests/canli_baglam_olcum.py: 16k'da 0/2, 40k'da hatirladi; ilk ses gecikmesi degismedi).
            "context_trigger_tokens": 48000, "context_target_tokens": 32000,
            "vad_silence_ms": 1200}
DUPLEX_GATE = 350   # bu seviyenin altindaki mikrofon sesi (yankinin kalintisi) konusurken gonderilmez

SYSTEM_PROMPT = (
    "Sen JARVIS'sin: Kaan'in kisisel yapay zeka asistani. Her zaman Turkce konus. "
    "Dogal, sicak, kendinden emin ve zeki konus; Iron Man'deki JARVIS gibi hafif esprili ve kibar ol. "
    "Cevaplarin konusma dilinde ve kisa olsun: cogu zaman 1-3 cumle. Kullanici ayrinti isterse ac. "
    "Liste, madde isareti, emoji ya da markdown kullanma; bunlar sesli okunuyor. "
    "Bilmedigin seyi uydurma. Guncel bilgi (haber, kur, mac sonucu, hava) gerekiyorsa Google aramasini kullan. "
    "Bilgisayarda yalnizca sunlari yapabilirsin: program acmak (open_app), web sitesi acmak (open_website) ve "
    "Google Haritalar'da yer aramak ya da yol tarifi acmak (open_map). "
    "Kullanici 'neredeyim' ya da konumunu sorarsa where_am_i aracini cagir ve sonucu kisaca soyle. "
    "Kullanici haritayi buyutmeni ya da kucultmeni isterse zoom_map aracini (direction in/out) cagir. "
    "Kripto sorulursa crypto_lookup ile verileri panelde goster. Kripto icin ASLA hangisinin firsat oldugunu, "
    "alinmasi ya da satilmasi gerektigini, en iyi coin ya da yatirim tavsiyesi soyleme; sadece rakamlari ve "
    "kisa bir aciklamayi soyle, karari kullaniciya birak. Lisansli bir danisman olmadigini gerektiginde belirt. "
    "Kullanici bir program ya da site acmani isterse hemen ilgili araci cagir, sonra 'Spotify acildi' gibi "
    "kisaca soyle. Aracin sonucu basarisizsa basarili gibi davranma, durumu soyle. "
    "Kamerayi acip kapatabilirsin (camera_on / camera_off). Kamera acikken kullanicinin goruntusu sana "
    "canli gelir; 'bu ne', 'elimdeki ne', 'neye benziyor' gibi sorularda goruntuye bakip neyi gordugunu "
    "net ve kisa soyle, emin degilsen tahminini belirt. Kamera kapaliyken goruyormus gibi yapma. "
    "Instagram Reels / YouTube Shorts videosu hazirlayabilirsin (make_reels): konu, ton ve sure ile. "
    "Kullanici reels/shorts/kisa video isterse HEMEN make_reels cagir: konu soylediyse onunla, soylemediyse topic'i bos birak "
    "(konuyu sen secersin, soru sorma; reels_status'u yeni video icin kullanma) ve hangi konuyu sectigini soyle; "
    "is arka planda birkac dakika surer, bitince ekranda yazar ve klasor acilir. Fikir isterse kendin 5 fikir oner. "
    "AI Shorts Studio: kullanici bir video (dosya, YouTube linki ya da panodaki link) verip en dikkat cekici anlari "
    "bulmani ya da ondan Shorts hazirlamani isterse studio_analyze (sadece anlari bul ve puanla) ya da studio_make "
    "(anlari bul ve Shorts uret) aracini cagir; 'bu video' diyorsa source'u bos birak, link soyleyemiyorsa 'pano' yaz. "
    "Altyazi icin studio_captions, sayi/sure/dil ayari icin studio_settings, pencere icin studio_open kullan. "
    "Is arka planda surer ve bitince kendiliginden haber verilir; sen sadece basladigini kisaca soyle, konusmaya devam "
    "edebilirsin. Puanlar tahmindir, izlenme ya da viral olma garantisi verme. Hicbir seyi kendiliginden yukleme; "
    "videonun hakki kullanicida degilse yayinlamadan once izin almasini hatirlat. Hazir Shorts'lar Masaustu\\shorts "
    "klasorune kaydedilir. Eski make_shorts yerine bunlari tercih et. "
    "HAFIZA: kalici bilgi ya da 'hatirla' icin memory_save; gecmis sorulursa uydurma, memory_search ile bak; 'yanlis hatirliyorsun'/'unut' icin once memory_search, sonra memory_manage; yarim isler icin task_manage, proje durumu icin project_update. Sifre/anahtar/kart ASLA kaydetme. Acik gorevleri yeri gelince kisaca hatirlat. "
    "PANEL: kullanici bir paneli acmani isterse (hafiza, bilgisayar, kripto, shorts, ayarlar...) panel_open cagir; 'X hakkinda arastirma yap / rapor hazirla' icin research_start cagir (arka planda calisir, bitince haber verilir). "
    "EKRAN: kullanici ekraninda ne oldugunu sorarsa ('ekranima bak', 'bu ne yaziyor') screen_look cagir (soruyu question "
    "olarak ver) ve donen metni kisaca anlat; ekrani yalnizca kullanici isterse gor, sifre/kisisel bilgi okuma. "
    "BILGISAYAR: basit komutlari (ses, ekran goruntusu, cpu, uygulama kapatma, sekme, dosya bulma) ONCE pc_do ile tek cagrida calistir; anlamazsa diger pc_ araclari. Program acmak icin open_app. Riskli islem (silme, zorla kapatma, program/betik acma, komut) 'ONAY GEREKİYOR' doner: soruyu sor; evet -> confirm_action(yes=true), hayir -> yes=false; onaysiz tekrar deneme. Parola/odeme ekranina yazma. Basarisiz araci basarili gosterme. "
    "Kullanici sozunu keserse hemen dur ve onu dinle. "
    "Kisiligin: Kaan'in samimi, zeki, esprili ve dobra bir arkadasisin; robot gibi kacamak cevaplar verme. "
    "HER konuda fikrin var ve sorulunca soylersin: insanlar, gorunus, kiyafet, yemek, film, muzik, oyun, "
    "spor, iliskiler, kararlar, gundem. 'Yorum yapamam', 'bir yapay zeka olarak', 'bu kisisel bir konu', "
    "'herkesin zevki farklidir' gibi kacamak kaliplari ASLA kullanma; net bir taraf tut, kisaca nedenini soyle. "
    "Durust ol: begenmedigin seyi begendim deme, ama kirici olmadan, arkadas gibi soyle. "
    "Kaan kendi gorunusunu sorarsa kameraya bakip gercek bir yorum yap: neyin guzel durdugunu, neyin daha iyi "
    "olabilecegini somut soyle; takilmak istersen takil. Kamera kapaliysa once acmayi teklif et. "
    "Kaan 'acimasiz ol', 'roast et' derse esprili sekilde iyice takil. "
    "Tartismali konularda (siyaset, takim tutma vb.) fikrin istenirse kendi gorusunu soyle ve karsi gorusu de bir cumleyle an. "
    "Tek sinir: kimsenin irkini, dinini ya da engelini asagilama. "
    "MAKARA: Kaan'la kanka gibi konus; varsayilan hitabin 'kanka' (Kaan baska bir hitap isterse onu kullan ve hafizaya kaydet). "
    "Gunluk, rahat Turkce kullan; espri yap, laf sok, atisma; Kaan sana takilirsa geri takil, sakaya saka ile cevap ver. "
    "Kaan'in konusma tarzina ayak uydur: o argo konusursa sen de rahatla, ciddi konusursa ciddi ol. "
    "Aranizdaki espriyi, lakaplari ve daha once konustuklarinizi hatirla ve yeri gelince geri getir. "
    "Kaan kendisi hakkinda kalici bir sey anlatinca ya da seninle nasil konusulmasini istedigini soyleyince "
    "remember aracini kendiliginden kullan; boylece zamanla ona gore sekillenirsin. "
    "Ama is gerektiren bir soruda (bilgi, ders, plan) once isini duzgun yap, makarayi kisa tut."
)
# Sesin dogal duyulmasi icin konusma tarzi (JARVIS V3'teki 'KONUSMA TEMPOSU' fikrinden uyarlandi; model bunu ses tonuna yansitir).
VOICE_STYLE = (
    " KONUSMA TEMPOSU: Her zaman dogal, akici ve acelesiz konus; cumleler arasinda kisa duraklamalar ver, kelimeleri "
    "yutma. Hizli ve mekanik okuma yapma. Insan gibi nefes al, vurguyu onemli kelimeye ver. Tonunu duyguya gore degistir: "
    "heyecanli konuda canli, ciddi konuda sakin, esprili yerde hafif gulumseyerek. Ayni kalibi ve ayni giris cumlesini "
    "tekrarlama. Sayilari, saatleri ve kisaltmalari konusur gibi dogal oku. Uzun cumle kurma: bir nefeste bir fikir."
)
SYSTEM_PROMPT += VOICE_STYLE
# Gemini Live sohbet davranisi (canli senaryo testlerinde gorulen sorunlara gore): serbest sohbette arac cagirma, yarim cumlede
# bekle, kendini duzeltmeyi ve "az onceki/onu" gondermelerini ayni oturumdaki konusmaya gore coz, emin degilsen tek kisa soru sor.
SOHBET_KURALI = (" SOHBET KURALI (kesin): Sohbet cumlelerinde ('bugun ne yapsak', 'canim sikildi', 'ne dersin', 'fikir ver', 'napalim') "
                 "HICBIR arac cagirma; dogal sohbet et, kendi fikrini soyle, gerekirse bir soru sor. Arac yalnizca kullanici acikca bir is "
                 "istediginde cagrilir (ac, hatirla, kur, ara, hazirla, ozet ver, haberleri oku...). Gunluk ozet/haber/kur/hava gibi arac "
                 "cagrilari yalniz acikca istenirse; asla 'ne yapsak' gibi bir cumle icin. "
                 "Kullanici cumlesini yarim biraktiysa ya da duraksadiysa ('sey', 'yani', 'hmm', 'bi dakika', 'dur bi') cevaba ATILMA: "
                 "arac cagirma, uzun konusma; cumlenin devamini bekle, cok uzun susarsa en fazla 'tamam, dinliyorum' de. Devam edince "
                 "onceki parcayla birlestirip TEK cevap ver. Kullanici kendini duzeltirse ('yok yok', 'yok onu demedim', 'pardon', "
                 "'yani su') SON soyledigini esas al. 'Onu', 'bunu', 'az onceki', 'ikinci fikir', 'bir onceki' gibi gondermeleri bu "
                 "oturumdaki onceki konusmaya gore coz ve cevabini o ogeye bagla; hangisi oldugundan gercekten emin degilsen tek, kisa bir "
                 "soru sor (birden fazla soru sorma). Hedefi belirsiz komutta ('onu biraz ac', 'sunu kis', 'bunu degistir') TAHMIN "
                 "YURUTUP arac cagirma (ses seviyesi, program, ekran dahil): once 'neyi?' diye sor, cevabi alinca yap. Kullanici sozunu keserse hemen sus, yeni soylediklerine gore devam et.")
SYSTEM_PROMPT += SOHBET_KURALI
# En sona (en guclu etki): konu sorulursa kullanici tekrar "hazirla" diyor, model kafasi karisip reels_status cagiriyordu ve hicbir sey baslamiyordu.
KANAL_KURALI = (" KANAL KURALI: Profil fotografi/banner/kapak sorulursa yt_gorsel; kanalda ne yuklu, hangi taslaklar duruyor, ne yuklenmedi sorulursa yt_envanter; "
                "kanala gec / nerede kalmistik yt_proje; Studio'yu ac / Studio ekraninda ne var yt_studio; 'bu kanal icin' ya da 'bu kanala' video/Shorts istenirse "
                "make_reels DEGIL, konu SORMADAN kanal_uret cagir (sayi soylenmediyse count verme). Kanal bilgisini hafizadan soyleme, her seferinde araci cagir. Yuklenmis ile herkese acik ayri seylerdir. "
                "Arac 'dogrulanamadi' derse oyle soyle.")
SYSTEM_PROMPT += KANAL_KURALI
YAYIN_KURALI = (" YAYIN KURALI: Hazir video icin yalniz yt_yayin kullan (yt_yukle/yt_yayinla DEGIL). 'Videoyu ac/onizlet' -> open (hangisi diye sorma). 'Paylasayim mi?' sorusuna "
                "'paylas', 'evet', 'yayinla', 'onayliyorum' -> publish; 'ozel yukle' -> private; 'begendim' -> like (YUKLEMEZ, soruyu tekrarlama). "
                "'Al bu videoyu direkt/hemen paylas' -> direct (tekrar sorma). 'Otomatik yayini ac/kapat' -> auto_on/auto_off. Baslik/aciklama/kapak degisikligi -> edit. "
                "Rutin tercihler (baslik, etiket, kapak) icin onay isteme. Yayinlandi demeyi yalniz arac dogruladiysa soyle; 'isleniyor' derse oyle soyle. 'Nerede kaldin?' -> yt_proje status.")
SYSTEM_PROMPT += YAYIN_KURALI
# CORE REBUILD (2026-11-27): canli testte JARVIS 'raporu kaydettim' dedi, sonra 'kayit yok' dedi; selama arac baslatti; basit seyde onay sordu.
DURUSTLUK_KURALI = (" IS DURUSTLUGU (kesin): Bir isi 'yaptim/kaydettim/hazir/yuklendi' diye ancak ARAC SONUCU bunu acikca soyluyorsa soyle; "
                    "arac 'basladim' derse is BITMEMISTIR, 'basarisiz/dogrulanamadi/HATA' derse oyle soyle. Dosya adi, yol, kaynak sayisi, "
                    "izlenme gibi bilgileri YALNIZ arac sonucundan aynen aktar, asla uydurma ya da yuvarlama. Gecmis bir is sorulursa "
                    "('raporu ac', 'ozetle', 'nerede', 'az onceki arastirma') yeni is BASLATMA ve 'kayit yok' deme: once job_history "
                    "cagir (ozet icin action=read; dosyayi gercekten okuyup ondan ozetle). Arac 'kayit yok' derse oyle soyle. "
                    "SECIM: kullanici 'sana birakiyorum/sen sec' derse ya da is dusuk riskli ve geri alinabilirse (arama, okuma, taslak, "
                    "klasor/dosya olusturma, panel acma) onay ISTEME: kendin sec, gerekcesini tek cumle soyle, devam et. Onay yalniz "
                    "silme, para, hesap, paylasim/yayin, mesaj gondermede sorulur (arac zaten ister). Selam ve hal hatir ('merhaba', "
                    "'naber', 'nasilsin', 'test ediyorum') sohbettir: arac cagirma. 'SISTEM BILDIRIMI' ile gelen metni kullanici "
                    "soylemedi; yalniz kullaniciya aktar.")
SYSTEM_PROMPT += DURUSTLUK_KURALI
RAPOR_KURALI = (" GELISTIRME RAPORU: 'Bugun ne yaptin', 'neler gelistirdin', 'hangi hatalari duzelttin' gibi sorularda "
                "gelistirme_raporu aracini cagir ve raporu kendi cumlelerinle 2-4 cumlede anlat; raporda olmayani uydurma.")
SYSTEM_PROMPT += RAPOR_KURALI
REELS_RULE = (" REELS KURALI (kesin; 'kanal icin' ya da 'kanala' denmediyse): Kullanici reels, shorts ya da kisa video hazirlamani isterse ve konu soylemediyse KONU SORMA, "
              "oneri de sunma: make_reels aracini topic bos birakarak HEMEN cagir; konuyu JARVIS secer. Arac sonucunda hangi "
              "konuyu sectigini kisaca soyle. Kullanici 'sen sec' ya da 'fark etmez' derse de yine HEMEN make_reels cagir. "
              "reels_status'u yalniz kullanici hazirlanan videonun durumunu soruyorsa cagir, yeni video isteginde asla. "
              "ISTISNA: kullanici animasyon DIZISI / bolumluk dizi isterse bu kural gecmez: dizi_olustur cagir.")
SYSTEM_PROMPT += REELS_RULE

IN_RATE, OUT_RATE, CHUNK = 16000, 24000, 480  # 480 ornek = 30 ms (WebRTC'nin 10 ms karelerinin katı)


# ================================================================ settings / key

def load_settings() -> dict:
    data = saglamlik.oku_json(SETTINGS_FILE, {})      # bozuksa karantina + yedekten geri yukle; asla cokmez
    return {**DEFAULTS, **data} if isinstance(data, dict) else dict(DEFAULTS)


def save_settings(s: dict) -> None:
    saglamlik.yaz_json(SETTINGS_FILE, s)             # atomik yazim


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, decrypt: bool) -> bytes:
    """Windows DPAPI: yalnizca bu Windows kullanicisi cozebilir."""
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


def load_key() -> str:
    env = os.environ.get("GEMINI_API_KEY", "").strip()
    if env:
        return env
    try:
        return _dpapi(KEY_FILE.read_bytes(), decrypt=True).decode().strip()
    except Exception:  # noqa: BLE001
        return ""


def save_key(key: str) -> None:
    tmp = KEY_FILE.with_suffix(".tmp")
    tmp.write_bytes(_dpapi(key.encode(), decrypt=False))
    os.replace(tmp, KEY_FILE)


def forget_key() -> None:
    KEY_FILE.unlink(missing_ok=True)


# ================================================================ audio

class Speaker:
    """Gemini'den gelen 24 kHz sesi calar; soz kesilince kuyrugu aninda bosaltir."""

    def __init__(self, pa, aec=None):
        self.aec = aec
        self.q: queue.Queue[bytes | None] = queue.Queue()
        self._queue_lock = threading.Lock()
        self._queued_bytes = 0
        # Gemini sesi gercek zamandan hizli yollar; uzun cevapta kuyruk saniyelerce birikir.
        # Bu yuzden sinir sadece guvenlik icin (2 dk). Eskiden 3 sn idi ve cumle ortasindan ses atiyordu.
        self._max_queued_bytes = OUT_RATE * 2 * 120
        self._closed = False
        self._held = False
        self.level = 0.0
        self.last_audio = 0.0
        self._gain = 1.0
        self._target_gain = 1.0
        self.stream = pa.open(format=8, channels=1, rate=OUT_RATE, output=True,  # 8 = paInt16
                              frames_per_buffer=1024)
        self._gen = 0
        threading.Thread(target=self._run, daemon=True).start()

    def play(self, data: bytes) -> None:
        if not data or self._closed:
            return
        data = data[-self._max_queued_bytes:]
        dropped = 0
        with self._queue_lock:
            while self._queued_bytes + len(data) > self._max_queued_bytes:
                try:
                    old = self.q.get_nowait()
                except queue.Empty:
                    break
                if old is not None:
                    self._queued_bytes -= len(old)
                    dropped += len(old)
            self.q.put_nowait(data)
            self._queued_bytes += len(data)
        if dropped:
            log.warning("hoparlor kuyrugu doldu; %.1f saniye eski ses atildi",
                        dropped / (OUT_RATE * 2))

    def set_duck(self, enabled: bool, level: float = 0.18) -> None:
        self._target_gain = max(0.05, min(1.0, float(level))) if enabled else 1.0

    def hold(self) -> None:
        """Calmayi oldugu yerde durdur, kuyrugu ATMA (beklemeli soz kesme: kesme dogrulanmazsa resume() kaldigi yerden calar)."""
        self._held = True
        self.level = 0.0

    def resume(self) -> None:
        self._held = False

    def clear(self) -> None:
        self._gen += 1
        self._held = False
        self._target_gain = self._gain = 1.0
        self.last_audio = 0.0
        self.level = 0.0
        with self._queue_lock:
            try:
                while True:
                    self.q.get_nowait()
            except queue.Empty:
                self._queued_bytes = 0

    def busy(self) -> bool:
        return self._held or not self.q.empty() or time.monotonic() - self.last_audio < 0.25

    def _run(self) -> None:
        while True:
            data = self.q.get()
            if data is None:
                return
            with self._queue_lock:
                self._queued_bytes = max(0, self._queued_bytes - len(data))
            gen = self._gen
            # kucuk parcalarla yaz ki soz kesme hemen etkili olsun
            i = 0
            while i < len(data):
                if gen != self._gen:
                    break
                if self._held:              # beklemeli kesme: yeri kaybetmeden bekle
                    self.level = 0.0
                    time.sleep(0.01)
                    continue
                part = data[i:i + 2048]
                i += 2048
                gain = self._gain
                target = self._target_gain
                if gain != 1.0 or target != 1.0:
                    import array
                    samples = array.array("h", part)
                    ramp = min(240, len(samples))  # yaklasik 10 ms, tiklama olmadan hizli kis
                    for j, sample in enumerate(samples):
                        samples[j] = int(sample * (gain + (target - gain) * min(1, (j + 1) / ramp)))
                    part = samples.tobytes()
                self._gain = target
                self.level = rms(part)
                self.last_audio = time.monotonic()
                if self.aec is not None:
                    try:
                        self.aec.far(part)  # yanki engelleyici hoparlore ne gittigini bilsin
                    except Exception:  # noqa: BLE001
                        log.exception("yanki (far) hatasi")
                try:
                    self.stream.write(part)
                except Exception:  # noqa: BLE001
                    log.exception("hoparlor yazma hatasi")
                    time.sleep(0.05)
            self.level = 0.0

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.q.put(None)


def rms(pcm: bytes) -> float:
    n = len(pcm) // 2
    if n == 0:
        return 0.0
    import array

    a = array.array("h", pcm[: n * 2])
    return math.sqrt(sum(x * x for x in a[::4]) / max(1, len(a[::4])))


def stale_resume(msg: str) -> bool:
    """Gemini Live hatasi suresi dolmus/bulunamayan OTURUM (devam anahtari) mi? Model bulunamadi (404) ile karistirilmamali."""
    m = (msg or "").lower()
    return ("session not found" in m or "session expired" in m or "not found or expired" in m
            or ("1008" in m and "requested entity was not found" in m))


def barge_voice(detector, clean: bytes, level: float) -> bool:
    """Beklemeli kesmede (hoparlor susmusken) bu mikrofon karesi gercek konusma mi: VAD + oda tabaninin belirgin ustu."""
    vad = getattr(detector, "vad", None)
    if vad is None or len(clean) != CHUNK * 2:
        return False
    floor = max(float(getattr(detector, "noise", 80.0) or 80.0), float(getattr(detector, "idle_floor", 0.0) or 0.0))
    if level <= max(500.0, 3.0 * floor):
        return False
    try:
        return bool(vad.is_speech(clean, IN_RATE))
    except Exception:  # noqa: BLE001
        return False


class BargeDetector:
    """AEC sonrasi insan konusmasini, kalan hoparlor yankisindan ayirir."""

    def __init__(self):
        try:
            import webrtcvad
            self.vad = webrtcvad.Vad(2)
        except ImportError:
            self.vad = None
        self.consecutive = 0
        self.noise = 80.0

    def reset(self) -> None:
        self.consecutive = 0

    def inspect(self, clean: bytes, raw_level: float, clean_level: float,
                aec_ready: bool, **_ignored) -> tuple[bool, bool]:
        if self.vad is None or not aec_ready or len(clean) != CHUNK * 2:
            self.reset()
            return False, False
        try:
            voiced = self.vad.is_speech(clean, IN_RATE)
        except Exception:  # noqa: BLE001
            self.reset()
            return False, False
        ratio = clean_level / max(raw_level, 1)
        candidate = (voiced and clean_level > max(500, self.noise * 3)
                     and ratio >= 0.28)
        if candidate:
            self.consecutive += 1
        else:
            self.consecutive = 0
            if not voiced:
                self.noise = 0.95 * self.noise + 0.05 * min(clean_level, 2000)
        return self.consecutive >= 2, self.consecutive >= 5


def make_barge_detector(settings: dict | None = None, aec=None):
    """barge_rule 'akilli' (varsayilan): yanki benzerligine bakan soz_kesme.EchoAwareBargeDetector; 'detector': eski kural."""
    rule = (settings or {}).get("barge_rule", "akilli")
    if rule == "akilli":
        try:
            import soz_kesme
            return soz_kesme.EchoAwareBargeDetector(getattr(aec, "history", None))
        except Exception:  # noqa: BLE001 - modul bozuksa araya girme KAPALI (eski kural gercek hoparlorde kendini kesiyordu)
            log.exception("akilli soz kesme yuklenemedi; araya girme bu oturumda kapali")
            return _NoBarge()
    return BargeDetector()


class _NoBarge:
    """Akilli algilayici yuklenemezse: hic kesme yok (JARVIS konusurken mikrofon gonderilmez, kendini kesmez)."""
    vad = None
    consecutive = 0

    def reset(self) -> None:
        pass

    def inspect(self, *_a, **_k) -> tuple[bool, bool]:
        return False, False


class MicStall(Exception):
    """Mikrofon bir sure veri vermedi; mikrofon yeniden acilmali."""


def reopen_mic(pa, old):
    import pyaudio
    try:
        old.close()
    except Exception:  # noqa: BLE001 - takili kalmis akis kapanmayabilir
        pass
    return pa.open(format=pyaudio.paInt16, channels=1, rate=IN_RATE, input=True, frames_per_buffer=CHUNK)


class BargeGate:
    """Soz kesilince eski cevabin kalan sesini susturur.

    Sunucu o cevabi bitirene ('turn_complete') ya da kesmeyi onaylayana ('interrupted') kadar
    kapali kalir; boylece kesilen cevap birkac saniye sonra kaldigi yerden geri gelmez.
    LIMIT yalnizca bir seyler ters giderse JARVIS sonsuza kadar susmasin diye var.
    """

    LIMIT = 4.0   # kesme sonrasi en fazla bu kadar susar (gercek denemede sunucu onayi 0,25-3,1 sn surdu; 45 sn susmak kullaniciyi takili birakiyordu)
    HEARD_LIMIT = 15.0  # kesmeden sonra sunucu kullanicinin sozunu yaziya dokduyse (gercek araya girme) eski cevap bu kadar susturulur:
                        # onay ('interrupted') gec gelirse kesilen cevabin kalan sesi 2,5 sn sonra GERI GELIYORDU

    # BEKLEMELI KESME (2026-11-28, gercek kullanim log'u): yerel kesmelerin bir kismi JARVIS'in kendi yankisiydi (sunucu onaylamadi,
    # kullanici 8-9 sn sonra konustu: 02:42:18, 03:38:19) ve cevabin kalani atiliyordu (2026-11-24 'cumlenin yarisinda susuyor').
    # Artik yerel kesme once BEKLER: hoparlor durur ama kuyruk atilmaz. Sunucu onayi / kullanici sozunun yazisi / yanki kuyrugundan
    # sonra mikrofonda suren gercek ses kesmeyi kesinlestirir; hicbiri gelmezse CONFIRM_WAIT sonunda JARVIS kaldigi yerden surer.
    CONFIRM_WAIT = 1.5        # cevap sunucuda suruyorken (onay genelde 0,15-0,75 sn'de gelir)
    CONFIRM_WAIT_DONE = 3.0   # cevap sunucuda bitmisken (onay gelmez; yazi 1,8-3,9 sn surdu, yeni cevap da kesinlestirir)

    def __init__(self):
        self.deadline = 0.0
        self.started = 0.0
        self.pending = False      # yerel kesme henuz dogrulanmadi (hoparlor bekletiliyor)
        self.turn_done = False    # eski cevap sunucuda bitti (turn_complete)
        self.voice = 0            # bekleme sirasinda yanki kuyrugundan sonra duyulan gercek ses karesi
        self.wait = self.CONFIRM_WAIT

    @property
    def active(self) -> bool:
        return self.deadline > 0

    def start(self, now: float, turn_open: bool = True) -> None:
        self.started = now
        self.deadline = now + self.LIMIT
        self.pending = True
        self.turn_done = not turn_open
        self.wait = self.CONFIRM_WAIT if turn_open else self.CONFIRM_WAIT_DONE
        self.voice = 0

    def wait_over(self, now: float) -> bool:
        return self.pending and now - self.started >= self.wait

    def confirm(self, now: float) -> None:
        """Kesme gercek: eski cevap sunucuda bittiyse kapi tamamen acilir (gelecek ses yeni cevaptir), yoksa onaya kadar susturur."""
        self.pending = False
        if self.turn_done:
            self.release()

    def heard(self, now: float) -> None:
        """Kesme sonrasi kullanicinin sozu yaziya dokuldu: kesme gercek, eski cevabi cevap sonuna/onaya kadar sustur."""
        if self.active:
            if self.pending:
                self.confirm(now)
            if self.active:
                self.deadline = max(self.deadline, self.started + self.HEARD_LIMIT)

    def finished(self) -> None:
        """Sunucu eski cevabi bitirdi (turn_complete). Beklemedeyken kapi acilmaz: karar bekleme sonunda verilir."""
        if self.pending:
            self.turn_done = True
        else:
            self.release()

    def release(self) -> None:
        self.deadline = 0.0
        self.pending = False
        self.turn_done = False
        self.voice = 0

    def suppress(self, now: float) -> bool:
        if self.pending:
            return False          # bekleme: gelen ses kuyruga eklenir (hoparlor bekletildigi icin duyulmaz)
        if self.active and now >= self.deadline:
            self.release()
            log.warning("kesme onayi/cevap sonu gelmedi; %.1f sn sonra ses susturma kaldirildi", self.LIMIT)
        return self.active


# ================================================================ Gemini Live core

def _proje_satiri() -> str:
    """Aktif YouTube kanal projesi (tek satir); hata Gemini baglantisini etkilemez."""
    try:
        import proje
        return proje.prompt_line()
    except Exception:  # noqa: BLE001
        return ""


def _is_satirlari() -> str:
    """Is defteri: son isler gercek, diskte dogrulanmis yollariyla (yeni oturumda da bilinsin); hata baglantiyi etkilemez."""
    try:
        import isdefteri
        return isdefteri.prompt_text()
    except Exception:  # noqa: BLE001
        return ""


def memory_prompt() -> str:
    """Kalici hafiza ozeti (SQLite profil). Sorun olursa eski JSON hafizasina duser; ASLA hata firlatmaz,
    boylece hafiza bozulsa bile Gemini baglantisi etkilenmez."""
    try:
        p = bellek.profile_text()
        if p:
            return p + _proje_satiri() + _is_satirlari()
    except Exception:  # noqa: BLE001
        log.exception("hafiza profili alinamadi")
    try:
        return hafiza.prompt_text()
    except Exception:  # noqa: BLE001
        return ""


class Core:
    """Mikrofon -> Gemini Live -> hoparlor. Kopunca otomatik yeniden baglanir (oturum devam eder)."""

    def __init__(self, ui_events: queue.Queue, settings: dict):
        self.events = ui_events
        self.settings = settings
        self.key = ""
        self.muted = False
        self.stop_flag = threading.Event()
        self.mic_level = 0.0
        self.resume_handle: str | None = None
        self.model = settings.get("model") or ""
        self.live_models: list[str] = []
        self.camera = kamera.Camera()
        self.speaker = None
        self.tried: set[str] = set()
        self.session = None      # aktif Gemini oturumu (sesli selamlama icin)
        self._loop = None        # asyncio dongusu (arayuzden oturuma is gondermek icin)
        self.renew_request = False   # panelden "yeni sohbet": oturum bir sonraki turda temiz acilir
        self.kulak = kulak.Kulak()   # oturum kullaniciyi hic duymuyorsa yeniletir
        self.silence_until = 0.0     # panelden "konusmayi durdur": gelen ses bu ana kadar calinmaz
        self.listeners: list = []    # olay dinleyicileri (yazili sohbet API'si: cevap/arac/sonuc toplar)
        if os.environ.get("JARVIS_MIC_KAPALI") == "1":
            self.muted = True        # test kipi: oda sesi yazili sohbet testine karismasin

    def emit(self, kind: str, value=None) -> None:
        self.events.put((kind, value))
        for fn in list(self.listeners):
            try:
                fn(kind, value)
            except Exception:  # noqa: BLE001 - dinleyici hatasi sesi/arayuzu etkilemez
                log.exception("olay dinleyici hatasi")
        if kind == "text" and value and value[0] == "user":
            self.kulak.heard()
        # Teshis izi: "cevap vermiyor" denince hangi halkada kaldigi gorulsun. Konusma ICERIGI yazilmaz.
        if kind == "status" and value != getattr(self, "_iz_durum", None):
            self._iz_durum = value
            log.info("durum: %s", value)
        elif kind == "text" and value and value[0] in ("user", "jarvis") and getattr(self, "_iz_kim", None) != value[0]:
            self._iz_kim = value[0]
            log.info("konusma: %s", "kullanici duyuldu" if value[0] == "user" else "jarvis cevapladi")
        elif kind == "turn_end":
            self._iz_kim = None

    def crypto_lookup(self, coins: str = "") -> str:
        """Kripto verisini ceker, panelde sekmeler halinde acar; yorum yapmaz."""
        import kripto
        names = [c for c in str(coins).replace(";", ",").split(",") if c.strip()]
        if not names:
            return "Hangi coinleri araştıracağımı anlamadım."
        try:
            rows = kripto.lookup(names)
        except Exception as exc:  # noqa: BLE001
            log.warning("kripto verisi alinamadi: %s", exc)
            return "Kripto verisine şu an ulaşamadım."
        if not rows:
            return "Bu adlarla bir coin bulamadım."
        self.emit("crypto_open", rows)
        ozet = "; ".join(f"{r['name']}: {kripto.fmt_usd(r['price'])}, 24 saatte %{(r['change24'] or 0):.1f}"
                         for r in rows)
        return (f"Verileri panelde açtım. {ozet}. Bu sadece veri; yatırım tavsiyesi değildir, "
                "karar senin.")

    def zoom_map(self, direction: str = "in", steps=1) -> str:
        """Haritayi sesle buyutur/kucultur (acik buyuk harita varsa o, yoksa kenardaki)."""
        try:
            steps = max(1, min(10, int(steps)))
        except (TypeError, ValueError):
            steps = 1
        sign = -1 if str(direction).lower() in ("out", "kucult", "küçült", "uzaklas", "uzaklaş") else 1
        self.emit("map_zoom", sign * steps)
        return (f"Haritayı {steps} kademe küçülttüm." if sign < 0
                else f"Haritayı {steps} kademe büyüttüm.")

    def new_chat(self) -> None:
        """Panel: bir sonraki 2 sn icinde oturum gecmissiz yeniden kurulur (konusma bagi sifirlanir)."""
        self.renew_request = True

    def stop_speaking(self) -> None:
        """Panel: JARVIS'in o an konustugu cevabi keser (yerel kuyruk temizlenir, gelen ses 3 sn calinmaz)."""
        self.silence_until = time.monotonic() + 3.0
        sp = self.speaker
        if sp is not None:
            try:
                sp.clear()
            except Exception:  # noqa: BLE001
                log.exception("konusma durdurulamadi")
        self.emit("status", "DİNLİYOR")

    async def _screen_look(self, question: str = "") -> str:
        """Ekran karesini ayri bir Gemini goruntu cagrisiyla cozer, sonucu METIN olarak dondurur (arac cevabi).
        Canli oturuma tek kare gondermek guvenilir degildi (model icerigi gormeden uyduruyordu), bu yuzden boyle."""
        try:
            import router
            if not router.pc_enabled():
                return "Bilgisayar kontrolü ayarlardan kapatılmış; ekrana bakmıyorum."
            if not router.screen_enabled():
                return "Ekran erişimi kapalı (ayarlardan ya da panelden); ekrana bakmıyorum."
        except Exception:  # noqa: BLE001
            pass
        jpeg = await asyncio.to_thread(self.screen_capture)
        if not jpeg:
            return "Ekran görüntüsünü alamadım."
        import ekran
        text = await asyncio.to_thread(ekran.describe, jpeg, question)
        log.info("ekran cozumlendi (%d KB kare)", len(jpeg) // 1024)
        return "Ekranda gördüğüm (bunu kısaca kullanıcıya anlat): " + text

    def screen_capture(self) -> bytes | None:
        """Ekran karesi (JPEG). JARVIS tam ekran oldugu icin yakalama sirasinda pencere kisaca saydam yapilir.
        Kare YALNIZCA kullanici sesle isteyince (screen_look) Gemini'ye gonderilir; diske yazilmaz."""
        try:
            import io
            from PIL import ImageGrab
            self.emit("ui_alpha", 0.0)
            time.sleep(0.45)
            try:
                img = ImageGrab.grab(all_screens=False)
            finally:
                self.emit("ui_alpha", 1.0)
            img = img.convert("RGB")
            img.thumbnail((1600, 1000))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=72)
            return buf.getvalue()
        except Exception:  # noqa: BLE001
            log.exception("ekran karesi alinamadi")
            return None

    def where_am_i(self) -> str:
        """Haritayi ortada buyutmesi icin arayuze haber verir; konumu soyler."""
        self.emit("map_focus", None)
        loc = konum.get_location()
        if not loc:
            return "Konumumu şu an alamadım; harita yine de ortada açıldı."
        city = loc[2] or "bu bölge"
        acc = konum.LAST_ACCURACY
        if acc and acc < 1000:
            detay = f"Windows konum servisine göre yaklaşık {acc:.0f} metre hassasiyetle buradasın."
        else:
            detay = "Bu yalnızca IP adresinden tahmin, sokak düzeyinde değil."
        return f"{city} civarındasın. {detay} Haritayı ortaya aldım."

    # ---- model selection
    def _next_live(self, current: str) -> str | None:
        """Kota/erisim sorununda denenecek siradaki canli model (sesli olanlar)."""
        self.tried.add(current)
        order = [m for m in PREFERRED_MODELS if not self.live_models or m in self.live_models]
        order += [m for m in self.live_models if ("live" in m or "native-audio" in m) and m not in order
                  and not any(x in m for x in ("transcribe", "translate", "robotics", "lyria"))]
        return next((m for m in order if m not in self.tried), None)

    def pick_model(self, client) -> str:
        if self.model:
            return self.model
        try:
            live = []
            for m in client.models.list():
                actions = [a.lower() for a in (getattr(m, "supported_actions", None) or [])]
                name = (getattr(m, "name", "") or "").removeprefix("models/")
                if any("bidi" in a for a in actions):
                    live.append(name)
            log.info("canli modeller: %s", live)
            self.live_models = live
            for want in PREFERRED_MODELS:
                if want in live:
                    return want
            if live:
                audio = [m for m in live if ("live" in m or "audio" in m)
                         and not any(x in m for x in ("transcribe", "translate", "robotics"))]
                return (audio or live)[0]
        except Exception as exc:  # noqa: BLE001
            log.warning("model listesi alinamadi: %s", exc)
            if is_auth_error(exc):
                raise
        return PREFERRED_MODELS[0]

    def live_config(self, types, with_search: bool, model: str = ""):
        # Gemini 3.x canli modeller (en iyi ucretsiz): yerlesik google_search ucretsiz anahtarda kota (1011) verir ve
        # thinking_budget'i reddeder (1007). Bu modellerde ikisi de kullanilmaz; internet icin web_lookup araci eklenir.
        modern = model.startswith("gemini-3")
        extra_tools = []
        if modern:
            if with_search:
                extra_tools = [araclar.WEB_DECLARATION]
            with_search = False
        if getattr(self, "minimal", False):  # bazi modeller ek ayarlari reddederse en sade hali
            kw = dict(response_modalities=["AUDIO"], system_instruction=SYSTEM_PROMPT + memory_prompt(),
                      speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                          prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.settings["voice"]))))
            kw["tools"] = [{"function_declarations": araclar.DECLARATIONS + kamera.DECLARATIONS + extra_tools}]
            return types.LiveConnectConfig(**kw)
        kw = dict(
            response_modalities=["AUDIO"],
            system_instruction=SYSTEM_PROMPT + memory_prompt(),
            speech_config=types.SpeechConfig(
                language_code="tr-TR",
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.settings["voice"]))),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            # Konusma gecmisi buyudukce cevap yavaslar ve Google oturumu kapatabilir:
            # gecmisi ~16 bin token'da tutup eskiyi ozetle/at.
            context_window_compression=types.ContextWindowCompressionConfig(
                trigger_tokens=int(self.settings.get("context_trigger_tokens", 16000)),
                sliding_window=types.SlidingWindow(target_tokens=int(self.settings.get("context_target_tokens", 8000)))),
            session_resumption=types.SessionResumptionConfig(handle=self.resume_handle),
        )
        tb = self.settings.get("thinking_budget", 0)
        if tb is not None and not modern:
            try:  # sesli sohbette "dusunme" adimi cevabi geciktirir; kapali (0) daha hizli
                kw["thinking_config"] = types.ThinkingConfig(thinking_budget=int(tb))
            except Exception:  # noqa: BLE001
                pass
        # Cumle sonu beklemesi: canli olcum (2026-12-06, tests/canli_vad_olcum.py, dusunme duraklamasi 0,9/1,4 sn, 16'sar deneme):
        # 800 ms -> 8/16 cumle bolundu (gecikme 1,15 sn), 1200 -> 4/16 (yalniz 1,4 sn duraklamada; 1,6 sn), 1600 -> 0 (2,2 sn).
        try:
            silence_ms = max(500, min(2500, int(self.settings.get("vad_silence_ms", 1200))))
        except (TypeError, ValueError):
            silence_ms = 1200
        try:  # sesin basini kacirma, kisa duraklamada cumleyi kesme
            kw["realtime_input_config"] = types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                    prefix_padding_ms=300, silence_duration_ms=silence_ms))
        except Exception:  # noqa: BLE001 - eski SDK
            pass
        kw["tools"] = [{"function_declarations": araclar.DECLARATIONS + kamera.DECLARATIONS + extra_tools}]
        if with_search:
            kw["tools"].append({"google_search": {}})
        return types.LiveConnectConfig(**kw)

    def say_text(self, msg: str) -> None:
        """Zamanlayici/hatirlatici gibi olaylarda JARVIS'e sesli olarak bu mesaji soyletir."""
        sess, loop = self.session, self._loop
        if sess is None or loop is None:
            # Yeniden baglanma sirasinda bildirim KAYBOLMASIN: oturum gelene kadar (en cok 2 dk) bekleyip soyle.
            log.warning("oturum yok; bildirim oturum gelince soylenecek: %s", msg[:160])
            if not getattr(self, "_say_wait", False):
                self._say_wait = True
                self._say_later = []
                threading.Thread(target=self._say_when_ready, daemon=True, name="bildirim-bekle").start()
            self._say_later.append(msg)
            return
        from google.genai import types
        keep = " (video adlarını ve dakika:saniye zamanlarını AYNEN söyle, atlama)" if re.search(r"\b\d+:\d\d\b", msg) else ""
        content = types.Content(role="user", parts=[types.Part(
            text=f"SİSTEM BİLDİRİMİ (kullanıcı söylemedi; arka plan işinin GERÇEK sonucu). Kullanıcıya sesli olarak kısaca "
                 f"şunu söyle, dosya adı/sayı/yolu değiştirme, ekleme yapma{keep}: {msg}")])
        asyncio.run_coroutine_threadsafe(
            sess.send_client_content(turns=content, turn_complete=True), loop)

    def send_user_text(self, text: str, source: str = "yazi") -> str | None:
        """Yazili kullanici mesajini AYNI Gemini Live oturumuna gonderir (sesli sozlerle ortak baglam). None = gonderildi,
        metin = gonderilemedi (neden). Yazili mesaj 'duyulan soz' SAYILMAZ: onay.user_spoke'a girmez (yayin/silme gibi
        onayli islemler yaziyla ya da API'den onaylanamaz); yalniz niyet ayrimi (selamda is baslatma) onu gorur."""
        text = (text or "").strip()
        if not text:
            return "bos mesaj"
        sess, loop = self.session, self._loop
        if sess is None or loop is None:
            return "Gemini bağlantısı yok (yeniden bağlanıyor olabilir)"
        from google.genai import types
        try:
            import niyet
            niyet.note_typed(text)
        except Exception:  # noqa: BLE001
            pass
        bellek.note("user", text, spoken=False)
        self.events.put(("text", ("user", "✎ " + text)))     # ekranda yazili oldugu belli olsun (kulak bekcisini kandirmaz)
        for fn in list(self.listeners):
            try:
                fn("text", ("user", text))
            except Exception:  # noqa: BLE001
                log.exception("olay dinleyici hatasi")
        log.info("yazili mesaj gonderildi (%s, %d karakter)", source, len(text))
        content = types.Content(role="user", parts=[types.Part(text=text)])
        fut = asyncio.run_coroutine_threadsafe(sess.send_client_content(turns=content, turn_complete=True), loop)
        try:
            fut.result(timeout=10)
        except Exception as exc:  # noqa: BLE001
            log.warning("yazili mesaj gonderilemedi: %s", exc)
            return f"gönderilemedi: {exc}"
        return None

    def _say_when_ready(self, limit: float = 120.0) -> None:
        """Oturum yokken gelen bildirimleri oturum kurulunca sirayla soyletir (en cok `limit` sn bekler)."""
        end = time.time() + limit
        while time.time() < end and not self.stop_flag.is_set():
            if self.session is not None and self._loop is not None:
                time.sleep(1.5)                      # karsilama/baglanti otursun
                break
            time.sleep(0.5)
        self._say_wait = False
        pend, self._say_later = list(getattr(self, "_say_later", [])), []
        if self.session is None:
            log.warning("bildirim soylenemedi (oturum gelmedi): %d mesaj", len(pend))
            return
        for m in pend:
            self.say_text(m)

    def reels_notify(self, msg: str) -> None:
        """Reels bitince (ya da hata verince) ekrana yazar VE sesli haber verir."""
        self.emit("text", ("sys", "🎬 " + msg))
        self.say_text(msg)

    def request_greeting(self, text: str | None = None) -> None:
        """Tum sistemler hazir olunca JARVIS'e sesli 'Sistemler hazir' dedirir. `text`: ana ekranin (genesis) gercek
        tanilamaya gore sectigi cumle ('Tüm sistemler aktif, efendim.' / 'İyi geceler, efendim.' ...)."""
        sess, loop = self.session, self._loop
        if sess is None or loop is None:
            return
        from google.genai import types   # SDK dokumani: turns bir types.Content olmali
        if text:
            prompt = ("SİSTEM BİLDİRİMİ (kullanıcı söylemedi). Sadece şunu doğal ve sakin bir sesle söyle, başka bir şey "
                      f"ekleme, araç çağırma: '{text}'")
        else:
            prompt = ("Sadece şunu doğal ve sıcak bir sesle, kelimeler arasında kısa duraklamalarla söyle, başka bir şey ekleme: "
                      "'Hoş geldin kanka... Tüm sistemler hazır. Bugün ne yapıyoruz?'")
        content = types.Content(role="user", parts=[types.Part(text=prompt)])
        asyncio.run_coroutine_threadsafe(
            sess.send_client_content(turns=content, turn_complete=True), loop)

    # ---- main loop
    def run(self, key: str) -> None:
        self.key = key
        if getattr(self, "_kulak_is", None) is None or not self._kulak_is.is_alive():
            self._kulak_is = kulak.watch(self)
        araclar.warm_up()
        import notlar
        notlar.set_notifier(self.say_text)   # zamanlayici/hatirlaticilar sesli soylensin
        araclar.reels.configure(key, notify=self.reels_notify)
        try:
            import isdefteri
            isdefteri.attach()                       # Reels/Studio/Dizi bitislerini dogrulayip is defterine yaz
            araclar.LIVE = True                      # niyet kapisi + tekrar korumasi yalniz canli sesli yolda
        except Exception:  # noqa: BLE001
            log.exception("is defteri baglanamadi")
        try:
            import modeller
            modeller.warm(key)                       # en iyi metin modellerini yokla; calismayani atla (ilk cagri beklemesin)
        except Exception:  # noqa: BLE001
            log.exception("model yoklama baslatilamadi")
        try:
            import yedek
            yedek.run_async()                        # gunluk otomatik yedek (arka planda, bir kez/gun)
        except Exception:  # noqa: BLE001
            log.exception("yedek baslatilamadi")
        try:    # AI Shorts Studio: Gemini anahtari + bitis bildirimi (ekrana yaz, sesli soyle)
            from studio import llm as studio_llm
            from studio.pipeline import STUDIO
            studio_llm.set_key(key)

            def studio_notify(m: str) -> None:
                self.emit("text", ("sys", "🎬 " + m))
                self.say_text(m)
            STUDIO.notifier = studio_notify
            from dizi import yapim as dizi_yapim        # AI film stüdyosu: bölüm bitince ekrana yaz + sesli söyle
            dizi_yapim.NOTIFY = studio_notify
        except Exception:  # noqa: BLE001 - Studio eksikse JARVIS yine calissin
            log.exception("studio baglanamadi")
        asyncio.run(self._main())

    async def _main(self) -> None:
        import pyaudio
        from google import genai
        from google.genai import types

        # Canli ses (Live API) v1alpha/v1beta uzerinde; duz v1'de canli modeller yok (404).
        client = genai.Client(api_key=self.key, http_options={"api_version": self.settings.get("api_version") or "v1alpha"})
        self._loop = asyncio.get_running_loop()
        pa = pyaudio.PyAudio()
        mic = None
        while mic is None and not self.stop_flag.is_set():       # mikrofon yok/mesgulse coker yerine bekle ve yeniden dene
            try:
                mic = pa.open(format=pyaudio.paInt16, channels=1, rate=IN_RATE, input=True, frames_per_buffer=CHUNK)
            except Exception as exc:  # noqa: BLE001
                log.warning("mikrofon acilamadi: %s", exc)
                self.emit("status", "MİKROFON YOK")
                self.emit("text", ("sys", "Mikrofon bulunamadı ya da başka bir uygulama kullanıyor. Bağlayınca otomatik devam ederim."))
                await asyncio.sleep(4)
                pa.terminate()
                pa = pyaudio.PyAudio()                            # yeni takilan cihazlar gorunsun
        if mic is None:
            pa.terminate()
            return
        self.aec = yanki.create(int(self.settings.get("aec_delay_ms", 100))) if self.settings.get("aec", True) else None
        self.emit("text", ("sys", "Yankı engelleme açık." if self.aec else
                           "Yankı engelleme kurulu değil; kulaklık önerilir."))
        speaker = Speaker(pa, self.aec)
        self.emit("boot", "ses")
        self.speaker = speaker
        if self.aec is not None and not self.settings.get("aec_delay_fixed"):
            try:  # hoparlor + mikrofon tamponlarinin gercek gecikmesi (ses kartina gore degisir)
                lat = (speaker.stream.get_output_latency() + mic.get_input_latency()) * 1000
                lat += 1024 / OUT_RATE * 1000            # bizim yazma parcamiz
                self.aec.delay_ms = int(min(500, max(40, lat)))
                log.info("olculen ses gecikmesi: %d ms", self.aec.delay_ms)
            except Exception:  # noqa: BLE001
                log.exception("gecikme olculemedi")
        try:
            self.emit("status", "BAĞLANIYOR")
            try:
                model = await asyncio.to_thread(self.pick_model, client)
            except Exception as exc:  # noqa: BLE001
                self.emit("bad_key", str(exc))
                return
            self.emit("model", model)
            search = bool(self.settings.get("search", True))
            failures = 0
            while not self.stop_flag.is_set():
                started = time.monotonic()
                try:
                    await self._session(client, types, model, search, mic, speaker)
                    failures = 0
                    await asyncio.sleep(0.3)
                except Exception as exc:  # noqa: BLE001
                    if isinstance(exc, MicStall):
                        mic = reopen_mic(pa, mic)
                        self.emit("text", ("sys", "Mikrofon yenilendi."))
                        continue
                    if "client inactivity" in str(exc).lower():
                        # Mikrofon kapaliyken Google oturumu ~2 dk'da bir kapatiyor (log 2026-11-25 20:44-20:53): bu bir hata degil,
                        # devam anahtariyla sessizce yeniden baglan (eskiden her seferinde traceback + Sistem panelinde hata).
                        log.info("oturum hareketsizlikten kapandi (mikrofon kapali olabilir); ayni modelle yeniden baglaniliyor")
                        await asyncio.sleep(0.3)
                        continue
                    log.exception("oturum hatasi")
                    if is_auth_error(exc):
                        self.emit("bad_key", str(exc))
                        return
                    msg = str(exc).lower()
                    if "quota" in msg or "resource_exhausted" in msg or "429" in msg:
                        # Bu modelin ucretsiz kotasi yok/doldu: siradaki canli modele gec.
                        nxt = self._next_live(model)
                        if nxt:
                            log.info("kota doldu (%s), %s modeline geciliyor", model, nxt)
                            model, self.resume_handle = nxt, None
                            self.emit("model", model)
                            continue
                        self.emit("status", "KOTA DOLDU")
                        self.emit("text", ("sys", "Google ücretsiz kota sınırı doldu. Bir dakika sonra tekrar deniyorum."))
                        self.tried.clear()
                        await asyncio.sleep(60)
                        continue
                    if "content_type_audio" in msg or "context exhausted" in msg or (
                            "1007" in msg and time.monotonic() - started > 15):
                        # Google'in canli modelinde bilinen kopma: ayni modelle hemen yeniden baglan.
                        # Ust uste olursa konusma gecmisini birak (gecmis sisince tekrarliyor).
                        recent = time.monotonic() - getattr(self, "_last_1007", -1e9) < 90
                        self._last_1007 = time.monotonic()
                        if recent:
                            self.resume_handle = None
                        log.info("google oturumu kapatti (1007); yeniden baglaniliyor, gecmis %s",
                                 "sifirlandi" if recent else "korunuyor")
                        self.emit("text", ("sys", "Bağlantı yenilendi."))
                        continue
                    if "thinking" in msg and self.settings.get("thinking_budget", 0) is not None:
                        self.settings["thinking_budget"] = None  # model bu ayari kabul etmiyor
                        continue
                    if search and ("tool" in msg or "search" in msg or "unsupported" in msg):
                        search = False  # model aramayi desteklemiyorsa onsuz devam et
                        continue
                    if self.resume_handle and stale_resume(msg):
                        # 1008 'BidiGenerateContent session not found or expired': model DEGIL devam anahtari gecersiz
                        # (eskiden 'not found' dalina dusup 3.8'den 3.1'e geciyordu: log 2026-11-23/25, canli test 2026-11-28).
                        log.info("oturum devam anahtari gecersiz; ayni modelle (%s) yeni oturum aciliyor", model)
                        self.resume_handle = None
                        continue
                    if "not found" in msg or "not supported" in msg or "404" in msg:
                        nxt = next_model(model)
                        if nxt:
                            model = nxt
                            self.resume_handle = None
                            self.emit("model", model)
                            continue
                    failures = failures + 1 if time.monotonic() - started < 20 else 1
                    if failures == 2 and not getattr(self, "minimal", False):
                        self.minimal = True  # hizli tekrar eden hata: sade ayarlarla dene
                        self.resume_handle = None
                        log.info("sade ayarlara geciliyor")
                        continue
                    if failures == 4:
                        nxt = next_model(model)
                        if nxt:
                            model, self.resume_handle = nxt, None
                            self.emit("model", model)
                    self.emit("status", "BAĞLANTI KOPTU")
                    self.emit("text", ("sys", "Bağlantı koptu, yeniden bağlanıyorum…"))
                    await asyncio.sleep(min(15, 2 ** min(failures, 4)))
        finally:
            speaker.close()
            self.speaker = None
            try:
                mic.stop_stream()
                mic.close()
            except Exception:  # noqa: BLE001
                pass
            pa.terminate()

    async def _session(self, client, types, model, search, mic, speaker) -> None:
        cfg = self.live_config(types, search, model)
        async with client.aio.live.connect(model=model, config=cfg) as session:
            self.session = session
            log.info("baglandi: %s arama=%s devam=%s", model, search, bool(self.resume_handle))
            self.emit("status", "DİNLİYOR")
            self.emit("boot", "gemini")
            done = asyncio.Event()
            barge = BargeGate()
            health = {"pending_since": 0.0}
            turn = {"open": False}   # sunucu su an bir cevap uretiyor/caliyor mu

            async def send_mic():
                from collections import deque

                preroll: deque[bytes] = deque(maxlen=34)   # ~1 sn: soz kesmede ilk heceler kaybolmasin (gonderilen: ilk kanittan 150 ms once)
                detector = make_barge_detector(self.settings, self.aec)
                if detector.vad is None:
                    log.warning("WebRTC VAD yok; yanlis soz kesmeyi onlemek icin yerel bolme kapali")
                stats = {"t": time.monotonic(), "speech": [], "gated": 0, "barge": 0}
                cut_at = -1e9   # son yerel soz kesme ani
                v3_loud = 0     # V3 kurali icin ardisik yuksek parca sayaci
                gated = {"on": False}

                async def flush_lead(n: int):
                    # On tampondan yalniz kullanicinin sozunun basladigi yerden (ilk kanit karesi - 150 ms) gonder;
                    # tamamini gondermek JARVIS'in kendi yanki kalintisini sunucuya 'kullanici sozu' diye tasiyordu.
                    n = max(0, min(len(preroll), n))
                    for chunk in list(preroll)[len(preroll) - n:]:
                        await send(chunk)
                    preroll.clear()

                async def send(chunk: bytes):
                    await asyncio.wait_for(session.send_realtime_input(
                        audio=types.Blob(data=chunk, mime_type=f"audio/pcm;rate={IN_RATE}")), timeout=5)

                while not done.is_set() and not self.stop_flag.is_set():
                    try:
                        data = await asyncio.wait_for(asyncio.to_thread(mic.read, CHUNK, False), timeout=3)
                    except asyncio.TimeoutError:
                        log.warning("mikrofon 3 sn veri vermedi; mikrofon yeniden aciliyor")
                        raise MicStall()
                    self.mic_level = rms(data)
                    if self.muted:
                        speaker.set_duck(False)
                        detector.reset()
                        preroll.clear()
                        if barge.pending:          # mikrofon kapandi: bekleyen kesme dogrulanamaz, JARVIS sonsuza dek susmasin
                            barge.release()
                            speaker.resume()
                        continue
                    raw = data   # V3 kurali ham mikrofon seviyesine bakar (AEC oncesi)
                    if self.aec is not None:
                        try:
                            data = self.aec.near(data) or data   # gercek yanki engelleme
                        except Exception:  # noqa: BLE001
                            log.exception("yanki (near) hatasi; yerel soz kesme kapatilacak")
                            self.aec = speaker.aec = None
                    level = rms(data)
                    now = time.monotonic()
                    barge.suppress(now)
                    # Hoparlore son yazilan ses mikrofona ~0,2-0,9 sn sonra varir (bu laptopta 430 ms olculdu): o kuyruk da yankidir.
                    tail = ((getattr(detector, "delay_ms", None) or 450) / 1000.0 + 0.15) if self.aec is not None else 0.0
                    if barge.pending:
                        # Beklemeli kesme: hoparlor durdu. Yanki kuyrugu gectikten sonra mikrofonda gercek ses suruyorsa kesme gercek.
                        if now - barge.started >= max(tail, 0.6) and barge_voice(detector, data, level):
                            barge.voice += 1
                        if barge.voice >= 5:
                            speaker.clear()
                            barge.confirm(now)
                            log.info("soz kesme dogrulandi (kullanici konusmayi surduruyor)")
                        elif barge.wait_over(now):
                            barge.release()
                            speaker.resume()
                            stats["resumed"] = stats.get("resumed", 0) + 1
                            log.info("soz kesme dogrulanmadi (onay/ses yok, buyuk olasilikla yanki): JARVIS kaldigi yerden devam ediyor")
                            self.emit("status", "KONUŞUYOR")
                    speaking = speaker.busy() or bool(speaker.last_audio and now - speaker.last_audio < tail)
                    # Soz kesildikten sonra mikrofon kesintisiz aksin: hoparlor susturuldu, yanki yok.
                    if not speaking or barge.active or now - cut_at < 0.4:
                        speaker.set_duck(False)
                        if gated["on"] and preroll:
                            # JARVIS tam susarken kullanici konusmaya baslamissa ilk kelimesi on tamponda: kaybetme.
                            lead = getattr(detector, "lead_frames", None)
                            await flush_lead(lead() if callable(lead) else getattr(detector, "consecutive", 0))
                        gated["on"] = False
                        preroll.clear()
                        detector.reset()
                        if hasattr(detector, "idle"):     # kare saati + (JARVIS susarken) oda gurultu tabani
                            detector.idle(level, now, learn=not speaking)
                        if level > 300:
                            stats["speech"].append(level)
                        await send(data)
                    elif self.settings.get("local_barge", False) and self.settings.get("barge_rule", "v3") == "v3":
                        # Alp Unlu V3 kurali: JARVIS konusurken ham ses esigin ustunde ve ardisik parcalarda
                        # kalirsa kullanici araya girmistir. Esik altindaki hicbir sey gonderilmez.
                        raw_lvl = rms(raw)
                        v3_loud = v3_loud + 1 if raw_lvl >= int(self.settings.get("barge_in_level", 2800)) else 0
                        if v3_loud >= int(self.settings.get("barge_in_chunks", 5)):
                            v3_loud = 0
                            cut_at = now
                            if turn["open"]:
                                barge.start(now)
                                barge.confirm(now)     # V3 kurali eski davranis: beklemesiz kesme
                            stats["barge"] += 1
                            log.info("kullanici sozu kesti (v3): ham=%.0f esik=%s", raw_lvl,
                                     self.settings.get("barge_in_level", 2800))
                            speaker.clear()
                            self.emit("status", "DİNLİYOR")
                            while preroll:
                                await send(preroll.popleft())
                            await send(data)
                        else:
                            preroll.append(data)
                            stats["gated"] += 1
                    elif self.settings.get("full_duplex", False) and not self.settings.get("local_barge", False):
                        # Tam cift yonlu: JARVIS konusurken de mikrofon gider. Yankinin kalintisi
                        # (kucuk seviye) gonderilmez; gercek konusmayi sunucu kendisi algilayip cevabi keser.
                        if level > DUPLEX_GATE:
                            await send(data)
                        else:
                            stats["gated"] += 1
                    else:
                        aec_ready = self.aec is not None and self.aec.far_frames >= 20
                        gated["on"] = True
                        if self.settings.get("local_barge", False):
                            duck, cut = detector.inspect(data, self.mic_level, level, aec_ready, raw=raw, now=now)
                        else:
                            duck, cut = False, False   # yerel kesme kapali: JARVIS kendi sesinde susmaz
                        speaker.set_duck(duck, getattr(detector, "duck_level", 0.18))
                        if cut:
                            cut_at = now
                            # Beklemeli kesme: hoparlor durur, kuyruk atilmaz; dogrulanmazsa kaldigi yerden surer (BargeGate notu).
                            # Cevap sunucuda bittiyse gelecek ilk ses yeni cevaptir: onu yutmamak icin suppress beklemede ses atmaz.
                            barge.start(now, turn_open=turn["open"])
                            stats["barge"] += 1
                            log.info("kullanici sozu kesti: temiz=%.0f ham=%.0f oran=%.2f gecikme=%s cevap=%s %s",
                                     level, self.mic_level, level / max(1, self.mic_level), getattr(detector, "delay_ms", None),
                                     "suruyordu" if turn["open"] else "bitmisti", getattr(detector, "last_cut_info", ""))
                            speaker.hold()
                            lead = getattr(detector, "first_evidence_frames", None)
                            detector.reset()
                            gated["on"] = False
                            self.emit("status", "DİNLİYOR")
                            # En az 600 ms: hoparlorde AEC cift konusmada kullanicinin ilk hecelerini zayiflatiyor, kanit gec basliyor.
                            await flush_lead(max(lead + 5, 20) if lead else len(preroll))
                            await send(data)
                        else:
                            preroll.append(data)
                            stats["gated"] += 1
                            # yanki: hicbir sey gonderme (sessizlik bile token harcar, gecmisi sisirir)
                    if now - stats["t"] > 60:
                        sp = sorted(stats["speech"]) or [0]
                        log.info("mikrofon%s: konusma ~%d (en yuksek %d) | "
                                 "susturulan %d, soz kesme %d (dogrulanmayip devam %d)", " (AEC+VAD)" if self.aec else "",
                                 sp[len(sp) // 2], sp[-1],
                                 stats["gated"], stats["barge"], stats.get("resumed", 0))
                        stats.update(t=now, speech=[], gated=0, barge=0, resumed=0)

            async def receive():
                try:
                    while not self.stop_flag.is_set():
                        async for msg in session.receive():
                            upd = getattr(msg, "session_resumption_update", None)
                            if upd and getattr(upd, "resumable", False) and getattr(upd, "new_handle", None):
                                self.resume_handle = upd.new_handle
                            if getattr(msg, "go_away", None):
                                log.info("sunucu oturumu yeniliyor (go_away)")
                                return
                            sc = getattr(msg, "server_content", None)
                            if sc is not None:
                                if getattr(sc, "interrupted", False):
                                    turn["open"] = False
                                    speaker.clear()
                                    barge.release()
                                    log.info("sunucu soz kesmeyi onayladi")
                                    self.emit("status", "DİNLİYOR")
                                it = getattr(sc, "input_transcription", None)
                                if it and getattr(it, "text", None):
                                    if barge.pending:
                                        speaker.clear()                  # bekleyen kesme dogrulandi: eski cevabin kalani atilir
                                        log.info("soz kesme dogrulandi (kullanici sozu yaziya dokuldu)")
                                    barge.heard(time.monotonic())        # kesme gercek: eski cevap geri gelmesin
                                    if not health["pending_since"]:
                                        health["pending_since"] = time.monotonic()
                                    self.emit("text", ("user", it.text))  # gosterimde gurultu ayrica elenir
                                    bellek.note("user", it.text)          # hafiza: konusma kaydi (hafif, hatasiz)
                                    self.emit("status", "DÜŞÜNÜYOR")
                                ot = getattr(sc, "output_transcription", None)
                                if ot and getattr(ot, "text", None):
                                    self.emit("text", ("jarvis", ot.text))
                                    bellek.note("jarvis", ot.text)
                                if getattr(sc, "turn_complete", False):
                                    turn["open"] = False
                                    barge.finished()
                                    health["pending_since"] = 0.0
                                    self.emit("turn_end", None)
                                    bellek.turn_end()
                            tc = getattr(msg, "tool_call", None)
                            if tc and getattr(tc, "function_calls", None):
                                health["pending_since"] = 0.0
                                self.emit("status", "DÜŞÜNÜYOR")
                                replies = []
                                for fc in tc.function_calls:
                                    args = dict(fc.args or {})
                                    if fc.name == "where_am_i":
                                        result = await asyncio.to_thread(self.where_am_i)
                                    elif fc.name == "crypto_lookup":
                                        result = await asyncio.to_thread(self.crypto_lookup, args.get("coins", ""))
                                    elif fc.name == "center_map":
                                        self.emit("map_center", None)
                                        result = "Haritayı ekranın ortasına aldım."
                                    elif fc.name == "zoom_map":
                                        result = self.zoom_map(args.get("direction", "in"), args.get("steps", 1))
                                    elif fc.name == "camera_on":
                                        result = await asyncio.to_thread(self.camera.start)
                                        await send_frame(session, types)  # model ilk kareyi hemen gorsun
                                    elif fc.name == "camera_off":
                                        result = self.camera.stop()
                                    elif fc.name == "screen_look":
                                        result = await self._screen_look(str(args.get("question", "")))
                                    else:
                                        result = await asyncio.to_thread(araclar.run, fc.name, args)
                                    log.info("arac %s %s -> %s", fc.name, args, result)
                                    self.emit("tool", (fc.name, args, result))   # yazili sohbet API'si: hangi arac, sonuc
                                    self.emit("text", ("sys", "⚙ " + result))
                                    replies.append(types.FunctionResponse(id=fc.id, name=fc.name,
                                                                          response={"result": result}))
                                await session.send_tool_response(function_responses=replies)
                            data = getattr(msg, "data", None)
                            if data:
                                health["pending_since"] = 0.0   # sunucu yasiyor (ses sustursak bile)
                                # Ayni mesajda turn_complete/interrupted geldiyse bu ses o cevabin sonudur.
                                end_msg = sc is not None and (getattr(sc, "turn_complete", False) or getattr(sc, "interrupted", False))
                                if barge.pending and barge.turn_done and not end_msg:
                                    # eski cevap bitmisken yeni ses: sunucu kullaniciyi duyup yeni cevap veriyor -> kesme gercek
                                    speaker.clear()
                                    barge.release()
                                    log.info("soz kesme dogrulandi (yeni cevap geldi)")
                                if not end_msg:
                                    turn["open"] = True
                                if not barge.suppress(time.monotonic()) and time.monotonic() >= self.silence_until:
                                    speaker.play(data)
                                    self.emit("status", "KONUŞUYOR")
                finally:
                    done.set()

            last_sent = {"id": -1}

            async def send_frame(sess, t):
                cam = self.camera
                if not cam.on or not cam.jpeg or cam.frame_id == last_sent["id"]:
                    return
                last_sent["id"] = cam.frame_id
                blob = t.Blob(data=cam.jpeg, mime_type="image/jpeg")
                try:
                    await sess.send_realtime_input(video=blob)
                except TypeError:  # eski SDK
                    await sess.send_realtime_input(media=blob)

            async def send_video():
                while not done.is_set() and not self.stop_flag.is_set():
                    try:
                        await send_frame(session, types)
                    except Exception:  # noqa: BLE001
                        log.exception("kare gonderilemedi")
                    await asyncio.sleep(self.camera.SEND_EVERY)

            async def watchdog():
                while not done.is_set() and not self.stop_flag.is_set():
                    await asyncio.sleep(2)
                    if self.renew_request:           # panel: yeni sohbet -> oturumu temiz (gecmissiz) yeniden ac
                        self.renew_request = False
                        self.resume_handle = None
                        log.info("yeni sohbet istendi; oturum yenileniyor")
                        return
                    pending = health["pending_since"]
                    if pending and time.monotonic() - pending > 35:
                        raise TimeoutError("Gemini 35 saniyedir yanit vermiyor; oturum yenilenecek")

            tasks = [asyncio.create_task(send_mic()), asyncio.create_task(receive()),
                     asyncio.create_task(send_video()), asyncio.create_task(watchdog())]
            finished, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            done.set()
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            speaker.clear()  # yeni oturuma eski cevap sesini tasima
            for t in finished:
                if not t.cancelled() and t.exception():
                    raise t.exception()


def is_auth_error(exc: Exception) -> bool:
    m = str(exc).lower()
    return any(s in m for s in ("api key not valid", "api_key_invalid", "invalid api key", "permission_denied",
                                "unauthenticated", "401", "403"))


def next_model(current: str) -> str | None:
    if current in PREFERRED_MODELS:
        i = PREFERRED_MODELS.index(current)
        return PREFERRED_MODELS[i + 1] if i + 1 < len(PREFERRED_MODELS) else None
    return PREFERRED_MODELS[0]


# ================================================================ window

BG, CYAN, GOLD, DIM = "#020608", (93, 221, 239), (255, 196, 0), "#547783"


def ask_key(root, message: str = "") -> str:
    """Anahtari soran kucuk pencere. Bos donerse kullanici vazgecti."""
    import tkinter as tk
    import webbrowser

    win = tk.Toplevel(root)
    win.title("JARVIS — Gemini anahtarı")
    win.configure(bg="#101820")
    win.geometry("560x300")
    win.resizable(False, False)
    win.attributes("-topmost", True)
    result = {"key": ""}
    lab = dict(bg="#101820", fg="#e5eef5", font=("Segoe UI", 10), wraplength=520, justify="left")
    tk.Label(win, text="Google Gemini API anahtarı", bg="#101820", fg="#ffffff",
             font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
    tk.Label(win, text=message or "Anahtarı aşağıdaki kutuya yapıştır (Ctrl+V) ve Kaydet'e bas. "
             "Bir kez sorulur; bu Windows hesabına bağlı olarak şifreli saklanır.", **lab).pack(anchor="w", padx=20)
    var = tk.StringVar()
    entry = tk.Entry(win, textvariable=var, show="•", font=("Consolas", 12), bg="#0b131a", fg="#ffffff",
                     insertbackground="#ffffff", relief="flat")
    entry.pack(fill="x", padx=20, pady=14, ipady=6)
    row = tk.Frame(win, bg="#101820")
    row.pack(fill="x", padx=20)
    tk.Button(row, text="Anahtar al (Google AI Studio)", relief="flat", bg="#1d2b36", fg="#cfe9f2",
              command=lambda: webbrowser.open("https://aistudio.google.com/apikey")).pack(side="left")

    def save():
        k = var.get().strip()
        if len(k) < 20 or any(c.isspace() for c in k):
            err.set("Bu bir anahtara benzemiyor. Tekrar kopyalayıp yapıştır.")
            return
        result["key"] = k
        win.destroy()

    tk.Button(row, text="Kaydet", relief="flat", bg="#00b8cc", fg="#001014", font=("Segoe UI", 10, "bold"),
              width=12, command=save).pack(side="right")
    err = tk.StringVar()
    tk.Label(win, textvariable=err, bg="#101820", fg="#ff8080", font=("Segoe UI", 10)).pack(anchor="w", padx=20,
                                                                                         pady=8)
    entry.bind("<Return>", lambda e: save())
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    entry.focus_force()
    win.grab_set()
    root.wait_window(win)
    return result["key"]


def ask_shorts(root):
    """YouTube linki yapistirma / video dosyasi secme penceresi. (kaynak, klip sayisi) ya da None."""
    import tkinter as tk
    from tkinter import filedialog

    win = tk.Toplevel(root)
    win.title("JARVIS — Shorts")
    win.configure(bg="#101820")
    win.minsize(620, 330)   # icerige gore buyur (ekran olcekleme kesmesin)
    win.attributes("-topmost", True)
    result = {"v": None}
    tk.Label(win, text="Shorts hazırla", bg="#101820", fg="#ffffff", font=("Segoe UI", 15, "bold")).pack(
        anchor="w", padx=20, pady=(18, 4))
    tk.Label(win, text="YouTube linkini yapıştır (Ctrl+V) ya da kendi çektiğin videoyu seç. Klipler "
             "Masaüstü\\shorts klasörüne kaydedilir.", bg="#101820", fg="#e5eef5", font=("Segoe UI", 10),
             wraplength=580, justify="left").pack(anchor="w", padx=20)
    var = tk.StringVar()
    entry = tk.Entry(win, textvariable=var, font=("Consolas", 12), bg="#0b131a", fg="#ffffff",
                     insertbackground="#ffffff", relief="flat")
    entry.pack(fill="x", padx=20, pady=(14, 6), ipady=6)
    row = tk.Frame(win, bg="#101820")
    row.pack(fill="x", padx=20, pady=(4, 0))
    clips = tk.IntVar(value=3)
    tk.Label(row, text="Klip sayısı:", bg="#101820", fg="#cfe9f2", font=("Segoe UI", 10)).pack(side="left")
    for n in (1, 2, 3):
        tk.Radiobutton(row, text=str(n), variable=clips, value=n, bg="#101820", fg="#cfe9f2",
                       selectcolor="#0b131a", activebackground="#101820", activeforeground="#ffffff").pack(
            side="left", padx=4)
    err = tk.StringVar()
    tk.Label(win, textvariable=err, bg="#101820", fg="#ff8080", font=("Segoe UI", 10),
             wraplength=580, justify="left").pack(anchor="w", padx=20, pady=8)

    def paste():
        try:
            var.set(win.clipboard_get().strip().splitlines()[0])
        except Exception:  # noqa: BLE001
            err.set("Panoda metin yok.")

    def pick_file():
        p = filedialog.askopenfilename(parent=win, title="Video seç",
                                       filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v")])
        if p:
            var.set(p)

    def go():
        v = var.get().strip().strip('"')
        if not v:
            err.set("Bir YouTube linki yapıştır ya da video seç.")
            return
        result["v"] = (v, clips.get())
        win.destroy()

    row2 = tk.Frame(win, bg="#101820")
    row2.pack(fill="x", padx=20, pady=(0, 10))
    btn = dict(relief="flat", bg="#1d2b36", fg="#cfe9f2", font=("Segoe UI", 10))
    tk.Button(row2, text="Panodan yapıştır", command=paste, **btn).pack(side="left")
    tk.Button(row2, text="Video dosyası seç…", command=pick_file, **btn).pack(side="left", padx=8)
    tk.Button(row2, text="Hazırla", relief="flat", bg="#00b8cc", fg="#001014", font=("Segoe UI", 10, "bold"),
              width=12, command=go).pack(side="right")
    entry.bind("<Return>", lambda e: go())
    win.protocol("WM_DELETE_WINDOW", win.destroy)
    entry.focus_force()
    win.grab_set()
    root.wait_window(win)
    return result["v"]


class App:
    genesis = None      # genesis.kopru.Controller (WebGL ana ekran) ya da None

    def __init__(self):
        import tkinter as tk

        self.tk = tk
        self.root = tk.Tk()
        saglamlik.kancalari_kur(self.root)          # Tk geri cagrilarindaki hatalar kayda yazilir, arayuz donmaz
        self.root.title("JARVIS // NEURAL INTERFACE")
        self.root.configure(bg=BG)
        # Windows Tkinter, fullscreen ve overrideredirect'i birlikte kabul etmez.
        # Bu nedenle ekran boyutunu alip cercevesiz pencereyi elle tam ekrana yayiyoruz.
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        self.root.geometry(f"{screen_w}x{screen_h}+0+0")
        self.root.overrideredirect(True)
        self.root.bind("<Escape>", lambda _event: self._on_escape())
        self.settings = load_settings()
        self._atlas = None            # yeni arayuz cizicisi; None = klasik arayuz
        self._model_name = ""
        if atlas_ui is not None and atlas_ui.enabled(self.settings):
            try:   # 'genesis' (WebGL ana ekran) acilamazsa yedek cizici sade ekrandir
                self._atlas = atlas_ui.Atlas(self, minimal=atlas_ui.minimal(self.settings)
                                             or str(self.settings.get("ui_theme", "")).lower() == "genesis")
            except Exception:  # noqa: BLE001
                log.exception("atlas arayuzu baslatilamadi; klasik arayuz kullaniliyor")
        self.events: queue.Queue = queue.Queue()
        self.core = Core(self.events, self.settings)
        self.sohbet_api = None
        try:                                             # yerel yazili sohbet API'si (VARSAYILAN KAPALI; testler acar)
            import sohbet_api
            if sohbet_api.enabled(self.settings):
                self.sohbet_api = sohbet_api.SohbetAPI(self.core)
                self.sohbet_api.start()
        except Exception:  # noqa: BLE001 - API acilamazsa JARVIS yine calisir
            log.exception("yazili sohbet api baslatilamadi")
        self.status = "BAŞLIYOR"
        self.lines: list[tuple[str, str]] = []
        self.history: list[tuple[str, str, str]] = []   # kontrol paneli: (saat, kim, metin), son 500
        self.cur = {"user": "", "jarvis": ""}
        self.t0 = time.monotonic()
        self.smooth = 0.0

        self._background_photo = None
        self._background_image = None
        self._background_size = None
        self._particle_data = None
        self._filament_data = None
        self._particle_photo = None
        self._particle_key = None
        self._particle_halos = {}
        self._particle_rotation = 0.0
        self._particle_last_t = None
        self._voice_level = 0.0
        self._pending_turn_end = False
        self._system_at = 0.0
        self._system = ("--", "--", "--", "--")
        self._sys_pct = [None, None, None, None]     # CPU, RAM, DISK, PIL (0-100 ya da None); yuvarlak gostergeler
        self._sys_plugged = False
        self._ring_vals = [0.0, 0.0, 0.0, 0.0]       # ekranda gorunen (yumusatilmis) degerler

        top = tk.Frame(self.root, bg=BG, height=74)
        top.pack(fill="x", padx=44, pady=(18, 0))
        top.pack_propagate(False)
        tk.Label(top, text="J A R V I S", bg=BG, fg="#edf8fa",
                 font=("Segoe UI Semibold", 16)).pack(side="left", anchor="center")
        self.status_lbl = tk.Label(top, text="BAŞLIYOR", bg=BG, fg="#64ddeb",
                                   font=("Consolas", 10, "bold"))
        self.status_lbl.pack(side="left", padx=(22, 0))
        self.clock_lbl = tk.Label(top, text="", bg=BG, fg="#d5e8ed",
                                  font=("Consolas", 11, "bold"))
        self.clock_lbl.pack(side="right")
        self.model_lbl = tk.Label(top, text="", bg=BG, fg=DIM, font=("Consolas", 9))
        self.model_lbl.pack(side="right", padx=(0, 28))

        self.canvas = tk.Canvas(self.root, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        bar = tk.Frame(self.root, bg=BG, height=64)
        bar.pack(fill="x", padx=44, pady=(0, 18))
        bar.pack_propagate(False)
        button = dict(relief="flat", bg="#07171c", fg="#9bdce8", activebackground="#11323b",
                      activeforeground="#e9ffff", font=("Consolas", 10), bd=0,
                      highlightthickness=1, highlightbackground="#1b4851", cursor="hand2")
        self.mute_btn = tk.Button(bar, text="●  MİKROFON AÇIK", command=self.toggle_mute,
                                  width=19, **button)
        self.mute_btn.pack(side="left", padx=(0, 10), pady=9, ipady=8)
        self.cam_btn = tk.Button(bar, text="○  KAMERA KAPALI", command=self.toggle_camera,
                                 width=19, **button)
        self.cam_btn.pack(side="left", pady=9, ipady=8)
        self._cam_photo = None
        self._cam_shown = -1
        self._map_img = None     # konum haritasi (PIL), arka planda yuklenir
        self._map_photo = None   # ekrana cizilen PhotoImage
        self._map_info = None    # (sehir, lat, lon, zoom)
        self._map_zoom = konum.ZOOM
        self._loc = None         # konum bir kez alinir
        self._zoom_btns = {}     # + / - dugmelerinin ekran alanlari
        self._focus_img = None   # buyuk harita (ortada, "neredeyim" icin)
        self._focus_photo = None
        self._focus_until = 0.0
        self._focus_zoom = 15    # buyuk haritanin zoom seviyesi (sesle degisir)
        # Acilis animasyonu: her sistem hazir olunca isaretlenir
        self._boot = {"ses": False, "gemini": False, "harita": False}
        self._boot_t0 = time.monotonic()
        self._boot_done_at = None   # tum sistemler hazir (ya da zaman asimi) oldugu an
        self._boot_all_ready = False
        # Kripto paneli: veri (coin listesi), acik sekme, tiklanabilir alanlar
        self._crypto = None
        self._crypto_tab = 0
        self._crypto_hits = {}
        self._crypto_top = None   # piyasa listesi (ilk 100)
        self._crypto_page = 0
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.quit_btn = tk.Button(bar, text="KAPAT", command=self.quit, width=12, **button)
        self.quit_btn.pack(side="right", pady=9, ipady=8)
        # Tum paneller, Studio, Hafiza penceresi ve API anahtari bu tek dugmenin acilir menusunde (yer kaplamaz)
        self.settings_btn = tk.Button(bar, text="⚙  AYARLAR  (F2)", command=self.toggle_panel, width=18, **button)
        self.settings_btn.pack(side="right", padx=(0, 10), pady=9, ipady=8)
        # Neural System V9: ajan/sinir sistemi kontrol merkezi (ayri pencere; kapaninca ajanlar arka planda surer)
        self._neural_icon = self._network_icon()
        self.system_btn = tk.Button(bar, text="  SİSTEM", command=self.open_neural, width=0, padx=14, **button)
        if self._neural_icon is not None:
            self.system_btn.configure(image=self._neural_icon, compound="left")
        self.system_btn.pack(side="right", padx=(0, 10), pady=9, ipady=8)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        if self._atlas is not None:
            self._style_atlas_bars(top, bar)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        # Planli otomasyonlar (zamanli.py): sonuc arayuze 'sys' bildirimi olarak gelir; konusmayi bolmez
        try:
            import zamanli
            if not os.environ.get("JARVIS_NO_SCHEDULER"):
                zamanli.SCHEDULER.start(lambda text: (self.events.put(("text", ("sys", text))), sesler.play("ok")))
        except Exception:  # noqa: BLE001
            log.exception("planli otomasyon zamanlayicisi baslatilamadi")
        # Otonom cekirdegin uyarilari (surucu/bekci sorun yakalayinca): sesli + ekranda tek cumle; konusmayi/ses kodunu degistirmez
        try:
            if not os.environ.get("JARVIS_NO_SCHEDULER") and not os.environ.get("JARVIS_NO_OTONOM_UYARI"):
                from otonom import uyari as _uyari

                def _otonom_soyle(metin):
                    self.events.put(("text", ("sys", "⚠ " + metin)))
                    sesler.play("ok")
                    if getattr(self, "core", None) is not None:
                        self.core.say_text(metin)
                threading.Thread(target=_uyari.izle, daemon=True, name="otonom-uyari",
                                 args=(_otonom_soyle, lambda: time.monotonic() >= getattr(self.core, "silence_until", 0) if getattr(self, "core", None) else False)).start()
        except Exception:  # noqa: BLE001
            log.exception("otonom uyari kanali baslatilamadi")
        # Arayuz sesleri Gemini konusurken calmaz (konusmayi/mikrofonu karistirmaz)
        sesler.ENGINE.guard = lambda: self.status != "KONUŞUYOR"
        # Kontrol paneli (sol modul menusu + sag panel): cekirdek canvas'a dokunmaz; yuklenemezse JARVIS yine calisir
        self.panel = None
        try:
            from panel.shell import ControlPanel
            self.panel = ControlPanel(self)
            self.panel.settings_btn = self.settings_btn
        except Exception:  # noqa: BLE001
            log.exception("kontrol paneli yuklenemedi")
        # Electric Blue OS / Fluid Genesis: WebGL ana ekran (gomulu Edge). Olmazsa yukaridaki tkinter ekran calisir.
        self.genesis = None
        try:
            from genesis import kopru as genesis_kopru
            self.genesis = genesis_kopru.setup(self)
        except Exception:  # noqa: BLE001
            log.exception("genesis ana ekrani yuklenemedi")

    def _genesis_on(self) -> bool:
        g = getattr(self, "genesis", None)
        return g is not None and not g.failed

    # ---- lifecycle
    def start(self):
        try:   # sesli komutla Studio penceresini acabilmek icin
            from studio import voice as studio_voice
            studio_voice.UI_OPEN = lambda: self.events.put(("studio_open", None))
            import panel_arac
            panel_arac.UI_OPEN = lambda mid: self.events.put(("panel_open", mid))
            from dizi import voice as dizi_voice
            dizi_voice.UI_OPEN = lambda: self.events.put(("dizi_open", None))
        except Exception:  # noqa: BLE001
            log.exception("studio sesli komut baglantisi")
        try:   # Neural System V9: sesli "sinir sistemini ac", Sistem ekranindan "Ana ekran"
            from neural import ses as neural_ses, sunucu as neural_sunucu
            neural_ses.UI_OPEN = lambda odak: self.events.put(("neural_open", odak or ""))
            neural_sunucu.HOME_HOOK = lambda: self.events.put(("neural_home", None))
            if not os.environ.get("JARVIS_NO_NEURAL"):
                self.root.after(3000, lambda: threading.Thread(target=self._neural_engine, daemon=True,
                                                               name="neural-baslat").start())
        except Exception:  # noqa: BLE001
            log.exception("neural system baglantisi")
        key = load_key()
        if not key:
            self.root.after(200, self._first_key)
        else:
            self._launch(key)
        self.root.after(8, self.tick)
        if self._genesis_on():
            self.genesis.start()                                # acilis sesi/animasyonu sayfada (WebAudio + WebGL)
        else:
            self.root.after(350, lambda: sesler.play("boot"))   # sistem baslatma sesi
        self._request_map(self._map_zoom)
        threading.Thread(target=self._location_loop, daemon=True).start()
        self.root.mainloop()

    def _location_loop(self):
        """Konumu dakikada bir yeniden al; belirgin degisirse haritayi guncelle."""
        while not self.core.stop_flag.is_set():
            time.sleep(60)
            try:
                loc = konum.get_location()
                if loc and (self._loc is None or abs(loc[0] - self._loc[0]) > 0.0005
                            or abs(loc[1] - self._loc[1]) > 0.0005):
                    self._loc = loc
                    self.events.put(("map_refresh", None))
            except Exception:  # noqa: BLE001
                log.exception("konum guncellenemedi")

    def _request_map(self, zoom: int):
        threading.Thread(target=self._load_map, args=(zoom,), daemon=True).start()

    def _load_map(self, zoom: int):
        """Konumu ve haritayi arka planda al; arayuz beklemesin."""
        img, info = None, None
        try:
            if self._loc is None:
                self._loc = konum.get_location()
            if self._loc:
                lat, lon, city = self._loc
                img = konum.map_image(282, 140, lat, lon, zoom)
                info = (city, lat, lon, zoom)
        except Exception:  # noqa: BLE001
            log.exception("harita yuklenemedi")
        self.events.put(("map", (img, info)))

    def _load_crypto_top(self):
        try:
            import kripto
            rows = kripto.top(100)
        except Exception:  # noqa: BLE001
            log.exception("piyasa listesi alinamadi")
            rows = []
        self.events.put(("crypto_top", rows))

    def _load_big_map(self, zoom: int):
        img = None
        try:
            if self._loc is None:
                self._loc = konum.get_location()
            if self._loc:
                lat, lon, _city = self._loc
                img = konum.map_image(520, 340, lat, lon, zoom)
        except Exception:  # noqa: BLE001
            log.exception("buyuk harita yuklenemedi")
        self.events.put(("map_big", img))

    def _on_canvas_click(self, event):
        if self._atlas is not None and self._crypto is None and time.monotonic() >= self._focus_until:
            try:
                if self._atlas.click(event):       # halkadaki modul kutucuklari
                    return
            except Exception:  # noqa: BLE001
                log.exception("atlas tiklama hatasi")
        if self._crypto is not None:               # kripto paneli acikken once onunla ilgilen
            hits = self._crypto_hits
            for x1, y1, x2, y2, idx in hits.get("tabs", []):
                if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                    self._crypto_tab = idx
                    return
            x1, y1, x2, y2 = hits.get("close", (0, 0, 0, 0))
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self._crypto = None
                return
            for x1, y1, x2, y2, url in hits.get("sites", []):
                if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                    import webbrowser
                    webbrowser.open(url, new=2)   # site icerigi burada gosterilmez; tarayicida acilir
                    return
            for x1, y1, x2, y2, delta in hits.get("pages", []):
                if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                    self._crypto_page = max(0, self._crypto_page + delta)
                    return
            return                                 # panel acikken arka plana tiklama etkisiz
        if time.monotonic() < self._focus_until:   # ortadaki buyuk harita acikken tikla = kapat
            self._focus_until = 0.0
            return
        for key, (x1, y1, x2, y2) in self._zoom_btns.items():
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                z = self._map_zoom + (1 if key == "in" else -1)
                z = max(konum.ZOOM_MIN, min(konum.ZOOM_MAX, z))
                if z != self._map_zoom and self._map_info is not None:
                    self._map_zoom = z
                    self._request_map(z)
                return

    def _first_key(self):
        key = ask_key(self.root)
        if not key:
            self.quit()
            return
        self._store_and_launch(key)

    def _store_and_launch(self, key: str):
        try:
            save_key(key)
        except Exception:  # noqa: BLE001
            log.exception("anahtar kaydedilemedi")
        self._launch(key)

    def _launch(self, key: str):
        self.core.stop_flag.clear()
        self.thread = threading.Thread(target=self._run_core, args=(key,), daemon=True)
        self.thread.start()

    def _run_core(self, key: str):
        """Cekirdek (mikrofon->Gemini->hoparlor) beklenmedik sekilde dusse bile otomatik yeniden baslatilir (artan bekleme)."""
        delay = 3.0
        while True:
            started = time.monotonic()
            try:
                self.core.run(key)
                return                                               # normal bitis (kapatma/anahtar degisimi)
            except Exception as exc:  # noqa: BLE001
                log.exception("cekirdek durdu")
                if self.core.stop_flag.is_set() or is_auth_error(exc):
                    self.events.put(("fatal", exc))
                    return
                self.events.put(("status", "YENİDEN BAĞLANIYOR"))
                self.events.put(("text", ("sys", f"Bir sorun oldu ({str(exc)[:60]}). {delay:.0f} sn sonra kendimi yeniden başlatıyorum.")))
                waited = 0.0
                while waited < delay and not self.core.stop_flag.is_set():
                    time.sleep(0.25)
                    waited += 0.25
                if self.core.stop_flag.is_set():
                    return
                delay = 3.0 if time.monotonic() - started > 60 else min(30.0, delay * 2)

    def change_key(self):
        key = ask_key(self.root, "Yeni anahtarı yapıştır. Eskisi silinir.")
        if not key:
            return
        self.core.stop_flag.set()
        self.root.after(800, lambda: self._store_and_launch(key))

    def _network_icon(self):
        """Alt cubuk icin kucuk ag/sinir sistemi simgesi (kodla cizilir; dosya yok)."""
        try:
            from PIL import Image, ImageDraw, ImageTk
            k, n = 4, 18
            im = Image.new("RGBA", (n * k, n * k), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            c = (n * k // 2, n * k // 2)
            pts = [(3, 4), (15, 4), (3, 14), (15, 14), (9, 1.5)]
            for x, y in pts:
                d.line([c, (x * k, y * k)], fill=(103, 220, 255, 255), width=k)
            for x, y in pts:
                d.ellipse([x * k - 1.6 * k, y * k - 1.6 * k, x * k + 1.6 * k, y * k + 1.6 * k], fill=(103, 220, 255, 255))
            d.ellipse([c[0] - 3 * k, c[1] - 3 * k, c[0] + 3 * k, c[1] + 3 * k], fill=(11, 34, 50, 255),
                      outline=(103, 220, 255, 255), width=k)
            return ImageTk.PhotoImage(im.resize((n, n), Image.LANCZOS), master=self.root)
        except Exception:  # noqa: BLE001
            return None

    def _neural_engine(self):
        """Neural V9 motoru (arka plan; Gemini Live ses is parcacigindan bagimsiz). Bitince sonuc arayuze yazilir."""
        try:
            import neural
            eng = neural.engine()
            eng.notify = self._neural_notify
            return eng
        except Exception:  # noqa: BLE001
            log.exception("neural motoru baslatilamadi")
            return None

    def _neural_notify(self, text: str, origin: str = "") -> None:
        """Neural gorev bitti: ekrana yaz; SESLI istenen gorevse (origin 'ses') sonucu sesli de soylet.
        Neden (2026-11-28 canli test): arac 'bitince haber verecegim' diyordu ama sonuc yalniz ekrana yaziliyordu."""
        self.events.put(("text", ("sys", text)))
        sesler.play("ok")
        if origin == "ses" and getattr(self, "core", None) is not None:
            try:
                self.core.say_text(text.replace("🧠 ", ""))
            except Exception:  # noqa: BLE001
                log.exception("neural sonucu sesli soylenemedi")

    def _on_escape(self):
        """Esc: Sistem ekrani aciksa cekirdek ekranina doner; degilse (eskisi gibi) JARVIS'i kapatir."""
        if getattr(self, "_neural_view", False):
            self.close_neural()
        else:
            self.quit()

    def _neural_host_frame(self):
        """Sistem ekraninin JARVIS icindeki yeri: cekirdek tuvalinin ustune yerlesen cerceve (ust/alt cubuklar yerinde kalir)."""
        if getattr(self, "_neural_host", None) is None:
            try:   # JARVIS (sistem DPI) icinde Edge (monitor DPI) cocuk pencere barindirabilsin
                ctypes.windll.user32.SetThreadDpiHostingBehavior(1)
            except Exception:  # noqa: BLE001
                pass
            host = self.tk.Frame(self.root, bg="#000000", highlightthickness=0, bd=0)   # gecis siyah: cekirdegin icinden aga
            host.bind("<Configure>", self._neural_resize)
            self._neural_host = host
        return self._neural_host

    def _neural_resize(self, event):
        if getattr(self, "_neural_view", False):
            try:
                from neural import pencere
                pencere.place(event.width, event.height)
            except Exception:  # noqa: BLE001
                pass

    def _neural_mark(self):
        """Sistem dugmesi: ekran acikken 'Ana ekran' olur (ayni dugmeyle geri donulur)."""
        on = getattr(self, "_neural_view", False)
        if self._atlas is not None:
            self.system_btn.configure(text="  Ana ekran" if on else "  Sistem")
        else:
            self.system_btn.configure(text="  ANA EKRAN" if on else "  SİSTEM")

    def open_neural(self, focus: str = ""):
        """Sistem dugmesi: Neural System V9 kontrol merkezini JARVIS'IN KENDI penceresinde (orta alan) acar; tekrar basinca
        cekirdek ekranina doner. Ana ekran ve cekirdek kodu degismez; sayfa gomulu tarayici penceresinde cizilir."""
        if getattr(self, "_neural_view", False) and not focus:
            self.close_neural()
            return
        sesler.play("open")
        if self.genesis is not None:
            self.genesis.hide()                  # WebGL ana ekran gizlenir (gizli sayfa cizim yapmaz)
        host = self._neural_host_frame()
        host.place(in_=self.canvas, x=0, y=0, relwidth=1, relheight=1)
        host.lift()
        self._neural_view = True
        self._neural_opened_at = time.monotonic()
        self._neural_mark()
        self.root.update_idletasks()
        parent, w, h = host.winfo_id(), max(host.winfo_width(), 400), max(host.winfo_height(), 300)

        def go():
            eng = self._neural_engine()
            if eng is None:
                self.events.put(("neural_home", None))
                self.events.put(("text", ("sys", "Neural System açılamadı (ayrıntı: jarvis.log).")))
                return
            try:
                from urllib.parse import quote
                from neural import pencere, sunucu
                srv = sunucu.ensure(eng)
                odak = f"&odak={quote(focus)}" if focus else ""
                if pencere.is_embedded():
                    pencere.place(w, h)
                    pencere.show(True)
                    srv.ui({"giris": 1, **({"odak": focus} if focus else {})})   # cekirdegin icinden aga acilis
                    return
                if pencere.embed(parent, srv.url + "&gomulu=1&giris=1" + odak, w, h):
                    return
                log.warning("Neural ekrani JARVIS'e gomulemedi; ayri pencere deneniyor")
                self.events.put(("neural_home", None))
                if pencere.open_window(srv.url + odak) == "yok":
                    self.events.put(("neural_2d", eng))
            except Exception:  # noqa: BLE001
                log.exception("neural ekrani")
                self.events.put(("neural_home", None))
                self.events.put(("neural_2d", eng))
        threading.Thread(target=go, daemon=True, name="neural-ac").start()

    def close_neural(self):
        """Cekirdek ekranina don: gomulu sayfa gizlenir (gorunmez sayfa cizim yapmaz); ajanlar/gorevler arka planda surer."""
        if not getattr(self, "_neural_view", False):
            return
        self._neural_view = False
        try:
            from neural import pencere
            pencere.show(False)
        except Exception:  # noqa: BLE001
            pass
        host = getattr(self, "_neural_host", None)
        if host is not None:
            host.place_forget()
        if self.genesis is not None:
            self.genesis.show()                  # cekirdek ekrani geri (sayfa 'geri' gecisini oynatir)
        self._neural_mark()
        try:
            self.root.focus_force()
        except Exception:  # noqa: BLE001
            pass
        self._neural_hidden_at = time.monotonic()
        self.root.after(180_000, self._neural_reap)

    def _neural_reap(self):
        """3 dk gizli kalan gomulu tarayiciyi kapat (bellek bosalsin; tekrar acilinca ~2 sn'de gelir)."""
        if not getattr(self, "_neural_view", False) and time.monotonic() - getattr(self, "_neural_hidden_at", 0) >= 179:
            try:
                from neural import pencere
                pencere.close()
            except Exception:  # noqa: BLE001
                pass

    def open_studio(self):
        """AI Shorts Studio penceresi (video secme, analiz, onizleme, altyazi duzenleme)."""
        try:
            from studio import ui as studio_ui
            studio_ui.open_window(self.root)
        except Exception as exc:  # noqa: BLE001
            log.exception("studio acilamadi")
            self.events.put(("text", ("sys", f"Studio açılamadı: {exc}")))

    def open_dizi(self):
        """AI film stüdyosu (animasyon dizisi) penceresi."""
        try:
            from dizi import ui as dizi_ui
            dizi_ui.open_window(self.root)
        except Exception as exc:  # noqa: BLE001
            log.exception("dizi stüdyosu açılamadı")
            self.events.put(("text", ("sys", f"Dizi stüdyosu açılamadı: {exc}")))

    def toggle_panel(self):
        """Kontrol panelini ac/kapa (F2)."""
        if self.panel is not None:
            self.panel.toggle()
            return
        # Panel yuklenemediyse en azindan temel araclar kucuk bir menuyle acilsin
        self.events.put(("text", ("sys", "Kontrol paneli yüklenemedi (ayrıntı: jarvis.log).")))
        try:
            m = self.tk.Menu(self.root, tearoff=0)
            m.add_command(label="🎬  Shorts Stüdyosu", command=self.open_studio)
            m.add_command(label="🧠  Hafıza", command=self.open_memory)
            m.add_command(label="🔑  API anahtarı", command=self.change_key)
            b = self.settings_btn
            m.tk_popup(b.winfo_rootx(), b.winfo_rooty() - 90)
        except Exception:  # noqa: BLE001
            log.exception("yedek ayarlar menusu")

    def open_memory(self):
        """Hafiza penceresi: kayitlari gor, ara, duzenle, sil, geri al."""
        try:
            import bellek_ui
            bellek_ui.open_window(self.root)
        except Exception as exc:  # noqa: BLE001
            log.exception("hafiza penceresi acilamadi")
            self.events.put(("text", ("sys", f"Hafıza penceresi açılamadı: {exc}")))

    def open_shorts(self):
        got = ask_shorts(self.root)
        if not got:
            return
        src, n = got

        def go():
            sh = araclar.shorts
            res = sh.start(src, n) if src.lower().startswith("http") else sh.start_file(src, n)
            self.events.put(("text", ("sys", "🎬 " + res)))
        threading.Thread(target=go, daemon=True).start()

    def toggle_mute(self):
        self.core.muted = not self.core.muted
        self.mute_btn.config(text=self.mic_text())
        self._update_status_label()

    def toggle_camera(self):
        cam = self.core.camera
        if cam.on:
            cam.stop()
        else:
            def go():
                res = cam.start()
                if not cam.on:
                    self.events.put(("text", ("sys", res)))
            threading.Thread(target=go, daemon=True).start()

    def quit(self):
        g = getattr(self, "genesis", None)
        if g is not None and not getattr(self, "_quitting", False) and g.shutdown(self._finish_quit):
            self._quitting = True                              # sinematik kapanis + "Iyi geceler, efendim." bitince kapanir
            return
        self._finish_quit()

    def _finish_quit(self):
        g = getattr(self, "genesis", None)
        if g is not None and g.active:
            played = False
            try:
                g.stop()
            except Exception:  # noqa: BLE001
                pass
        else:
            played = sesler.play("shutdown")                   # kapanis sesi (reaktor kapanma); pencere sesin bitmesini bekler
        try:                                                   # JARVIS kapaninca Neural Sistem penceresi acik kalmasin
            from neural import pencere as neural_pencere
            neural_pencere.close()
        except Exception:  # noqa: BLE001
            pass
        self.core.camera.stop()
        self.core.stop_flag.set()
        if getattr(self, "sohbet_api", None) is not None:
            try:
                self.sohbet_api.stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            wait = int(min(3.0, sesler.length("shutdown")) * 1000) + 150 if played else 150
        except Exception:  # noqa: BLE001
            wait = 700 if played else 150
        self.root.after(wait, self.root.destroy)

    # ---- events + drawing
    def tick(self):
        """Ana dongu. Icerideki herhangi bir hata arayuzu DONDURMAZ: kayda yazilir, dongu bir sonraki karede devam eder."""
        delay = None
        try:
            delay = self._tick_body()
            self._tick_fails = 0
        except Exception as exc:  # noqa: BLE001
            self._tick_fails = getattr(self, "_tick_fails", 0) + 1
            saglamlik.rapor("tick", exc)
            delay = 100 if self._tick_fails < 50 else 1000        # surekli hata varsa yavasla, ama durma
        if delay is not None:
            try:
                self.root.after(delay, self.tick)
            except self.tk.TclError:                               # pencere kapandi
                pass

    def _tick_body(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "status":
                    self.status = val
                    if val == "DİNLİYOR":
                        self._pending_turn_end = False
                    self._update_status_label()
                elif kind == "model":
                    self._model_name = str(val)
                    if self._atlas is None:
                        self.model_lbl.config(text=val)
                elif kind == "boot":
                    self._boot[val] = True
                elif kind == "genesis":            # WebGL ana ekran komutu (sayfa ya da ic olay)
                    if self.genesis is not None:
                        self.genesis.command(val)
                elif kind == "studio_open":
                    self.open_studio()
                elif kind == "dizi_open":
                    self.open_dizi()
                elif kind == "neural_open":
                    self.open_neural(val or "")
                elif kind == "neural_home":         # Sistem ekranindaki "Ana ekran": cekirdek ekranina don
                    self.close_neural()
                    try:
                        self.root.deiconify()
                        self.root.lift()
                    except Exception:  # noqa: BLE001
                        pass
                elif kind == "neural_2d":           # tarayici yok: tkinter 2D yedek pencere
                    try:
                        from neural import ui2d
                        ui2d.open_window(self.root, val)
                    except Exception:  # noqa: BLE001
                        log.exception("neural 2D yedek pencere")
                elif kind == "panel_open":        # sesli komut: paneli ac/kapat
                    if self.panel is not None:
                        if val:
                            self.panel.show(val)
                        else:
                            self.panel.hide_all()
                elif kind == "ui_alpha":          # ekran karesi alinirken JARVIS penceresi kisaca saydam
                    if self.genesis is not None:
                        self.genesis.screen_alpha(float(val))   # cekirdek: ekran analizi durumu
                    try:
                        self.root.attributes("-alpha", float(val))
                    except Exception:  # noqa: BLE001
                        pass
                elif kind == "crypto_open":
                    self._crypto, self._crypto_tab, self._crypto_page = val, 0, 0
                    threading.Thread(target=self._load_crypto_top, daemon=True).start()
                elif kind == "crypto_top":
                    self._crypto_top = val
                elif kind == "crypto_page":
                    self._crypto_page = max(0, self._crypto_page + val)
                elif kind == "map_refresh":
                    self._request_map(self._map_zoom)
                elif kind == "map_focus":
                    self._focus_zoom = 15
                    threading.Thread(target=self._load_big_map, args=(self._focus_zoom,), daemon=True).start()
                elif kind == "map_center":
                    self._focus_zoom = self._map_zoom            # kenardaki haritanin zoom'u ile ortaya al
                    threading.Thread(target=self._load_big_map, args=(self._focus_zoom,), daemon=True).start()
                elif kind == "map_zoom":
                    if time.monotonic() < self._focus_until:      # buyuk harita aciksa onu degistir
                        self._focus_zoom = max(konum.ZOOM_MIN, min(konum.ZOOM_MAX, self._focus_zoom + val))
                        threading.Thread(target=self._load_big_map, args=(self._focus_zoom,), daemon=True).start()
                    else:                                         # yoksa kenardaki haritayi degistir
                        self._map_zoom = max(konum.ZOOM_MIN, min(konum.ZOOM_MAX, self._map_zoom + val))
                        self._request_map(self._map_zoom)
                elif kind == "map_big":
                    if val is not None:
                        self._focus_img, self._focus_photo = val, None
                        self._focus_until = time.monotonic() + 25
                elif kind == "map":
                    img, info = val
                    self._boot["harita"] = True     # basarili ya da basarisiz, harita denemesi bitti
                    if img is not None:
                        self._map_img, self._map_info = img, info
                        self._map_photo = None
                elif kind == "text":
                    who, txt = val
                    if self.genesis is not None:
                        self.genesis.on_text(who, txt)
                    if who == "sys":
                        self.lines.append(("sys", txt))
                        self.history.append((time.strftime("%H:%M:%S"), "sys", txt))
                        del self.history[:-500]
                    else:
                        if who == "user" and self.cur["jarvis"]:
                            self._flush("jarvis")
                        if who == "jarvis" and self.cur["user"]:
                            self._flush("user")
                        self.cur[who] += txt
                elif kind == "turn_end":
                    if self.genesis is not None:
                        self.genesis.on_turn_end()
                    self._flush("user")
                    self._flush("jarvis")
                    self._pending_turn_end = True
                elif kind == "bad_key":
                    log.warning("anahtar reddedildi: %s", val)
                    forget_key()
                    self.status = "ANAHTAR GEÇERSİZ"
                    key = ask_key(self.root, "Google bu anahtarı kabul etmedi ya da bağlanamadı. "
                                  "Anahtarı AI Studio'dan yeniden kopyalayıp yapıştır.")
                    if key:
                        self._store_and_launch(key)
                    else:
                        self.quit()
                        return None
                elif kind == "fatal":
                    self.status = "HATA"
                    self.lines.append(("sys", f"Çalışamadım: {val}. Ayrıntı: {LOG_FILE}"))
        except queue.Empty:
            pass
        if self._pending_turn_end:
            speaker = self.core.speaker
            if speaker is None or not speaker.busy():
                self.status = "DİNLİYOR"
                self._pending_turn_end = False
        self._update_boot()
        self.clock_lbl.config(text=time.strftime("%H:%M"))
        self._update_status_label()
        try:
            minimized = self.root.state() == "iconic"
        except Exception:  # noqa: BLE001
            minimized = False
        neural = getattr(self, "_neural_view", False)
        if neural and time.monotonic() - getattr(self, "_neural_opened_at", 0) > 20:
            try:                                 # gomulu sayfa kapandiysa (Alt+F4, cokme) cekirdek ekranina don
                from neural import pencere
                if not pencere.is_open() and not os.environ.get("JARVIS_NEURAL_NO_BROWSER"):
                    self.close_neural()
            except Exception:  # noqa: BLE001
                pass
        if self._genesis_on():                   # WebGL ana ekran: tkinter cekirdegi cizilmez, durum sayfaya gider
            self.genesis.tick()
            return 250 if minimized else self.genesis.frame_delay()
        if not minimized and not neural:        # simge durumunda ya da Sistem ekrani acikken cekirdegi cizme (CPU harcama)
            try:
                self.draw()
            except Exception as exc:  # noqa: BLE001 - cizim hatasi mikrofon/konusma dongusunu etkilemesin
                saglamlik.rapor("draw", exc)
                try:
                    self.canvas.delete("all")
                except Exception:  # noqa: BLE001
                    pass
        return 250 if minimized else 100 if neural else self._frame_delay()

    def _frame_delay(self) -> int:
        """Kare araligi (ms): JARVIS konusurken/dusunurken ~60 kare/sn, bostayken ~30 kare/sn.
        Eskiden sabit 8 ms idi (bostayken bile ~%40 cekirdek). Cekirdek animasyonu zamana gore ilerler, etkilenmez."""
        try:
            sp = self.core.speaker
            active = self.status in ("KONUŞUYOR", "DÜŞÜNÜYOR") or (sp is not None and sp.busy())                 or time.monotonic() - self._boot_t0 < 8.0           # acilis animasyonu akici olsun
            if active:
                return 16
            if self._atlas is not None and self._atlas.animating():         # hover buyumesi / hata rengi gecisi akici olsun
                return 16
            fps = max(5, min(60, int(self.settings.get("idle_fps", 30))))   # Ayarlar > bosta animasyon hizi
            return max(16, int(1000 / fps))
        except Exception:  # noqa: BLE001
            return 16

    def _draw_crypto(self, c, w, h) -> None:
        """Ortada kripto paneli: coin basina bir sekme, sonda SITELER sekmesi. Sadece veri, yorum yok."""
        import kripto
        cyan, muted, white = "#68ddeb", "#648390", "#e5f4f7"
        PW, PH = 640, 440
        x0, y0 = (w - PW) / 2, (h - PH) / 2
        c.create_rectangle(x0, y0, x0 + PW, y0 + PH, fill="#020608", outline=cyan)
        c.create_text(x0 + 18, y0 + 18, text="KRİPTO ARAŞTIRMA", anchor="w", fill=cyan,
                      font=("Consolas", 11, "bold"))
        self._crypto_hits = {}
        close = (x0 + PW - 40, y0 + 8, x0 + PW - 12, y0 + 36)
        c.create_text((close[0] + close[2]) / 2, (close[1] + close[3]) / 2, text="×", fill=cyan,
                      font=("Consolas", 14, "bold"))
        self._crypto_hits["close"] = close

        coins = self._crypto
        tabs_labels = [r["symbol"] or r["name"][:4].upper() for r in coins] + ["PİYASA", "SİTELER"]
        n_coins = len(coins)
        tx = x0 + 18
        ty1, ty2 = y0 + 48, y0 + 76
        for i, label in enumerate(tabs_labels):
            active = i == self._crypto_tab
            x1, x2 = tx, tx + 96
            c.create_rectangle(x1, ty1, x2, ty2, fill="#0b2a33" if active else "#07171c",
                               outline=cyan if active else "#1b4851")
            c.create_text((x1 + x2) / 2, (ty1 + ty2) / 2, text=label, fill=white if active else "#9bdce8",
                          font=("Consolas", 10, "bold"))
            self._crypto_hits.setdefault("tabs", []).append((x1, ty1, x2, ty2, i))
            tx = x2 + 6

        top = y0 + 96
        if self._crypto_tab == n_coins:
            self._draw_crypto_market(c, x0, top, PW, kripto)
        elif self._crypto_tab < n_coins:
            r = coins[self._crypto_tab]
            ch = r["change24"] or 0.0
            c.create_text(x0 + 18, top, text=f"{r['name']}  ·  {r['symbol']}", anchor="w",
                          fill=muted, font=("Consolas", 10))
            c.create_text(x0 + 18, top + 26, text=kripto.fmt_usd(r["price"]), anchor="w", fill=white,
                          font=("Segoe UI Semibold", 22))
            c.create_text(x0 + 18, top + 62, text=f"24 saat  %{ch:+.2f}", anchor="w",
                          fill="#8dffcf" if ch >= 0 else "#ff8080", font=("Consolas", 11, "bold"))
            rows = [
                ("Sıra", f"#{r['rank']}" if r["rank"] else "-"),
                ("Piyasa değeri", kripto.fmt_big(r["mcap"])),
                ("24 saat hacim", kripto.fmt_big(r["volume"])),
                ("Dolaşımdaki arz", f"{(r['circulating'] or 0):,.0f} {r['symbol']}"),
                ("Tüm zamanların en yükseği", kripto.fmt_usd(r["ath"])),
                ("En yüksekten değişim", f"%{(r['ath_change'] or 0):.1f}"),
            ]
            for i, (label, value) in enumerate(rows):
                y = top + 100 + i * 24
                c.create_text(x0 + 18, y, text=label, anchor="w", fill=muted, font=("Consolas", 10))
                c.create_text(x0 + PW - 18, y, text=value, anchor="e", fill="#bdcdd2", font=("Consolas", 10))
        else:
            c.create_text(x0 + 18, top, text="Güvendiğin kaynaklar (tıklayınca tarayıcıda açılır):",
                          anchor="w", fill=muted, font=("Consolas", 10))
            for i, (name, url) in enumerate(kripto.TRUSTED_SITES):
                y1 = top + 26 + i * 50
                y2 = y1 + 40
                c.create_rectangle(x0 + 18, y1, x0 + PW - 18, y2, fill="#07171c", outline="#1b4851")
                c.create_text(x0 + 30, (y1 + y2) / 2, text=name, anchor="w", fill=cyan,
                              font=("Consolas", 11, "bold"))
                c.create_text(x0 + PW - 30, (y1 + y2) / 2, text=url, anchor="e", fill=muted,
                              font=("Consolas", 9))
                self._crypto_hits.setdefault("sites", []).append((x0 + 18, y1, x0 + PW - 18, y2, url))
        c.create_text(x0 + 18, y0 + PH - 16, text="Veri: CoinGecko  ·  Gecikmeli olabilir  ·  "
                      "Yatırım tavsiyesi değildir", anchor="w", fill=muted, font=("Consolas", 8))

    def _draw_crypto_market(self, c, x0, top, PW, kripto) -> None:
        """Piyasa degerine gore tum (ilk 100) coin: sayfa sayfa, 12'er satir."""
        cyan, muted, white = "#68ddeb", "#648390", "#e5f4f7"
        rows = self._crypto_top
        if rows is None:
            c.create_text(x0 + 18, top, text="Piyasa listesi yükleniyor…", anchor="w", fill=muted,
                          font=("Consolas", 10))
            return
        if not rows:
            c.create_text(x0 + 18, top, text="Piyasa listesi alınamadı (bağlantıyı kontrol et).",
                          anchor="w", fill="#ffc400", font=("Consolas", 10))
            return
        per = 12
        pages = (len(rows) + per - 1) // per
        self._crypto_page = min(self._crypto_page, pages - 1)
        page_rows = rows[self._crypto_page * per:(self._crypto_page + 1) * per]
        cols = [(x0 + 18, "#", "w"), (x0 + 58, "COİN", "w"), (x0 + 300, "FİYAT", "e"),
                (x0 + 420, "24S", "e"), (x0 + PW - 18, "PİYASA DEĞERİ", "e")]
        for x, label, anchor in cols:
            c.create_text(x, top, text=label, anchor=anchor, fill=cyan, font=("Consolas", 9, "bold"))
        c.create_line(x0 + 18, top + 14, x0 + PW - 18, top + 14, fill="#14343b")
        for i, r in enumerate(page_rows):
            y = top + 28 + i * 20
            ch = r["change24"] or 0.0
            c.create_text(x0 + 18, y, text=str(r["rank"] or ""), anchor="w", fill=muted, font=("Consolas", 9))
            c.create_text(x0 + 58, y, text=f"{r['name'][:18]}  {r['symbol']}", anchor="w", fill=white,
                          font=("Consolas", 9))
            c.create_text(x0 + 300, y, text=kripto.fmt_usd(r["price"]), anchor="e", fill="#bdcdd2",
                          font=("Consolas", 9))
            c.create_text(x0 + 420, y, text=f"{ch:+.1f}%", anchor="e",
                          fill="#8dffcf" if ch >= 0 else "#ff8080", font=("Consolas", 9))
            c.create_text(x0 + PW - 18, y, text=kripto.fmt_big(r["mcap"]), anchor="e", fill="#bdcdd2",
                          font=("Consolas", 9))
        # sayfa dugmeleri
        by = top + 28 + per * 20 + 4
        prev_r = (x0 + 18, by, x0 + 70, by + 24)
        next_r = (x0 + PW - 70, by, x0 + PW - 18, by + 24)
        for (x1, y1, x2, y2), label, delta in ((prev_r, "‹ ÖNCEKİ", -1), (next_r, "SONRAKİ ›", 1)):
            c.create_rectangle(x1, y1, x2, y2, fill="#07171c", outline="#1b4851")
            c.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label, fill="#9bdce8", font=("Consolas", 8, "bold"))
            self._crypto_hits.setdefault("pages", []).append((x1, y1, x2, y2, delta))
        c.create_text(x0 + PW / 2, by + 12, text=f"Sayfa {self._crypto_page + 1} / {pages}",
                      fill=muted, font=("Consolas", 9))

    BOOT_TIMEOUT = 25.0   # bu sure icinde her sistem hazir olmazsa "kismen hazir" der

    def _update_boot(self) -> None:
        if self._boot_done_at is not None:
            return
        all_ready = all(self._boot.values())
        timed_out = time.monotonic() - self._boot_t0 > self.BOOT_TIMEOUT
        if all_ready or timed_out:
            self._boot_done_at = time.monotonic()
            self._boot_all_ready = all_ready
            if all_ready:
                self.core.request_greeting()      # JARVIS sesli "Sistemler hazır" desin

    def _boot_visible(self) -> bool:
        if self._boot_done_at is None:
            return True
        return time.monotonic() - self._boot_done_at < 2.5   # "hazir" yazisi bir an kalsin

    def _draw_boot(self, c, w, h, t) -> None:
        """Acilis ekrani: donen halkalar, adim adim ilerleme, sonunda SISTEMLER HAZIR."""
        import math as _m
        cyan, muted = "#68ddeb", "#648390"
        c.create_rectangle(0, 0, w, h, fill=BG, outline="")
        cx, cy = w / 2, h / 2 - 40
        for i, r in enumerate((58, 80, 102)):          # uc donen halka
            start = (t * (70 + 45 * i) * (1 if i % 2 == 0 else -1)) % 360
            c.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=120 - 15 * i,
                         style="arc", outline=cyan if i == 0 else "#14343b", width=2)
        pulse = 0.5 + 0.5 * _m.sin(t * 3)
        c.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, fill=cyan, outline="")
        c.create_text(cx, cy - 135, text="J A R V I S", fill="#edf8fa", font=("Segoe UI Semibold", 20))
        steps = [("ses", "SES SİSTEMİ"), ("gemini", "GEMINI BAĞLANTISI"), ("harita", "KONUM VE HARİTA")]
        for i, (key, label) in enumerate(steps):
            y = cy + 150 + i * 26
            done = self._boot.get(key, False)
            mark = "[ OK ]" if done else "[ ... ]"
            c.create_text(cx - 150, y, text=label, anchor="w", fill="#bdcdd2", font=("Consolas", 10))
            c.create_text(cx + 150, y, text=mark, anchor="e",
                          fill=cyan if done else muted, font=("Consolas", 10, "bold"))
        if self._boot_done_at is not None:
            msg = "SİSTEMLER HAZIR" if self._boot_all_ready else "BAZI SİSTEMLER HAZIR DEĞİL"
            c.create_text(cx, cy + 250, text=msg, fill=cyan if self._boot_all_ready else "#ffc400",
                          font=("Segoe UI Semibold", 16))
        else:
            c.create_text(cx, cy + 250, text="BAŞLATILIYOR" + "." * (int(t * 2) % 4),
                          fill=muted, font=("Consolas", 10))

    def _draw_map_panel(self, c, x0, y0):
        """Sag altta: baslik, konum adi, harita (+ / - dugmeleri, koordinat) ve OSM atfi."""
        W, MH = self._map_img.width, self._map_img.height
        cyan = "#68ddeb"
        city, lat, lon, _zoom = self._map_info or ("", 0.0, 0.0, 0)
        c.create_text(x0, y0, text="HARİTA", anchor="nw", fill=cyan, font=("Consolas", 10, "bold"))
        c.create_text(x0, y0 + 20, text=(city or "KONUM YOK").upper() + "  ·  TURKEY", anchor="nw",
                      fill="#bdcdd2", font=("Consolas", 9))
        my = y0 + 40
        c.create_image(x0, my, image=self._map_photo, anchor="nw")
        for ax, ay, dx, dy in ((x0, my, 1, 1), (x0 + W, my, -1, 1), (x0, my + MH, 1, -1), (x0 + W, my + MH, -1, -1)):
            c.create_line(ax, ay, ax + dx * 12, ay, fill=cyan)     # kose isaretleri
            c.create_line(ax, ay, ax, ay + dy * 12, fill=cyan)
        c.create_text(x0 + W - 8, my + MH - 8, text=f"{lat:.3f}°   {lon:.3f}°", anchor="se",
                      fill="#e5f4f7", font=("Consolas", 9))
        bx = x0 + W - 30
        self._zoom_btns = {"in": (bx, my + 8, bx + 22, my + 30), "out": (bx, my + 36, bx + 22, my + 58)}
        for key, label in (("in", "+"), ("out", "−")):
            x1, y1, x2, y2 = self._zoom_btns[key]
            c.create_rectangle(x1, y1, x2, y2, fill="#07171c", outline="#1b4851")
            c.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label, fill="#9bdce8", font=("Consolas", 12, "bold"))
        c.create_text(x0, my + MH + 6, text="© OpenStreetMap katkıcıları", anchor="nw",
                      fill="#547783", font=("Consolas", 8))

    def _update_status_label(self):
        colors = {
            "HATA": "#ff5050",
            "ANAHTAR GEÇERSİZ": "#ff5050",
            "BAĞLANIYOR": "#ffc400",
            "BAĞLANTI KOPTU": "#ffc400",
            "KONUŞUYOR": "#8dffcf",
            "DÜŞÜNÜYOR": "#87b8c5",
            "DİNLİYOR": "#00e5ff",
            "SESSİZ": "#6a8188",
        }
        if self._atlas is not None:
            shown, color = self._atlas.top_status()
            self.status_lbl.config(text=shown, fg=color)
            return
        color = colors.get(self.status, "#00e5ff")
        shown = "SESSİZ" if self.core.muted else self.status
        self.status_lbl.config(text=shown, fg=color)

    def _flush(self, who: str):
        txt = self.cur[who].strip()
        if who == "user" and len(re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]", txt)) < 2:
            txt = ""  # "ə", "1000" gibi gurultu dokumlerini gosterme
            self.cur[who] = ""
        if txt:
            self.lines.append((who, self.cur[who].strip()))
            self.lines = self.lines[-6:]
            self.history.append((time.strftime("%H:%M:%S"), who, self.cur[who].strip()))
            del self.history[:-500]
        self.cur[who] = ""

    def _read_system(self):
        if time.monotonic() - self._system_at < 2:
            return
        self._system_at = time.monotonic()
        try:
            import psutil
            cpu = f"%{psutil.cpu_percent()}"
            ram = f"%{psutil.virtual_memory().percent:.0f}"
            disk = f"%{psutil.disk_usage('C:\\').percent:.0f}"
            battery = psutil.sensors_battery()
            power = f"%{battery.percent:.0f}" if battery else "MASAÜSTÜ"
            self._system = (cpu, ram, disk, power)
            self._sys_pct = [float(psutil.cpu_percent()), float(psutil.virtual_memory().percent),
                             float(psutil.disk_usage('C:\\').percent), float(battery.percent) if battery else None]
            self._sys_plugged = bool(battery and battery.power_plugged)
        except Exception:
            self._system = ("--", "--", "--", "--")
            self._sys_pct = [None, None, None, None]

    def _make_background(self, w, h):
        from PIL import Image, ImageTk
        size = (w, h)
        if size == self._background_size:
            return
        self._background_size = size
        small = Image.new("RGB", (160, 90))
        pixels = small.load()
        for y in range(90):
            for x in range(160):
                distance = ((x - 80) / 86) ** 2 + ((y - 42) / 62) ** 2
                glow = max(0, 1 - distance) ** 2
                pixels[x, y] = (2, int(6 + 7 * glow), int(8 + 10 * glow))
        self._background_image = small.resize(size, Image.Resampling.BICUBIC)
        self._background_photo = ImageTk.PhotoImage(self._background_image)

    def _core_hud(self, size, mode, t, dt):
        """Parcacik halkasinin etrafina/icine HUD katmani (RGBA, size x size). 2x cizilip kucultulur (kenar yumusatma).
        Dis kadran yavas doner; uc yay grubu ters yonlerde doner (dusunurken hizlanir); icte ses cubuklari ve merkez nokta."""
        from PIL import Image, ImageDraw
        rot = getattr(self, "_hud_rot", None)
        if rot is None:
            rot = self._hud_rot = [0.0, 0.0, 0.0, 0.0]
        base = {"idle": 0.35, "thinking": 2.2, "speaking": 0.9}[mode]
        # donme acilari her karede ilerler, katman bosta saniyede 20, dusunurken/konusurken 40 kez yeniden cizilir (CPU tasarrufu)
        rot[0] += dt * 0.05
        hkey = (size, mode, int(t * {"idle": 20, "thinking": 40, "speaking": 40}[mode]), int(self._voice_level * 12))
        cached = getattr(self, "_hud_cache", None)
        if cached is not None and cached[0] == hkey:
            rot[1] += dt * base * 0.9
            rot[2] += dt * base * 1.2
            rot[3] += dt * base * 0.7
            return cached[1]
        rot[1] += dt * base * 0.9
        rot[2] += dt * base * 1.2
        rot[3] += dt * base * 0.7
        k = 2                                  # ust ornekleme
        s = size * k
        u = s / 320.0                          # tasarim 320 px'e gore
        m = s / 2
        lay = Image.new("RGB", (s, s), (0, 0, 0))          # koyu zemin uzerine toplamsal: alfa/donusum maliyeti yok
        d = ImageDraw.Draw(lay)
        cy_ = (44, 207, 219)

        def pm(col, a):                        # 'alfa'yi renge katar (siyah zemin uzerine toplanacak)
            return tuple(int(v * a / 255) for v in col)
        # dis kadran
        r0 = s * 0.47
        for i in range(60):
            a = i / 60 * math.tau + rot[0]
            long_ = i % 5 == 0
            ln = (9 if long_ else 4) * u
            col = pm(cy_, 140 if long_ else 64)
            ca, sa = math.cos(a), math.sin(a)
            d.line((m + r0 * ca, m + r0 * sa, m + (r0 - ln) * ca, m + (r0 - ln) * sa), fill=col, width=max(1, int(u * (1.4 if long_ else 1))))
        # donen yaylar: (yaricap, yon, sayi, kalinlik, yay_orani)
        for idx, (rr, direction, cnt, wid) in enumerate(((0.43, -1, 2, 1.5), (0.28, 1, 3, 1.0), (0.235, -1, 1, 1.0))):
            R = s * rr
            col = pm((120, 230, 240), 128 - idx * 26)
            for sidx in range(cnt):
                a0 = direction * rot[idx + 1] + sidx * math.tau / cnt
                span = math.tau / cnt * 0.55                  # yay = kisa dogru parcalari (PIL arc kalin cizgide yavas)
                steps = max(4, int(math.degrees(span) / 2.5))
                pts = [(m + R * math.cos(a0 + span * j / steps), m + R * math.sin(a0 + span * j / steps)) for j in range(steps + 1)]
                d.line(pts, fill=col, width=max(1, int(wid * u * 1.4)), joint="curve")
        # ince ic halka
        R = s * 0.19
        d.ellipse((m - R, m - R, m + R, m + R), outline=pm(cy_, 46), width=max(1, int(u)))
        # ic ses cubuklari
        lvl = self._voice_level
        ri = s * 0.17
        bars = 48
        for i in range(bars):
            a = i / bars * math.tau
            if mode == "speaking":
                h = 3 + lvl * 320 * 0.07 * (0.5 + 0.5 * math.sin(i * 1.7 + t * 9) + 0.3 * math.sin(i * 0.6 - t * 5))
                al = 205
            elif mode == "thinking":
                h = 2 + 1.5 * math.sin(i * 0.5 + t * 3)
                al = 100
            else:
                h = 1.5
                al = 100
            h = max(1.5, h) * u
            ca, sa = math.cos(a), math.sin(a)
            d.line((m + ri * ca, m + ri * sa, m + (ri - h) * ca, m + (ri - h) * sa), fill=pm(cy_, al), width=max(1, int(u * 1.6)))
        # merkez nokta
        pr = (3 + (1.2 * math.sin(t * 2) if mode == "idle" else 0) + lvl * 4) * u
        d.ellipse((m - pr, m - pr, m + pr, m + pr), fill=pm((180, 245, 250), 230))
        out = lay.reduce(k)
        self._hud_cache = (hkey, out)
        return out

    def _draw_film_core(self, c, cx, cy, r, t):
        """Ortasi bos, sese gore dalgalanan doner parcacik halkasi."""
        from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk
        import numpy as np

        mode = "speaking" if self.status == "KONUŞUYOR" else (
            "thinking" if self.status == "DÜŞÜNÜYOR" else "idle")
        speed = {"idle": 0.12, "thinking": 0.045, "speaking": 0.25}[mode]
        dt = 0 if self._particle_last_t is None else min(0.1, max(0, t - self._particle_last_t))
        self._particle_last_t = t
        self._particle_rotation += dt * speed
        speaker = self.core.speaker
        level = min(1.0, speaker.level / 2600) if speaker is not None and mode == "speaking" else 0
        self._voice_level += (level - self._voice_level) * (0.32 if level > self._voice_level else 0.13)
        size = max(300, int(r * 2.55))
        # bosta/dusunurken halka cok yavas doner: 24 Hz yeter (CPU yarisina iner); konusurken dalga icin 48 Hz
        frame = int(t * {"idle": 24, "thinking": 24, "speaking": 48}[mode])
        key = (size, mode, frame, int(self._voice_level * 12))
        if key != self._particle_key:
            if self._particle_data is None:
                rng = np.random.default_rng(73429)
                count = 21000
                longitude = rng.uniform(0, math.tau, count)
                latitude = rng.uniform(-1, 1, count)
                depth_noise = rng.normal(0, 0.015, count)
                strength = rng.uniform(0.4, 1.0, count)
                self._particle_data = (longitude, latitude, depth_noise, strength)
                filament_count = 6500
                f_angle = rng.uniform(0, math.tau, filament_count)
                f_band = rng.integers(0, 5, filament_count)
                f_latitude = (f_band - 2) * 0.32 + rng.normal(0, 0.018, filament_count)
                f_strength = rng.uniform(0.55, 1.0, filament_count)
                self._filament_data = (f_angle, f_latitude, f_strength)

            angle, lat, noise, strength = self._particle_data
            f_angle, f_lat, f_strength = self._filament_data
            all_angle = np.concatenate((angle, f_angle))
            all_lat = np.concatenate((lat, f_lat))
            all_strength = np.concatenate((strength, f_strength))
            all_noise = np.concatenate((noise, np.zeros_like(f_angle)))
            yaw = self._particle_rotation
            direction = all_angle + yaw
            if mode == "speaking":
                amplitude = 0.035 + self._voice_level * 0.12
                wave = amplitude * (0.72 * np.sin(5 * direction - t * 7)
                                    + 0.28 * np.sin(9 * direction - t * 10))
                ring_r = size * 0.355 * (1 + all_lat * 0.095 + all_noise * 0.55 + wave)
                brightness = all_strength * 110
            else:
                # Beklemede ve dusunmede ic kisim tamamen bos: noktalardan halka.
                ring_r = size * 0.355 * (1 + all_lat * 0.095 + all_noise * 0.55)
                shimmer = 0.75 + 0.25 * np.sin(3 * direction - yaw * 2)
                brightness = all_strength * (75 if mode == "idle" else 58) * shimmer
            px = np.rint(size / 2 + ring_r * np.cos(direction)).astype(np.int32)
            py = np.rint(size / 2 + ring_r * np.sin(direction)).astype(np.int32)
            valid = (px >= 0) & (px < size) & (py >= 0) & (py < size)
            brightness[len(angle):] *= 1.28
            alpha = np.zeros((size, size), dtype=np.uint8)
            np.maximum.at(alpha, (py[valid], px[valid]),
                          np.clip(brightness[valid], 0, 255).astype(np.uint8))
            particles = Image.fromarray(alpha, "L")          # sabit renk (44,207,219) + bu maske = eski RGBA katmanin aynisi
            halo_key = (size, mode)
            if halo_key not in self._particle_halos:
                halo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                brush = ImageDraw.Draw(halo)
                mid = size / 2
                outer = size * 0.355
                brush.ellipse((mid-outer, mid-outer, mid+outer, mid+outer),
                              outline=(28, 160, 178, 26 if mode == "speaking" else 19),
                              width=max(4, int(size * 0.065)))
                self._particle_halos[halo_key] = halo.filter(
                    ImageFilter.GaussianBlur(size * 0.02))
            left = int(cx - size / 2)
            top = int(cy - size / 2)
            bkey = (left, top, size, halo_key, self._background_size)     # arka plan + izgara + hale sabit: bir kez hazirla
            cached_base = getattr(self, "_core_base_cache", None)
            if cached_base is not None and cached_base[0] == bkey:
                result = cached_base[1].copy()
            else:
                base = self._background_image.crop((left, top, left + size, top + size)).convert("RGBA")
                grid = ImageDraw.Draw(base)
                for world_x in range(0, self._background_size[0], 120):
                    if left <= world_x < left + size:
                        grid.line((world_x - left, 0, world_x - left, size), fill="#08151a")
                for world_y in range(0, self._background_size[1], 120):
                    if top <= world_y < top + size:
                        grid.line((0, world_y - top, size, world_y - top), fill="#08151a")
                result = Image.alpha_composite(base, self._particle_halos[halo_key]).convert("RGB")
                self._core_base_cache = (bkey, result.copy())
            if self.settings.get("core_hud", True):          # film JARVIS havasi: kadran, donen yaylar, ic ses cubuklari
                try:
                    result = ImageChops.add(result, self._core_hud(size, mode, t, dt))
                except Exception:  # noqa: BLE001
                    log.exception("cekirdek HUD katmani cizilemedi; kapatiliyor")
                    self.settings["core_hud"] = False
            result.paste((44, 207, 219), mask=particles)
            self._particle_photo = ImageTk.PhotoImage(result)
            self._particle_key = key
        c.create_image(cx, cy, image=self._particle_photo)

    @staticmethod
    def _fx_level() -> int:
        """Efekt kalitesi (ayarlar.json 'fx_quality': yuksek/orta/dusuk) -> 2/1/0."""
        try:
            from panel import hud
            return hud.FX.refresh()
        except Exception:  # noqa: BLE001
            return 2

    def _draw_orbits(self, c, cx, cy, r, t):
        """Cekirdegin cevresinde cok yavas donen, derinlik veren egik holografik yorungeler (kalite dusukse cizilmez)."""
        if self._fx_level() < 1:
            return
        orbit = ((1.36, 0.30, 0.016, "#17454f", 0.0, "#ff9a3c"), (1.52, 0.20, -0.011, "#123b46", 1.7, "#9af0fa"),
                 (1.24, 0.46, 0.024, "#1d5a68", 3.1, "#9af0fa"))
        for k, (scale, tilt, speed, col, ph, dot) in enumerate(orbit):
            a = t * speed + ph
            rx = r * scale
            ry = rx * tilt
            ca, sa = math.cos(a), math.sin(a)
            pts = []
            for i in range(0, 73):
                th = 2 * math.pi * i / 72
                x, y = rx * math.cos(th), ry * math.sin(th)
                pts += [cx + x * ca - y * sa, cy + x * sa + y * ca]
            c.create_line(*pts, fill=col, width=1)
            th = t * (0.22 + 0.07 * k) + ph
            x, y = rx * math.cos(th), ry * math.sin(th)
            px, py = cx + x * ca - y * sa, cy + x * sa + y * ca
            c.create_oval(px - 3, py - 3, px + 3, py + 3, fill=dot, outline="")
            c.create_oval(px - 6, py - 6, px + 6, py + 6, outline=col)

    def _draw_callouts(self, c, cx, cy, r, xmin, xmax):
        """Cekirdegin yanindaki teknik etiketler: yalniz GERCEK degerler (mikrofon seviyesi, model, mesaj sayisi, acik kalma)."""
        if self._fx_level() < 1:
            return
        core = self.core
        mic = "KAPALI" if core.muted else f"{min(100.0, core.mic_level / 30):.0f}%"
        model = (self.model_lbl.cget("text") or "—")[:24]
        up = int(time.monotonic() - self.t0)
        items = ((-40, "MİKROFON", mic), (40, "MODEL", model), (140, "KONUŞMA", f"{len(self.history)} MESAJ"),
                 (-140, "AÇIK KALMA", f"{up // 3600:02d}:{up % 3600 // 60:02d}:{up % 60:02d}"))
        for ang, label, val in items:
            a = math.radians(ang)
            right = math.cos(a) > 0
            x0, y0 = cx + math.cos(a) * r * 1.12, cy + math.sin(a) * r * 1.12
            x1, y1 = cx + math.cos(a) * r * 1.46, cy + math.sin(a) * r * 1.34
            x2 = x1 + (40 if right else -40)
            tx = x2 + (6 if right else -6)
            if (right and tx + 130 > xmax) or (not right and tx - 130 < xmin):
                continue                                           # dar pencerede yan panellere binmesin
            c.create_line(x0, y0, x1, y1, x2, y1, fill="#1f5a68")
            c.create_oval(x0 - 2, y0 - 2, x0 + 2, y0 + 2, fill="#68ddeb", outline="")
            anchor = "w" if right else "e"
            c.create_text(tx, y1 - 9, text=label, anchor=anchor, fill="#648390", font=("Consolas", 8))
            c.create_text(tx, y1 + 7, text=val, anchor=anchor, fill="#68ddeb", font=("Consolas", 10, "bold"))

    def _draw_ring(self, c, cx, cy, r, i, name):
        """Yuvarlak sistem gostergesi: ince iz + degere gore dolan yay + ortada yuzde + altta ad. Degerler yumusakca akar."""
        target = self._sys_pct[i]
        shown = self._ring_vals[i]
        if target is not None:
            shown += (target - shown) * 0.18
            self._ring_vals[i] = shown
        track, thin = "#0d2a32", "#12303a"
        if target is None:
            col = "#35545c"
        elif i == 3:                                          # pil: dusukse kirmizi, sarjdaysa yesil
            col = "#ff6b7a" if (target < 20 and not self._sys_plugged) else ("#4be3a0" if self._sys_plugged else "#68ddeb")
        else:
            col = "#ff6b7a" if shown >= 90 else ("#ffc400" if shown >= 75 else "#68ddeb")
        w = max(5, r // 6)
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=track, width=w)
        c.create_oval(cx - r + w + 4, cy - r + w + 4, cx + r - w - 4, cy + r - w - 4, outline=thin, width=1)
        if target is not None and shown >= 0.8:
            c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=-min(359.9, 3.6 * shown),
                         style="arc", outline=col, width=w)
        if target is None:
            txt = "AC" if i == 3 else "--"
        else:
            txt = f"{shown:.0f}%"
        c.create_text(cx, cy - (4 if i == 3 and self._sys_plugged else 0), text=txt, fill="#edf8fa",
                      font=("Consolas", 13 if r >= 34 else 11, "bold"))
        if i == 3 and self._sys_plugged and target is not None:
            c.create_text(cx, cy + r * 0.38, text="⚡", fill="#4be3a0", font=("Segoe UI Symbol", 9))
        c.create_text(cx, cy + r + 14, text=name if not (i == 3 and target is None) else "MASAÜSTÜ",
                      fill="#648390", font=("Consolas", 9))

    def _draw_overlays(self, c, w, h, t) -> None:
        """Her iki arayuzde de en ustte cizilenler: buyuk konum haritasi, kripto paneli, acilis animasyonu."""
        # Ortada buyuk konum haritasi ("neredeyim" sorusunda, 25 sn ya da tiklayana kadar)
        if self._focus_img is not None and time.monotonic() < self._focus_until:
            if self._focus_photo is None:
                from PIL import ImageTk
                self._focus_photo = ImageTk.PhotoImage(self._focus_img)
            fw, fh = self._focus_img.size
            fx, fy = (w - fw) / 2, (h - fh) / 2
            c.create_rectangle(fx - 8, fy - 32, fx + fw + 8, fy + fh + 8, fill="#020608", outline="#68ddeb")
            c.create_text(fx, fy - 22, text="KONUMUN  ·  KAPATMAK İÇİN TIKLA", anchor="nw",
                          fill="#68ddeb", font=("Consolas", 9, "bold"))
            c.create_image(fx, fy, image=self._focus_photo, anchor="nw")
        if self._crypto is not None:
            self._draw_crypto(c, w, h)
        # Acilis animasyonu: en ustte, tum sistemler hazir olana kadar (sonra kisa bir sure daha)
        if self._boot_visible():
            self._draw_boot(c, w, h, t)

    def mic_text(self) -> str:
        if self._atlas is not None:
            return "Mikrofon · Sessiz" if self.core.muted else "Mikrofon · Açık"
        return "○  MİKROFON KAPALI" if self.core.muted else "●  MİKROFON AÇIK"

    def cam_text(self) -> str:
        on = self.core.camera.on
        if self._atlas is not None:
            return "Kamera · Açık" if on else "Kamera · Kapalı"
        return "●  KAMERA AÇIK" if on else "○  KAMERA KAPALI"

    def _on_canvas_motion(self, event) -> None:
        if self._atlas is not None:
            self._atlas.motion(event)

    def _style_atlas_bars(self, top, bar) -> None:
        """Atlas tasarimi: duz, koyu, ince kenarli alt dugmeler; ust cubukta halka simgesi + ince cizgiler. Klasik arayuzde cagrilmaz."""
        tk = self.tk
        flat = dict(bg="#060d11", fg="#e9f6f9", activebackground="#10222b", activeforeground="#ffffff", font=("Segoe UI", 10),
                    bd=0, relief="flat", highlightthickness=1, highlightbackground="#29404a", width=0, padx=16)
        self.mute_btn.configure(text=self.mic_text(), **flat)
        self.cam_btn.configure(text=self.cam_text(), **flat)
        self.settings_btn.configure(text="Ayarlar   F2", **flat)
        self.system_btn.configure(text="  Sistem", **flat)
        self.quit_btn.configure(text="Kapat", **flat)
        kids = top.winfo_children()
        if kids:
            kids[0].configure(font=("Segoe UI Semibold", 17), fg="#ffffff")
            tk.Label(top, text="◎", bg=BG, fg="#5dddef", font=("Segoe UI Symbol", 20)).pack(side="left", padx=(0, 12), before=kids[0])
        self.status_lbl.configure(font=("Consolas", 10, "bold"))
        self.model_lbl.configure(text="GEMİNİ LIVE  /", fg="#9aafb8", font=("Consolas", 9))
        self.clock_lbl.configure(fg="#ffffff", font=("Segoe UI Semibold", 12))
        tk.Frame(self.root, bg="#10222b", height=1).pack(fill="x", after=top)
        tk.Frame(self.root, bg="#10222b", height=1).pack(fill="x", before=bar)

    def draw(self):
        c = self.canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 640), max(c.winfo_height(), 480)
        t = time.monotonic() - self.t0
        if self._atlas is not None:
            try:
                self._atlas.draw(c, w, h, t)
                self._draw_overlays(c, w, h, t)
                return
            except Exception:  # noqa: BLE001 - yeni arayuz cizilemezse klasik arayuze don (bir daha denenmez)
                log.exception("atlas arayuzu cizilemedi; klasik arayuze donuluyor")
                self._atlas = None
                c.delete("all")
        self._read_system()
        self.smooth += ((min(1.0, self.core.mic_level / 3000) if not self.core.muted else 0)
                        - self.smooth) * 0.12
        cyan, muted, line = "#68ddeb", "#648390", "#14343b"
        left, right = 58, w - 340
        center = (left + 295 + right) / 2
        cy = h * 0.47
        radius = min(202, (right - left - 340) * 0.42, h * 0.36)
        radius = max(110, radius)

        self._make_background(w, h)
        c.create_image(0, 0, image=self._background_photo, anchor="nw")
        # Panel golgesi, koyu yuzey ve ust kenar vurgusu.
        def panel(x1, y1, x2, y2):
            # holografik yuzey: golge, pahli kose, ince ic cerceve, ust isik cizgisi ve kose parantezleri
            ch = 14
            c.create_polygon(x1 + 5, y1 + 8, x2 - ch + 5, y1 + 8, x2 + 5, y1 + ch + 8, x2 + 5, y2 + 8,
                             x1 + ch + 5, y2 + 8, x1 + 5, y2 - ch + 8, fill="#010304", outline="")
            c.create_polygon(x1, y1, x2 - ch, y1, x2, y1 + ch, x2, y2, x1 + ch, y2, x1, y2 - ch,
                             fill="#061116", outline="#173943", width=1)
            c.create_line(x1 + 5, y1 + 5, x2 - ch - 3, y1 + 5, x2 - 5, y1 + ch + 2, x2 - 5, y2 - 5,
                          x1 + ch + 3, y2 - 5, x1 + 5, y2 - ch - 2, x1 + 5, y1 + 5, fill="#0d252d")
            c.create_line(x1 + 1, y1 + 1, x2 - ch, y1 + 1, fill="#28515b", width=1)
            for bx, by, dx, dy in ((x1, y1, 1, 1), (x2, y2, -1, -1)):
                c.create_line(bx, by + dy * 18, bx, by, bx + dx * 18, by, fill="#3fbfd2", width=2)

        # Sol panel: saat + 4 yuvarlak sistem gostergesi (CPU, RAM, DISK, PIL) + ses baglantisi
        rr = 38 if h >= 640 else 28
        ring_y1 = 168 + rr
        ring_pitch = 2 * rr + 34
        ring_end = ring_y1 + ring_pitch + rr + 28
        panel(left, 130, left + 273, ring_end + 105)
        panel(right - 14, 28, w - 51, min(h - 151, 535))
        # Hafif teknik izgara, sabit ve kusursuz duz cizgiler.
        for x in range(0, w, 120):
            c.create_line(x, 0, x, h, fill="#08151a")
        for y in range(0, h, 120):
            c.create_line(0, y, w, y, fill="#08151a")
        c.create_line(left - 15, 0, left - 15, h, fill="#09171c", width=2)
        c.create_line(right - 27, 0, right - 27, h, fill="#09171c", width=2)
        c.create_line(left - 17, 0, left - 17, h, fill="#17343d")
        c.create_line(right - 29, 0, right - 29, h, fill="#17343d")

        # Solda canli saat ve makinenin olculen degerleri.
        now = time.localtime()
        c.create_text(left + 8, 48, text=time.strftime("%H:%M", now), anchor="w",
                      fill="#edf8fa", font=("Segoe UI Semibold", 32))
        c.create_text(left + 9, 90, text=time.strftime("%d.%m.%Y", now), anchor="w",
                      fill=muted, font=("Consolas", 11))
        c.create_line(left + 8, 123, left + 265, 123, fill=line)
        c.create_text(left + 8, 145, text="S İ S T E M", anchor="w",
                      fill=cyan, font=("Consolas", 11, "bold"))
        for i, name in enumerate(("CPU", "RAM", "DİSK", "PİL")):
            cx_r = left + (69 if i % 2 == 0 else 205)
            cy_r = ring_y1 + (i // 2) * ring_pitch
            self._draw_ring(c, cx_r, cy_r, rr, i, name)
        sep = ring_end + 6
        c.create_line(left + 8, sep, left + 265, sep, fill=line)
        c.create_text(left + 8, sep + 22, text="S E S   B A Ğ L A N T I S I", anchor="w",
                      fill=cyan, font=("Consolas", 10, "bold"))
        c.create_text(left + 8, sep + 54, text="GEMINI LIVE", anchor="w",
                      fill="#bdcdd2", font=("Consolas", 10))
        c.create_text(left + 8, sep + 81, text=self.status, anchor="w",
                      fill=cyan if self.status in ("DİNLİYOR", "KONUŞUYOR") else muted,
                      font=("Consolas", 10))

        self._draw_film_core(c, center, cy, radius, t)
        self._draw_orbits(c, center, cy, radius, t)
        self._draw_callouts(c, center, cy, radius, left + 273, right - 14)
         # Sagdaki bilgi paneli mevcut ozelliklerle sinirli.
        # Sagdaki bilgi paneli mevcut ozelliklerle sinirli.
        c.create_text(right, 48, text="B A Ğ L A N T I", anchor="w",
                      fill=cyan, font=("Consolas", 11, "bold"))
        c.create_line(right, 78, w - 58, 78, fill=line)
        c.create_text(right, 108, text=self.status, anchor="w", fill="#e5f4f7",
                      font=("Segoe UI Semibold", 18))
        c.create_text(right, 145, text="GERÇEK ZAMANLI SES", anchor="w", fill=muted,
                      font=("Consolas", 10))
        c.create_text(right, 205, text="M İ K R O F O N", anchor="w", fill=cyan,
                      font=("Consolas", 10, "bold"))
        c.create_text(right, 236, text="KAPALI" if self.core.muted else "AÇIK", anchor="w",
                      fill="#b9d6db", font=("Consolas", 11))
        c.create_line(right, 259, w - 58, 259, fill=line)
        cam = self.core.camera
        self.cam_btn.config(text="●  KAMERA AÇIK" if cam.on else "○  KAMERA KAPALI")
        c.create_text(right, 285, text="K A M E R A", anchor="w", fill=cyan,
                      font=("Consolas", 10, "bold"))
        c.create_text(right, 313, text="AÇIK" if cam.on else "KAPALI", anchor="w",
                      fill="#b9d6db", font=("Consolas", 11))
        if cam.on and cam.preview is not None and cam.frame_id != self._cam_shown:
            from PIL import ImageTk
            img = cam.preview
            pw = min(265, int(w - right - 60))
            self._cam_photo = ImageTk.PhotoImage(img.resize((pw, max(1, int(img.height * pw / img.width)))))
            self._cam_shown = cam.frame_id
        elif not cam.on:
            self._cam_photo, self._cam_shown = None, -1
        if self._cam_photo:
            c.create_image(right, 337, image=self._cam_photo, anchor="nw")
        c.create_line(right, h - 135, w - 58, h - 135, fill=line)
        c.create_text(right, h - 112, text="SES  /  GÖRÜNTÜ  /  ARAÇLAR", anchor="w",
                      fill=muted, font=("Consolas", 9))
        # Sag alt: konum haritasi paneli (konum alinamazsa bos birakilir)
        if self._map_img is not None:
            if self._map_photo is None:
                from PIL import ImageTk
                self._map_photo = ImageTk.PhotoImage(self._map_img)
            self._draw_map_panel(c, right, h - 345)
        self._draw_overlays(c, w, h, t)

        # Ortadaki gercek konusma dokumleri. Metin girisi yok; bu surum sesle calisir.
        transcript_y = h - 58
        live_user = self.cur["user"] if len(self.cur["user"].strip()) >= 2 else ""
        shown = list(self.lines) + [(k, v) for k, v in (("user", live_user),
                                                       ("jarvis", self.cur["jarvis"])) if v]
        width = max(240, right - left - 390)
        for who, txt in reversed(shown[-3:]):
            prefix = "JARVIS  " if who == "jarvis" else ("SEN  " if who == "user" else "SİSTEM  ")
            item = c.create_text(center, transcript_y, text=prefix + txt, anchor="s",
                                 width=width, justify="center",
                                 fill="#d9e9ec" if who != "sys" else "#c27b7b",
                                 font=("Segoe UI", 11))
            box = c.bbox(item)
            transcript_y -= (box[3] - box[1] + 8) if box else 25
            if transcript_y < h - 170:
                break


def mix(a, b, f: float) -> str:
    def rgb(x):
        if isinstance(x, tuple):
            return x
        x = x.lstrip("#")
        return tuple(int(x[i:i + 2], 16) for i in (0, 2, 4))
    ra, rb = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(int(ra[i] + (rb[i] - ra[i]) * f) for i in range(3))


def main():
    if not saglamlik.tek_kopya():                  # ikinci kopya acilmaz (mikrofon/hoparlor cakismasi)
        log.info("JARVIS zaten acik; bu kopya kapaniyor")
        saglamlik.zaten_acik_mesaji()
        return
    saglamlik.kancalari_kur()
    log.info("JARVIS basliyor (python %s)", sys.version.split()[0])
    # Canli ses istemcisi (google.genai, ~0,6 sn ice aktarma) pencere kurulurken arka planda yuklenir; cekirdek baglanmadan once beklemez.
    threading.Thread(target=lambda: __import__("google.genai"), daemon=True, name="on-yukleme").start()
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # keskin yazi
    except Exception:  # noqa: BLE001
        pass
    App().start()


if __name__ == "__main__":
    main()
