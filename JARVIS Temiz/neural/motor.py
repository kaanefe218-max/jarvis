"""Görev motoru: JARVIS Core tüm ajanların yöneticisi.

* Kalıcı kuyruk (SQLite `tasks`): öncelik, durum, adımlar ve adım çıktıları (checkpoint) saklanır. JARVIS kapanıp açılınca
  yarım görevler "duraklatıldı (yeniden başlatma)" olarak bekler; "kaldığın yerden devam et" ile tamamlanan adımlar
  TEKRARLANMADAN sürer.
* DAG: bağımlılığı olmayan adımlar paralel (genel sınır `paralel`, ajan başına `Agent.paralel`), bağımlılar sırayla.
* Hata: sınırlı yeniden deneme (artan bekleme) → varsa alternatif yöntem → başarısız; kod hatasıysa kendini onarma kaydı.
* Onay/kota: adım "onay" ya da "kota" durumunda iş parçacığını tutmadan bekler; onay/süre gelince kendiliğinden sürer.
* Zaman aşımı, iptal, duraklat/devam, tümünü duraklat, ACİL DURDURMA. Bir görevin çökmesi motoru ya da JARVIS'i çökertmez.
* Ağır işler düşük öncelikli iş parçacıklarında; Gemini Live ses iş parçacığıyla hiçbir kilit paylaşılmaz.
* V9: her görev bir çalışma modu taşır (FAST/DEEP/MULTI/EVOLUTION, gerekçesiyle); ağır adımlar (video kodlama, dizi yapımı)
  Resource Manager'dan (zeka.resources_ok) geçmeden başlamaz, yetersizse sıraya alınır (en çok RESOURCE_WAIT_S);
  güvenlikle ilgili her olay ekle-yalnız zincirli denetim günlüğüne (denetim.Audit) yazılır; Self-Evolution günde
  EVOLUTION_PER_DAY görevle sınırlıdır; JARVIS'in uyguladığı bir yama elle (onaylı) geri alınabilir (rollback).
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import ajanlar, butce, denetim, gizli, guvenlik, kayit, olay, onarim, ortak, plan as planlib, yol, zeka
from .ajanlar import Blocked, Cancelled, Ctx, NeedApproval, Soft
from .butce import LimitReached

log = logging.getLogger("jarvis.neural.motor")

TERMINAL = {"bitti", "hata", "iptal", "atlandi", "reddedildi"}
BAD = {"hata", "iptal", "atlandi", "reddedildi"}
TASK_ACTIVE = {"kuyrukta", "calisiyor", "bekliyor"}
TASK_DONE = {"tamamlandi", "basarisiz", "iptal"}
KEEP_TASKS = 200
RESOURCE_WAIT_S = 900          # ağır adım kaynak beklerken en fazla bu kadar sıraya alınır
# Yalnız bu türler "kod hatası" sayılır ve kendini onarma kaydı açar; ağ/servis/zaman aşımı hataları onarım görevi AÇMAZ.
CODE_ERRORS = (TypeError, AttributeError, KeyError, IndexError, ZeroDivisionError, NameError, UnboundLocalError,
               AssertionError)


def _low_priority() -> None:
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), -1)   # BELOW_NORMAL
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- audit eylemi (her planın ilk adımı)
@ajanlar.action("plan_denetimi", "a19", "Plan güvenlik denetimi", ("kod_oku",), 15, 1)
def plan_denetimi(ctx: Ctx) -> dict:
    others = [s for s in ctx.task.steps if s.id != ctx.step.id]
    problems = ctx.tool("kod_oku", guvenlik.audit_plan, others)
    if problems:
        raise Blocked("Plan güvenlik denetiminden geçmedi: " + "; ".join(problems[:3]))
    return ajanlar.out(f"{len(others)} adım izin politikasına ve bütçeye uygun", veri={"gecti": True, "sorunlar": []})


@dataclass
class Step:
    id: str
    action: str
    agent: str
    title: str
    args: dict = field(default_factory=dict)
    deps: list = field(default_factory=list)
    always: bool = False
    alt: Optional[dict] = None
    state: str = "bekliyor"        # bekliyor|hazir|calisiyor|onay|kota|bitti|hata|iptal|atlandi|reddedildi
    attempts: int = 0
    max_attempts: int = 2
    timeout_s: float = 180.0
    output: Optional[dict] = None
    error: str = ""
    started: float = 0.0
    ended: float = 0.0
    span_id: str = ""
    progress: float = 0.0
    wait_until: float = 0.0
    approved: bool = False
    approval_id: str = ""
    used_alt: bool = False
    note: str = ""
    ready_since: float = 0.0       # kaynak bekleyen ağır adımın sıraya girdiği an

    def __post_init__(self) -> None:
        self.cancel = threading.Event()
        self.abandoned = False

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items()}


@dataclass
class Task:
    id: str
    title: str
    goal: str
    kind: str
    mode: str
    level: str
    priority: int = 3
    origin: str = "ses"
    state: str = "kuyrukta"
    created: float = field(default_factory=time.time)
    started: float = 0.0
    ended: float = 0.0
    trace_id: str = field(default_factory=olay.new_trace)
    root_span: str = field(default_factory=olay.new_span)
    steps: list = field(default_factory=list)
    args: dict = field(default_factory=dict)
    report: str = ""
    error: str = ""
    note: str = ""
    progress: float = 0.0
    paused_reason: str = ""
    v9: str = ""                   # FAST | DEEP | MULTI | EVOLUTION (zeka.select_mode)
    v9_neden: str = ""

    def step(self, sid: str) -> Optional[Step]:
        for s in self.steps:
            if s.id == sid:
                return s
        return None

    def step_output(self, action: str) -> Optional[dict]:
        for s in self.steps:
            if s.action == action and s.output:
                return s.output
        return None

    def to_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if k != "steps"}
        d["steps"] = [s.to_dict() for s in self.steps]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Task":
        steps = [Step(**{k: v for k, v in s.items() if k in Step.__dataclass_fields__}) for s in d.get("steps", [])]
        t = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__ and k != "steps"})
        t.steps = steps
        return t

    def brief(self) -> dict:
        return {"id": self.id, "title": self.title, "state": self.state, "mode": self.mode, "mode_ad": planlib.MODES.get(self.mode, self.mode),
                "v9": self.v9, "v9_ad": zeka.LABEL.get(self.v9, self.v9), "v9_neden": self.v9_neden,
                "kind": self.kind, "priority": self.priority, "origin": self.origin, "created": self.created,
                "started": self.started, "ended": self.ended, "progress": round(self.progress, 3), "error": self.error,
                "note": self.note, "paused_reason": self.paused_reason, "trace_id": self.trace_id,
                "steps": [{"id": s.id, "title": s.title, "agent": s.agent, "action": s.action, "state": s.state,
                           "deps": s.deps, "attempts": s.attempts, "error": s.error, "ozet": (s.output or {}).get("ozet", ""),
                           "started": s.started, "ended": s.ended, "progress": s.progress, "approval_id": s.approval_id,
                           "note": s.note} for s in self.steps],
                "report": self.report[:6000]}


class Engine:
    def __init__(self, path: Optional[Path] = None, start: bool = True, repo_root: Optional[Path] = None) -> None:
        self.path = Path(path or yol.db_path())
        self.bus = olay.Bus(self.path)
        self.audit = denetim.Audit(self.path.parent / "denetim.jsonl")    # kapatma ayarı yok (güvenlik katmanı)
        self.bus.subscribe(self.audit.on_event)
        self.db = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.cv = threading.Condition(self.lock)
        with self.lock:
            self.db.execute("""CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, state TEXT, priority INTEGER,
                created REAL, updated REAL, data TEXT)""")
            self.db.commit()
        self.budget = butce.Budget(self.db, self.lock, self.bus)
        self.budget.hook()
        self.approvals = guvenlik.Approvals(self.db, self.lock, self.bus)
        self.memory = ortak.Memory(self.db, self.lock, self.bus)
        self.incidents = onarim.Incidents(self.db, self.lock, self.bus)
        self.repo_root = Path(repo_root or yol.ROOT)
        self.agents = {a.id: kayit.AgentState(a.id) for a in kayit.AGENTS_LIST}
        self.tasks: dict[str, Task] = {}
        self.running: dict[tuple, object] = {}
        self.paused_all = False
        self.estopped = False
        self.auto_repair = bool(butce.settings().get("oto_onarim", True))
        self.notify: Optional[Callable[[str], None]] = None
        self.clients = 0                                  # bağlı Sistem ekranı sayısı (sunucu günceller)
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=max(1, min(6, butce.settings()["paralel"])),
                                        thread_name_prefix="neural-ajan", initializer=_low_priority)
        from . import kopru
        self.bridge = kopru.Bridge(self)                   # JARVIS'in sesli işleri (araçlar, Studio/Reels) → ajan ağı
        self._load()
        self._hook_router()
        self.bridge.hook()
        self._thread = None
        self._health_thread = None
        if start:
            self.start()

    # ---------------------------------------------------------------- yaşam döngüsü
    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="neural-zamanlayici")
            self._thread.start()
            self._health_thread = threading.Thread(target=self._health_loop, daemon=True, name="neural-saglik")
            self._health_thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        with self.cv:
            self.cv.notify_all()
        for t in list(self.tasks.values()):
            for s in t.steps:
                s.cancel.set()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.budget.unhook()
        self._unhook_router()
        self.bridge.unhook()
        if self._thread is not None:
            self._thread.join(2)
        with self.lock:
            try:
                self.db.commit()
                self.db.close()
            except sqlite3.Error:
                pass
        self.bus.close()

    def _load(self) -> None:
        with self.lock:
            rows = self.db.execute("SELECT data FROM tasks ORDER BY created DESC LIMIT 60").fetchall()
            act = self.db.execute("SELECT data FROM tasks WHERE state NOT IN ('tamamlandi','basarisiz','iptal')").fetchall()
        seen = set()
        for r in list(act) + list(rows):
            try:
                t = Task.from_dict(json.loads(r[0]))
            except (ValueError, TypeError):
                continue
            if t.id in seen:
                continue
            seen.add(t.id)
            if t.origin == "jarvis" and t.state not in TASK_DONE:   # izlenen JARVIS işi: JARVIS kapanınca o iş de bitti
                t.state, t.error = "iptal", "JARVIS kapandığı için izleme kesildi"
                for s in t.steps:
                    if s.state not in TERMINAL:
                        s.state = "iptal"
            if t.state not in TASK_DONE:                       # yarım kalan görev: checkpoint'ten devam beklesin
                for s in t.steps:
                    if s.state in ("calisiyor", "hazir"):
                        s.state = "bekliyor"
                t.state = "duraklatildi"
                t.paused_reason = "JARVIS yeniden başladı; 'kaldığın yerden devam et' ile sürer"
            self.tasks[t.id] = t

    def _save(self, t: Task) -> None:
        with self.lock:
            self.db.execute("INSERT INTO tasks(id,state,priority,created,updated,data) VALUES (?,?,?,?,?,?) "
                            "ON CONFLICT(id) DO UPDATE SET state=excluded.state, updated=excluded.updated, data=excluded.data",
                            (t.id, t.state, t.priority, t.created, time.time(), json.dumps(t.to_dict(), ensure_ascii=False, default=str)))
            self.db.commit()

    def _prune(self) -> None:
        with self.lock:
            n = self.db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            if n > KEEP_TASKS:
                self.db.execute("DELETE FROM tasks WHERE id IN (SELECT id FROM tasks WHERE state IN "
                                "('tamamlandi','basarisiz','iptal') ORDER BY created LIMIT ?)", (n - KEEP_TASKS,))
                self.db.commit()
            done = sorted((t for t in self.tasks.values() if t.state in TASK_DONE), key=lambda t: t.created)
            for t in done[:-60]:
                self.tasks.pop(t.id, None)

    # ---------------------------------------------------------------- olay yardımcıları
    def _emit(self, etype: str, task: Optional[Task] = None, step: Optional[Step] = None, **f) -> dict:
        if task is not None:
            f.setdefault("task_id", task.id)
            f.setdefault("trace_id", task.trace_id)
            f.setdefault("parent_span_id", task.root_span)
        if step is not None:
            f.setdefault("span_id", step.span_id)
            f.setdefault("agent_id", step.agent)
        return self.bus.emit(etype, **f)

    def _agent(self, aid: str) -> kayit.AgentState:
        return self.agents[aid]

    def _set_agent(self, aid: str, status: str, task: Optional[Task] = None, step: Optional[Step] = None) -> None:
        st = self.agents.get(aid)
        if st is None:
            return
        st.status = status
        st.last_at = time.time()
        if task is not None:
            st.task_id = task.id
        if step is not None:
            st.step = step.title

    def _trace(self, aid: str, **f) -> None:
        """Ajanın canlı iş izi (araç, API, model, karşı ajan, veri, başlangıç, sonuç, ilerleme)."""
        st = self.agents.get(aid)
        if st is None:
            return
        for k, v in f.items():
            if hasattr(st, k):
                setattr(st, k, gizli.temizle(v, 120) if isinstance(v, str) else v)

    def _running_of(self, aid: str) -> int:
        n = 0
        for t in self.tasks.values():
            n += sum(1 for s in t.steps if s.agent == aid and s.state == "calisiyor")
        return n

    # ---------------------------------------------------------------- görev oluşturma
    def _llm_pick(self, goal: str) -> Optional[list]:
        try:
            text, _ = self.budget.llm("planlama", kayit.CORE, 2, planlib.llm_pick_prompt(goal), 0.1)
            from studio import llm as sllm
            obj = sllm.extract_json(text)
            kinds = obj.get("turler") if isinstance(obj, dict) else None
            return [str(k) for k in kinds] if isinstance(kinds, list) else None
        except Exception as exc:  # noqa: BLE001
            log.info("Gemini planı seçilemedi: %s", str(exc)[:120])
            return None

    def submit(self, goal: str, origin: str = "ses", priority: int = 3, plan: Optional[planlib.Plan] = None) -> dict:
        goal = gizli.temizle(goal, 600)
        if self.estopped:
            return {"ok": False, "mesaj": "Acil durdurma etkin; önce 'devam et' ile sistemi yeniden başlat."}
        pl = plan or planlib.build(goal, llm_pick=self._llm_pick)
        if pl.level == "basit" or not pl.steps:
            return {"ok": False, "basit": True, "mod": "FAST", "mesaj": pl.note or "Basit istek: ajan sistemi gerekmiyor."}
        if "evrim" in (pl.kind or "").split("+"):
            from . import evrim
            if evrim.evolution_count_today(self) >= evrim.EVOLUTION_PER_DAY:
                return {"ok": False, "mesaj": f"Bugün {evrim.EVOLUTION_PER_DAY} kendini geliştirme görevi çalıştı; sınır doldu "
                                              "(sonsuz döngü koruması). Yarın tekrar denenebilir."}
        tid = "g-" + time.strftime("%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        t = Task(tid, pl.title, goal, pl.kind, pl.mode, pl.level, max(1, min(5, int(priority))), origin, args=dict(pl.args),
                 v9=getattr(pl, "v9", "") or "", v9_neden=getattr(pl, "v9_neden", "") or "")
        audit = Step("guvenlik", "plan_denetimi", "a19", "Plan güvenlik denetimi", max_attempts=1, timeout_s=15)
        t.steps.append(audit)
        for sp in pl.steps:
            act = ajanlar.ACTIONS[sp.action]
            t.steps.append(Step(sp.id, sp.action, act.agent, act.title, dict(sp.args), list(sp.deps) or ["guvenlik"],
                                sp.always, sp.alt, max_attempts=act.attempts, timeout_s=act.timeout_s))
        for s in t.steps:
            s.span_id = olay.new_span()
        with self.lock:
            self.tasks[t.id] = t
            self._save(t)
        self._emit("task.created", t, agent_id=kayit.CORE, status="kuyrukta",
                   payload_summary=f"{t.title} — {zeka.LABEL.get(t.v9, t.v9)} ({planlib.MODES.get(t.mode, t.mode)}), "
                                   f"{len(t.steps)} adım, {len({s.agent for s in t.steps})} ajan",
                   resource_usage={"v9": t.v9, "v9_neden": t.v9_neden})
        with self.cv:
            self.cv.notify_all()
        return {"ok": True, "task_id": t.id, "baslik": t.title, "mod": planlib.MODES.get(t.mode, t.mode),
                "v9": t.v9, "v9_ad": zeka.LABEL.get(t.v9, t.v9), "v9_neden": t.v9_neden,
                "adimlar": [f"{s.title} → {kayit.AGENTS[s.agent].ad}" for s in t.steps]}

    def submit_repair(self, incident_id: str) -> Optional[str]:
        inc = self.incidents.get(incident_id)
        if not inc or not self.auto_repair:
            return None
        res = self.submit(inc["signature"], origin="onarim", priority=2, plan=planlib.build_repair(incident_id, inc["signature"]))
        return res.get("task_id")

    # ---------------------------------------------------------------- zamanlayıcı
    def _loop(self) -> None:
        _low_priority()
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:  # noqa: BLE001
                log.exception("neural zamanlayıcı turu")
            with self.cv:
                self.cv.wait(0.4)

    def _tick(self) -> None:
        now = time.time()
        launch = []
        with self.lock:
            if self.estopped:
                return
            limit = max(1, butce.settings()["paralel"])
            busy = sum(1 for t in self.tasks.values() for s in t.steps if s.state == "calisiyor")
            for t in sorted((t for t in self.tasks.values() if t.state in TASK_ACTIVE and t.origin != "jarvis"),
                            key=lambda t: (t.priority, t.created)):
                if t.state == "kuyrukta":
                    t.state, t.started = "calisiyor", now
                    self._emit("task.started", t, agent_id=kayit.CORE, status="calisiyor", payload_summary=t.title)
                self._advance(t, now)
                if not self.paused_all:
                    for s in t.steps:
                        if s.state == "hazir" and ajanlar.ACTIONS.get(s.action) is not None and ajanlar.ACTIONS[s.action].heavy:
                            ok, why = zeka.resources_ok(True)
                            if not ok:                               # Resource Manager: ağır adım sıraya alınır
                                s.ready_since = s.ready_since or now
                                if now - s.ready_since > RESOURCE_WAIT_S:
                                    self._fail(t, s, f"Kaynak yetersiz ({why}); {RESOURCE_WAIT_S // 60} dk beklendi", retry=False)
                                elif s.note != f"Kaynak bekleniyor: {why}":
                                    s.note = f"Kaynak bekleniyor: {why}"
                                    self._emit("task.waiting", t, s, status="kaynak", payload_summary=f"{s.title}: {why}")
                                continue
                            s.ready_since = 0.0
                        if s.state == "hazir" and busy < limit and self._running_of(s.agent) < kayit.AGENTS[s.agent].paralel:
                            s.state = "calisiyor"
                            s.started = now
                            s.cancel.clear()
                            s.abandoned = False
                            busy += 1
                            launch.append((t, s))
                self._update_task(t, now)
        for t, s in launch:
            try:
                self._handoffs(t, s)
            except Exception:  # noqa: BLE001
                log.debug("mesaj olayı", exc_info=True)
            self.running[(t.id, s.id)] = self._pool.submit(self._run_step, t, s)

    def _advance(self, t: Task, now: float) -> None:
        audit = t.step("guvenlik")
        blocked = audit is not None and audit.state in BAD              # güvenlik denetimi geçmediyse yalnız rapor çalışır
        for s in t.steps:
            if s.state == "bekliyor":
                if s.wait_until > now:
                    continue
                deps = [t.step(d) for d in s.deps if t.step(d) is not None]
                if blocked and s.id not in ("guvenlik", "rapor"):
                    s.state, s.error, s.ended = "atlandi", "Plan güvenlik denetiminden geçmedi", now
                    continue
                if all(d.state == "bitti" for d in deps):
                    s.state = "hazir"
                elif all(d.state in TERMINAL for d in deps):
                    if s.always:
                        s.state = "hazir"
                    else:
                        s.state, s.error = "atlandi", "Önceki adım tamamlanamadı"
                        s.ended = now
                        self._emit("agent.idle", t, s, status="atlandi", payload_summary=f"{s.title}: atlandı (önceki adım yok)")
            elif s.state == "onay":
                st = self.approvals.state_of(t.id, s.id)
                if st == "onaylandi":
                    s.approved, s.state = True, "hazir"
                elif st in ("reddedildi", "iptal"):
                    s.state, s.error, s.ended = "reddedildi", "Kullanıcı onaylamadı; işlem yapılmadı", now
                    self._set_agent(s.agent, "idle")
                    self._emit("agent.idle", t, s, status="reddedildi", payload_summary=f"{s.title}: onay verilmedi")
            elif s.state == "kota" and now >= s.wait_until:
                s.state = "hazir"
                self._emit("agent.retrying", t, s, status="kota", payload_summary=f"{s.title}: kota beklemesi bitti, yeniden")
            elif s.state == "calisiyor" and s.started and now - s.started > s.timeout_s and not s.abandoned:
                s.abandoned = True
                s.cancel.set()
                self._fail(t, s, f"Zaman aşımı ({int(s.timeout_s)} sn)", retry=True)

    def _update_task(self, t: Task, now: float) -> None:
        if all(s.state in TERMINAL for s in t.steps):
            self._finalize(t, now)
            return
        n = len(t.steps)
        prog = sum(1.0 if s.state in TERMINAL else (0.5 * s.progress if s.state == "calisiyor" else 0.0) for s in t.steps) / max(1, n)
        if abs(prog - t.progress) >= 0.04:
            t.progress = prog
            cur = next((s for s in t.steps if s.state == "calisiyor"), None)
            self._emit("task.progress", t, agent_id=kayit.CORE, progress=prog, status=t.state,
                       payload_summary=(cur.title if cur else ""))
        waiting = [s for s in t.steps if s.state in ("onay", "kota")]
        moving = [s for s in t.steps if s.state in ("calisiyor", "hazir")]
        new = "bekliyor" if waiting and not moving else "calisiyor"
        if new != t.state and t.state in TASK_ACTIVE:
            t.state = new
            if new == "bekliyor":
                why = "kullanıcı onayı" if any(s.state == "onay" for s in waiting) else "Gemini kotası"
                self._emit("task.waiting", t, agent_id=kayit.CORE, status="bekliyor", payload_summary=f"{t.title}: {why} bekleniyor")
            self._save(t)

    def _finalize(self, t: Task, now: float) -> None:
        rep = t.step("rapor")
        ok = bool(rep and rep.state == "bitti")
        partial = any(s.state in ("hata", "reddedildi") for s in t.steps)
        t.ended, t.progress = now, 1.0
        if t.state == "iptal":
            pass
        elif ok:
            t.state = "tamamlandi"
            t.report = (rep.output or {}).get("metin", "")
        else:
            t.state = "basarisiz"
            t.error = next((s.error for s in t.steps if s.state == "hata"), "Görev tamamlanamadı")
        summary = (rep.output or {}).get("ozet", "") if ok else t.error
        if t.state == "tamamlandi":
            self._emit("task.completed", t, agent_id=kayit.CORE, status="kismen" if partial else "tamam", progress=1.0,
                       duration_ms=(now - (t.started or t.created)) * 1000, payload_summary=f"{t.title}: {summary}")
        elif t.state == "basarisiz":
            self._emit("task.failed", t, agent_id=kayit.CORE, status="hata", duration_ms=(now - (t.started or t.created)) * 1000,
                       payload_summary=f"{t.title}: {t.error}")
        for aid in {s.agent for s in t.steps}:
            if self._running_of(aid) == 0 and self.agents[aid].status not in ("error",):
                self._set_agent(aid, "idle")
        self._save(t)
        self._prune()
        if self.notify and t.origin != "sim":
            msg = (f"🧠 Neural: \"{t.title}\" " + ("tamamlandı" + (" (bazı adımlar eksik)" if partial else "") + f". {summary}"
                                                    if t.state == "tamamlandi" else f"tamamlanamadı: {t.error}"))
            text = gizli.temizle(msg, 300)
            try:
                try:
                    self.notify(text, origin=t.origin)   # kaynak: sesli istenen gorevin sonucu sesli de soylenir (App)
                except TypeError:
                    self.notify(text)
            except Exception:  # noqa: BLE001
                log.debug("bildirim", exc_info=True)

    # ---------------------------------------------------------------- mesajlar (damarlar)
    def _hop(self, t: Task, path: list, kind: str, summary: str) -> None:
        for a, b in zip(path, path[1:]):
            self._trace(a, peer=b)
            self._trace(b, peer=a)
            self._emit("message.sent", t, agent_id=a, source_agent_id=a, target_agent_id=b, status=kind,
                       payload_summary=summary)
            self._emit("message.received", t, agent_id=b, source_agent_id=a, target_agent_id=b, status=kind,
                       payload_summary=summary)

    def _handoffs(self, t: Task, s: Step) -> None:
        if not s.deps:
            self._hop(t, kayit.route(kayit.CORE, s.agent), "gorev", s.title)
            return
        for d in s.deps:
            dep = t.step(d)
            if dep is None:
                continue
            if dep.id == "guvenlik":                         # denetimden geçen plan: görevi Core dağıtır
                self._hop(t, kayit.route(kayit.CORE, s.agent), "gorev", s.title)
            elif dep.output and dep.agent != s.agent:
                self._hop(t, kayit.route(dep.agent, s.agent), "sonuc", f"{dep.title} → {s.title}: {dep.output.get('ozet', '')}")

    # ---------------------------------------------------------------- adım çalıştırma (iş parçacığı)
    def _step_progress(self, t: Task, s: Step, p: float, note: str = "") -> None:
        s.progress = max(0.0, min(1.0, float(p)))
        self._trace(s.agent, progress=s.progress)
        if note:
            s.note = gizli.temizle(note, 120)

    def _run_step(self, t: Task, s: Step) -> None:
        aid = s.agent
        self.budget.context(t.id, aid)
        s.attempts += 1
        t0 = time.time()
        with self.lock:
            self._set_agent(aid, "active", t, s)
            self.agents[aid].running = self._running_of(aid)
            src = next((t.step(d).agent for d in s.deps if t.step(d) is not None and t.step(d).agent != aid), kayit.CORE)
            self._trace(aid, started_at=time.time(), ok=None, progress=None, tool="", data="", peer=src,
                        model=kayit.AGENTS[aid].model if kayit.AGENTS[aid].model == "deterministik" else "")
        self._emit("agent.activated", t, s, status=s.action, payload_summary=f"{s.title} ({s.attempts}. deneme)"
                   if s.attempts > 1 else s.title, resource_usage={"gorev": t.title, "adim": s.title, "peer": src})
        ctx = Ctx(self, t, s, {d: (t.step(d).output if t.step(d) else None) for d in s.deps})
        try:
            res = ajanlar.ACTIONS[s.action].fn(ctx, **s.args)
            if self._stop.is_set():
                return
            with self.lock:
                if s.abandoned or s.state != "calisiyor":
                    return
                s.output = res if isinstance(res, dict) else ajanlar.out(str(res))
                s.state, s.ended, s.progress = "bitti", time.time(), 1.0
                self._trace(aid, ok=True, tool="")
                st = self.agents[aid]
                st.busy_ms += (s.ended - t0) * 1000
                st.done += 1
                st.last_result = s.output.get("ozet", "")
                self._set_agent(aid, "done" if self._running_of(aid) == 0 else "active")
                self._save(t)
            self._emit("agent.completed", t, s, status="bitti", duration_ms=(time.time() - t0) * 1000,
                       payload_summary=s.output.get("ozet", ""))
            if s.id == "guvenlik":                            # denetim sonucu Kalite üzerinden Core'a döner
                self._hop(t, kayit.route(aid, kayit.CORE), "denetim", s.output.get("ozet", ""))
        except NeedApproval as exc:
            with self.lock:
                if s.abandoned:
                    return
                s.approval_id = self.approvals.request(t.id, s.id, aid, exc.tool, exc.summary, t.trace_id, s.span_id)
                s.state = "onay"
                self._set_agent(aid, "approval", t, s)
                self._save(t)
            self._hop(t, kayit.route(aid, kayit.CORE), "onay", exc.summary)
        except LimitReached as exc:
            with self.lock:
                if s.abandoned:
                    return
                if exc.kind in ("kota", "gunluk"):
                    s.state = "kota"
                    s.wait_until = time.time() + max(30.0, exc.wait_s)
                    s.attempts = max(0, s.attempts - 1)
                    s.note = exc.detail
                    self._set_agent(aid, "waiting", t, s)
                else:
                    self._fail(t, s, exc.detail, retry=False)
                self._save(t)
            self._emit("budget.limit_reached", t, s, status=exc.kind, payload_summary=exc.detail)
        except Cancelled:
            with self.lock:
                if s.state == "calisiyor":
                    s.state, s.ended, s.error = "iptal", time.time(), "İptal edildi"
                self._set_agent(aid, "idle")
                self._save(t)
        except Blocked as exc:
            with self.lock:
                if not s.abandoned:
                    self._fail(t, s, str(exc), retry=False, status="engellendi")
                    self._save(t)
        except Soft as exc:
            with self.lock:
                if not s.abandoned:
                    self._fail(t, s, str(exc), retry=True)
                    self._save(t)
        except Exception as exc:  # noqa: BLE001 - kod hatası: kayıt + (gerekirse) kendini onarma
            if self._stop.is_set():
                return
            tb = traceback.format_exc()
            log.warning("neural adım hatası %s/%s: %s", t.id, s.id, exc)
            final = False
            with self.lock:
                if not s.abandoned:
                    final = self._fail(t, s, f"{type(exc).__name__}: {exc}", retry=True)
                    self._save(t)
            if final and t.origin not in ("onarim", "sim") and isinstance(exc, CODE_ERRORS):
                self._incident(t, s, exc, tb)
        finally:
            self.budget.context("", "")
            self.running.pop((t.id, s.id), None)
            with self.cv:
                self.agents[aid].running = self._running_of(aid)
                self.cv.notify_all()

    def _fail(self, t: Task, s: Step, msg: str, retry: bool = True, status: str = "hata") -> bool:
        """Yeniden dene / alternatif / başarısız. True = kesin başarısız."""
        msg = gizli.temizle(msg, 240)
        st = self.agents[s.agent]
        st.last_error = msg
        if retry and s.attempts < s.max_attempts:
            s.state, s.wait_until, s.error = "bekliyor", time.time() + 2.0 * s.attempts, msg
            self._set_agent(s.agent, "retrying", t, s)
            self._emit("agent.retrying", t, s, status="yeniden", payload_summary=f"{s.title}: {msg} — {s.attempts + 1}. deneme")
            return False
        if s.alt and not s.used_alt and s.alt.get("action") in ajanlar.ACTIONS:
            act = ajanlar.ACTIONS[s.alt["action"]]
            s.used_alt, s.action, s.agent, s.args = True, act.name, act.agent, dict(s.alt.get("args") or {})
            s.attempts, s.state, s.title = 0, "bekliyor", act.title + " (alternatif)"
            self._emit("agent.retrying", t, s, status="alternatif", payload_summary=f"Alternatif yöntem: {act.title} ({msg})")
            return False
        s.state, s.ended, s.error = "hata", time.time(), msg
        st.failed += 1
        self._trace(s.agent, ok=False, tool="")
        self._set_agent(s.agent, "error", t, s)
        self._emit("agent.failed", t, s, status=status, payload_summary=f"{s.title}: {msg}")
        return True

    def _incident(self, t: Task, s: Step, exc: BaseException, tb: str) -> None:
        try:
            iid = self.incidents.open(t.id, s.id, s.agent, exc, tb, self.repo_root)
            if iid:
                self._hop(t, kayit.route(s.agent, "a13"), "hata", f"Hata kaydı {iid}: {type(exc).__name__}")
                self.submit_repair(iid)
        except Exception:  # noqa: BLE001
            log.exception("hata kaydı açılamadı")

    # ---------------------------------------------------------------- denetim komutları
    def _find(self, task_id: Optional[str]) -> Optional[Task]:
        if task_id:
            return self.tasks.get(task_id)
        act = [t for t in self.tasks.values() if t.state in TASK_ACTIVE | {"duraklatildi"}]
        return max(act, key=lambda t: t.created) if act else None

    def pause(self, task_id: Optional[str] = None) -> str:
        with self.lock:
            t = self._find(task_id)
            if t is None or t.state not in TASK_ACTIVE:
                return "Duraklatılacak çalışan görev yok."
            if t.origin == "jarvis":
                return "Bu JARVIS işi (Studio/Reels) duraklatılamaz; istersen iptal edebilirsin."
            t.state, t.paused_reason = "duraklatildi", "kullanıcı duraklattı"
            self._save(t)
        self._emit("task.paused", t, agent_id=kayit.CORE, status="duraklatildi", payload_summary=t.title)
        return f"\"{t.title}\" duraklatıldı (çalışan adım bitince yeni adım başlamaz)."

    def resume(self, task_id: Optional[str] = None) -> str:
        with self.lock:
            ts = [self.tasks[task_id]] if task_id and task_id in self.tasks else \
                [t for t in self.tasks.values() if t.state == "duraklatildi"]
            ts = [t for t in ts if t.state == "duraklatildi"]
            for t in ts:
                t.state, t.paused_reason = "calisiyor", ""
                self._save(t)
            self.paused_all = False
        for t in ts:
            self._emit("task.resumed", t, agent_id=kayit.CORE, status="calisiyor", payload_summary=t.title)
        with self.cv:
            self.cv.notify_all()
        return (f"{len(ts)} görev kaldığı yerden sürüyor." if ts else "Duraklatılmış görev yok.")

    def retry_failed(self, task_id: Optional[str] = None) -> str:
        with self.lock:
            cands = [self.tasks[task_id]] if task_id and task_id in self.tasks else \
                sorted((t for t in self.tasks.values() if t.state == "basarisiz"), key=lambda t: -t.created)[:1]
            done = []
            for t in cands:
                if t.state != "basarisiz":
                    continue
                for s in t.steps:
                    if s.state in ("hata", "atlandi"):
                        s.state, s.attempts, s.error, s.wait_until = "bekliyor", 0, "", 0.0
                if t.step("rapor"):
                    t.step("rapor").state = "bekliyor"
                t.state, t.ended, t.error = "calisiyor", 0.0, ""
                self._save(t)
                done.append(t)
        for t in done:
            self._emit("task.resumed", t, agent_id=kayit.CORE, status="yeniden", payload_summary=f"{t.title}: başarısız adımlar yeniden")
        with self.cv:
            self.cv.notify_all()
        return f"{len(done)} görevin başarısız adımları checkpoint'ten yeniden başlatıldı." if done else "Yeniden denenecek başarısız görev yok."

    def cancel(self, task_id: Optional[str] = None, why: str = "kullanıcı iptal etti") -> str:
        with self.lock:
            t = self._find(task_id)
            if t is None or t.state in TASK_DONE:
                return "İptal edilecek görev yok."
            if t.origin == "jarvis":                           # izlenen JARVIS işi: asıl işi iptal et (bitişi işin kendisi bildirir)
                return self.bridge.cancel(t.id) or "Bu JARVIS işi buradan iptal edilemiyor."
            now = time.time()
            for s in t.steps:
                if s.state not in TERMINAL:
                    s.cancel.set()
                    s.state, s.ended, s.error = "iptal", now, why
            t.state, t.ended, t.error = "iptal", now, why
            self.approvals.cancel_task(t.id)
            for aid in {s.agent for s in t.steps}:
                self._set_agent(aid, "idle")
            self._save(t)
        self._emit("task.cancelled", t, agent_id=kayit.CORE, status="iptal", payload_summary=f"{t.title}: {why}")
        return f"\"{t.title}\" iptal edildi."

    def pause_all(self) -> str:
        with self.lock:
            ts = [t for t in self.tasks.values() if t.state in TASK_ACTIVE and t.origin != "jarvis"]
        for t in ts:
            self.pause(t.id)
        with self.lock:
            self.paused_all = True
        return f"{len(ts)} görev duraklatıldı; yeni adım başlamıyor."

    def emergency_stop(self) -> str:
        with self.lock:
            self.estopped = True
            ts = [t for t in self.tasks.values() if t.state in TASK_ACTIVE | {"duraklatildi"}]
        for t in ts:
            self.cancel(t.id, "acil durdurma")
        n = self.approvals.cancel_all()
        self.bus.emit("system.emergency_stop", agent_id=kayit.CORE, status="durduruldu",
                      payload_summary=f"Acil durdurma: {len(ts)} görev iptal, {n} onay isteği kapatıldı")
        return f"Acil durdurma: {len(ts)} görev durduruldu, {n} bekleyen onay kapatıldı. Yeniden başlatmak için 'devam et'."

    def release(self) -> str:
        with self.lock:
            was = self.estopped
            self.estopped = False
            self.paused_all = False
        if was:
            self.bus.emit("system.resumed", agent_id=kayit.CORE, status="hazir", payload_summary="Acil durdurma kaldırıldı")
        return self.resume() if not was else "Acil durdurma kaldırıldı; yeni görev kabul ediliyor."

    def rollback(self, incident_id: str = "", by: str = "") -> str:
        """JARVIS'in kendi uyguladığı (aktarılan) yamayı ana çalışma ağacından geri alır. Yalnız kullanıcı kararıyla çağrılır
        (Sistem ekranı ya da sesli onay); entegrasyon testi başarısızsa geri alma ayrıca otomatiktir (onarim.entegrasyon_testi)."""
        if by not in ("arayuz", "ses"):
            return "Geri alma yalnız kullanıcı kararıyla (Sistem ekranı ya da sesli onay) yapılır."
        from . import evrim
        cands = [i for i in self.incidents.listing(50) if i.get("state") in ("aktarildi", "dogrulandi")]
        inc = next((i for i in cands if i["id"] == incident_id), None) if incident_id else (cands[0] if cands else None)
        if inc is None:
            return "Geri alınacak (JARVIS'in uyguladığı) bir düzeltme yok."
        pf = yol.data_dir() / "onarim" / f"{inc['id']}.patch"
        ok, msg = evrim.rollback(pf, self.repo_root)
        self.incidents.update(inc["id"], state="geri_alindi" if ok else inc["state"])
        self.audit.append("kod.geri_alma", f"{inc['id']} ({inc['signature']}): {msg}", status="tamam" if ok else "olmadi",
                          agent_id="a18")
        return msg

    def decide(self, approval_id: str, yes: bool, by: str) -> str:
        res = self.approvals.decide(approval_id, yes, by)
        with self.cv:
            self.cv.notify_all()
        return res

    # ---------------------------------------------------------------- Gemini Live araç olayları (Core)
    def _hook_router(self) -> None:
        try:
            import router
            if self._router_obs not in router.OBSERVERS:
                router.OBSERVERS.append(self._router_obs)
        except Exception:  # noqa: BLE001
            pass

    def _unhook_router(self) -> None:
        try:
            import router
            if self._router_obs in router.OBSERVERS:
                router.OBSERVERS.remove(self._router_obs)
        except Exception:  # noqa: BLE001
            pass

    def _router_obs(self, stage: str, name: str, ms: float, ok: bool) -> None:
        if getattr(self.budget.local, "task_id", ""):
            return
        self.bridge.tool(stage, name, ms, ok)          # aracı işi yapan ajana atfeder (yoksa Core doğrudan)

    # ---------------------------------------------------------------- sağlık
    _gpu_cache: tuple = (0.0, None)

    def _gpu(self) -> Optional[dict]:
        t, val = self._gpu_cache
        if time.time() - t < 10:
            return val
        val = None
        try:
            import subprocess
            r = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3,
                               creationflags=0x08000000)
            if r.returncode == 0 and r.stdout.strip():
                name, util, used, total = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
                val = {"ad": name, "kullanim": float(util), "vram_mb": float(used), "vram_toplam_mb": float(total)}
        except Exception:  # noqa: BLE001
            val = None
        self._gpu_cache = (time.time(), val)
        return val

    def health(self) -> dict:
        out: dict = {"olcum": time.time()}
        try:
            import psutil
            p = psutil.Process()
            out["cpu"] = psutil.cpu_percent(interval=None)
            vm = psutil.virtual_memory()
            out["ram"] = vm.percent
            out["ram_jarvis_mb"] = round(p.memory_info().rss / 1e6)
        except Exception:  # noqa: BLE001
            out["cpu"] = out["ram"] = None
        out["gpu"] = self._gpu()
        since = time.time() - 24 * 3600
        tasks = [t for t in self.tasks.values() if t.created >= since]
        steps = [s for t in tasks for s in t.steps if s.state in ("bitti", "hata")]
        out["adim_basarili"] = sum(1 for s in steps if s.state == "bitti")
        out["adim_hatali"] = sum(1 for s in steps if s.state == "hata")
        out["ajan_hata_orani"] = round(out["adim_hatali"] / len(steps), 3) if steps else None
        out["gorev_tamam"] = sum(1 for t in tasks if t.state == "tamamlandi")
        out["gorev_hata"] = sum(1 for t in tasks if t.state == "basarisiz")
        lat = self.bus.query(types=("tool.completed",), since_ts=time.time() - 3600, limit=400)
        ds = [e["duration_ms"] for e in lat if e.get("duration_ms") is not None]
        out["arac_gecikme_ms"] = round(sum(ds) / len(ds)) if ds else None
        out["arac_gecikme_ornek"] = len(ds)
        u = self.budget.usage()
        out["butce"] = u
        out["v9"] = {"bilesenler": zeka.components_check(), "uyarilar": zeka.warnings(self), "api_ag": _api_summary(),
                     "denetim": self.audit.verify()}
        out["bilesenler"] = {
            "zamanlayici": bool(self._thread and self._thread.is_alive()),
            "olay_veritabani": True,
            "gemini_son_basari": u.get("son_basari"),
            "sistem_ekrani_baglanti": self.clients,
            "acil_durdurma": self.estopped,
        }
        return out

    def _health_loop(self) -> None:
        while not self._stop.wait(10):
            if self.clients <= 0:
                continue
            try:
                h = self.health()
                self.bus.emit("system.health_updated", agent_id=kayit.CORE, status="olcum",
                              payload_summary=f"CPU %{h.get('cpu')}, RAM %{h.get('ram')}",
                              resource_usage={k: h.get(k) for k in ("cpu", "ram", "ram_jarvis_mb", "gpu", "ajan_hata_orani",
                                                                   "arac_gecikme_ms")})
            except Exception:  # noqa: BLE001
                log.debug("sağlık ölçümü", exc_info=True)

    # ---------------------------------------------------------------- görev-kanal etkinliği
    def active_channels(self) -> dict:
        """{kanal: [görev,...]}: çalışan her görevin GERÇEKTEN kullandığı kanallar + şu an çalışan adımların atama yolu.
        Bir kanal onu kullanan bütün görevler bitene kadar aktif kalır (arayüz bunu kesintisiz yanık gösterir)."""
        with self.lock:
            live = [t for t in self.tasks.values() if t.state in TASK_ACTIVE | {"duraklatildi"}]
            running = [(t.id, s.agent, s.state) for t in live for s in t.steps if s.state in ("calisiyor", "onay", "kota")]
        out: dict = {}
        for t in live:
            for e in self.bus.query(task_id=t.id, types=("message.sent",), limit=1500):
                if e.get("source_agent_id") and e.get("target_agent_id"):
                    out.setdefault(kayit.channel_id(e["source_agent_id"], e["target_agent_id"]), set()).add(t.id)
        for tid, aid, _ in running:
            path = kayit.route(kayit.CORE, aid)
            for a, b in zip(path, path[1:]):
                out.setdefault(kayit.channel_id(a, b), set()).add(tid)
        return {k: sorted(v) for k, v in out.items()}

    # ---------------------------------------------------------------- anlık durum (API / arayüz / ses)
    def snapshot(self) -> dict:
        now = time.time()
        with self.lock:
            tasks = sorted(self.tasks.values(), key=lambda t: -t.created)
            active = [t.brief() for t in tasks if t.state not in TASK_DONE]
            recent = [t.brief() for t in tasks if t.state in TASK_DONE][:40]
            agents = {aid: asdict(st) for aid, st in self.agents.items()}
        msgs = self.bus.query(types=("message.sent",), since_ts=now - 60, limit=400)
        links: dict = {}
        for e in msgs:
            for a in (e["source_agent_id"], e["target_agent_id"]):
                links.setdefault(a, set()).add(kayit.channel_id(e["source_agent_id"], e["target_agent_id"]))
        for aid, st in agents.items():
            st["links"] = sorted(links.get(aid, ()))
            ag = kayit.AGENTS[aid]
            st.update(ad=ag.ad, dept=ag.dept, rol=ag.rol, model=ag.model, araclar=list(ag.araclar))
        today = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        n_active = sum(1 for a in agents.values() if a["status"] in ("active", "retrying"))
        errors = [a for a in agents.values() if a["status"] == "error"]
        state = ("ACİL DURDURMA" if self.estopped else "DURAKLATILDI" if self.paused_all else
                 "ÇALIŞIYOR" if active else "HAZIR")
        recent_tools = self.bus.query(types=("tool.started",), limit=40)
        kanal = self.active_channels()
        son_sesli = next((e for e in reversed(recent_tools) if (e.get("resource_usage") or {}).get("kaynak") == "gemini_live"), None)
        return {
            "yapi": kayit.describe(),
            "ajanlar": agents,
            "son_sesli": son_sesli,
            "kanal_aktif": kanal,
            "gorevler": active,
            "gecmis": recent,
            "onaylar": self.approvals.pending(),
            "olaylar": self.incidents.listing(10),
            "sayaclar": {"toplam_birim": len(kayit.AGENTS), "aktif_ajan": n_active,
                         "veri_aktarimi_dk": len(msgs), "veri_aktarimi_bugun": self.bus.count(("message.sent",), today),
                         "tamamlanan_bugun": self.bus.count(("task.completed",), today),
                         "hata_ajan": len(errors), "genel_durum": state},
            "butce": self.budget.usage(),
            "son_seq": self.bus.last_seq(),
            "mod": "gercek",
            "duraklatildi": self.paused_all, "acil": self.estopped,
            "hafiza": {"istatistik": self.memory.stats()},
            "v9": {"modlar": zeka.LABEL, "uyarilar": zeka.warnings(self), "api_ag": _api_summary(),
                   "denetim_son": self.audit.recent(5)},
            "zaman": now,
        }


def _api_summary() -> dict:
    try:
        import api_ag
        return api_ag.summary()
    except Exception:  # noqa: BLE001
        return {}
