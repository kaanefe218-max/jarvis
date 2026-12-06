"""Arac yonlendirici: izin politikasi, hata yalitimi, performans kaydi ve eylem gunlugu.

* gate(): riskli islemleri onay (onay.py) ya da engel arkasina alir. Onay gelmeden islem calismaz.
* dispatch(): HER arac cagrisini sarar; arac patlasa bile uygulama cokmez, sure olculur (performans.jsonl).
* log_action(): bilgisayar kontrol eylemlerinin sade gunlugu (pc_log.jsonl). Yazilan metin/sifre gunluge KONMAZ.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.router")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
PERF_FILE = Path(os.environ.get("JARVIS_PERF_FILE") or (APP_DIR / "performans.jsonl"))
PCLOG_FILE = Path(os.environ.get("JARVIS_PCLOG_FILE") or (APP_DIR / "pc_log.jsonl"))
SETTINGS = Path(os.environ.get("JARVIS_SETTINGS_FILE") or (APP_DIR / "ayarlar.json"))

SAFE, CONFIRM, BLOCK = "safe", "confirm", "block"
_lock = threading.Lock()
_stats: dict[str, dict] = {}
_recent = deque(maxlen=200)
# Gozlemciler (ör. Neural System V9 olay veriyolu): fn(asama, arac, sure_ms, ok) asama: "start" | "end". Hatasi araci ASLA bozmaz.
OBSERVERS: list = []


def _tell(stage: str, name: str, ms: float, ok: bool) -> None:
    for fn in list(OBSERVERS):
        try:
            fn(stage, name, ms, ok)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- politika

def pc_enabled() -> bool:
    """ayarlar.json'da "pc_control": false ise bilgisayar kontrolu tamamen kapalidir (varsayilan acik)."""
    try:
        return bool(json.loads(SETTINGS.read_text(encoding="utf-8")).get("pc_control", True))
    except Exception:  # noqa: BLE001
        return True                                   # dosya yok/bozuk: varsayilan (acik)


def setting_get(key: str, default=None):
    """ayarlar.json'dan tek ayar okur (dosya yoksa/bozuksa default; bozuk dosya karantinaya alinip yedekten geri yuklenir)."""
    import saglamlik
    data = saglamlik.oku_json(SETTINGS, {})
    return data.get(key, default) if isinstance(data, dict) else default


def setting_set(key: str, value) -> None:
    """ayarlar.json'a tek ayar yazar (diger ayarlar korunur, atomik yazim)."""
    with _lock:
        import saglamlik
        data = saglamlik.oku_json(SETTINGS, {})
        if not isinstance(data, dict):
            data = {}
        data[key] = value
        saglamlik.yaz_json(SETTINGS, data)


def screen_enabled() -> bool:
    """Ekran erisimi (screen_look / panelden ekran analizi). ayarlar.json'da "screen_access": false ise kapali."""
    return bool(setting_get("screen_access", True)) and pc_enabled()


def gate(tool: str, args: dict, level: str, question: str, confirmed: bool = False,
         block_msg: str = "Bu işlemi güvenlik nedeniyle yapmıyorum.") -> Optional[str]:
    """None: devam. Metin: kullaniciya soylenecek (onay istegi ya da engel)."""
    if level == BLOCK:
        return block_msg
    if level == CONFIRM and not confirmed:
        import onay
        return onay.request(tool, {k: v for k, v in args.items() if k != "confirmed"}, question)
    return None


class RateLimiter:
    """Kontrolden cikmis dongulere karsi: pencere basina en fazla n eylem."""

    def __init__(self, n: int, per: float) -> None:
        self.n, self.per, self.t = n, per, deque()

    def ok(self) -> bool:
        now = time.monotonic()
        while self.t and now - self.t[0] > self.per:
            self.t.popleft()
        if len(self.t) >= self.n:
            return False
        self.t.append(now)
        return True


# ---------------------------------------------------------------- gunluk / performans

def _append(path: Path, rec: dict, max_bytes: int = 2_000_000) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > max_bytes:      # basit dondurme
            path.replace(path.with_suffix(".eski"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def log_action(tool: str, action: str, detail: str, result: str) -> None:
    _append(PCLOG_FILE, {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": tool, "action": action,
                         "detail": detail[:120], "result": (result or "")[:120]})


def recent_actions(n: int = 5) -> list[dict]:
    try:
        lines = PCLOG_FILE.read_text(encoding="utf-8").splitlines()[-n:]
        return [json.loads(x) for x in lines]
    except Exception:  # noqa: BLE001
        return []


def record(name: str, ms: float, ok: bool) -> None:
    with _lock:
        s = _stats.setdefault(name, {"n": 0, "err": 0, "total_ms": 0.0, "max_ms": 0.0})
        s["n"] += 1
        s["err"] += 0 if ok else 1
        s["total_ms"] += ms
        s["max_ms"] = max(s["max_ms"], ms)
    if ms > 150 or not ok:                       # yalnizca yavas/hatali cagrilari diske yaz
        _append(PERF_FILE, {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "tool": name, "ms": round(ms), "ok": ok})


def stats() -> dict:
    with _lock:
        return {k: {**v, "avg_ms": round(v["total_ms"] / max(1, v["n"]), 1)} for k, v in _stats.items()}


def dispatch(name: str, args: dict, handlers: dict) -> str:
    """Tek giris noktasi: arac calistirir, hatalari yalitir, sureyi olcer. ASLA istisna firlatmaz."""
    fn: Optional[Callable] = handlers.get(name)
    if fn is None:
        return "Böyle bir araç yok. İşlem yapılmadı."
    t0 = time.perf_counter()
    ok = True
    _tell("start", name, 0.0, True)
    try:
        res = fn(**(args or {}))
        return res if isinstance(res, str) else str(res)
    except TypeError as exc:                      # modelin yanlis/eksik arguman vermesi
        ok = False
        log.warning("arac %s argüman hatası: %s", name, exc)
        return "BAŞARISIZ (işlem yapılmadı): bu araç verilen bilgilerle çalışmadı; kullanıcıdan netleştirmesini iste."
    except Exception as exc:  # noqa: BLE001
        ok = False
        log.exception("arac hatasi %s", name)
        return f"BAŞARISIZ (işlem yapılmadı ya da yarım kaldı; yapıldı deme): işlem sırasında hata oldu: {exc}"
    finally:
        ms = (time.perf_counter() - t0) * 1000
        record(name, ms, ok)
        _tell("end", name, ms, ok)
