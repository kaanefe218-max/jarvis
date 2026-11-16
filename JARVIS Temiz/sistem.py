"""Sistem bilgisi ve medya kontrolu (Windows).

Required Notice: Copyright Alp Ünlü (https://github.com/alpunlu12-commits/jarvis)
Required Notice: İlk mimari FatihMakes'in projesine dayanır, izniyle (https://github.com/FatihMakes)

Bu dosya JARVIS V3'un actions/sys_info.py ve actions/media.py dosyalarindaki fikirleri bu surume uyarlar
(PolyForm Noncommercial 1.0.0). Medya tuslari Windows'un kendi tus olaylari ile gonderilir; hicbir veri
disariya gitmez.
"""
from __future__ import annotations

import ctypes
import logging

log = logging.getLogger("jarvis.sistem")

# Windows sanal tus kodlari
VK = {
    "oynat": 0xB3,      # VK_MEDIA_PLAY_PAUSE
    "durdur": 0xB3,
    "sonraki": 0xB0,    # VK_MEDIA_NEXT_TRACK
    "onceki": 0xB1,     # VK_MEDIA_PREV_TRACK
    "ses_ac": 0xAF,     # VK_VOLUME_UP
    "ses_kis": 0xAE,    # VK_VOLUME_DOWN
    "sessiz": 0xAD,     # VK_VOLUME_MUTE
}
KEYEVENTF_KEYUP = 0x0002


def _press(vk: int) -> None:
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def sys_info(**_) -> str:
    try:
        import psutil
    except ImportError:
        return "Sistem bilgisi için gerekli kütüphane yok."
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage("C:\\")
    parts = [f"İşlemci yüzde {cpu:.0f}", f"bellek yüzde {ram.percent:.0f}",
             f"disk yüzde {disk.percent:.0f}"]
    batt = psutil.sensors_battery()
    if batt is not None:
        durum = "şarjda" if batt.power_plugged else "pilde"
        parts.append(f"pil yüzde {batt.percent:.0f}, {durum}")
    return "Sistem durumu: " + ", ".join(parts) + "."


def control_media(action: str = "oynat", **_) -> str:
    key = (action or "").strip().lower()
    if key not in VK:
        return "Bu medya komutunu tanımıyorum. Oynat, durdur, sonraki, önceki, ses aç, ses kıs ya da sessiz de."
    try:
        _press(VK[key])
    except Exception as exc:  # noqa: BLE001
        log.warning("medya tusu gonderilemedi: %s", exc)
        return "Medya komutu gönderilemedi."
    return {"oynat": "Oynatıldı.", "durdur": "Duraklatıldı.", "sonraki": "Sonraki parçaya geçtim.",
            "onceki": "Önceki parçaya döndüm.", "ses_ac": "Sesi açtım.", "ses_kis": "Sesi kıstım.",
            "sessiz": "Sessize aldım."}[key]


DECLARATIONS = [
    {"name": "sys_info", "description": "Bilgisayarın işlemci, bellek, disk ve pil durumunu sesli söyler.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "control_media", "description": ("Müziği/videoyu kontrol eder: oynat, durdur, sonraki, önceki, "
                                              "ses aç, ses kıs, sessiz."),
     "parameters": {"type": "OBJECT", "properties": {
         "action": {"type": "STRING", "description": "oynat, durdur, sonraki, onceki, ses_ac, ses_kis, sessiz"}},
         "required": ["action"]}},
]

HANDLERS = {"sys_info": sys_info, "control_media": control_media}
