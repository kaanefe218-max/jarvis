"""Denetim günlüğü (Audit Logger): güvenlikle ilgili her kararın ekle-yalnız, ZİNCİRLİ kaydı.

* Kaydedilenler: onay isteği/verilmesi/reddi, yetki dışı ya da yasak araç engeli, bütçe/kota sınırı, acil durdurma ve
  devam, hata kaydı ve onarım durumu (ana sisteme aktarım, geri alma), evrim (kendini geliştirme) kararları.
* Her kayıt bir öncekinin SHA-256 özetini taşır; bir satır silinir ya da değiştirilirse `verify()` zincirin koptuğu yeri bulur.
* Self-Evolution bu dosyayı ve modülü DEĞİŞTİREMEZ (guvenlik.PROTECTED); hiçbir ajan aracı günlüğü kapatamaz ya da yazamaz.
  Motor her başlatılışta günlüğü olay veriyoluna bağlar (kapatma ayarı YOK).
* İçerik `gizli.temizle`'den geçer: anahtar/parola/kart benzeri metin günlüğe yazılmaz.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import Optional

from . import gizli, yol

log = logging.getLogger("jarvis.neural.denetim")

AUDIT_TYPES = {"approval.requested", "approval.granted", "approval.denied", "budget.limit_reached",
               "system.emergency_stop", "system.resumed", "incident.opened", "incident.updated"}
GENESIS = "0" * 64


def _digest(rec: dict) -> str:
    body = json.dumps({k: v for k, v in rec.items() if k != "ozet_hash"}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class Audit:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path or (yol.data_dir() / "denetim.jsonl"))
        self.lock = threading.Lock()
        self.last = self._tail()

    def _tail(self) -> str:
        try:
            with self.path.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 8192))
                lines = [ln for ln in f.read().splitlines() if ln.strip()]
            return json.loads(lines[-1].decode("utf-8"))["ozet_hash"] if lines else GENESIS
        except (OSError, ValueError, KeyError, IndexError):
            return GENESIS

    def append(self, tur: str, ozet: str, **f) -> dict:
        with self.lock:
            rec = {"ts": round(time.time(), 3), "zaman": time.strftime("%Y-%m-%d %H:%M:%S"), "tur": tur,
                   "ozet": gizli.temizle(ozet, 300), "gorev": f.get("task_id") or "", "ajan": f.get("agent_id") or "",
                   "durum": f.get("status") or "", "onceki": self.last}
            rec["ozet_hash"] = _digest(rec)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                self.last = rec["ozet_hash"]
            except OSError:
                log.warning("denetim günlüğü yazılamadı", exc_info=True)
            return rec

    def on_event(self, ev: dict) -> None:
        """Olay veriyolu abonesi: güvenlikle ilgili olayları günlüğe yazar (simülasyon olayları yazılmaz)."""
        try:
            if ev.get("sim"):
                return
            et = ev.get("event_type", "")
            blocked = et == "tool.failed" and ev.get("status") == "engellendi"
            if et in AUDIT_TYPES or blocked:
                self.append("arac.engellendi" if blocked else et, ev.get("payload_summary") or "", task_id=ev.get("task_id"),
                            agent_id=ev.get("agent_id"), status=ev.get("status"))
        except Exception:  # noqa: BLE001
            log.debug("denetim olayı", exc_info=True)

    def verify(self) -> dict:
        """Zinciri baştan doğrular: {'ok': bool, 'kayit': n, 'kopuk_satir': i|None}."""
        prev, n = GENESIS, 0
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return {"ok": True, "kayit": 0, "kopuk_satir": None}
        for i, ln in enumerate(lines, 1):
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
            except ValueError:
                return {"ok": False, "kayit": n, "kopuk_satir": i}
            if rec.get("onceki") != prev or rec.get("ozet_hash") != _digest(rec):
                return {"ok": False, "kayit": n, "kopuk_satir": i}
            prev, n = rec["ozet_hash"], n + 1
        return {"ok": True, "kayit": n, "kopuk_satir": None}

    def recent(self, n: int = 30) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-n:]
        except OSError:
            return []
        out = []
        for ln in reversed(lines):
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
        return out
