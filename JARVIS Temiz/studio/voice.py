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
        s.llm_mode = llm_mode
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
     "description": ("AI Shorts Studio: bir videoyu (yerel dosya, YouTube linki ya da panodaki link) baştan sona "
                     "analiz edip konuşma, ses tonu ve görüntüye göre en dikkat çekici (komik, heyecanlı, "
                     "şaşırtıcı, duygusal) anları bulur ve 100 üzerinden puanlar. Shorts üretmez; kullanıcı "
                     "'en dikkat çekici anları bul', 'en iyi bölümleri seç' dediğinde kullan. 'bu video' denirse "
                     "source boş bırak. Uzun videolarda birkaç dakika sürer, arka planda çalışır."),
     "parameters": {"type": "OBJECT", "properties": {
         "source": {"type": "STRING", "description": "Dosya yolu, YouTube linki ya da 'pano'. Boşsa Studio'daki video."},
         "count": {"type": "INTEGER", "description": "Kaç an bulunsun (1-10, varsayılan 5)"}}}},
    {"name": "studio_make",
     "description": ("AI Shorts Studio: videoyu analiz edip en iyi bölümleri tam otomatik dikey Shorts'a çevirir "
                     "(yüz takipli kadraj, akıllı zoom, sessizlik kırpma, kelime senkron altyazı, ses dengeleme, "
                     "başlık/açıklama/hashtag). 'bu videodan 5 tane Shorts hazırla', 'videoları hazırla ve "
                     "klasöre kaydet' gibi isteklerde kullan. Sonuç Masaüstü\\shorts klasörüne kaydedilir. "
                     "Hiçbir şey yüklenmez. Sadece kullanıcının hakkı olan videolar için."),
     "parameters": {"type": "OBJECT", "properties": {
         "source": {"type": "STRING", "description": "Dosya yolu, YouTube linki ya da 'pano'. Boşsa Studio'daki video."},
         "count": {"type": "INTEGER", "description": "Kaç Shorts (1-10, varsayılan 5)"}}}},
    {"name": "studio_render",
     "description": ("Daha önce analiz edilmiş videodan seçilen (ya da hepsini) bölümleri Shorts'a çevirir. "
                     "'şu bölümleri hazırla' gibi isteklerde kullan."),
     "parameters": {"type": "OBJECT", "properties": {
         "ids": {"type": "STRING", "description": "Bölüm numaraları, örn. '1,3'. Boşsa hepsi."}}}},
    {"name": "studio_captions",
     "description": ("Shorts altyazılarını açar/kapatır ya da stilini değiştirir (vurgu, klasik, kutu). "
                     "Hazır klipler varsa yeni altyazıyla yeniden oluşturur. 'altyazıları ekle' için kullan."),
     "parameters": {"type": "OBJECT", "properties": {
         "enable": {"type": "BOOLEAN"}, "style": {"type": "STRING", "description": "vurgu, klasik ya da kutu"}}}},
    {"name": "studio_settings",
     "description": "Studio ayarları: kaç Shorts, Shorts uzunluğu (saniye), dil (tr/en), yapay zekâ modu (auto/local/off).",
     "parameters": {"type": "OBJECT", "properties": {
         "count": {"type": "INTEGER"}, "min_sec": {"type": "NUMBER"}, "max_sec": {"type": "NUMBER"},
         "language": {"type": "STRING"}, "llm_mode": {"type": "STRING"}}}},
    {"name": "studio_status", "description": "AI Shorts Studio işinin durumunu söyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "studio_cancel", "description": "Çalışan Studio işini iptal eder.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "studio_open", "description": "AI Shorts Studio penceresini açar (video seçme, önizleme, altyazı düzenleme).",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "studio_open_folder", "description": "Hazırlanan Shorts videolarının klasörünü açar.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]

HANDLERS = {"studio_analyze": studio_analyze, "studio_make": studio_make, "studio_render": studio_render,
            "studio_captions": studio_captions, "studio_settings": studio_settings,
            "studio_status": studio_status, "studio_cancel": studio_cancel, "studio_open": studio_open,
            "studio_open_folder": studio_open_folder}
