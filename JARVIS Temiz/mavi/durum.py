"""Ortak arayüz durumu (tek kaynak): JARVIS olayları → çekirdeğin 13 gerçek durumu + halka + paneller.

Animasyonlar rastgele zamanlayıcılara DEĞİL, bu modüle gelen gerçek olaylara bağlıdır:
* Gemini durum metni (DİNLİYOR / KONUŞUYOR / DÜŞÜNÜYOR / BAĞLANIYOR / HATA ...) `feed("status", ...)`
* Gerçek ses genliği (mikrofon, hoparlör) `levels(mic, voice)`
* Araç çağrıları (ekran analizi, kamera...) ve Neural görevleri → `Ring` + `deep` durumu
* Uyku/uyanma/kapanış komutları

`State` iş parçacığı güvenlidir; aboneler (SSE istemcileri) kuyruk alır. Hiçbir yerde ağ/disk/GUI çağrısı yapmaz (test edilebilir).
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Optional

from . import halka

STATES = ("idle", "listening", "speaking", "thinking", "deep", "task", "camera", "screen", "error", "repair",
          "success", "sleep", "waking")
LABEL = {"idle": "Hazır", "listening": "Dinliyorum", "speaking": "Konuşuyor", "thinking": "Düşünüyor",
         "deep": "Derin düşünüyor", "task": "Görev yürütülüyor", "camera": "Kamera analizi", "screen": "Ekran analizi",
         "error": "Hata", "repair": "Onarılıyor", "success": "Tamamlandı", "sleep": "Uyku", "waking": "Uyanıyor"}

# Gemini Live durum metni → ham durum
_STATUS = {"DİNLİYOR": "idle", "KONUŞUYOR": "speaking", "DÜŞÜNÜYOR": "thinking",
           "BAĞLANIYOR": "repair", "YENİDEN BAĞLANIYOR": "repair", "BAĞLANTI KOPTU": "repair", "BAŞLIYOR": "repair",
           "HATA": "error", "ANAHTAR GEÇERSİZ": "error", "KOTA DOLDU": "error", "MİKROFON YOK": "error"}
# durum önceliği: yüksek olan gösterilir (uyku her şeyi, hata çoğunu bastırır)
_PRIO = {"sleep": 100, "waking": 95, "error": 90, "success": 85, "speaking": 80, "repair": 75, "deep": 70, "screen": 65,
         "camera": 60, "task": 55, "thinking": 50, "listening": 30, "idle": 0}
SCREEN_TOOLS = {"screen_look", "pc_screenshot", "ekran_bak"}
LISTEN_HOLD = 1.0           # dinliyor durumu kısa titremelere karşı bu kadar tutulur
SUCCESS_HOLD = 1.6
LINE_TTL = 12.0             # konuşma satırı sunucuda bu kadar sonra silinir (arayüz kendi solmasını yapar)


class State:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subs: list["queue.Queue[dict]"] = []
        self.ring = halka.Ring(on_change=self._on_ring)
        self.data: dict = {
            "durum": "idle", "etiket": LABEL["idle"], "metin": "", "ham_durum": "BAŞLIYOR",
            "mik_sessiz": False, "kamera": False, "uyku": False, "odak": False, "kapanis": False,
            "model": "", "bagli": False, "acilis": "bekliyor", "tanilama": None,
            "sistem": {}, "hava": None, "konum": "", "ayar": {}, "paneller": {}, "satirlar": [],
            "derin": False, "hata": "", "halka": self.ring.snapshot(), "gorev_sayisi": 0,
        }
        self._flags: dict = {"status": "idle", "speaking": False, "screen_until": 0.0, "success_until": 0.0,
                             "listen_until": 0.0, "deep_tasks": set(), "error": "", "waking_until": 0.0}
        self._lv = {"mic": 0.0, "voice": 0.0}
        self._lv_sent = 0.0
        self.version = 0

    # ------------------------------------------------------------------ abonelik
    def subscribe(self) -> "queue.Queue[dict]":
        q: "queue.Queue[dict]" = queue.Queue(maxsize=2000)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, ev: dict) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:                       # yavaş istemci: eski olay atılır, yenisi girer
                try:
                    q.get_nowait()
                    q.put_nowait(ev)
                except (queue.Empty, queue.Full):
                    pass

    def snapshot(self) -> dict:
        with self._lock:
            self._expire_lines()
            d = dict(self.data)
            d["halka"] = self.ring.snapshot()
            d["seviye"] = dict(self._lv)
            d["surum"] = self.version
            return d

    def set(self, **kw) -> None:
        """Alanları günceller; yalnız değişenler yayınlanır."""
        changed = {}
        with self._lock:
            for k, v in kw.items():
                if self.data.get(k) != v:
                    self.data[k] = v
                    changed[k] = v
            if changed:
                self.version += 1
        if changed:
            self.publish({"t": "durum", "d": changed})

    # ------------------------------------------------------------------ ham durumdan çekirdek durumu
    def _resolve(self, now: Optional[float] = None) -> str:
        now = time.monotonic() if now is None else now
        f, d = self._flags, self.data
        cands = []
        if d["uyku"]:
            return "sleep"
        if now < f["waking_until"]:
            return "waking"
        base = f["status"]
        if base == "listening" and now >= f["listen_until"]:
            base = "idle"
        cands.append(base)
        if f["error"]:
            cands.append("error")
        if now < f["success_until"]:
            cands.append("success")
        if now < f["screen_until"]:
            cands.append("screen")
        if f["deep_tasks"]:
            cands.append("deep")
        if self.ring.snapshot()["aktif"]:
            cands.append("task")
        if d["kamera"]:
            cands.append("camera")
        return max(cands, key=lambda s: _PRIO[s])

    def refresh(self) -> str:
        """Zamana bağlı geçişleri (dinleme tutma, başarı süresi, uyanma) uygular; ana döngü ~10 Hz çağırır."""
        s = self._resolve()
        self.set(durum=s, etiket=LABEL[s])
        return s

    # ------------------------------------------------------------------ JARVIS olayları
    def feed(self, kind: str, value=None) -> None:
        """`jarvis.App` olay kuyruğundaki her olayı buraya da iletir (davranışı değişmez)."""
        if kind == "status":
            st = str(value)
            raw = _STATUS.get(st, "idle")
            with self._lock:
                self._flags["status"] = raw
                self._flags["speaking"] = raw == "speaking"
                if raw == "error":
                    self._flags["error"] = st
                elif raw in ("idle", "speaking", "thinking"):
                    self._flags["error"] = ""
            self.set(ham_durum=st, hata=st if raw == "error" else "", bagli=raw != "repair" and raw != "error")
        elif kind == "text":
            who, txt = value
            self.add_line(who, txt)
        elif kind == "turn_end":
            self.publish({"t": "tur_sonu"})
        elif kind == "model":
            self.set(model=str(value))
        elif kind == "fatal":
            with self._lock:
                self._flags["error"] = "HATA"
            self.set(hata=str(value)[:120])
        self.refresh()

    def levels(self, mic: float, voice: float) -> None:
        """Gerçek mikrofon ve hoparlör genliği (0-1). ~20 Hz'e sınırlanır; mikrofon belirgin eşiği geçerse 'dinliyor'."""
        mic, voice = max(0.0, min(1.0, mic)), max(0.0, min(1.0, voice))
        now = time.monotonic()
        with self._lock:
            self._lv = {"mic": mic, "voice": voice}
            if mic > 0.12 and self._flags["status"] == "idle" and not self.data["mik_sessiz"]:
                self._flags["status"] = "listening"
                self._flags["listen_until"] = now + LISTEN_HOLD
            elif mic > 0.12 and self._flags["status"] == "listening":
                self._flags["listen_until"] = now + LISTEN_HOLD
            send = now - self._lv_sent >= 0.05
            if send:
                self._lv_sent = now
        if send:
            self.publish({"t": "seviye", "mic": round(mic, 3), "voice": round(voice, 3)})
        self.refresh()

    def add_line(self, who: str, text: str) -> None:
        """Geçici konuşma satırı (sys/user/jarvis). Aynı konuşmacının parçaları birleşir; arayüz birkaç sn sonra siler."""
        if not text:
            return
        now = time.time()
        with self._lock:
            lines = self.data["satirlar"]
            if lines and lines[-1]["kim"] == who and who in ("user", "jarvis") and now - lines[-1]["t"] < 6:
                lines[-1]["metin"] = (lines[-1]["metin"] + text)[-400:]
                lines[-1]["t"] = now
            else:
                lines.append({"kim": who, "metin": str(text)[:400], "t": now})
            del lines[:-4]
            payload = [dict(x) for x in lines]
        self.publish({"t": "satir", "satirlar": payload})

    def _expire_lines(self) -> None:
        now = time.time()
        self.data["satirlar"] = [x for x in self.data["satirlar"] if now - x["t"] < LINE_TTL]

    # ------------------------------------------------------------------ araç ve görev olayları
    def tool_event(self, name: str, phase: str) -> None:
        """Gemini Live araç çağrısı (router.OBSERVERS): ekran analizi gibi araçlar özel çekirdek durumu üretir."""
        if name in SCREEN_TOOLS and phase == "start":
            with self._lock:
                self._flags["screen_until"] = time.monotonic() + 6.0
        elif name in SCREEN_TOOLS and phase in ("end", "error"):
            with self._lock:
                self._flags["screen_until"] = time.monotonic() + 0.4
        self.refresh()

    def set_deep(self, task_id: str, on: bool) -> None:
        """Derin düşünme: Neural motorunun DEEP/EVOLUTION/MULTI modundaki çalışan görevleri."""
        with self._lock:
            (self._flags["deep_tasks"].add if on else self._flags["deep_tasks"].discard)(task_id)
            self.data["derin"] = bool(self._flags["deep_tasks"])
        self.refresh()

    def _on_ring(self, snap: dict) -> None:
        with self._lock:
            ended_ok = snap["aktif"] == 0 and snap["tamam_seq"] != self.data["halka"].get("tamam_seq") and snap["tamam_ok"]
            self.data["halka"] = snap
            if ended_ok:
                self._flags["success_until"] = time.monotonic() + SUCCESS_HOLD
        self.publish({"t": "halka", "d": snap})
        self.set(gorev_sayisi=snap["aktif"])
        self.refresh()

    # ------------------------------------------------------------------ komutlar
    def sleep(self) -> None:
        self.set(uyku=True)
        self.publish({"t": "uyku", "uyku": True})
        self.refresh()

    def wake(self) -> None:
        with self._lock:
            self._flags["waking_until"] = time.monotonic() + 2.4
        self.set(uyku=False)
        self.publish({"t": "uyku", "uyku": False})
        self.refresh()

    def shutdown(self) -> None:
        self.set(kapanis=True)
        self.publish({"t": "kapanis"})

    def error(self, text: str) -> None:
        with self._lock:
            self._flags["error"] = text or "HATA"
        self.set(hata=text)
        self.refresh()

    def clear_error(self) -> None:
        with self._lock:
            self._flags["error"] = ""
        self.set(hata="")
        self.refresh()

    # ------------------------------------------------------------------ geçici holografik paneller
    def panel(self, pid: str, baslik: str, govde, tur: str = "metin", otomatik_kapat: Optional[float] = None) -> None:
        """Geçici holografik panel aç/güncelle. `govde`: metin ya da {satir: [...]}/liste. Arayüz küçültür/kapatır."""
        p = {"id": pid, "baslik": baslik, "govde": govde, "tur": tur, "t": time.time(), "kapat": otomatik_kapat}
        with self._lock:
            self.data["paneller"][pid] = p
        self.publish({"t": "panel", "p": p})

    def close_panel(self, pid: str) -> None:
        with self._lock:
            self.data["paneller"].pop(pid, None)
        self.publish({"t": "panel_kapat", "id": pid})

    def ui(self, msg: dict) -> None:
        """Arayüze tek seferlik komut (ör. {"ekran": "beyin"})."""
        self.publish({"t": "ui", "d": dict(msg)})


_STATE: Optional[State] = None
_LOCK = threading.Lock()


def get() -> State:
    global _STATE
    with _LOCK:
        if _STATE is None:
            _STATE = State()
        return _STATE
