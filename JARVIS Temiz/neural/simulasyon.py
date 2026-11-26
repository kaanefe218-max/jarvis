"""Simülasyon modu: arayüzde ajan akışını göstermek için SAHTE olaylar — gerçek moddan tamamen ayrı.

* Kendi bellek-içi veriyolunu kullanır (`olay.Bus(":memory:", sim=True)`, her olayda sim=1): gerçek geçmişe, sayaçlara,
  bütçeye ya da görev kuyruğuna ASLA yazmaz; hiçbir araç/API çağırmaz.
* Senaryolar gerçek plan şablonlarından (plan.py) ve gerçek kanal yollarından (kayit.route) türetilir; böylece gösterilen akış
  gerçek sistemin yapısıyla aynıdır ama içerik "SİMÜLASYON" etiketlidir.
* Otomatik oynatma, hız (0.25x-4x), duraklat/sürdür, aşama ileri/geri, hata ve onay enjeksiyonu.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

from . import kayit, olay, plan as planlib

SCENARIOS = {
    "studyo": ("AI Stüdyo (Shorts)", "uzay hakkında shorts videosu hazırla"),
    "arastirma": ("Araştırma", "yapay zeka ajanları hakkında araştırma raporu hazırla"),
    "yazilim": ("Yazılım geliştirme / test", "testleri çalıştır ve sistem sağlığını kontrol et"),
    "onarim": ("Kendini onarma", None),
    "coklu": ("Çoklu görev", None),
    "bosta": ("Boşta", None),
}


def _frames_for(p: planlib.Plan, tid: str, fail: Optional[str] = None, approve_at: Optional[str] = None) -> list[list]:
    """Planı topolojik dalgalara böler; her dalga = bir aşama (ileri/geri gezinme birimi)."""
    steps = [planlib.StepSpec("guvenlik", "plan_denetimi")] + p.steps
    for s in p.steps:
        if not s.deps:
            s.deps = ["guvenlik"]
    done: set = set()
    frames: list[list] = [[("task.created", {"task_id": tid, "agent_id": kayit.CORE, "status": "kuyrukta",
                                              "payload_summary": f"[SİMÜLASYON] {p.title}"})]]
    agent_of = {s.id: (s.agent if s.id != "guvenlik" else "a19") for s in steps}
    title_of = {s.id: s.id for s in steps}
    while len(done) < len(steps):
        wave = [s for s in steps if s.id not in done and all(d in done for d in s.deps)]
        if not wave:
            break
        fr = []
        for s in wave:
            ag = agent_of[s.id]
            srcs = [agent_of[d] for d in s.deps if d != "guvenlik"] or [kayit.CORE]
            for src in srcs:
                path = kayit.route(src, ag)
                for a, b in zip(path, path[1:]):
                    fr.append(("message.sent", {"task_id": tid, "agent_id": a, "source_agent_id": a, "target_agent_id": b,
                                                "status": "gorev" if src == kayit.CORE else "sonuc",
                                                "payload_summary": f"[SİMÜLASYON] {title_of.get((s.deps or ['core'])[0], '')} → {s.id}"}))
            fr.append(("agent.activated", {"task_id": tid, "agent_id": ag, "status": s.id,
                                           "payload_summary": f"[SİMÜLASYON] {s.id}"}))
        frames.append(fr)
        fr2 = []
        for s in wave:
            ag = agent_of[s.id]
            if fail and s.id == fail:
                fr2.append(("agent.retrying", {"task_id": tid, "agent_id": ag, "status": "yeniden",
                                               "payload_summary": "[SİMÜLASYON] geçici hata, yeniden deneniyor"}))
                fr2.append(("agent.failed", {"task_id": tid, "agent_id": ag, "status": "hata",
                                             "payload_summary": "[SİMÜLASYON] adım başarısız"}))
            elif approve_at and s.id == approve_at:
                fr2.append(("approval.requested", {"task_id": tid, "agent_id": ag, "status": "bekliyor",
                                                   "payload_summary": "[SİMÜLASYON] kullanıcı onayı isteniyor"}))
            else:
                fr2.append(("tool.completed", {"task_id": tid, "agent_id": ag, "status": "sim", "duration_ms": 0,
                                               "payload_summary": "[SİMÜLASYON] araç (çağrılmadı)"}))
                fr2.append(("agent.completed", {"task_id": tid, "agent_id": ag, "status": "bitti",
                                                "payload_summary": f"[SİMÜLASYON] {s.id} tamam"}))
            done.add(s.id)
        frames.append(fr2)
        frames.append([("task.progress", {"task_id": tid, "agent_id": kayit.CORE, "progress": len(done) / len(steps),
                                          "payload_summary": f"[SİMÜLASYON] {len(done)}/{len(steps)}"})])
    frames.append([("task.completed" if not fail else "task.failed",
                    {"task_id": tid, "agent_id": kayit.CORE, "status": "tamam" if not fail else "hata", "progress": 1.0,
                     "payload_summary": f"[SİMÜLASYON] {p.title}"})])
    return frames


def build(name: str, inject: str = "") -> list[list]:
    if name == "bosta":
        return [[("system.mode", {"agent_id": kayit.CORE, "status": "bosta",
                                  "payload_summary": "[SİMÜLASYON] Boşta: ağ görünür, akış yok"})]]
    if name == "onarim":
        p = planlib.build_repair("sim", "ZeroDivisionError:ornek.py:hesapla")
        frames = [[("agent.failed", {"task_id": "sim-hata", "agent_id": "a11", "status": "hata",
                                     "payload_summary": "[SİMÜLASYON] Kripto analisti: ZeroDivisionError"})],
                  [("incident.opened", {"agent_id": "a11", "status": "acik",
                                        "payload_summary": "[SİMÜLASYON] hata kaydı → Yazılım departmanı"})]]
        return frames + _frames_for(p, "sim-onarim", approve_at="aktar" if inject != "hata" else None,
                                    fail="test" if inject == "hata" else None)
    if name == "coklu":
        out: list[list] = []
        parts = [_frames_for(planlib.build(g), f"sim-{i}") for i, g in enumerate(
            ["yapay zeka araştırma raporu hazırla", "bitcoin piyasasını analiz et", "testleri çalıştır ve sistem sağlığını kontrol et"])]
        for k in range(max(len(x) for x in parts)):
            out.append([ev for x in parts if k < len(x) for ev in x[k]])
        return out
    goal = SCENARIOS.get(name, SCENARIOS["arastirma"])[1]
    p = planlib.build(goal)
    if inject == "hata":
        return _frames_for(p, f"sim-{name}", fail=p.steps[2].id if len(p.steps) > 2 else None)
    if inject == "onay" or name == "studyo":
        return _frames_for(p, f"sim-{name}", approve_at="yayin" if name == "studyo" else p.steps[-2].id)
    return _frames_for(p, f"sim-{name}")


class Simulator:
    def __init__(self) -> None:
        self.bus = olay.Bus(":memory:", sim=True)
        self.name, self.frames, self.i = "", [], 0
        self.speed, self.playing = 1.0, False
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        threading.Thread(target=self._loop, daemon=True, name="neural-sim").start()

    def snapshot(self) -> dict:
        return {"yapi": kayit.describe(), "ajanlar": {a.id: {"id": a.id, "status": "idle", "ad": a.ad, "dept": a.dept,
                                                            "rol": a.rol} for a in kayit.AGENTS_LIST},
                "gorevler": [], "gecmis": [], "onaylar": [], "sayaclar": {"toplam_birim": len(kayit.AGENTS)},
                "son_seq": self.bus.last_seq(), "mod": "sim", "senaryo": self.name, "asama": self.i,
                "asama_sayisi": len(self.frames), "oynuyor": self.playing, "hiz": self.speed,
                "senaryolar": {k: v[0] for k, v in SCENARIOS.items()}}

    def _reset_marker(self) -> None:
        self.bus.emit("system.mode", agent_id=kayit.CORE, status="sim_reset",
                      payload_summary=f"[SİMÜLASYON] {SCENARIOS.get(self.name, ('',))[0]}")

    def _play_frame(self, k: int) -> None:
        for etype, f in self.frames[k]:
            self.bus.emit(etype, **f)

    def command(self, cmd: str, body: dict) -> str:
        with self._lock:
            if cmd == "start":
                name = str(body.get("senaryo") or "arastirma")
                if name not in SCENARIOS:
                    return "Bilinmeyen senaryo."
                self.name, self.frames, self.i = name, build(name, str(body.get("enjekte") or "")), 0
                self.playing = True
                self._reset_marker()
            elif cmd == "pause":
                self.playing = False
            elif cmd == "resume":
                self.playing = bool(self.frames)
            elif cmd == "speed":
                self.speed = max(0.25, min(4.0, float(body.get("hiz") or 1.0)))
            elif cmd == "next":
                self.playing = False
                if self.i < len(self.frames):
                    self._play_frame(self.i)
                    self.i += 1
            elif cmd == "prev":
                self.playing = False
                target = max(0, self.i - 1)
                self._reset_marker()
                for k in range(target):
                    self._play_frame(k)
                self.i = target
            elif cmd == "stop":
                self.playing, self.frames, self.i = False, [], 0
                self._reset_marker()
            else:
                return "Bilinmeyen simülasyon komutu."
            self._wake.set()
            return f"Simülasyon: {SCENARIOS.get(self.name, ('-',))[0]} — aşama {self.i}/{len(self.frames)}" + \
                   (" (oynuyor)" if self.playing else "")

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(0.9 / max(0.25, self.speed))
            self._wake.clear()
            with self._lock:
                if self.playing and self.i < len(self.frames):
                    self._play_frame(self.i)
                    self.i += 1
                    if self.i >= len(self.frames):
                        self.playing = False

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
