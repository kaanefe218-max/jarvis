"""JARVIS işleri → sinir ağı köprüsü (KULLANICI İSTEĞİ 2026-11-26: "JARVIS işini yapıyor ama hangi ajanı kullandığını
ya da ajan kullanıp kullanmadığını bilmiyorum").

JARVIS'in sesli isteklerle yaptığı GERÇEK işler ağda görünür; sahte hareket yoktur:
* Gemini Live araç çağrısı (router.OBSERVERS): aracın yeteneğine sahip ajana atfedilir. Core → (yönetici) → ajan "görev"
  mesajı, ajan aktif, araç sonucu, ajan tamam/hata, birkaç saniye sonra boşta. Ajanı olmayan kişisel işler (hava, uygulama,
  hafıza, PC...) "JARVIS Core doğrudan" olarak yalnız çekirdekte görünür.
* Uzun işler (Studio "günün videosu"/Shorts/restorasyon, Reels): hattın KENDİ aşama bildirimleri (studio.pipeline.OBSERVERS,
  reels.OBSERVERS) canlı bir "JARVIS işi" görevine dönüşür; her aşama o işi yapan ajanın adımıdır, aşama değişince sonuç bir
  önceki ajandan sonrakine kanal üzerinden aktarılır. İş bitince/iptal/hata görev de öyle biter. Bu görevler motor tarafından
  ÇALIŞTIRILMAZ (origin="jarvis"), yalnız izlenir; iptal edilirse asıl işin iptali çağrılır.
* V9 (AI Studio ↔ Neural): üretim başarıyla bitince aynı göreve iki GERÇEK adım eklenir: Kalite kapısı (Sonuç ve Kalite
  Doğrulama, a17: studyo_kalite.check_video — teknik + slayt gibi video + monoton ses + montaj + dizide karakter kilidi) ve
  Stüdyo hafızası (Hafıza ve Deneyim, a22: studyo_hafiza.record + ortak hafızaya "deneyim"). Kapıdan geçemeyen video
  kullanıcıya söylenir; hiçbir şey silinmez/yüklenmez.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from . import gizli, kayit, olay

log = logging.getLogger("jarvis.neural.kopru")

# Gemini Live aracı → işi yapan ajan (yetenek sahibi). Listede olmayan araçlar: JARVIS Core doğrudan.
TOOL_AGENT = {
    "web_lookup": "a01", "research_start": "a01", "rakip_kanal": "a01", "job_history": "a22", "get_news": "a02", "viral_analyze": "a02",
    "get_rates": "a10", "get_stock": "a10", "get_gold": "a10", "crypto_lookup": "a11",
    "daily_brief": "a20", "set_reminder": "a20", "list_reminders": "a20",
    "kanal_uret": "a05", "make_reels": "a05", "reels_status": "a05", "reels_cancel": "a05", "reels_open_folder": "a05",
    "studio_analyze": "a05", "studio_make": "a05", "studio_restore": "a05", "studio_yt": "a05", "studio_render": "a07",
    "studio_captions": "a08", "studio_status": "a05", "studio_cancel": "a05", "studio_yt_open": "a05",
    "make_shorts": "a05", "shorts_status": "a05",
    "yt_analitik": "a05", "yt_yorumlar": "a05",
    "dizi_olustur": "a05", "dizi_bolum": "a05", "dizi_durum": "a05", "dizi_devam": "a05", "dizi_iptal": "a05", "dizi_ac": "a05",
    "dizi_yayinla": "a05", "dizi_ogren": "a05",
    # Operasyon: bilgisayar/araç kontrolü (a21) ve hafıza/deneyim (a22)
    "open_app": "a21", "open_website": "a21", "pc_do": "a21", "pc_app": "a21", "pc_browser": "a21", "pc_window": "a21",
    "pc_volume": "a21", "pc_input": "a21", "pc_files": "a21", "pc_status": "a21", "pc_command": "a21", "pc_spotify": "a21",
    "pc_screenshot": "a21", "pc_clipboard": "a21", "screen_look": "a21",
    "memory_save": "a22", "memory_search": "a22", "memory_manage": "a22", "remember": "a22", "forget": "a22",
    "add_note": "a22", "delete_note": "a22", "project_update": "a22", "task_manage": "a20", "add_event": "a20",
}
for _n in ("yt_yayin", "yt_yukle", "yt_yayinla", "yt_altyazi_yukle", "yt_kanal_durum", "yt_baglan", "yt_kanal_uygula", "yt_video_yonet",
           "yt_video_sil", "yt_liste", "yt_yorum_yonet", "yt_envanter", "yt_gorsel", "yt_studio", "yt_kanal_kur", "yt_kanal_olustur",
           "yt_yorum_cevapla"):
    TOOL_AGENT.setdefault(_n, "a05")
SKIP_TOOLS = {"confirm_action"}                       # onay akışı: ayrı onay olayları zaten var

# Studio aşama grubu (studio.pipeline.phase) → ajan
STUDIO_PHASE = {"araştırma": ("a02", "Kaynak/trend araştırması"), "an analizi": ("a07", "Anların analizi ve karşılaştırma"),
                "indirme": ("a07", "Kaynak görüntünün alınması"), "yerel analiz": ("a07", "Görüntü/ses analizi"),
                "render": ("a07", "Kurgu ve video üretimi"), "doğrulama": ("a17", "Çıktı doğrulama"),
                "yayın paketi": ("a05", "Yayın paketi (yükleme yok)"), "başlangıç": ("a05", "Üretim planı"),
                "diğer": ("a05", "Stüdyo işi")}
# Reels aşama metni (anahtar kelime) → ajan
REELS_STAGE = (("viral", "a02", "Viral/trend analizi"), ("metin", "a06", "Senaryo yazımı"), ("senaryo", "a06", "Senaryo iyileştirme"),
               ("tekrar deniyorum", "a06", "Senaryo (Gemini yoğun, yeniden)"), ("seslendir", "a08", "Seslendirme"),
               ("fotoğraf", "a09", "Görsel bulma"), ("video", "a07", "Video kodlama"), ("başlıyor", "a05", "Üretim planı"))
IDLE_AFTER_S = 4.0
LIVE_API = {"web_lookup": "Web araması (Tavily/DuckDuckGo)", "get_news": "Google Haberler RSS", "viral_analyze": "Gemini API + web",
            "research_start": "Web + Gemini (atıflı rapor)", "get_rates": "Frankfurter (ECB)", "get_stock": "Finnhub API",
            "get_gold": "Alpha Vantage / gold-api", "crypto_lookup": "CoinGecko API", "daily_brief": "Yerel özet (hava/kur/haber)",
            "kanal_uret": "Studio: yt-dlp + Gemini (izleme) + FFmpeg", "make_reels": "Reels: Gemini + Edge TTS + FFmpeg",
            "studio_render": "FFmpeg", "studio_captions": "faster-whisper + FFmpeg", "yt_analitik": "YouTube Analytics API"}
PHASE_API = {"araştırma": "YouTube (yt-dlp) + web", "an analizi": "Gemini API (video izleme)", "indirme": "yt-dlp + FFmpeg",
             "yerel analiz": "FFmpeg + yerel analiz (ASR/sahne)", "render": "FFmpeg (NVENC/x264)", "doğrulama": "FFmpeg (ffprobe)",
             "yayın paketi": "Gemini + yerel dosya (YÜKLEME YOK)", "başlangıç": "Studio", "diğer": "Studio"}
REELS_API = {"a02": "Gemini + web (viral)", "a06": "Gemini API", "a08": "Gemini TTS / Edge TTS", "a09": "Pexels/Pixabay/Wikimedia",
             "a07": "FFmpeg", "a05": "Reels motoru"}


DIZI_API = {"a02": "Web (Tavily/DuckDuckGo) + Gemini", "a06": "Gemini API (senaryo)", "a05": "Yapımcı (yerel)",
            "a09": "Yerel kukla/mekân motoru", "a08": "Kokoro TTS (yerel) + montaj",
            "a07": "Yerel render + FFmpeg (NVENC)", "a17": "FFmpeg ölçüm + Gemini (hikâye eleştirisi)",
            "a05_yayin": "Gemini (yayın metni) — YÜKLEME YOK"}


def live_api(name: str) -> str:
    return LIVE_API.get(name) or ("YouTube Data API" if name.startswith("yt_") else "Studio" if name.startswith("studio_") else "")


def agent_for_tool(name: str) -> Optional[str]:
    if name in TOOL_AGENT:
        return TOOL_AGENT[name]
    if name.startswith("yt_"):
        return "a05"
    if name.startswith("pc_"):
        return "a21"
    if name.startswith("studio_"):
        return "a05"
    return None


def _gate_on() -> bool:
    try:
        from . import butce
        return bool(butce.settings().get("kalite_kapisi", True))
    except Exception:  # noqa: BLE001
        return True


def _outputs(f: dict, limit: int = 5) -> list[str]:
    """Bitiş bildirimindeki çıktı videoları: 'file' / 'files' ya da 'folder' içinde işin başından sonra yazılmış .mp4'ler."""
    out: list[str] = []
    for x in ([f.get("file")] if f.get("file") else []) + list(f.get("files") or []):
        if x and str(x).lower().endswith(".mp4") and Path(x).is_file() and str(x) not in out:
            out.append(str(x))
    folder = f.get("folder")
    if not out and folder and Path(folder).is_dir():
        since = float(f.get("since") or 0)
        vids = sorted((p for p in Path(folder).glob("*.mp4") if p.stat().st_mtime >= since - 5 and p.stat().st_size > 20_000),
                      key=lambda p: p.stat().st_mtime)
        out = [str(p) for p in vids]
    return out[:limit]


