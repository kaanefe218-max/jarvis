"""Ortak arayüz durumu: JARVIS'in GERÇEK durumundan (Core olayları, hoparlör/mikrofon seviyesi, kamera, Neural görevleri,
açılış tanılaması) ana ekrana giden tek sözlük. Animasyonlar zamanlayıcıya değil buradaki değerlere bağlıdır.

Saf fonksiyonlar (`core_state`, `Progress`) testle sınanır; `Builder` App'in tk iş parçacığında her karede çağrılır,
ağ/disk işi yapmaz (sistem ölçümü ve hava arka plandaki iş parçacığında, önbellekli).
"""
from __future__ import annotations

import threading
import time
from typing import Optional

ERROR_STATUS = {"HATA", "ANAHTAR GEÇERSİZ", "KOTA DOLDU", "BAĞLANTI KOPTU", "MİKROFON YOK"}
REPAIR_STATUS = {"YENİDEN BAĞLANIYOR"}
DEEP_MODES = {"DEEP", "MULTI", "EVOLUTION"}
ACTIVE = {"kuyrukta", "calisiyor", "bekliyor"}
DONE = {"tamamlandi", "basarisiz", "iptal"}

TEXT = {"dinleme": "Dinliyorum", "dusunme": "Düşünüyorum", "derin": "Derin düşünüyorum", "gorev": "Görev yürütülüyor",
        "kamera": "Kamerayı inceliyorum", "ekran": "Ekranı inceliyorum", "onarim": "Bağlantı yeniden kuruluyor"}
ERROR_TEXT = {"HATA": "Bir hata oluştu", "ANAHTAR GEÇERSİZ": "API anahtarı geçersiz", "KOTA DOLDU": "Gemini kotası doldu",
              "BAĞLANTI KOPTU": "Bağlantı koptu", "MİKROFON YOK": "Mikrofon bulunamadı"}


def core_state(status: str, *, speaking: bool, mic: float, muted: bool, camera: bool, screen: bool,
               tasks: list, sleeping: bool, connected_once: bool) -> str:
    """Çekirdeğin 13 durumundan biri. 'basari' ve 'uyanma' olaydır (ayrıca gönderilir), burada üretilmez."""
    if sleeping:
        return "uyku"
    if status in ERROR_STATUS:
        return "hata"
    if status in REPAIR_STATUS or (status == "BAĞLANIYOR" and connected_once):
        return "onarim"
    if screen:
        return "ekran"
    if speaking or status == "KONUŞUYOR":
        return "konusma"
    running = [t for t in tasks if t.get("state") in ACTIVE]
    if status == "DÜŞÜNÜYOR":
        return "derin" if any(t.get("v9") in DEEP_MODES for t in running) else "dusunme"
    if camera:
        return "kamera"
    if not muted and mic > 0.12:
        return "dinleme"
    if running:
        return "gorev"
    return "bekleme"


class Progress:
    """Halka ilerlemesi (Pure Ring Progress). Toplu iş: ilk görev başladığından tümü bitene kadar katılan görevler.
    Biten görev 1 sayılır (başka biri bitince diğerlerinin ilerlemesi sıfırlanmaz). Hiçbir görev gerçek ilerleme
    bildirmiyorsa değer None = belirsiz (halkada yalnız hareketli ışık; sahte yüzde yok)."""

    def __init__(self) -> None:
        self.batch: dict = {}          # id -> son ilerleme (0-1)
        self.done_ok: set = set()
        self.done_bad: set = set()

    def update(self, tasks: list) -> tuple[Optional[dict], Optional[str]]:
        """(halka durumu ya da None, olay: 'basari' | 'hata' | None)."""
        by_id = {t["id"]: t for t in tasks if t.get("id")}
        for tid, t in by_id.items():
            if t.get("state") in ACTIVE and tid not in self.batch:
                self.batch[tid] = 0.0
        if not self.batch:
            return None, None
        known = False
        for tid in list(self.batch):
            t = by_id.get(tid)
            if t is None:                         # listeden düştü (eski görev): tamamlanmış say
                self.done_ok.add(tid)
                self.batch[tid] = 1.0
                continue
            st = t.get("state")
            if st == "tamamlandi":
                self.done_ok.add(tid)
                self.batch[tid] = 1.0
            elif st in DONE:
                self.done_bad.add(tid)
                self.batch[tid] = 1.0
            else:
                p = float(t.get("progress") or 0.0)
                self.batch[tid] = max(0.0, min(0.999, p))
                if p > 0:
                    known = True
        active = [tid for tid, t in by_id.items() if tid in self.batch and t.get("state") in ACTIVE]
        if not active:                            # toplu iş bitti
            ev = "basari" if self.done_ok - self.done_bad else "hata"     # en az bir görev gerçekten tamamlandı
            n = len(self.batch)
            self.batch.clear()
            self.done_ok.clear()
            self.done_bad.clear()
            return {"deger": 1.0, "belirsiz": False, "sayi": n, "aktif": 0}, ev
        if not known and not (self.done_ok or self.done_bad):
            value = None
        else:
            value = sum(self.batch.values()) / len(self.batch)
        return {"deger": value, "belirsiz": value is None, "sayi": len(self.batch), "aktif": len(active)}, None


