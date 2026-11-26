"""AI Shorts Studio'nun Gemini arac tanimlari (sesli komutlar).

"Jarvis, bu videonun en dikkat cekici anlarini bul"          -> studio_analyze
"Jarvis, bu videodan 5 tane Shorts hazirla"                    -> studio_make (analiz + kurgu, tam otomatik)
"Jarvis, en iyi bolumleri sec" / "altyazilari ekle" / ...     -> studio_analyze / studio_captions
Is arka planda yurur; JARVIS'in konusma sistemi calismaya devam eder, bitince haber verilir.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Callable, Optional

from . import common
from .pipeline import STUDIO, out_root

UI_OPEN: Optional[Callable[[], None]] = None     # jarvis.py arayuz acici baglar


def _clipboard() -> str:
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True,
                           text=True, timeout=10, creationflags=common.NO_WINDOW)
        return (r.stdout or "").strip().splitlines()[0].strip().strip('"') if (r.stdout or "").strip() else ""
    except Exception:  # noqa: BLE001
        return ""


def _source(arg: str) -> str:
    """Bos -> Studio'da yuklu video; 'pano' -> panodaki link/yol; aksi halde verilen deger."""
    arg = (arg or "").strip()
    if arg.lower() in ("", "pano", "panodaki", "clipboard", "bu", "bu video", "şu", "bu videoyu"):
        if arg.lower() in ("pano", "panodaki", "clipboard"):
            return _clipboard()
        if STUDIO.video:
            return STUDIO.video
        clip = _clipboard()
        if clip.lower().startswith("http") or (clip and Path(clip.strip('"')).suffix.lower() in common.VIDEO_EXT):
            return clip
        return ""
    return arg


def _clipboard_is_video() -> bool:
    clip = _clipboard()
    return bool(clip) and (clip.lower().startswith("http") or Path(clip.strip('"')).suffix.lower() in common.VIDEO_EXT)


def _open_ui() -> None:
    if UI_OPEN:
        try:
            UI_OPEN()
        except Exception:  # noqa: BLE001
            pass


def _need_source() -> str:
    _open_ui()
    return ("Hangi videoyu kullanacağımı bilmiyorum. Studio penceresini açtım: videoyu oradan seç ya da YouTube "
            "linkini panoya kopyalayıp 'panodaki videoyu kullan' de.")


def studio_analyze(source: str = "", count: int = 0, **_) -> str:
    src = _source(source)
    if not src:
        return _need_source()
    _open_ui()
    return STUDIO.analyze_async(src, count=int(count) if count else None)


def studio_make(source: str = "", count: int = 0, **_) -> str:
    src = _source(source)
    if not src:
        return _need_source()
    _open_ui()
    return STUDIO.make_async(src, count=int(count) if count else None)


def studio_restore(source: str = "", topic: str = "", find: bool = False, get: str = "", **_) -> str:
    """Restorasyon/ASMR modu: konuşmasız işlem videosundan yerel (ücretsiz) kurgu + Shorts.
    find: örnek video olmadan serbest lisanslı klip ARA (indirmez); get: kullanıcı ONAYLADIKTAN sonra aday numaralarını indirip yap."""
    if get:
        _open_ui()
        return STUDIO.restore_fetch_async([int(x) for x in re.findall(r"\d+", str(get))])
    if find or (not source and not STUDIO.video and not _clipboard_is_video()):
        _open_ui()
        return STUDIO.restore_find_async(topic or None)
    src = _source(source)
    if not src:
        return _need_source()
    _open_ui()
    return STUDIO.restore_make_async(src, topic=(topic or None))


def studio_yt(topic: str = "", count: int = 0, get: str = "", **_) -> str:
    """Konu seç -> YouTube'da araştır -> güçlü anları bul -> 5 Shorts. Konu boşsa üç konu önerir."""
    from . import konu
    _open_ui()
    if get:
        return STUDIO.bes_fetch_async([int(x) for x in re.findall(r"\d+", str(get))])
    if not (topic or "").strip():
        return konu.suggest_text()
    return STUDIO.bes_run_async(topic, int(count) if count else konu.parse_count(topic))


