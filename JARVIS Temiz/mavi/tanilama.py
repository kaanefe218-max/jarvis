"""Açılış tanılaması (şartname §14): sinematik açılış sürerken arka planda GERÇEK kontroller.

* Kontroller paralel çalışır, her biri zaman aşımı denetimlidir (asılı kalan kontrol "zaman aşımı" olur, açılışı tutmaz).
* "Tüm sistemler aktif, efendim." YALNIZ zorunlu kontroller `ok` ve hiçbir kontrol `hata` değilse söylenir.
  Aksi halde hangi servisin hazır olmadığı söylenir; yanlış başarı bildirimi verilmez.
* İsteğe bağlı bir modülün hatası `uyari`dır: JARVIS çalışır, yalnız arayüz/sesli rapor o modülü adıyla anar.
* Hata veren kontrolün güvenli yeniden bağlantı eylemi (`onar`) varsa BİR kez denenir ve kontrol yeniden çalışır.
"""
from __future__ import annotations

import concurrent.futures as cf
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("jarvis.mavi.tanilama")

OK, WARN, FAIL = "ok", "uyari", "hata"
SUCCESS_LINE = "Tüm sistemler aktif, efendim."


@dataclass
class Probe:
    id: str
    ad: str
    fn: Callable[[], tuple]          # (durum, ayrıntı)
    zorunlu: bool = True
    onar: Optional[Callable[[], None]] = None
    zaman_asimi: float = 4.0


@dataclass
class Rapor:
    kontroller: list = field(default_factory=list)
    sure_ms: int = 0

    @property
    def hazir(self) -> bool:
        return all(c["durum"] == OK for c in self.kontroller if c["zorunlu"]) and not any(
            c["durum"] == FAIL for c in self.kontroller)

    @property
    def eksikler(self) -> list:
        return [c for c in self.kontroller if c["durum"] != OK]

    def konusma(self) -> str:
        """Sesli cümle. Hazırsa sabit selam; değilse eksik servislerin adı (kısa, dürüst)."""
        if self.hazir and not self.eksikler:
            return SUCCESS_LINE
        zor = [c["ad"] for c in self.eksikler if c["zorunlu"]]
        ops = [c["ad"] for c in self.eksikler if not c["zorunlu"]]
        if zor:
            return "Dikkat, efendim: " + ", ".join(zor[:3]) + " hazır değil." + (
                " Ayrıca " + ", ".join(ops[:2]) + " devre dışı." if ops else "")
        return "Sistemler çalışıyor, efendim; yalnız " + ", ".join(ops[:3]) + " hazır değil."

    def dict(self) -> dict:
        return {"kontroller": self.kontroller, "hazir": self.hazir, "sure_ms": self.sure_ms,
                "eksik": [c["id"] for c in self.eksikler], "konusma": self.konusma()}


def _one(p: Probe) -> dict:
    t0 = time.perf_counter()
    try:
        st, detay = p.fn()
    except Exception as exc:  # noqa: BLE001
        st, detay = FAIL, f"{type(exc).__name__}: {str(exc)[:80]}"
    if st not in (OK, WARN, FAIL):
        st = FAIL
    if not p.zorunlu and st == FAIL:
        st = WARN                                      # isteğe bağlı modül hatası JARVIS'i engellemez
    return {"id": p.id, "ad": p.ad, "durum": st, "detay": str(detay)[:160], "zorunlu": p.zorunlu,
            "ms": int((time.perf_counter() - t0) * 1000), "onarildi": False}


def calistir(probes: list, genel_zaman_asimi: float = 8.0, yeniden_dene: bool = True) -> Rapor:
    """Tüm kontrolleri paralel çalıştırır. Rapor sırası probe sırasıdır."""
    t0 = time.perf_counter()
    rapor = Rapor()
    if not probes:
        return rapor
    ex = cf.ThreadPoolExecutor(max_workers=min(8, len(probes)), thread_name_prefix="mavi-tani")
    try:
        futs = {p.id: ex.submit(_one, p) for p in probes}
        deadline = time.perf_counter() + genel_zaman_asimi
        by_id = {p.id: p for p in probes}
        for p in probes:
            left = max(0.05, min(p.zaman_asimi, deadline - time.perf_counter()))
            try:
                res = futs[p.id].result(timeout=left)
            except cf.TimeoutError:
                res = {"id": p.id, "ad": p.ad, "durum": FAIL if p.zorunlu else WARN, "detay": "zaman aşımı",
                       "zorunlu": p.zorunlu, "ms": int(left * 1000), "onarildi": False}
            rapor.kontroller.append(res)
        if yeniden_dene:
            for i, res in enumerate(rapor.kontroller):
                p = by_id[res["id"]]
                if res["durum"] != OK and p.onar is not None:
                    try:
                        p.onar()
                        time.sleep(0.2)
                        again = _one(p)
                        again["onarildi"] = True
                        rapor.kontroller[i] = again
                    except Exception:  # noqa: BLE001
                        log.debug("onarım denemesi başarısız: %s", p.id, exc_info=True)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    rapor.sure_ms = int((time.perf_counter() - t0) * 1000)
    return rapor


