"""Pure Ring Progress — görev ilerlemesinin TEK temsilcisi: çekirdeğin mavi çemberi.

Kurallar (şartname §7):
* Yüzde yazısı, ayrı çubuk, ikinci halka YOK. Bu modül yalnız 0-1 arası bir doluluk ve bir "belirsiz" bayrağı üretir.
* İlerleme gerçek işlem olaylarından gelir. Miktar bilinmiyorsa SAHTE yüzde üretilmez: görev `bilinmiyor` sayılır ve
  halkada yumuşak hareketli bir ışık gösterilir (arayüz `indeterminate` bayrağını okur).
* Çoklu görevde halka toplu ilerlemeyi gösterir: biten görev 1,0 sayılır, diğerlerinin ilerlemesi SIFIRLANMAZ.
  Aynı toplu iş (batch) sürdükçe gösterilen değer geri gitmez (yeni görev eklenince ortalama düşse de halka geri sarmaz).
* Tüm görevler bitince `tamam_seq` artar → arayüz halkayı kısa süre yeşile çevirir ve kristal çing çalar.
* Hata/iptal ile biten görev "başarı" tonu üretmez (yalnız hepsi hatasız bittiyse `tamam_ok`).
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Optional

RUN, PAUSED, DONE, FAILED, CANCELLED = "calisiyor", "duraklatildi", "bitti", "hata", "iptal"
ACTIVE = (RUN, PAUSED)


class Task:
    __slots__ = ("id", "title", "state", "progress", "known", "started", "ended", "note", "source", "weight")

    def __init__(self, tid: str, title: str, source: str = "", weight: float = 1.0) -> None:
        self.id, self.title, self.source = tid, title, source
        self.state = RUN
        self.progress: Optional[float] = None      # None = bilinmiyor (sahte yüzde yok)
        self.known = False
        self.started = time.time()
        self.ended: Optional[float] = None
        self.note = ""
        self.weight = max(0.1, float(weight))

    def brief(self) -> dict:
        # `progress` arayüze YÜZDE YAZISI olarak gitmez; yalnız halkanın yayını için (arayüz sayıyı hiçbir yerde göstermez).
        return {"id": self.id, "title": self.title, "state": self.state, "source": self.source, "note": self.note,
                "known": self.known, "progress": None if self.progress is None else round(self.progress, 4),
                "started": self.started, "ended": self.ended}


class Ring:
    """Thread-güvenli toplayıcı. `on_change` her değişiklikte (kilit dışında) çağrılır."""

    def __init__(self, on_change: Optional[Callable[[dict], None]] = None, keep_done: int = 30) -> None:
        self._lock = threading.RLock()
        self.tasks: dict[str, Task] = {}
        self._batch: list[str] = []                # aktif toplu işin görev kimlikleri
        self._shown = 0.0                          # geri gitmeyen gösterim değeri
        self.tamam_seq = 0
        self.tamam_ok = True
        self.on_change = on_change
        self.keep_done = keep_done
        self._history: list[Task] = []

    # ------------------------------------------------------------------ olaylar
    def start(self, tid: str, title: str = "", source: str = "", known: bool = False, weight: float = 1.0) -> None:
        with self._lock:
            t = self.tasks.get(tid)
            if t is None or t.state not in ACTIVE:
                t = Task(tid, title or tid, source, weight)
                self.tasks[tid] = t
                if not self._active_ids(exclude=tid):      # önceki toplu iş bitmişse yeni toplu iş başlar
                    self._batch, self._shown = [], 0.0
                    self.tamam_ok = True
                if tid not in self._batch:
                    self._batch.append(tid)
            t.known = bool(known)
            if title:
                t.title = title
        self._emit()

    def progress(self, tid: str, frac: Optional[float], note: str = "") -> None:
        """frac: gerçek ilerleme 0-1; None = hâlâ bilinmiyor. Geçersiz/NaN değer yok sayılır (uydurma yok)."""
        with self._lock:
            t = self.tasks.get(tid)
            if t is None or t.state not in ACTIVE:
                return
            if frac is not None:
                try:
                    f = float(frac)
                except (TypeError, ValueError):
                    return
                if f != f:                                  # NaN
                    return
                f = min(1.0, max(0.0, f))
                t.progress = max(t.progress or 0.0, f) if t.known else f      # bilinen görevde geri gitme
                t.known = True
            if note:
                t.note = note[:140]
        self._emit()

    def finish(self, tid: str, ok: bool = True, note: str = "") -> None:
        with self._lock:
            t = self.tasks.get(tid)
            if t is None or t.state not in ACTIVE:
                return
            t.state = DONE if ok else FAILED
            t.ended = time.time()
            if ok:
                t.progress, t.known = 1.0, True
            else:
                self.tamam_ok = False
            if note:
                t.note = note[:140]
            self._after_end()
        self._emit()

    def cancel(self, tid: str) -> None:
        with self._lock:
            t = self.tasks.get(tid)
            if t is None or t.state not in ACTIVE:
                return
            t.state, t.ended = CANCELLED, time.time()
            self.tamam_ok = False
            self._after_end()
        self._emit()

    def pause(self, tid: str, paused: bool = True) -> None:
        with self._lock:
            t = self.tasks.get(tid)
            if t is None or t.state not in ACTIVE:
                return
            t.state = PAUSED if paused else RUN
        self._emit()

    # ------------------------------------------------------------------ iç
    def _active_ids(self, exclude: str = "") -> list[str]:
        return [i for i, t in self.tasks.items() if t.state in ACTIVE and i != exclude]

    def _after_end(self) -> None:
        if not self._active_ids():
            self.tamam_seq += 1
            self._history = [t for t in self.tasks.values() if t.state not in ACTIVE]
            self._batch = []
            self._shown = 1.0
            # biten görevleri sınırlı tut (bellek sızıntısı olmasın)
            done = sorted((t for t in self.tasks.values() if t.state not in ACTIVE), key=lambda t: t.ended or 0)
            for t in done[:-self.keep_done]:
                self.tasks.pop(t.id, None)

    def _compute(self) -> tuple[float, bool]:
        """(doluluk 0-1, belirsiz mi). Toplu iş: biten = 1, bilinen = ilerleme, bilinmeyen = 0 + belirsiz ışık."""
        ids = [i for i in self._batch if i in self.tasks]
        if not ids:
            return 0.0, False
        total = sum(self.tasks[i].weight for i in ids)
        got = 0.0
        indeterminate = False
        for i in ids:
            t = self.tasks[i]
            if t.state in (DONE, FAILED, CANCELLED):
                got += t.weight
            elif t.known and t.progress is not None:
                got += t.weight * t.progress
            else:
                indeterminate = indeterminate or t.state == RUN
        return (got / total if total else 0.0), indeterminate

    def snapshot(self) -> dict:
        with self._lock:
            active = [t for t in self.tasks.values() if t.state in ACTIVE]
            value, indet = self._compute()
            if active:
                self._shown = max(self._shown, value)       # batch sürerken geri gitme
            else:
                indet = False
            mode = "bos" if not active else ("belirsiz" if indet and value <= 0.0 else "ilerleme")
            return {"mod": mode, "doluluk": round(self._shown if active else 0.0, 4), "belirsiz": bool(indet),
                    "aktif": len(active), "duraklatildi": bool(active) and all(t.state == PAUSED for t in active),
                    "tamam_seq": self.tamam_seq, "tamam_ok": self.tamam_ok,
                    "gorevler": [t.brief() for t in active] + [t.brief() for t in sorted(
                        (t for t in self.tasks.values() if t.state not in ACTIVE), key=lambda t: -(t.ended or 0))[:8]]}

    def _emit(self) -> None:
        cb = self.on_change
        if cb is not None:
            try:
                cb(self.snapshot())
            except Exception:  # noqa: BLE001 - arayüz bildirimi görevi bozmasın
                pass