def reels_agent(stage: str) -> tuple[str, str]:
    s = (stage or "").lower()
    for key, aid, title in REELS_STAGE:
        if key in s:
            return aid, title
    return "a05", "Reels işi"


class Bridge:
    def __init__(self, engine) -> None:
        self.e = engine
        self.lock = threading.RLock()
        self.jobs: dict[str, str] = {}                # kaynak işin jetonu → izlenen görev kimliği
        self.cancels: dict[str, Callable[[], object]] = {}
        self.last_pct: dict[str, float] = {}

    # ---------------------------------------------------------------- Gemini Live araç çağrıları
    def tool(self, stage: str, name: str, ms: float, ok: bool) -> None:
        if name in SKIP_TOOLS or name.startswith("neural_"):
            return
        aid = agent_for_tool(name)
        e = self.e
        usage = {"kaynak": "gemini_live", "ajan": aid or "core"}
        if stage == "start":
            e.bus.emit("tool.started", agent_id=kayit.CORE, status=name, resource_usage=usage,
                       payload_summary=f"Gemini Live aracı: {name}" + (f" → {kayit.AGENTS[aid].ad}" if aid else " (JARVIS Core doğrudan)"))
            if aid:
                self._hop(kayit.route(kayit.CORE, aid), "gorev", f"Sesli istek: {name}")
                with e.lock:
                    e._set_agent(aid, "active")
                    e.agents[aid].step = f"Sesli istek: {name}"
                    e._trace(aid, tool=name, api=live_api(name), started_at=time.time(), ok=None, progress=None, peer=kayit.CORE,
                             data="", model="")
                e.bus.emit("agent.activated", agent_id=aid, status=name, payload_summary=f"Sesli istek: {name}",
                           resource_usage={**usage, "arac": name, "api": live_api(name), "peer": kayit.CORE})
            return
        e.bus.emit("tool.completed" if ok else "tool.failed", agent_id=kayit.CORE, status=name, duration_ms=ms, resource_usage=usage,
                   payload_summary=f"Gemini Live: {name} ({'tamam' if ok else 'hata'})" + (f" — {kayit.AGENTS[aid].ad}" if aid else ""))
        if not aid:
            return
        with e.lock:
            st = e.agents[aid]
            st.tool_calls += 1
            st.busy_ms += ms
            if ok:
                st.done += 1
                st.last_result = f"{name} tamam ({ms / 1000:.1f} sn)"
            else:
                st.failed += 1
                st.last_error = f"{name} hata verdi"
            e._set_agent(aid, "done" if ok else "error")
            e._trace(aid, tool="", ok=bool(ok))
        e.bus.emit("agent.completed" if ok else "agent.failed", agent_id=aid, status=name, duration_ms=ms, resource_usage=usage,
                   payload_summary=f"{name} {'tamamlandı' if ok else 'hata verdi'}")
        self._hop(kayit.route(aid, kayit.CORE), "sonuc", f"{name} sonucu Core'a")
        if ok:
            threading.Timer(IDLE_AFTER_S, self._idle, args=(aid, time.time())).start()

    def _idle(self, aid: str, since: float = 0.0) -> None:
        e = self.e
        with e.lock:
            st = e.agents.get(aid)
            if st is None or st.status != "done" or st.last_at > since + 0.001 or e._running_of(aid) or any(
                    t.origin == "jarvis" and t.state == "calisiyor" and any(s.agent == aid and s.state == "calisiyor" for s in t.steps)
                    for t in e.tasks.values()):
                return
            e._set_agent(aid, "idle")
        e.bus.emit("agent.idle", agent_id=aid, status="bosta", payload_summary="Sesli istek bitti, ajan boşta")

    def _hop(self, path: list, kind: str, summary: str, task=None) -> None:
        for a, b in zip(path, path[1:]):
            f = {"agent_id": a, "source_agent_id": a, "target_agent_id": b, "status": kind, "payload_summary": summary}
            if task is not None:
                f.update(task_id=task.id, trace_id=task.trace_id, parent_span_id=task.root_span)
            self.e.bus.emit("message.sent", **f)
            self.e.bus.emit("message.received", **{**f, "agent_id": b})

    # ---------------------------------------------------------------- uzun işler (Studio / Reels)
    def job(self, source: str, token: str, event: str, **f) -> None:
        try:
            if event == "start":
                self._start(source, token, f.get("what") or source, f.get("detail") or "", f.get("cancel"))
            elif event == "phase":
                if source == "dizi" and f.get("agent") in kayit.AGENTS:      # dizi işçisi uzmanı kendisi bildirir
                    aid, title = f["agent"], str(f.get("role") or "Dizi yapımı")
                    api = DIZI_API.get(aid, "Dizi stüdyosu (yerel)")
                else:
                    aid, title = (STUDIO_PHASE.get(f.get("phase") or "diğer", STUDIO_PHASE["diğer"]) if source == "studio"
                                  else reels_agent(f.get("stage", "")))
                    api = PHASE_API.get(f.get("phase") or "diğer", "Studio") if source == "studio" else REELS_API.get(aid, "Reels")
                self._phase(token, aid, title, f.get("stage", ""), f.get("pct"), api)
            elif event == "progress":
                self._progress(token, f.get("pct"), f.get("stage", ""))
            elif event == "end":
                self._end(token, f.get("state") or "bitti", f.get("message") or "", source=source,
                          files=_outputs(f), meta={k: f.get(k) for k in ("series", "tts", "kind") if f.get(k) is not None})
        except Exception:  # noqa: BLE001 - köprü asla asıl işi bozmaz
            log.exception("neural köprü olayı")

    def _task(self, token: str):
        tid = self.jobs.get(token)
        return self.e.tasks.get(tid) if tid else None

    def _start(self, source: str, token: str, what: str, detail: str, cancel: Optional[Callable] = None) -> None:
        from .motor import Step, Task
        e = self.e
        title = f"JARVIS işi: {what}" + (f" — {detail}" if detail else "")
        tid = "j-" + time.strftime("%m%d-%H%M%S") + "-" + olay.new_span()[:4]
        t = Task(tid, gizli.temizle(title, 140), title, f"jarvis_{source}", "izleme", "orta", 3, "jarvis", state="calisiyor",
                 started=time.time(), args={"kaynak": source})
        lead = Step("plan", "izleme", "a05", "Üretim planı (Stüdyo Yöneticisi)", state="calisiyor", started=time.time())
        lead.span_id = olay.new_span()
        t.steps.append(lead)
        with e.lock:
            e.tasks[tid] = t
            self.jobs[token] = tid
            if cancel:
                self.cancels[tid] = cancel
            e._set_agent("a05", "active", t, lead)
            e._save(t)
        e._emit("task.created", t, agent_id=kayit.CORE, status="calisiyor",
                payload_summary=f"{t.title} — sesli istekle başlayan JARVIS işi (ajan ağında canlı izleniyor)")
        e._emit("task.started", t, agent_id=kayit.CORE, status="calisiyor", payload_summary=t.title)
        self._hop(kayit.route(kayit.CORE, "a05"), "gorev", t.title, t)
        e._emit("agent.activated", t, lead, status="izleme", payload_summary=lead.title)

    def _close_step(self, t, s, state: str = "bitti", note: str = "") -> None:
        e = self.e
        e._trace(s.agent, tool="", ok=(state == "bitti") if state in ("bitti", "hata") else None)
        s.state, s.ended, s.progress = state, time.time(), 1.0 if state == "bitti" else s.progress
        if note:
            s.output = {"ozet": gizli.temizle(note, 200), "metin": gizli.temizle(note, 400)}
        st = e.agents[s.agent]
        st.busy_ms += (s.ended - (s.started or s.ended)) * 1000
        if state == "bitti":
            st.done += 1
            st.last_result = s.title
        e._set_agent(s.agent, "done" if state == "bitti" else ("error" if state == "hata" else "idle"))
        e._emit("agent.completed" if state == "bitti" else "agent.failed" if state == "hata" else "agent.idle", t, s,
                status=state, duration_ms=(s.ended - (s.started or s.ended)) * 1000, payload_summary=f"{s.title}: {state}")

    def _phase(self, token: str, aid: str, title: str, stage: str, pct, api: str = "") -> None:
        from .motor import Step
        e = self.e
        with e.lock:
            t = self._task(token)
            if t is None or t.state != "calisiyor":
                return
            cur = next((s for s in reversed(t.steps) if s.state == "calisiyor"), None)
            if cur is not None and cur.agent == aid and cur.title.startswith(title):
                cur.note = gizli.temizle(stage, 120)
                return
            prev_agent = cur.agent if cur is not None else kayit.CORE
            if cur is not None:
                self._close_step(t, cur, note=cur.note or cur.title)
            s = Step(f"a{len(t.steps)}", "izleme", aid, f"{title} ({kayit.AGENTS[aid].ad})", state="calisiyor", started=time.time(),
                     note=gizli.temizle(stage, 120))
            s.span_id = olay.new_span()
            t.steps.append(s)
            e._set_agent(aid, "active", t, s)
            e.agents[aid].step = s.title
            if pct is not None:
                t.progress = max(t.progress, min(0.98, float(pct) / 100))
            e._trace(aid, tool=title, api=api, data=stage, started_at=time.time(), ok=None, peer=prev_agent,
                     progress=(float(pct) / 100 if pct is not None else None))
            e._save(t)
        if prev_agent != aid:
            self._hop(kayit.route(prev_agent, aid), "sonuc" if prev_agent != kayit.CORE else "gorev", f"{t.title}: {title}", t)
        e._emit("agent.activated", t, s, status="izleme", payload_summary=f"{title}: {stage}",
                resource_usage={"arac": title, "api": api, "veri": gizli.temizle(stage, 120), "peer": prev_agent,
                                "gorev": t.title, "adim": s.title})
        e._emit("task.progress", t, agent_id=kayit.CORE, progress=t.progress, status="calisiyor", payload_summary=s.title)

    def _progress(self, token: str, pct, stage: str) -> None:
        e = self.e
        with e.lock:
            t = self._task(token)
            if t is None or pct is None or t.state != "calisiyor":
                return
            p = max(t.progress, min(0.98, float(pct) / 100))
            if p - self.last_pct.get(t.id, 0.0) < 0.04:
                return
            self.last_pct[t.id] = p
            t.progress = p
            cur = next((s for s in reversed(t.steps) if s.state == "calisiyor"), None)
            if cur is not None and stage:
                cur.note = gizli.temizle(stage, 120)
            if cur is not None:
                e._trace(cur.agent, data=stage, progress=p)
        e._emit("task.progress", t, agent_id=(cur.agent if cur is not None else kayit.CORE), progress=p, status="calisiyor",
                payload_summary=stage or t.title, resource_usage={"veri": gizli.temizle(stage, 120)} if stage else None)

    def _end(self, token: str, state: str, message: str, source: str = "", files: Optional[list] = None,
             meta: Optional[dict] = None) -> None:
        e = self.e
        with e.lock:
            t = self._task(token)
            self.jobs.pop(token, None)
            if t is None or t.state not in ("calisiyor", "bekliyor"):
                return
            ok = state in ("bitti", "hazır", "tamam")
            failed = state == "hata"
            for s in t.steps:
                if s.state == "calisiyor":
                    self._close_step(t, s, "bitti" if ok else ("hata" if failed else "iptal"), message if ok else "")
        if ok and files and os.environ.get("JARVIS_NO_STUDIO_GATE") != "1" and _gate_on():
            threading.Thread(target=self._post_production, args=(t, source, files, meta or {}, state, message), daemon=True,
                             name="neural-kalite-kapisi").start()
            return
        self._finish_job(t, ok, failed, state, message)

    # ---------------------------------------------------------------- üretim sonrası: kalite kapısı + stüdyo hafızası
    def _add_step(self, t, aid: str, title: str, prev: str):
        from .motor import Step
        e = self.e
        s = Step(f"a{len(t.steps)}", "izleme", aid, title, state="calisiyor", started=time.time())
        s.span_id = olay.new_span()
        with e.lock:
            t.steps.append(s)
            e._set_agent(aid, "active", t, s)
            e._save(t)
        self._hop(kayit.route(prev, aid), "sonuc", f"{t.title}: {title}", t)
        e._emit("agent.activated", t, s, status="izleme", payload_summary=title)
        return s

    def _post_production(self, t, source: str, files: list, meta: dict, state: str, message: str) -> None:
        e = self.e
        verdicts, summary = [], ""
        try:
            import studyo_kalite
            prev = t.steps[-1].agent if t.steps else "a05"
            gate = self._add_step(t, "a17", "Kalite kapısı (Sonuç ve Kalite Doğrulama Uzmanı)", prev)
            bible = None
            if source == "dizi" and meta.get("series"):
                try:
                    from dizi import bible as dbible
                    bible = dbible.load(meta["series"])
                except Exception:  # noqa: BLE001
                    bible = None
            kind = "shorts"
            for f in files[:5]:
                e._trace("a17", tool="kalite_kapisi", api="FFmpeg ölçüm (hareket, perde, LUFS, sessizlik)", data=Path(f).name)
                speech = "asmr" not in Path(f).name.lower()        # restorasyon/ASMR Shorts'u bilerek anlatımsızdır
                r = studyo_kalite.check_video(f, kind, bible, speech, 120.0, str(meta.get("tts") or ""))
                verdicts.append((f, r))
            passed = [v for v in verdicts if v[1].get("gecti")]
            summary = (f"{len(passed)}/{len(verdicts)} video kalite kapısını geçti" +
                       "".join(f"; {Path(f).name}: {r['puan']}/10" + (f" — {r['sorunlar'][0]}" if r.get("sorunlar") else "")
                               for f, r in verdicts[:3]))
            with e.lock:
                self._close_step(t, gate, "bitti", summary)
            mem = self._add_step(t, "a22", "Stüdyo hafızası (Hafıza ve Deneyim Uzmanı)", "a17")
            import studyo_hafiza
            for f, r in verdicts:
                rec = studyo_hafiza.record(source or "studio", t.title, f, r, kaynak="jarvis")
                try:
                    e.memory.put("a22", "deneyim", e.memory.key_of("uretim", rec["id"]),
                                 {"imza": f"üretim:{source}", "sonuc": "gecti" if r.get("gecti") else "kaldi", "baslik": t.title,
                                  "puan": r.get("puan"), "sorunlar": r.get("sorunlar")[:4]}, source="studyo_kalite", verified=True,
                                 task_id=t.id, trace_id=t.trace_id)
                except Exception:  # noqa: BLE001
                    log.debug("ortak hafızaya yazılamadı", exc_info=True)
            lessons = studyo_hafiza.lessons(source or None)
            with e.lock:
                self._close_step(t, mem, "bitti", f"{len(verdicts)} üretim kaydedildi" + (f"; ders: {lessons[0]}" if lessons else ""))
        except Exception as exc:  # noqa: BLE001 - kapı asıl işi bozmaz
            log.exception("kalite kapısı")
            summary = f"Kalite kapısı çalışamadı: {type(exc).__name__}"
            with e.lock:
                for s in t.steps:
                    if s.state == "calisiyor":
                        self._close_step(t, s, "hata", summary)
        failed_gate = [v for v in verdicts if not v[1].get("gecti")]
        msg = message + (f"\n\nKalite kapısı: {summary}" if summary else "")
        self._finish_job(t, True, False, state, msg)
        if failed_gate and e.notify:
            f, r = failed_gate[0]
            try:
                e.notify(gizli.temizle(f"🎬 Kalite kapısı: {Path(f).name} eşiği geçemedi ({r['puan']}/10) — "
                                       + "; ".join(r.get("sorunlar")[:2]), 300))
            except Exception:  # noqa: BLE001
                log.debug("bildirim", exc_info=True)

    def _finish_job(self, t, ok: bool, failed: bool, state: str, message: str) -> None:
        e = self.e
        with e.lock:
            t.ended, t.progress = time.time(), 1.0 if ok else t.progress
            t.state = "tamamlandi" if ok else ("basarisiz" if failed else "iptal")
            t.report = gizli.temizle(message, 3000)
            if failed:
                t.error = gizli.temizle(message, 240)
            self.cancels.pop(t.id, None)
            e._save(t)
        last = t.steps[-1].agent if t.steps else kayit.CORE
        self._hop(kayit.route(last, kayit.CORE), "sonuc", f"{t.title}: {state}", t)
        etype = "task.completed" if ok else ("task.failed" if failed else "task.cancelled")
        e._emit(etype, t, agent_id=kayit.CORE, status=state, progress=t.progress,
                duration_ms=(t.ended - t.started) * 1000, payload_summary=f"{t.title}: {gizli.temizle(message, 160) or state}")
        for aid in {s.agent for s in t.steps}:
            threading.Timer(IDLE_AFTER_S, self._idle, args=(aid, time.time())).start()

    def cancel(self, tid: str) -> Optional[str]:
        """İzlenen JARVIS işini iptal et: asıl işin iptali çağrılır (bitişi hattın kendi 'iptal' bildirimiyle gelir)."""
        fn = self.cancels.get(tid)
        if fn is None:
            return None
        try:
            return str(fn() or "İptal isteği gönderildi.")
        except Exception as exc:  # noqa: BLE001
            return f"İptal edilemedi: {exc}"

    # ---------------------------------------------------------------- kancalar
    def hook(self) -> None:
        try:
            from studio import pipeline
            if self._studio not in pipeline.OBSERVERS:
                pipeline.OBSERVERS.append(self._studio)
        except Exception:  # noqa: BLE001
            log.debug("studio kancası kurulamadı", exc_info=True)
        try:
            import reels
            if self._reels not in reels.OBSERVERS:
                reels.OBSERVERS.append(self._reels)
        except Exception:  # noqa: BLE001
            log.debug("reels kancası kurulamadı", exc_info=True)
        try:
            from dizi import yapim
            if self._dizi not in yapim.OBSERVERS:
                yapim.OBSERVERS.append(self._dizi)
        except Exception:  # noqa: BLE001
            log.debug("dizi kancası kurulamadı", exc_info=True)

    def unhook(self) -> None:
        for mod, fn in (("studio.pipeline", self._studio), ("reels", self._reels), ("dizi.yapim", self._dizi)):
            try:
                import importlib
                m = importlib.import_module(mod)
                if fn in m.OBSERVERS:
                    m.OBSERVERS.remove(fn)
            except Exception:  # noqa: BLE001
                pass

    def _studio(self, token: str, event: str, **f) -> None:
        if event == "start":
            def cancel():
                from studio import pipeline
                return pipeline.STUDIO.cancel()
            f["cancel"] = cancel
        self.job("studio", token, event, **f)

    def _dizi(self, token: str, event: str, **f) -> None:
        self.job("dizi", token, event, **f)      # iptal işlevi start alanında yapim'dan gelir

    def _reels(self, token: str, event: str, **f) -> None:
        if event == "start":
            def cancel():
                import reels
                return reels.cancel()
            f["cancel"] = cancel
        self.job("reels", token, event, **f)
