"""Otonom gorev motoru (v1, GUVENLI): hedef -> Gemini plani -> izinli arac adimlari -> rapor.

Tasarim (kasitli olarak dar ve guvenli):
* Plani yalniz Gemini yapar (Ollama/yerel model yok). Plan JSON'dur ve KATI dogrulanir: yalnizca SAFE_STEPS beyaz listesindeki araclar,
  yalnizca bildirilen argumanlar, en fazla MAX_STEPS adim. Beyaz liste disindaki arac (dosya silme, uygulama kapatma, klavye/fare,
  komut calistirma, mesaj gonderme, odeme...) asla calistirilmaz; yeni arac eklemek bilincli kod degisikligi ister.
* Adimlar `router.dispatch` ile calisir (hata yalitimi + performans kaydi). Onay isteyen bir sonuc gelirse adim ATLANIR ve bekleyen onay temizlenir.
* Her adim arasinda iptal ve duraklatma kontrol edilir; sonuc metinleri sinirli tutulur; son calismalar `ajan_gecmisi.json`'a yazilir.
* Sonuc raporunu yine Gemini yazar (yalnizca adim ciktilarina dayanarak); Gemini yoksa ham adim sonuclari rapor olur.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.ajan")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
HISTORY_FILE = Path(os.environ.get("JARVIS_AJAN_FILE") or (APP_DIR / "ajan_gecmisi.json"))
MAX_STEPS = 6
MAX_RESULT = 1500
KEEP_RUNS = 15

# arac -> (izinli argumanlar, aciklama, yazar mi). 'yazar' adimlari raporda belirtilir (yalnizca yerel ve geri alinabilir kayitlar).
SAFE_STEPS: dict[str, dict] = {
    "web_lookup": {"args": ("query",), "desc": "İnternette arar, kısa kaynak alıntıları döner", "writes": False},
    "memory_search": {"args": ("query",), "desc": "Kalıcı hafızada (kullanıcı bilgileri, projeler) arar", "writes": False},
    "get_weather": {"args": ("location",), "desc": "Hava durumu (location boşsa kullanıcının konumu)", "writes": False},
    "sys_info": {"args": (), "desc": "İşlemci, bellek, disk, pil durumu", "writes": False},
    "list_notes": {"args": (), "desc": "Son notları listeler", "writes": False},
    "list_reminders": {"args": (), "desc": "Hatırlatıcıları listeler", "writes": False},
    "list_events": {"args": (), "desc": "Yaklaşan takvim etkinlikleri", "writes": False},
    "list_timers": {"args": (), "desc": "Aktif zamanlayıcılar", "writes": False},
    "task_manage": {"args": ("action",), "desc": "Kalıcı görev listesi (yalnız action=list)", "writes": False,
                    "fixed": {"action": "list"}},
    "get_news": {"args": ("topic", "count"), "desc": "Güncel haber başlıkları (topic boşsa manşetler)", "writes": False},
    "get_rates": {"args": ("from_cur", "to_cur", "amount"), "desc": "Döviz kuru / para çevirme (boşsa dolar ve euro kaç TL)", "writes": False},
    "get_stock": {"args": ("symbol",), "desc": "ABD hisse fiyatı (şirket adı ya da sembol; yalnız bilgi)", "writes": False},
    "get_gold": {"args": ("metal",), "desc": "Altın/gümüş fiyatı: ons dolar, gram TL tahmini (yalnız bilgi)", "writes": False},
    "daily_brief": {"args": ("location",), "desc": "Günlük özet: tarih, hava, hatırlatıcı, takvim, görev, kur, manşet", "writes": False},
    "add_note": {"args": ("text",), "desc": "Kısa not kaydeder", "writes": True},
}


@dataclass
class Step:
    n: int
    tool: str
    args: dict
    why: str = ""
    state: str = "pending"       # pending | running | done | error | skipped | cancelled
    result: str = ""
    ms: int = 0


@dataclass
class Run:
    id: int
    goal: str
    state: str = "planning"      # planning | running | paused | done | error | cancelled
    steps: list = field(default_factory=list)
    report: str = ""
    error: str = ""
    note: str = ""
    started: float = field(default_factory=time.time)
    ended: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        for s in d["steps"]:
            s["result"] = s["result"][:300]
        return d


# ---------------------------------------------------------------- plan
def catalog_text() -> str:
    lines = []
    for name, spec in SAFE_STEPS.items():
        a = ", ".join(spec["args"]) or "argümansız"
        lines.append(f"- {name}({a}): {spec['desc']}")
    return "\n".join(lines)


def plan_prompt(goal: str) -> str:
    return (
        "Sen JARVIS'in görev planlayıcısısın. Kullanıcının hedefine ulaşmak için SADECE aşağıdaki araçlardan en fazla "
        f"{MAX_STEPS} adımlık, en kısa planı yap. Araç dışı hiçbir şey (dosya silme, uygulama açma/kapama, mesaj gönderme, satın alma) planlama.\n"
        "Gerekmiyorsa adım ekleme (boş liste olabilir). Aynı aracı aynı argümanla tekrarlama.\n"
        f"ARAÇLAR:\n{catalog_text()}\n\n"
        f"HEDEF: {goal.strip()[:500]}\n\n"
        'SADECE şu JSON\'u döndür: {"adimlar":[{"arac":"...","arglar":{"...":"..."},"neden":"kısa gerekçe"}],"not":"isteğe bağlı kısa not"}'
    )


def validate_plan(obj) -> tuple[list[Step], str]:
    """Gemini'nin JSON'unu katı dogrular. Gecersiz/izinsiz adimlar sessizce elenir (not'a yazilir)."""
    if isinstance(obj, list):
        obj = {"adimlar": obj}
    if not isinstance(obj, dict):
        return [], "Plan okunamadı."
    raw = obj.get("adimlar") or obj.get("steps") or []
    steps: list[Step] = []
    seen = set()
    dropped = []
    if not isinstance(raw, list):
        return [], "Plan biçimi geçersiz."
    for it in raw:
        if not isinstance(it, dict):
            continue
        tool = str(it.get("arac") or it.get("tool") or "").strip()
        spec = SAFE_STEPS.get(tool)
        if spec is None:
            dropped.append(tool or "?")
            continue
        args_in = it.get("arglar") or it.get("args") or {}
        if not isinstance(args_in, dict):
            args_in = {}
        args = {k: str(v)[:300] for k, v in args_in.items() if k in spec["args"] and isinstance(v, (str, int, float))}
        args.update(spec.get("fixed", {}))
        key = (tool, json.dumps(args, sort_keys=True, ensure_ascii=False))
        if key in seen:
            continue
        seen.add(key)
        steps.append(Step(len(steps) + 1, tool, args, str(it.get("neden") or it.get("why") or "")[:160]))
        if len(steps) >= MAX_STEPS:
            break
    note = str(obj.get("not") or obj.get("note") or "")[:200]
    if dropped:
        note = (note + " " if note else "") + "İzin verilmeyen adımlar elendi: " + ", ".join(dict.fromkeys(dropped)) + "."
    return steps, note


def make_plan(goal: str, ask: Optional[Callable] = None) -> tuple[list[Step], str]:
    """Hedefi Gemini ile planlar. `ask(prompt) -> (nesne, kaynak)`; varsayilan studio.llm.ask_json (yalniz Gemini)."""
    if ask is None:
        from studio import llm
        ask = lambda p: llm.ask_json(p, "auto", None, True)  # noqa: E731
    obj, src = ask(plan_prompt(goal))
    if obj is None:
        raise RuntimeError("Gemini plan üretemedi (anahtar yok, kota dolu ya da internet yok).")
    return validate_plan(obj)


# ---------------------------------------------------------------- calistirma
class Cancelled(Exception):
    pass


class Ajan:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ids = 0
        self.current: Optional[Run] = None
        self._pause = threading.Event()          # set = duraklatilmis
        self.version = 0                          # arayuz degisiklik algilar

    # ---- denetim
    def pause(self) -> bool:
        r = self.current
        if r is None or r.state not in ("running", "planning"):
            return False
        self._pause.set()
        return True

    def resume(self) -> bool:
        if not self._pause.is_set():
            return False
        self._pause.clear()
        return True

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def _touch(self, on_update: Optional[Callable]) -> None:
        self.version += 1
        if on_update:
            try:
                on_update(self.current)
            except Exception:  # noqa: BLE001
                log.debug("ajan on_update hatasi", exc_info=True)

    # ---- ana is
    def run(self, goal: str, check: Optional[Callable[[], None]] = None, on_update: Optional[Callable] = None,
            ask: Optional[Callable] = None, say: Optional[Callable[[str], str]] = None,
            handlers: Optional[dict] = None) -> Run:
        """Senkron calisir (arka plan is parcaciginda cagir). check(): iptalde istisna firlatir (panel.tasks.Cancelled)."""
        goal = (goal or "").strip()
        if len(goal) < 4:
            raise ValueError("Hedefi biraz daha açık yaz.")
        check = check or (lambda: None)
        with self._lock:
            if self.current is not None and self.current.state in ("planning", "running", "paused"):
                raise RuntimeError("Zaten çalışan bir otonom görev var.")
            self._ids += 1
            run = self.current = Run(self._ids, goal)
            self._pause.clear()
        self._touch(on_update)
        try:
            steps, note = make_plan(goal, ask)
            run.steps, run.note = steps, note
            run.state = "running"
            self._touch(on_update)
            if handlers is None:
                import araclar
                handlers = araclar.HANDLERS
            import router
            for st in run.steps:
                self._wait_while_paused(run, check, on_update)
                check()
                st.state = "running"
                self._touch(on_update)
                t0 = time.perf_counter()
                res = router.dispatch(st.tool, st.args, handlers)
                st.ms = int((time.perf_counter() - t0) * 1000)
                if res.startswith("ONAY GEREKİYOR"):
                    try:
                        import onay
                        onay.confirm(False)                 # bekleyen onayi temizle: otonom gorev onay istemez
                    except Exception:  # noqa: BLE001
                        pass
                    st.state, st.result = "skipped", "Bu adım onay gerektiriyor; otonom görevde atlandı."
                elif res.startswith(("BAŞARISIZ", "İşlem sırasında hata", "Bu araç verilen bilgilerle çalışmadı", "Böyle bir araç yok")):
                    st.state, st.result = "error", res[:MAX_RESULT]
                else:
                    st.state, st.result = "done", res[:MAX_RESULT]
                self._touch(on_update)
            check()
            run.report = self._report(run, say)
            run.state = "done"
        except Exception as exc:  # noqa: BLE001
            if type(exc).__name__ == "Cancelled":
                run.state = "cancelled"
                run.error = "İptal edildi."
                for st in run.steps:
                    if st.state in ("pending", "running"):
                        st.state = "cancelled"
                self._finish(run, on_update)
                raise
            run.state, run.error = "error", str(exc)[:300]
            log.warning("otonom gorev hatasi: %s", exc)
        self._finish(run, on_update)
        return run

    def _wait_while_paused(self, run: Run, check: Callable, on_update) -> None:
        if not self._pause.is_set():
            return
        run.state = "paused"
        self._touch(on_update)
        while self._pause.is_set():
            check()
            time.sleep(0.1)
        run.state = "running"
        self._touch(on_update)

    def _report(self, run: Run, say: Optional[Callable[[str], str]]) -> str:
        done = [s for s in run.steps if s.state == "done"]
        raw = "\n\n".join(f"[{s.n}] {s.tool} {json.dumps(s.args, ensure_ascii=False)}\n{s.result}" for s in done)
        if not run.steps:
            body = "Araç adımı gerekmedi."
        elif not done:
            return "Hiçbir adım başarıyla tamamlanamadı: " + "; ".join(f"{s.tool}: {s.state}" for s in run.steps)
        else:
            body = raw
        prompt = ("Aşağıdaki araç çıktılarına DAYANARAK kullanıcının hedefi için kısa, net bir Türkçe sonuç raporu yaz. "
                  "Çıktılarda olmayan bilgiyi uydurma; eksik/başarısız adım varsa belirt. Madde işaretli, en fazla 12 satır.\n\n"
                  f"HEDEF: {run.goal}\n\nÇIKTILAR:\n{body[:7000]}")
        try:
            if say is None:
                from studio import llm
                say = lambda p: llm.gemini(p, 0.2, 40_000, None)  # noqa: E731
            text = (say(prompt) or "").strip()
            if text:
                return text
        except Exception as exc:  # noqa: BLE001
            log.info("ajan raporu Gemini ile yazilamadi: %s", str(exc)[:100])
        return "(Gemini raporu yazamadı; ham sonuçlar)\n\n" + body[:4000]

    # ---- gecmis
    def _finish(self, run: Run, on_update) -> None:
        run.ended = time.time()
        self._touch(on_update)
        try:
            import saglamlik
            hist = saglamlik.oku_json(HISTORY_FILE, [])
            hist = (hist if isinstance(hist, list) else []) + [run.to_dict()]
            saglamlik.yaz_json(HISTORY_FILE, hist[-KEEP_RUNS:])
        except Exception:  # noqa: BLE001
            log.debug("ajan gecmisi yazilamadi", exc_info=True)

    def history(self) -> list[dict]:
        try:
            import saglamlik
            h = saglamlik.oku_json(HISTORY_FILE, [])
            return h if isinstance(h, list) else []
        except Exception:  # noqa: BLE001
            return []


AJAN = Ajan()