def kanal_uret(topic: str = "", count: int = 0, channel: str = "", amac: str = "yayin", **_) -> str:
    """Aktif (ya da söylenen) kanal projesi için: tek video (günün videosu, zirve ortada) ya da count>1 ise Shorts grubu. İş o kanalın kimliğine bağlanır."""
    import proje
    cid = proje.active()
    if channel:
        p, err = proje.find(channel)
        if err:
            return err
        cid = p["id"]
    if not cid:
        return "Hangi kanal için? Önce YouTube kanalını bağlayalım."
    d = proje.get(cid)
    t = (topic or "").strip() or d.get("topic", "")
    if not t:
        from . import gunluk
        t = gunluk.infer_topic(d)                        # kanal aciklamasinda acikca yaziyorsa (GTA 6) sorma, projeye yaz
        if t:
            proje.update(cid, topic=t, topic_from="kanal açıklaması")
    if not t:
        return f"{d['title']} kanalının konusunu bilmiyorum. Kanalın konusu ne? (Cevabı yt_proje set ile kaydet, sonra tekrar kanal_uret çağır.)"
    if cid != proje.active():
        proje.switch(cid)
    from . import bul
    STUDIO.ui_mode = "bes"
    _open_ui()
    if int(count or 0) <= 1 and not bul.restoration_topic(t):
        STUDIO.opener = _open_ui
        import onay
        import yt_yayin
        if yt_yayin._DRAFT.search(yt_yayin._n(onay.recent(0.5))):          # kullanici 'taslak/onizle' dediyse model ne derse desin yayin amacli sayilmaz
            amac = "taslak"
        return STUDIO.daily_async(t, "taslak" if amac != "yayin" else "yayin")
    return STUDIO.bes_run_async(t, int(count) if count else 5)


def studio_yt_open(number: int = 0, **_) -> str:
    """Hazır Shorts önizlemesini (1-5) açar."""
    import proje
    if proje.active() != STUDIO.pid:
        STUDIO.restore_project()
    return STUDIO.bes_select(int(number or 0))


def studio_render(ids: str = "", **_) -> str:
    nums = [int(x) for x in re.findall(r"\d+", str(ids))] if ids else None
    return STUDIO.render_async(nums or None)


def studio_captions(enable: bool = True, style: str = "", **_) -> str:
    style = (style or "").strip().lower()
    opts = {"captions": bool(enable)}
    if style in ("vurgu", "klasik", "kutu"):
        opts["caption_style"] = style
    if STUDIO.analysis and STUDIO.results:      # hazir klipler varsa yeni ayarla yeniden olustur
        ids = [r["id"] for r in STUDIO.results]
        return STUDIO.render_async(ids, **opts)
    for k, v in opts.items():
        setattr(STUDIO.settings, k, v)
    return ("Altyazılar açık olacak." if enable else "Altyazılar kapalı olacak.") + " Sonraki Shorts'lara uygulanır."


def studio_settings(count: int = 0, min_sec: float = 0, max_sec: float = 0, language: str = "",
                    llm_mode: str = "", **_) -> str:
    s = STUDIO.settings
    changed = []
    if count:
        s.count = max(1, min(10, int(count)))
        changed.append(f"{s.count} Shorts")
    if min_sec:
        s.min_len = max(10.0, min(50.0, float(min_sec)))
        changed.append(f"en az {s.min_len:.0f} sn")
    if max_sec:
        s.max_len = max(s.min_len + 5, min(59.0, float(max_sec)))
        changed.append(f"en çok {s.max_len:.0f} sn")
    if language in ("tr", "en"):
        s.language = language
        changed.append("dil " + language)
    if llm_mode in ("auto", "local", "off"):
        s.llm_mode = "off" if llm_mode == "off" else "auto"      # yerel model yok: "local" da Gemini demek
        changed.append("yapay zekâ: " + llm_mode)
    return ("Ayarladım: " + ", ".join(changed) + ".") if changed else "Hangi ayarı değiştireyim?"


def studio_status(**_) -> str:
    return STUDIO.status_text()


def studio_cancel(**_) -> str:
    return STUDIO.cancel()


def studio_open(**_) -> str:
    if UI_OPEN:
        _open_ui()
        return "AI Shorts Studio penceresini açtım."
    return "Studio penceresi şu an açılamıyor."


def studio_open_folder(**_) -> str:
    folder = Path(STUDIO.folder) if STUDIO.folder and Path(STUDIO.folder).is_dir() else out_root()
    try:
        os.startfile(str(folder))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return "Klasörü açamadım."
    return "Shorts klasörünü açtım."


