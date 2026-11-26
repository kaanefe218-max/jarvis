"""Olay veriyolu: arayüzdeki HER renk, damar hareketi, aşama ve sayaç buradaki gerçek olaylardan beslenir.

* Olay alanları OpenTelemetry modeline uyumludur: trace_id (32 hex) = görev, span_id (16 hex) = adım, parent_span_id.
  OpenTelemetry SDK bağımlılığı EKLENMEDİ (masaüstü uygulaması için gereksiz ağırlık); kimlikler ileride OTLP'ye aktarılabilir.
* Kalıcı geçmiş: SQLite (WAL) `events` tablosu; artan `seq` numarası SSE "Last-Event-ID" ile eksik olay telafisi sağlar.
* Canlı iletim: abonelere (sunucu SSE kuyrukları) anında; abone hatası yayını durdurmaz.
* Simülasyon kendi ayrı veriyolunu (`Bus(":memory:", sim=True)`) kullanır: gerçek geçmişe/sayaçlara asla karışmaz.
"""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional, Union

from . import gizli

log = logging.getLogger("jarvis.neural.olay")

TYPES = {
    "task.created", "task.started", "task.progress", "task.completed", "task.failed", "task.cancelled", "task.paused",
    "task.resumed", "task.waiting",
    "agent.activated", "agent.idle", "agent.completed", "agent.failed", "agent.retrying",
    "message.sent", "message.received",
    "tool.started", "tool.completed", "tool.failed",
    "memory.read", "memory.write",
    "approval.requested", "approval.granted", "approval.denied",
    "budget.limit_reached",
    "system.health_updated", "system.mode", "system.emergency_stop", "system.resumed",
    "incident.opened", "incident.updated",
}
FIELDS = ("event_id", "seq", "timestamp", "task_id", "trace_id", "span_id", "parent_span_id", "agent_id", "source_agent_id",
          "target_agent_id", "event_type", "status", "progress", "duration_ms", "payload_summary", "resource_usage", "sim")
KEEP = 20000


def new_trace() -> str:
    return secrets.token_hex(16)


def new_span() -> str:
    return secrets.token_hex(8)


