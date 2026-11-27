"""Kolektif hafıza: ajanların yetki dahilinde ortak kullandığı kayıtlar (kaynak, doğrulama, güncellik ve kapsamla).

Türler: dogrulanmis (çapraz doğrulanmış bilgi), arastirma (araştırma sonucu, tekrar araştırmayı önler), cozum (öğrenilen hata
çözümü), akis (başarılı iş akışı), arac (araç/API bilgisi), uzmanlik (ajan uzmanlık notu), onbellek (araç sonucu önbelleği, TTL).
Kullanıcı tercihleri ve proje bilgileri JARVIS'in mevcut kalıcı hafızasından (bellek.db) SALT OKUNUR gösterilir; kopyalanmaz.
Kapsam: "ortak" (herkes), "dept:<id>" (yalnız o departman), "ajan:<id>". Hassas içerik (anahtar/parola/kart) YAZILMAZ.
Her okuma/yazma memory.read / memory.write olayı üretir.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from typing import Optional

from . import gizli, kayit

KINDS = ("dogrulanmis", "arastirma", "cozum", "akis", "arac", "uzmanlik", "onbellek", "deneyim")


class Memory:
    def __init__(self, db: sqlite3.Connection, lock: threading.RLock, bus) -> None:
        self.db, self.lock, self.bus = db, lock, bus
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("""CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, key TEXT,
                value TEXT, source TEXT, verified INTEGER DEFAULT 0, agent TEXT, scope TEXT DEFAULT 'ortak', created REAL,
                updated REAL, expires REAL, hits INTEGER DEFAULT 0, UNIQUE(kind, key, scope))""")
            self.db.commit()

    @staticmethod
    def key_of(*parts) -> str:
        return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]

    @staticmethod
    def _can(agent_id: str, scope: str) -> bool:
        if scope == "ortak" or agent_id == kayit.CORE:
            return True
        ag = kayit.AGENTS.get(agent_id)
        if ag is None:
            return False
        return scope == f"dept:{ag.dept}" or scope == f"ajan:{agent_id}"

    def put(self, agent_id: str, kind: str, key: str, value, source: str = "", verified: bool = False,
            ttl_s: Optional[float] = None, scope: str = "ortak", task_id: Optional[str] = None, trace_id: Optional[str] = None) -> bool:
        if kind not in KINDS or not self._can(agent_id, scope):
            return False
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        if gizli.hassas_mi(text) and kind != "onbellek":
            text = gizli.temizle(text, limit=20000)              # maskelenmiş hâliyle; asla ham gizli bilgi
        elif kind == "onbellek":
            text = gizli.temizle(text, limit=40000)
        now = time.time()
        with self.lock:
            self.db.execute(
                "INSERT INTO memory(kind,key,value,source,verified,agent,scope,created,updated,expires,hits) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,0) ON CONFLICT(kind,key,scope) DO UPDATE SET value=excluded.value, "
                "source=excluded.source, verified=excluded.verified, agent=excluded.agent, updated=excluded.updated, "
                "expires=excluded.expires",
                (kind, key, text, gizli.temizle(source, 300), 1 if verified else 0, agent_id, scope, now, now,
                 now + ttl_s if ttl_s else None))
            self.db.commit()
        if kind != "onbellek":
            self.bus.emit("memory.write", task_id=task_id, trace_id=trace_id, agent_id=agent_id, status=kind,
                          payload_summary=f"{kind}: {gizli.temizle(text, 120)}")
        return True

    def get(self, agent_id: str, kind: str, key: str, scope: str = "ortak", task_id: Optional[str] = None,
            trace_id: Optional[str] = None):
        if not self._can(agent_id, scope):
            return None
        now = time.time()
        with self.lock:
            r = self.db.execute("SELECT * FROM memory WHERE kind=? AND key=? AND scope=?", (kind, key, scope)).fetchone()
            if r is None:
                return None
            if r["expires"] and r["expires"] < now:
                self.db.execute("DELETE FROM memory WHERE id=?", (r["id"],))
                self.db.commit()
                return None
            self.db.execute("UPDATE memory SET hits = hits + 1 WHERE id=?", (r["id"],))
            self.db.commit()
        self.bus.emit("memory.read", task_id=task_id, trace_id=trace_id, agent_id=agent_id, status=kind,
                      payload_summary=f"{kind} kaydı yeniden kullanıldı (tekrar sorgu yapılmadı)")
        try:
            return json.loads(r["value"])
        except ValueError:
            return r["value"]

    def search(self, text: str, limit: int = 20) -> list[dict]:
        q = f"%{(text or '').strip()[:60]}%"
        with self.lock:
            rows = self.db.execute("SELECT id,kind,key,value,source,verified,agent,scope,created,updated,expires,hits FROM memory "
                                   "WHERE kind != 'onbellek' AND (value LIKE ? OR source LIKE ?) ORDER BY updated DESC LIMIT ?",
                                   (q, q, limit)).fetchall()
        return [dict(r) for r in rows]

    def listing(self, kind: Optional[str] = None, limit: int = 60) -> list[dict]:
        with self.lock:
            if kind:
                rows = self.db.execute("SELECT * FROM memory WHERE kind=? ORDER BY updated DESC LIMIT ?", (kind, limit)).fetchall()
            else:
                rows = self.db.execute("SELECT * FROM memory ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["value"] = gizli.temizle(d["value"], 240)
            out.append(d)
        return out

    def stats(self) -> dict:
        with self.lock:
            rows = self.db.execute("SELECT kind, COUNT(*), COALESCE(SUM(hits),0) FROM memory GROUP BY kind").fetchall()
        return {k: {"kayit": n, "yeniden_kullanim": h} for k, n, h in rows}

    @staticmethod
    def user_profile() -> str:
        """JARVIS'in mevcut kalıcı hafızası (bellek.db) — salt okunur, kısa."""
        try:
            import bellek
            return gizli.temizle(bellek.profile_text() or "", 1200)
        except Exception:  # noqa: BLE001
            return ""
