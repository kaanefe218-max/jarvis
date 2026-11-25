"""Kulak bekcisi. Bazen Gemini oturumu baglanir, selam verir ama mikrofonu HIC duymaz (2026-11-25'te gozlendi; hata da gelmez).
jarvis.py'deki bekci yalniz duyulan soze cevap gelmezse devreye girer. Burasi: yuksek sesle konusuldu ama oturum acildigindan beri tek
kelime yazi gelmediyse oturumu yeniletir. Ses icerigine dokunmaz, yalniz seviye sayisina bakar."""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("jarvis")
LOUD = 900          # ham mikrofon rms; gercek konusma ~1300-3000
SPEECH = 1.0        # en az bu kadar toplam yuksek ses (sn)
WAIT = 6.0          # sustuktan sonra yazi icin taninan sure
GAP = 45.0          # iki yenileme arasi en az
MAX_RENEW = 3       # duyulana kadar en cok


class Kulak:
    def __init__(self):
        self.s = None
        self.ok = False
        self.loud = 0.0
        self.last_loud = self.last_t = 0.0
        self.renewed, self.renew_t = 0, -1e9
        self.peak = 0.0

    def heard(self) -> None:
        self.ok, self.loud, self.renewed = True, 0.0, 0

    def step(self, now: float, level: float, busy: bool, muted: bool, session) -> bool:
        """~0,1 sn'de bir. True: oturum yenilenmeli."""
        dt, self.last_t = min(0.3, max(0.0, now - self.last_t)), now
        if session is not self.s:
            self.s, self.ok, self.loud, self.peak = session, False, 0.0, 0.0
        if session is None or self.ok or muted or busy:
            return False
        self.peak = max(self.peak, level)
        if level >= LOUD:
            if now - self.last_loud > 20:
                self.loud = 0.0                      # eski tek tuk sesler birikmesin
            self.loud += dt
            self.last_loud = now
            return False
        if self.loud >= SPEECH and now - self.last_loud >= WAIT and now - self.renew_t >= GAP and self.renewed < MAX_RENEW:
            self.loud, self.renew_t = 0.0, now
            self.renewed += 1
            return True
        return False


def watch(core) -> threading.Thread:
    def work():
        n, shown = 0, None
        while not core.stop_flag.is_set():
            time.sleep(0.1)
            try:
                sp, k = core.speaker, core.kulak
                ses = core.session
                if k.step(time.monotonic(), core.mic_level, bool(sp and sp.busy()), core.muted, ses):
                    log.info("kulak: konusma var (en yuksek %.0f) ama oturum duymuyor; yenileniyor (%d)", k.peak, k.renewed)
                    core.emit("text", ("sys", "Seni duyamadım, bağlantıyı yeniliyorum. Birazdan tekrar söyle."))
                    core.renew_request = True
                n += 1
                if ses is not None and not k.ok and n % 200 == 0 and shown != (id(ses), int(k.peak)):
                    shown = (id(ses), int(k.peak))
                    log.info("kulak: henuz kullanici duyulmadi; mikrofon en yuksek %.0f, kapali=%s", k.peak, core.muted)
            except Exception:  # noqa: BLE001
                log.exception("kulak bekcisi")
                time.sleep(5)
    t = threading.Thread(target=work, daemon=True, name="kulak")
    t.start()
    return t