class Bus:
    def __init__(self, path: Union[str, Path] = ":memory:", sim: bool = False, keep: int = KEEP) -> None:
        self.sim = sim
        self.keep = keep
        self._lock = threading.RLock()
        self._subs: list[Callable[[dict], None]] = []
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            if str(path) != ":memory:":
                try:
                    self._db.execute("PRAGMA journal_mode=WAL")
                except sqlite3.DatabaseError:
                    pass
            self._db.execute("""CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT, timestamp REAL, task_id TEXT, trace_id TEXT,
                span_id TEXT, parent_span_id TEXT, agent_id TEXT, source_agent_id TEXT, target_agent_id TEXT,
                event_type TEXT, status TEXT, progress REAL, duration_ms REAL, payload_summary TEXT, resource_usage TEXT,
                sim INTEGER DEFAULT 0)""")
            self._db.execute("CREATE INDEX IF NOT EXISTS ev_task ON events(task_id)")
            self._db.execute("CREATE INDEX IF NOT EXISTS ev_type ON events(event_type)")
            self._db.commit()
        self._n = 0
        self._closed = False

    # ---------------------------------------------------------------- yayın
    def emit(self, event_type: str, **f) -> dict:
        if event_type not in TYPES:
            raise ValueError(f"bilinmeyen olay türü: {event_type}")
        ev = {
            "event_id": uuid.uuid4().hex,
            "timestamp": round(time.time(), 3),
            "task_id": f.get("task_id"),
            "trace_id": f.get("trace_id"),
            "span_id": f.get("span_id"),
            "parent_span_id": f.get("parent_span_id"),
            "agent_id": f.get("agent_id"),
            "source_agent_id": f.get("source_agent_id"),
            "target_agent_id": f.get("target_agent_id"),
            "event_type": event_type,
            "status": f.get("status"),
            "progress": None if f.get("progress") is None else max(0.0, min(1.0, float(f["progress"]))),
            "duration_ms": None if f.get("duration_ms") is None else round(float(f["duration_ms"]), 1),
            "payload_summary": gizli.temizle(f.get("payload_summary") or "", 300),   # hassas bilgi ASLA olaya girmez
            "resource_usage": f.get("resource_usage") or None,
            "sim": 1 if self.sim else 0,
        }
        with self._lock:
            if self._closed:                      # motor kapandı: geç kalan iş parçacığı olayı sessizce düşer
                ev["seq"] = -1
                return ev
            try:
                cur = self._db.execute(
                    "INSERT INTO events (event_id,timestamp,task_id,trace_id,span_id,parent_span_id,agent_id,source_agent_id,"
                    "target_agent_id,event_type,status,progress,duration_ms,payload_summary,resource_usage,sim) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ev["event_id"], ev["timestamp"], ev["task_id"], ev["trace_id"], ev["span_id"], ev["parent_span_id"],
                     ev["agent_id"], ev["source_agent_id"], ev["target_agent_id"], ev["event_type"], ev["status"],
                     ev["progress"], ev["duration_ms"], ev["payload_summary"],
                     json.dumps(ev["resource_usage"], ensure_ascii=False) if ev["resource_usage"] else None, ev["sim"]))
                ev["seq"] = cur.lastrowid
                self._n += 1
                if self._n % 50 == 0:
                    self._db.commit()
                    self._prune()
                else:
                    self._db.commit()
            except sqlite3.Error:
                log.exception("olay yazılamadı")
                ev["seq"] = -1
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(ev)
            except Exception:  # noqa: BLE001
                log.debug("olay abonesi hata verdi", exc_info=True)
        return ev

    def _prune(self) -> None:
        row = self._db.execute("SELECT MAX(seq) FROM events").fetchone()
        top = row[0] or 0
        if top > self.keep:
            self._db.execute("DELETE FROM events WHERE seq <= ?", (top - self.keep,))
            self._db.commit()

    # ---------------------------------------------------------------- abone / sorgu
    def subscribe(self, fn: Callable[[dict], None]) -> None:
        with self._lock:
            self._subs.append(fn)

    def unsubscribe(self, fn: Callable[[dict], None]) -> None:
        with self._lock:
            if fn in self._subs:
                self._subs.remove(fn)

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        if d.get("resource_usage"):
            try:
                d["resource_usage"] = json.loads(d["resource_usage"])
            except ValueError:
                d["resource_usage"] = None
        return d

    def since(self, seq: int = 0, limit: int = 2000) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM events WHERE seq > ? ORDER BY seq LIMIT ?", (int(seq), int(limit))).fetchall()
        return [self._row(r) for r in rows]

    def last_seq(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0])

    def query(self, task_id: Optional[str] = None, types: Optional[tuple] = None, agent_id: Optional[str] = None,
              since_ts: Optional[float] = None, limit: int = 500) -> list[dict]:
        q, a = "SELECT * FROM events WHERE 1=1", []
        if task_id:
            q += " AND task_id = ?"
            a.append(task_id)
        if agent_id:
            q += " AND (agent_id = ? OR source_agent_id = ? OR target_agent_id = ?)"
            a += [agent_id] * 3
        if types:
            q += " AND event_type IN (%s)" % ",".join("?" * len(types))
            a += list(types)
        if since_ts:
            q += " AND timestamp >= ?"
            a.append(since_ts)
        q += " ORDER BY seq DESC LIMIT ?"
        a.append(int(limit))
        with self._lock:
            rows = self._db.execute(q, a).fetchall()
        return [self._row(r) for r in reversed(rows)]

    def count(self, types: tuple, since_ts: float = 0.0) -> int:
        with self._lock:
            return int(self._db.execute(
                "SELECT COUNT(*) FROM events WHERE event_type IN (%s) AND timestamp >= ?" % ",".join("?" * len(types)),
                (*types, since_ts)).fetchone()[0])

    def close(self) -> None:
        with self._lock:
            self._closed = True
            try:
                self._db.commit()
                self._db.close()
            except sqlite3.Error:
                pass