DECLARATIONS = [
    {"name": "studio_analyze",
     "description": ("AI Shorts Studio: videoyu (dosya yolu, YouTube linki ya da 'pano') analiz edip en dikkat çekici "
                     "anları bulur ve puanlar; Shorts üretmez. 'Bu video' için source boş bırak."),
     "parameters": {"type": "OBJECT", "properties": {
         "source": {"type": "STRING"}, "count": {"type": "INTEGER"}}}},
    {"name": "studio_make",
     "description": ("AI Shorts Studio: videoyu analiz edip en iyi bölümleri tam otomatik dikey Shorts'a çevirir "
                     "(altyazı, kadraj, başlık dahil). Masaüstü/shorts'a kaydeder, hiçbir şey yüklemez."),
     "parameters": {"type": "OBJECT", "properties": {
         "source": {"type": "STRING"}, "count": {"type": "INTEGER"}}}},
    {"name": "studio_restore",
     "description": ("Restorasyon/ASMR (konuşmasız işlem) videosundan yerel kurguyla Shorts; konuşmalı için studio_make. "
                     "Video yoksa find=true: serbest lisanslı klip arar (indirmez); get='1,2': kullanıcı onayladıysa o adayları indirip yapar."),
     "parameters": {"type": "OBJECT", "properties": {"source": {"type": "STRING"}, "topic": {"type": "STRING"},
                                                      "find": {"type": "BOOLEAN"}, "get": {"type": "STRING"}}}},
    {"name": "studio_yt",
     "description": ("'Shorts hazırlayalım' denince topic BOŞ çağır: üç konu önerir (sonucu sesli oku). Konu seçilince/verilince "
                     "topic ile çağır: YouTube'da araştırıp 5 Shorts üretir. get='1,2': kullanıcı onayladıysa CC BY referansı indirir."),
     "parameters": {"type": "OBJECT", "properties": {"topic": {"type": "STRING"}, "count": {"type": "INTEGER"}, "get": {"type": "STRING"}}}},
    {"name": "kanal_uret", "description": "'Bu kanala bugün yeni bir video üret', 'kanal için video/Shorts hazırla', 'X kanalına beş Shorts' denince. count verme: konuyu araştırır, "
     "en güçlü anı seçer, TEK video üretir; count yalnız kullanıcı sayı söylediyse. topic yalnız kullanıcı ayrıca konu söylediyse (konu kayıtlı, SORMA). "
     "amac=taslak yalnız 'taslak hazırla/önizlet' denince.",
     "parameters": {"type": "OBJECT", "properties": {"topic": {"type": "STRING"}, "count": {"type": "INTEGER"}, "channel": {"type": "STRING"},
                                                     "amac": {"type": "STRING", "enum": ["yayin", "taslak"]}}}},
    {"name": "studio_yt_open", "description": "Aktif kanalın hazır taslaklarından/Shorts'larından numaralı olanı (1-5) oynatır. Sıra sayısıyla istek BELİRSİZ DEĞİLDİR, sormadan çağır: 'üçüncüyü aç' -> number=3, 'beşinci', '3'ü göster'.",
     "parameters": {"type": "OBJECT", "properties": {"number": {"type": "INTEGER"}}}},
    {"name": "studio_render",
     "description": "Analiz edilmiş videodan seçilen (ids, örn. '1,3') ya da tüm bölümleri Shorts'a çevirir.",
     "parameters": {"type": "OBJECT", "properties": {"ids": {"type": "STRING"}}}},
    {"name": "studio_captions",
     "description": "Shorts altyazısını açar/kapatır ya da stilini değiştirir (vurgu, klasik, kutu).",
     "parameters": {"type": "OBJECT", "properties": {
         "enable": {"type": "BOOLEAN"}, "style": {"type": "STRING"}}}},
    {"name": "studio_settings",
     "description": "Studio ayarı: count, min_sec, max_sec (süre), language (tr/en), llm_mode (auto=Gemini / off).",
     "parameters": {"type": "OBJECT", "properties": {
         "count": {"type": "INTEGER"}, "min_sec": {"type": "NUMBER"}, "max_sec": {"type": "NUMBER"},
         "language": {"type": "STRING"}, "llm_mode": {"type": "STRING"}}}},
    {"name": "studio_status", "description": "Studio işinin durumunu söyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "studio_cancel", "description": "Çalışan Studio işini iptal eder.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "studio_open", "description": "AI Shorts Studio penceresini açar.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "studio_open_folder", "description": "Shorts klasörünü açar.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]

HANDLERS = {"kanal_uret": kanal_uret, "studio_yt": studio_yt, "studio_yt_open": studio_yt_open, "studio_restore": studio_restore, "studio_analyze": studio_analyze, "studio_make": studio_make, "studio_render": studio_render,
            "studio_captions": studio_captions, "studio_settings": studio_settings,
            "studio_status": studio_status, "studio_cancel": studio_cancel, "studio_open": studio_open,
            "studio_open_folder": studio_open_folder}

try:                                                  # acilis: aktif kanal projesi ve kayitli taslaklari geri gelir
    STUDIO.restore_project()
except Exception:  # noqa: BLE001
    common.log.exception("kanal projesi geri yuklenemedi")
