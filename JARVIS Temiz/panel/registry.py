"""Modul kaydi: sira, kimlik, baslik, ikon. Bir modul dosyasi yuklenemezse (hata) yerine 'hata' modulu konur."""
from __future__ import annotations

import importlib
import logging

from .base import Module

log = logging.getLogger("jarvis.panel")

# (dosya, sinif, kimlik, baslik, ikon)
MODULES = [
    ("m_home", "HomeModule", "home", "Ana Sayfa", "⌂"),
    ("m_chat", "ChatModule", "chat", "Gemini Sohbet", "💬"),
    ("m_memory", "MemoryModule", "memory", "Hafıza Yönetimi", "🧠"),
    ("m_pc", "PcModule", "pc", "Bilgisayar Kontrolü", "🖥"),
    ("m_screen", "ScreenModule", "screen", "Ekran Analizi", "👁"),
    ("m_research", "ResearchModule", "research", "İnternet Araştırması", "🔎"),
    ("m_tasks", "TasksModule", "tasks", "Otonom Görevler", "⚙"),
    ("m_shorts", "ShortsModule", "shorts", "YouTube Shorts Stüdyosu", "🎬"),
    ("m_crypto", "CryptoModule", "crypto", "Kripto Analizi", "₿"),
    ("m_reminders", "RemindersModule", "reminders", "Hatırlatıcılar", "⏰"),
    ("m_system", "SystemModule", "system", "Sistem Performansı", "📈"),
    ("m_api", "ApiModule", "apis", "API Anahtarları", "🔑"),
    ("m_settings", "SettingsModule", "settings", "Ayarlar", "🛠"),
    ("m_modules", "ModuleManager", "modules", "Modül Yöneticisi", "🧩"),
    ("m_openjarvis", "OpenJarvisModule", "openjarvis", "OpenJarvis Uyumluluğu", "🧬"),
]


def _failed(mid: str, title: str, icon: str, error: str) -> type:
    class Failed(Module):
        ID, TITLE, ICON = mid, title, icon
        AVAILABLE = False
        NA_REASON = "Modül yüklenemedi"
        DESC = error

        def status(self):
            return ("err", "Yüklenemedi")

    Failed.__name__ = f"Failed_{mid}"
    return Failed


def load_classes(only: list[str] | None = None) -> list[type]:
    out = []
    for fname, cname, mid, title, icon in MODULES:
        if only is not None and mid not in only:
            continue
        try:
            mod = importlib.import_module(f"panel.{fname}")
            out.append(getattr(mod, cname))
        except Exception as exc:  # noqa: BLE001
            log.exception("panel modulu yuklenemedi: %s", fname)
            out.append(_failed(mid, title, icon, f"{type(exc).__name__}: {str(exc)[:160]}"))
    return out
