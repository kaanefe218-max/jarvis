"""Arka plan gorevleri: uzun isler arayuzu dondurmaz; ilerleme, iptal ve hata yonetimi burada.

Kullanim: TASKS.submit("hafiza", "Arama", fn, on_ok=..., on_err=...) ; fn(task) arka planda calisir,
task.update(pct, msg) ile ilerleme bildirir, task.check() iptal edilmisse Cancelled firlatir.
on_ok/on_err/on_done geri cagrilari ARAYUZ is parcaciginda calisir (shell her 100 ms'de pump() cagirir).
"""
from __future__ import annotations

import itertools
import logging
import threading
import time
from collections import deque
from typing import Callable, Optional

from .kit import friendly_error

log = logging.getLogger("jarvis.panel.tasks")


class Cancelled(Exception):
    pass


class Task:
    def __init__(self, tid: int, module: str, label: str, cancelable: bool) -> None:
        self.id, self.module, self.label, self.cancelable = tid, module, label, cancelable
        self.state = "running"          # running | done | error | cancelled
        self.progress = 0.0
        self.message = ""
        self.result = None
        self.error = ""
        self.started = time.time()
        self.ended = 0.0
        self.cancel_event = threading.Event()

    def update(self, pct: Optional[float] = None, msg: Optional[str] = None) -> None:
        if pct is not None:
            self.progress = max(0.0, min(100.0, float(pct)))
        if msg is not None:
            self.message = msg
        self.check()

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()

    @property
    def elapsed(self) -> float:
        return (self.ended or time.time()) - self.started


class TaskManager:
    def __init__(self) -> None:
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self.tasks: deque[Task] = deque(maxlen=100)
        self._cbs: deque = deque()
        self.version = 0

    def submit(self, module: str, label: str, fn: Callable[[Task], object], on_ok: Optional[Callable] = None,
               on_err: Optional[Callable] = None, on_done: Optional[Callable] = None,
               cancelable: bool = True) -> Task:
        task = Task(next(self._ids), module, label, cancelable)
        with self._lock:
            self.tasks.append(task)
            self.version += 1

        def work() -> None:
            state, cb = "done", (None, ())
            try:
                task.result = fn(task)
                cb = (on_ok, (task.result,))
            except Cancelled:
                state = "cancelled"
                task.error = "İptal edildi."
                cb = (on_err, (task.error, None))
            except Exception as exc:  # noqa: BLE001
                log.exception("gorev hatasi: %s/%s", module, label)
                state = "error"
                task.error = friendly_error(exc)
                cb = (on_err, (task.error, exc))
            task.ended = time.time()
            with self._lock:                       # durum ve geri cagri AYNI anda gorunur (wait_idle yarisi olmasin)
                task.state = state
                self.version += 1
                if cb[0]:
                    self._cbs.append(cb)
                if on_done:
                    self._cbs.append((on_done, (task,)))

        threading.Thread(target=work, daemon=True, name=f"panel-{module}").start()
        return task

    def pump(self) -> int:
        """Biten gorevlerin geri cagrilarini UI is parcaciginda calistirir. Calisan geri cagri sayisini dondurur."""
        n = 0
        while True:
            with self._lock:
                if not self._cbs:
                    break
                fn, args = self._cbs.popleft()
            try:
                fn(*args)
            except Exception:  # noqa: BLE001
                log.exception("gorev geri cagrisi hatasi")
            n += 1
        return n

    def cancel(self, task: "Task | int") -> bool:
        t = task if isinstance(task, Task) else next((x for x in self.tasks if x.id == task), None)
        if t is None or t.state != "running" or not t.cancelable:
            return False
        t.cancel_event.set()
        return True

    def running(self, module: Optional[str] = None) -> list[Task]:
        return [t for t in self.tasks if t.state == "running" and (module is None or t.module == module)]

    def finished(self, limit: int = 30) -> list[Task]:
        return [t for t in reversed(self.tasks) if t.state != "running"][:limit]

    def wait_idle(self, timeout: float = 10.0) -> bool:
        """Testler icin: tum gorevler bitene kadar bekler ve geri cagrilari calistirir."""
        end = time.time() + timeout
        while time.time() < end:
            if not self.running():
                self.pump()
                return True
            time.sleep(0.02)
            self.pump()
        return False


TASKS = TaskManager()
