"""Bütçe: ücretli API bütçesi 0 TL, Gemini ücretsiz kotası korunur, aşım BACKEND'de engellenir.

* Ölçülen değerler: `modeller.OBSERVERS` kancası JARVIS'teki HER Gemini metin/görsel çağrısının sonucunu sayar (model, başarı,
  hata). Çağrı bir Neural iş parçacığındaysa görev ve ajana da yazılır. Jeton sayısı yalnız Gemini cevabı bildirirse yazılır
  (bildirilmeyen "veri yok" kalır, tahmin uydurulmaz). Gemini Live sesli oturumu ayrı bağlantıdır; burada SAYILMAZ (söylenir).
* Sınırlar (ayarlar.json → "neural" sözlüğü ile değiştirilebilir; ajanlar DEĞİŞTİREMEZ, hiçbir araç bu ayarları yazmaz):
  gunluk_llm (Neural için günlük Gemini çağrısı), gorev_llm (görev başına), ajan başına (kayit.Agent.max_llm), llm_paralel,
  ucretli_tl (0 → ücretli araçlar engelli).
* Kota: 429 / RESOURCE_EXHAUSTED görülünce `kota_bekle_s` boyunca yeni çağrı yapılmaz; görev "kota bekleniyor" durumunda
  güvenle bekler ve süre dolunca kendiliğinden devam eder (budget.limit_reached olayı).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
import threading
import time
from typing import Optional

from . import yol

log = logging.getLogger("jarvis.neural.butce")

DEFAULTS = {"gunluk_llm": 40, "gorev_llm": 8, "llm_paralel": 1, "paralel": 3, "ucretli_tl": 0, "kota_bekle_s": 600,
            "tts": "edge",
            # V9 özellik anahtarları (kullanıcı ayarı; hiçbir ajan aracı ayar YAZAMAZ): her biri bağımsız kapatılabilir
            "api_ag": True,          # Evrensel API Ağı (kapalıysa yönlendirici ağa çıkmaz, ajanlar mevcut araçlarla sürer)
            "kalite_kapisi": True,   # üretim sonrası Neural kalite kapısı + stüdyo hafızası
            "oto_onarim": True}      # kod hatasında izole kendini onarma görevi açılması (aktarım her zaman onaylı)
# Ücretli olabilecek araçlar (şu an hiçbiri ajanlara bağlı değil; eklenirse 0 TL bütçede ENGELLİ).
PAID_TOOLS = {"elevenlabs", "ucretli_api"}
_QUOTA_WORDS = ("429", "resource_exhausted", "quota", "kota")


class LimitReached(Exception):
    def __init__(self, kind: str, detail: str, wait_s: float = 0.0) -> None:
        super().__init__(detail)
        self.kind, self.detail, self.wait_s = kind, detail, wait_s


def settings() -> dict:
    out = dict(DEFAULTS)
    try:
        data = json.loads(yol.settings_file().read_text(encoding="utf-8-sig"))
        user = data.get("neural") if isinstance(data, dict) else None
        if isinstance(user, dict):
            for k, v in user.items():
                if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])):
                    out[k] = v
    except (OSError, ValueError):
        pass
    out["ucretli_tl"] = 0           # SIFIR MALIYET politikasi: ayar ne derse desin ucretli harcama yok (otonom/guardian.py de denetler)
    return out


class Budget:
    def __init__(self, db: sqlite3.Connection, lock: threading.RLock, bus=None) -> None:
        self.db, self.lock, self.bus = db, lock, bus
        self.local = threading.local()
        self.quota_until = 0.0
        self.quota_model = ""
        self._sem = threading.Semaphore(max(1, settings()["llm_paralel"]))
        self.last_ok_at = 0.0
        self.last_error = ""
        with self.lock:
            self.db.execute("CREATE TABLE IF NOT EXISTS budget (day TEXT, scope TEXT, n INTEGER DEFAULT 0, "
                            "PRIMARY KEY(day, scope))")
            self.db.commit()
        self._hooked = False

    # ---------------------------------------------------------------- ölçüm kancası
    def hook(self) -> None:
        try:
            import modeller
            if self._observe not in modeller.OBSERVERS:
                modeller.OBSERVERS.append(self._observe)
            self._hooked = True
        except Exception:  # noqa: BLE001
            log.debug("modeller kancası kurulamadı", exc_info=True)

    def unhook(self) -> None:
        try:
            import modeller
            if self._observe in modeller.OBSERVERS:
                modeller.OBSERVERS.remove(self._observe)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def day() -> str:
        return dt.date.today().isoformat()

    def _inc(self, scope: str, n: int = 1) -> None:
        with self.lock:
            self.db.execute("INSERT INTO budget(day, scope, n) VALUES (?,?,?) ON CONFLICT(day, scope) DO UPDATE SET n = n + ?",
                            (self.day(), scope, n, n))
            self.db.commit()

    def get(self, scope: str, day: Optional[str] = None) -> int:
        with self.lock:
            r = self.db.execute("SELECT n FROM budget WHERE day=? AND scope=?", (day or self.day(), scope)).fetchone()
        return int(r[0]) if r else 0

    def context(self, task_id: str = "", agent_id: str = "") -> None:
        self.local.task_id, self.local.agent_id = task_id, agent_id

    def _observe(self, model: str, ok: bool, exc=None) -> None:
        tid = getattr(self.local, "task_id", "") or ""
        aid = getattr(self.local, "agent_id", "") or ""
        self._inc("gemini:tum")
        self._inc(f"model:{model}:{'ok' if ok else 'hata'}")
        if tid:
            self._inc("gemini:neural")
            self._inc(f"gorev:{tid}")
            self._inc(f"ajan:{aid}")
            self._inc(f"gorev_ajan:{tid}:{aid}")
        if ok:
            self.last_ok_at = time.time()
        else:
            msg = (type(exc).__name__ + " " + str(exc)).lower() if exc is not None else ""
            self.last_error = msg[:160]
            if any(w in msg for w in _QUOTA_WORDS):
                wait = float(settings()["kota_bekle_s"])
                self.quota_until = time.time() + wait
                self.quota_model = model
                if self.bus is not None:
                    self.bus.emit("budget.limit_reached", task_id=tid or None, agent_id=aid or None, status="kota",
                                  payload_summary=f"Gemini kotası doldu ({model}); {int(wait)} sn yeni çağrı yapılmayacak.")

    # ---------------------------------------------------------------- denetim
    def check_paid(self, tool: str) -> Optional[str]:
        if tool in PAID_TOOLS and settings()["ucretli_tl"] <= 0:
            return "Ücretli API bütçesi 0 TL: bu araç kullanılamaz (onaysız ücretli servise geçilmez)."
        return None

    def reserve(self, task_id: str, agent_id: str, max_agent: int, n: int = 1) -> None:
        """Çağrıdan ÖNCE: sınır aşılacaksa LimitReached. (Asıl sayım çağrı sonuçlanınca _observe ile yapılır.)"""
        s = settings()
        now = time.time()
        if self.quota_until > now:
            raise LimitReached("kota", f"Gemini kotası dolu; {int(self.quota_until - now)} sn sonra yeniden denenecek.",
                               self.quota_until - now)
        used = self.get("gemini:neural")
        if used + n > s["gunluk_llm"]:
            raise LimitReached("gunluk", f"Neural günlük Gemini sınırı ({s['gunluk_llm']}) doldu; yarın sıfırlanır.",
                               self._seconds_to_midnight())
        if self.get(f"gorev:{task_id}") + n > s["gorev_llm"]:
            raise LimitReached("gorev", f"Bu görevin Gemini sınırı ({s['gorev_llm']}) doldu.")
        if max_agent <= 0 or self.get(f"gorev_ajan:{task_id}:{agent_id}") + n > max_agent:
            raise LimitReached("ajan", f"{agent_id} ajanının bu görevdeki Gemini sınırı ({max_agent}) doldu.")

    @staticmethod
    def _seconds_to_midnight() -> float:
        now = dt.datetime.now()
        nxt = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
        return (nxt - now).total_seconds()

    def llm(self, task_id: str, agent_id: str, max_agent: int, prompt: str, temperature: float = 0.3,
            timeout_ms: int = 25_000) -> tuple[str, dict]:
        """Bütçeli tek Gemini metin çağrısı (hızlı/güvenilir lite modeller önce). (metin, meta) döner."""
        self.reserve(task_id, agent_id, max_agent)
        from studio import llm as sllm
        import modeller
        models = [m for m in modeller.text_models() if "lite" in m][:2] or list(modeller.LITE[:2])
        meta: dict = {}
        self.context(task_id, agent_id)
        with self._sem:
            text = sllm.gemini(prompt, temperature, timeout_ms, models, meta=meta)
        if meta.get("total_tokens"):
            self._inc(f"jeton:{agent_id}", int(meta["total_tokens"]))
            self._inc("jeton:neural", int(meta["total_tokens"]))
        return text, meta

    # ---------------------------------------------------------------- rapor
    def usage(self) -> dict:
        s = settings()
        day = self.day()
        with self.lock:
            rows = self.db.execute("SELECT scope, n FROM budget WHERE day=?", (day,)).fetchall()
        models: dict = {}
        agents: dict = {}
        for scope, n in rows:
            if scope.startswith("model:") and scope.count(":") >= 2:
                name, kind = scope[len("model:"):].rsplit(":", 1)
                models.setdefault(name, {"ok": 0, "hata": 0})[kind] = n
            elif scope.startswith("ajan:"):
                agents[scope[5:]] = {**agents.get(scope[5:], {}), "llm": n}
            elif scope.startswith("jeton:") and scope != "jeton:neural":
                agents[scope[6:]] = {**agents.get(scope[6:], {}), "jeton": n}
        now = time.time()
        return {
            "gun": day,
            "gemini_tum": self.get("gemini:tum"),
            "gemini_neural": self.get("gemini:neural"),
            "jeton_neural": self.get("jeton:neural") or None,
            "gunluk_sinir": s["gunluk_llm"], "gorev_sinir": s["gorev_llm"], "paralel": s["paralel"],
            "ucretli_tl": s["ucretli_tl"], "harcanan_tl": 0,
            "kota_bekleme_s": max(0, int(self.quota_until - now)), "kota_model": self.quota_model if self.quota_until > now else "",
            "modeller": models, "ajanlar": agents,
            "olculmeyen": "Gemini Live sesli oturumu bu sayaca girmez (ayrı bağlantı). Faturalandırma durumu API'den "
                          "doğrulanamaz; ücretsiz katman varsayılır, ücretli araç kullanılmaz.",
            "son_basari": self.last_ok_at or None, "son_hata": self.last_error,
        }