class Metrics:
    """CPU/RAM/disk/pil ve hava: arka planda, ana iş parçacığını bekletmeden."""

    def __init__(self, loc_fn=None) -> None:
        self.sys = {"cpu": None, "ram": None, "disk": None, "pil": None, "sarj": False}
        self.hava: Optional[dict] = None
        self._loc_fn = loc_fn
        self._stop = threading.Event()
        self._t: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._t is None:
            self._t = threading.Thread(target=self._loop, daemon=True, name="genesis-olcum")
            self._t.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        import os
        try:
            import psutil
        except Exception:  # noqa: BLE001
            psutil = None
        last_w = 0.0
        if psutil is not None:
            psutil.cpu_percent(None)
        while not self._stop.is_set():
            if psutil is not None:
                try:
                    bat = psutil.sensors_battery()
                    self.sys = {"cpu": round(psutil.cpu_percent(None)), "ram": round(psutil.virtual_memory().percent),
                                "disk": round(psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").percent),
                                "pil": None if bat is None else round(bat.percent),
                                "sarj": bool(bat and bat.power_plugged)}
                except Exception:  # noqa: BLE001
                    pass
            if time.time() - last_w > 900 and not os.environ.get("JARVIS_NO_WEATHER"):
                last_w = time.time()
                try:
                    loc = self._loc_fn() if self._loc_fn else None
                    if loc:
                        import hava
                        cur = hava.current(loc[0], loc[1])
                        if cur:
                            self.hava = {"derece": cur[0], "tur": cur[1], "sehir": loc[2] or ""}
                        else:
                            last_w -= 600                 # alınamadı: 5 dk sonra yeniden dene
                except Exception:  # noqa: BLE001
                    last_w -= 600
            self._stop.wait(2.0)


class Builder:
    """App'ten her karede anlık durum üretir (yalnız bellekteki değerler)."""

    def __init__(self) -> None:
        self.progress = Progress()
        self.amp = 0.0
        self.mic = 0.0
        self._listen_until = 0.0
        self._listen_hits = 0
        self.connected_once = False
        self.screen_until = 0.0
        self.sleeping = False
        self.focus = False
        self.last_state = "bekleme"

    def tasks_of(self, engine) -> list:
        if engine is None:
            return []
        try:
            out = []
            for t in list(engine.tasks.values()):
                if t.state in ACTIVE or (t.ended and time.time() - t.ended < 30):
                    cur = next((s for s in t.steps if s.state == "calisiyor"), None)
                    out.append({"id": t.id, "title": t.title, "state": t.state, "progress": t.progress, "v9": t.v9,
                                "origin": t.origin, "adim": cur.title if cur else "", "not": t.note or t.paused_reason})
            return out
        except Exception:  # noqa: BLE001
            return []

    def build(self, app, engine=None) -> tuple[dict, list]:
        """(durum, tek seferlik olaylar)."""
        core = app.core
        sp = getattr(core, "speaker", None)
        speaking = bool(sp is not None and sp.busy())
        raw_amp = min(1.0, (sp.level / 2600.0)) if (sp is not None and speaking) else 0.0
        self.amp += (raw_amp - self.amp) * (0.55 if raw_amp > self.amp else 0.22)
        raw_mic = 0.0 if core.muted else min(1.0, core.mic_level / 3000.0)
        self.mic += (raw_mic - self.mic) * 0.35
        now = time.monotonic()
        if raw_mic > 0.30:          # ≈ RMS 900: oda gürültüsü (ölçülen tepe ~1550 konuşmasız ama kısa) "dinleme" sayılmasın
            self._listen_hits += 1
            if self._listen_hits >= 3:      # ardışık 3 kare (~0,1 sn): tek darbe/tık dinleme değildir
                self._listen_until = now + 1.0
        else:
            self._listen_hits = 0
        status = app.status
        if status == "DİNLİYOR":
            self.connected_once = True
        tasks = self.tasks_of(engine)
        cam = bool(getattr(core.camera, "on", False))
        state = core_state(status, speaking=speaking, mic=1.0 if now < self._listen_until else 0.0, muted=core.muted,
                           camera=cam, screen=now < self.screen_until, tasks=tasks, sleeping=self.sleeping,
                           connected_once=self.connected_once)
        events = []
        ring, ev = self.progress.update(tasks)
        if ev:
            events.append({"tur": ev})
        if state == "hata" and self.last_state != "hata":
            events.append({"tur": "hata_basladi"})
        self.last_state = state
        text = ERROR_TEXT.get(status) if state == "hata" else TEXT.get(state, "")
        if core.muted and state not in ("hata", "uyku"):
            text = "Mikrofon kapalı"
        d = {"cekirdek": state, "ses": round(self.amp, 3), "mik": round(self.mic, 3), "yazi": text or "",
             "mikrofon": not core.muted, "kamera": cam, "odak": self.focus, "halka": ring,
             "gorevler": [t for t in tasks if t["state"] in ACTIVE][:8]}
        return d, events