# ---------------------------------------------------------------------- varsayılan (gerçek) kontroller
def varsayilan(ctx: dict) -> list:
    """`ctx`: App'in verdiği canlı bilgiler: gemini() -> (bagli, ayrıntı), ses() -> bool, mikrofon() -> (durum, ayrıntı),
    engine() -> neural motoru (ya da None), onar_gemini() -> None. Eksik anahtar = o kontrol atlanır/hata."""
    P: list = []

    def gemini():
        f = ctx.get("gemini")
        if f is None:
            return FAIL, "bağlantı bilgisi yok"
        ok, d = f()
        return (OK if ok else FAIL), d

    def ses():
        f = ctx.get("ses")
        if f is None:
            return FAIL, "ses sistemi bilgisi yok"
        ok, d = f()
        return (OK if ok else FAIL), d

    def mik():
        f = ctx.get("mikrofon")
        if f is None:
            return WARN, "mikrofon bilgisi yok"
        return f()

    def hafiza():
        import bellek
        n = bellek.stats() if hasattr(bellek, "stats") else None
        return OK, "hafıza veritabanı açıldı" + (f" ({n})" if isinstance(n, (int, str)) else "")

    def zeka():
        eng = ctx["engine"]() if ctx.get("engine") else None
        if eng is None:
            return FAIL, "merkezi zekâ (Neural motoru) başlatılamadı"
        snap = eng.snapshot()
        return OK, f"{snap['sayaclar']['toplam_birim']} birim, durum {snap['sayaclar']['genel_durum']}"

    def ajanlar():
        eng = ctx["engine"]() if ctx.get("engine") else None
        if eng is None:
            return FAIL, "motor yok"
        from neural import kayit
        n = len(kayit.AGENTS)
        bad = [a for a, st in eng.agents.items() if st.status == "error"]
        return (WARN, f"{len(bad)} ajan hatada") if bad else (OK, f"{n} birim hazır")

    def moduller():
        try:
            import araclar
            bad = [n for n, v in vars(araclar).items() if v is None and not n.startswith("_")]
        except Exception as exc:  # noqa: BLE001
            return FAIL, f"araç kaydı yüklenemedi: {type(exc).__name__}"
        return (WARN, "yüklenemeyen: " + ", ".join(map(str, bad[:4]))) if bad else (OK, "araç modülleri yüklendi")

    def servisler():
        eng = ctx["engine"]() if ctx.get("engine") else None
        try:
            from neural import baglanti
            rows = baglanti.status(eng)
        except Exception as exc:  # noqa: BLE001
            return WARN, f"servis durumu okunamadı: {type(exc).__name__}"
        off = [r["ad"] for r in rows if r.get("bagli") is False]
        return (WARN, "bağlı değil: " + ", ".join(off[:4])) if off else (OK, f"{len(rows)} servis denetlendi")

    def yarim():
        eng = ctx["engine"]() if ctx.get("engine") else None
        if eng is None:
            return OK, "motor yok"
        paused = [t for t in eng.tasks.values() if t.state == "duraklatildi" and "yeniden" in (t.paused_reason or "")]
        return (WARN, f"{len(paused)} yarım görev var (kaldığı yerden sürdürülebilir)") if paused else (OK, "yarım görev yok")

    def kritik():
        log_file = ctx.get("log_file")
        if not log_file:
            return OK, "kayıt dosyası yok"
        p = Path(log_file)
        if not p.is_file():
            return OK, "kayıt temiz"
        try:
            tail = p.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
        except OSError:
            return WARN, "kayıt okunamadı"
        bad = [ln for ln in tail if " CRITICAL " in ln]
        return (WARN, f"{len(bad)} kritik kayıt") if bad else (OK, "kritik hata kaydı yok")

    P.append(Probe("gemini", "Gemini bağlantısı", gemini, True, ctx.get("onar_gemini"), 5.0))
    P.append(Probe("ses", "Ses sistemi", ses, True))
    P.append(Probe("mikrofon", "Mikrofon", mik, False))
    P.append(Probe("hafiza", "Hafıza", hafiza, True))
    P.append(Probe("zeka", "Merkezi zekâ", zeka, True))
    P.append(Probe("ajanlar", "Ajan sistemi", ajanlar, True))
    P.append(Probe("moduller", "Modüller", moduller, False))
    P.append(Probe("servisler", "Gerekli servisler", servisler, False))
    P.append(Probe("yarim", "Yarım görevler", yarim, False))
    P.append(Probe("kritik", "Kritik hata kayıtları", kritik, False))
    return P
