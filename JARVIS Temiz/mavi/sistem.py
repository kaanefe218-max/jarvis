"""Sol göstergeler (CPU, RAM, disk, pil) ve sağ bilgi alanı (gerçek hava, şehir): arka plan örnekleyici.

* Ölçümler psutil'den; okunamayan değer `None` (arayüz çizmez, uydurma yok).
* Hava `hava.current` (wttr.in; 15 dk önbellek) + `konum.get_location`. Alınamazsa hava `None`; arayüz bölümü boş bırakır.
* Arka plan ve uyku modunda aralık uzar (kaynak tüketimi azalsın): `yavas(True)`.
* Testlerde `JARVIS_NO_WEATHER=1` ağ çağrısını kapatır.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable, Optional

log = logging.getLogger("jarvis.mavi.sistem")


def olc() -> dict:
    """Anlık sistem ölçümü. Her alan 0-100 ya da None."""
    out = {"cpu": None, "ram": None, "disk": None, "pil": None, "sarj": False}
    try:
        import psutil
        out["cpu"] = round(float(psutil.cpu_percent(interval=None)), 1)
        out["ram"] = round(float(psutil.virtual_memory().percent), 1)
        try:
            anchor = os.path.abspath(os.sep)
            out["disk"] = round(float(psutil.disk_usage(anchor).percent), 1)
        except Exception:  # noqa: BLE001
            pass
        try:
            b = psutil.sensors_battery()
            if b is not None:
                out["pil"] = round(float(b.percent), 1)
                out["sarj"] = bool(b.power_plugged)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        log.debug("psutil ölçümü başarısız", exc_info=True)
    return out


def hava_oku() -> Optional[dict]:
    """{'derece': int, 'tur': 'clear|partly|cloud|fog|rain|snow|storm', 'sehir': str} ya da None."""
    if os.environ.get("JARVIS_NO_WEATHER"):
        return None
    try:
        import hava
        import konum
        loc = konum.get_location()
        if not loc:
            return None
        cur = hava.current(loc[0], loc[1])
        if not cur:
            return None
        return {"derece": int(cur[0]), "tur": str(cur[1]), "sehir": str(loc[2] or "")}
    except Exception:  # noqa: BLE001
        log.debug("hava okunamadı", exc_info=True)
        return None


class Ornekleyici:
    def __init__(self, push: Callable[[dict], None], hava_fn: Callable[[], Optional[dict]] = hava_oku,
                 olc_fn: Callable[[], dict] = olc, aralik: float = 2.0) -> None:
        self.push, self.hava_fn, self.olc_fn = push, hava_fn, olc_fn
        self.aralik = aralik
        self._slow = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._hava_t = 0.0

    def yavas(self, on: bool) -> None:
        self._slow = bool(on)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="mavi-sistem")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def adim(self) -> None:
        """Tek örnekleme (testler doğrudan çağırır)."""
        self.push({"sistem": self.olc_fn()})
        if time.time() - self._hava_t > 900:
            self._hava_t = time.time()
            w = self.hava_fn()
            if w is not None:
                self.push({"hava": w, "konum": w.get("sehir", "")})

    def _run(self) -> None:
        try:
            import psutil
            psutil.cpu_percent(interval=None)          # ilk çağrı 0 döner; ısıt
        except Exception:  # noqa: BLE001
            pass
        while not self._stop.wait(self.aralik * (4 if self._slow else 1)):
            try:
                self.adim()
            except Exception:  # noqa: BLE001
                log.debug("örnekleme hatası", exc_info=True)
