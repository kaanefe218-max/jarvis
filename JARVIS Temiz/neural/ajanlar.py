"""Ajan eylemleri: her eylem bir ajana aittir ve MEVCUT JARVIS araçlarını kullanır (yeniden yazılmaz).

Eylem sözleşmesi: fn(ctx, **args) -> {"ozet": kısa, "metin": uzun, "veri": json, "kaynaklar": [...], "dosyalar": [...]}.
* Araç çağrısı yalnız `ctx.tool(ad, fn, ...)` ile: güvenlik politikası (guvenlik.check) + tool.started/completed olayları.
* Gemini yalnız `ctx.llm()` ile: bütçe sınırı; sınır dolarsa eylem DETERMİNİSTİK yedeğe düşer ve bunu çıktıda söyler.
* İnternet içeriği modele `gizli.veri_blogu` ile VERİ olarak verilir; plan adımlarını internet içeriği DEĞİŞTİREMEZ.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from . import gizli, guvenlik, kayit, yol
from .butce import LimitReached

log = logging.getLogger("jarvis.neural.ajan")


class NeedApproval(Exception):
    def __init__(self, tool: str, summary: str) -> None:
        super().__init__(summary)
        self.tool, self.summary = tool, summary


class Cancelled(Exception):
    pass


class Blocked(Exception):
    """Güvenlik politikası aracı reddetti (yeniden denenmez)."""


class Soft(Exception):
    """Beklenen, kod hatası OLMAYAN başarısızlık (sonuç yok, servis yok...): yeniden denenir ama onarım kaydı açmaz."""


@dataclass
class Action:
    name: str
    agent: str
    title: str
    fn: Callable
    tools: tuple = ()
    timeout_s: float = 180.0
    attempts: int = 2
    heavy: bool = False            # ağır adım (video kodlama vb.): Resource Manager yeterli RAM/disk yoksa sıraya alır


ACTIONS: dict[str, Action] = {}


def action(name: str, agent: str, title: str, tools: tuple = (), timeout_s: float = 180.0, attempts: int = 2, heavy: bool = False):
    def deco(fn):
        ACTIONS[name] = Action(name, agent, title, fn, tools, timeout_s, attempts, heavy)
        return fn
    return deco


def out(ozet: str, metin: str = "", veri=None, kaynaklar=None, dosyalar=None, **extra) -> dict:
    d = {"ozet": gizli.temizle(ozet, 240), "metin": metin or ozet, "veri": veri if veri is not None else {},
         "kaynaklar": kaynaklar or [], "dosyalar": [str(x) for x in (dosyalar or [])]}
    d.update(extra)
    return d


@dataclass
class Ctx:
    engine: object
    task: object
    step: object
    inputs: dict = field(default_factory=dict)     # dep step id -> output

    @property
    def agent_id(self) -> str:
        return self.step.agent

    @property
    def agent(self) -> kayit.Agent:
        return kayit.AGENTS[self.step.agent]

    # ---------------------------------------------------------------- denetim
    def check(self) -> None:
        if self.step.cancel.is_set():
            raise Cancelled()

    def progress(self, p: float, note: str = "") -> None:
        self.engine._step_progress(self.task, self.step, p, note)

    # ---------------------------------------------------------------- araç
    def tool(self, name: str, fn: Callable, *a, **kw):
        self.check()
        verdict, why = guvenlik.check(self.agent_id, name, self.engine.budget)
        if verdict == "block":
            self.engine._emit("tool.failed", self.task, self.step, status="engellendi", payload_summary=f"{name}: {why}")
            raise Blocked(why)
        if verdict == "approve" and not self.step.approved:
            raise NeedApproval(name, why)
        data = _data_hint(a, kw)
        self.engine._trace(self.agent_id, tool=name, api=kayit.TOOL_API.get(name, ""), data=data)
        self.engine._emit("tool.started", self.task, self.step, status=name, payload_summary=f"{name} çalışıyor" + (f": {data}" if data else ""),
                          resource_usage={"arac": name, "api": kayit.TOOL_API.get(name, ""), "veri": data})
        t0 = time.perf_counter()
        try:
            res = fn(*a, **kw)
        except Exception as exc:
            self.engine._emit("tool.failed", self.task, self.step, status=name, duration_ms=(time.perf_counter() - t0) * 1000,
                              payload_summary=f"{name}: {exc}", resource_usage={"arac": name, "ok": False})
            self.engine._agent(self.agent_id).tool_calls += 1
            self.engine._trace(self.agent_id, tool="", ok=False)
            raise
        ms = (time.perf_counter() - t0) * 1000
        self.engine._agent(self.agent_id).tool_calls += 1
        self.engine._emit("tool.completed", self.task, self.step, status=name, duration_ms=ms,
                          payload_summary=f"{name} tamam ({ms / 1000:.1f} sn)", resource_usage={"arac": name, "ok": True})
        self.engine._trace(self.agent_id, tool="", ok=True)
        return res

    def cached(self, name: str, parts: list, ttl_s: float, fn: Callable, *a, **kw):
        """Aynı araç+argüman sonucu süresi içinde yeniden kullanılır (tekrar araştırma/çağrı önlenir)."""
        mem = self.engine.memory
        key = mem.key_of(name, *parts)
        hit = mem.get(self.agent_id, "onbellek", key, task_id=self.task.id, trace_id=self.task.trace_id)
        if hit is not None:
            return hit
        res = self.tool(name, fn, *a, **kw)
        try:
            mem.put(self.agent_id, "onbellek", key, res, source=name, ttl_s=ttl_s, task_id=self.task.id, trace_id=self.task.trace_id)
        except Exception:  # noqa: BLE001
            log.debug("önbelleğe yazılamadı", exc_info=True)
        return res

    # ---------------------------------------------------------------- Gemini (bütçeli)
    def reserve_llm(self, n: int = 1) -> None:
        self.engine.budget.reserve(self.task.id, self.agent_id, self.agent.max_llm, n)

    def llm(self, prompt: str, temperature: float = 0.3) -> str:
        self.check()
        verdict, why = guvenlik.check(self.agent_id, "gemini", self.engine.budget)
        if verdict != "allow":
            raise Blocked(why)
        self.engine._trace(self.agent_id, tool="gemini", api="Gemini API")
        self.engine._emit("tool.started", self.task, self.step, status="gemini", payload_summary="Gemini metin çağrısı",
                          resource_usage={"arac": "gemini", "api": "Gemini API"})
        t0 = time.perf_counter()
        from . import zeka                                     # Context Manager: istem bağlam sınırında tutulur
        try:
            text, meta = self.engine.budget.llm(self.task.id, self.agent_id, self.agent.max_llm,
                                                zeka.fit_context(kayit.AGENTS[self.agent_id].talimat + "\n\n" + prompt), temperature)
        except LimitReached:
            raise
        except Exception as exc:
            self.engine._emit("tool.failed", self.task, self.step, status="gemini",
                              duration_ms=(time.perf_counter() - t0) * 1000, payload_summary=f"gemini: {exc}")
            raise Soft(f"Gemini cevap vermedi: {str(exc)[:120]}") from exc
        self.engine._trace(self.agent_id, tool="", model=meta.get("model") or "", ok=True)
        st = self.engine._agent(self.agent_id)
        st.llm_calls += 1
        st.tokens += int(meta.get("total_tokens") or 0)
        self.engine._emit("tool.completed", self.task, self.step, status="gemini", duration_ms=(time.perf_counter() - t0) * 1000,
                          payload_summary=f"Gemini ({meta.get('model', '?')})",
                          resource_usage={"arac": "gemini", "model": meta.get("model"), "jeton": meta.get("total_tokens"), "ok": True})
        return text

    # ---------------------------------------------------------------- hafıza / girdiler
    def mem_put(self, kind: str, key: str, value, source: str = "", verified: bool = False, ttl_s=None) -> None:
        self.engine.memory.put(self.agent_id, kind, key, value, source, verified, ttl_s, task_id=self.task.id,
                               trace_id=self.task.trace_id)

    def mem_get(self, kind: str, key: str):
        return self.engine.memory.get(self.agent_id, kind, key, task_id=self.task.id, trace_id=self.task.trace_id)

    def dep(self, action_name: str) -> Optional[dict]:
        for sid, o in self.inputs.items():
            st = self.task.step(sid)
            if st is not None and st.action == action_name and o:
                return o
        return None

    def deps(self, action_name: str) -> list[dict]:
        res = []
        for sid, o in self.inputs.items():
            st = self.task.step(sid)
            if st is not None and st.action == action_name and o:
                res.append(o)
        return res

    def all_inputs(self) -> list[dict]:
        return [o for o in self.inputs.values() if o]

    def require_approval(self, tool: str, summary: str) -> None:
        if not self.step.approved:
            raise NeedApproval(tool, summary)


def _data_hint(a: tuple, kw: dict) -> str:
    """Aracın işlediği veri/dosyanın güvenli kısa özeti (ilk metin/yol argümanı; hassas içerik maskelenir)."""
    for v in list(a) + list(kw.values()):
        if isinstance(v, Path):
            return gizli.temizle(v.name, 80)
        if isinstance(v, str) and v.strip():
            s = v.strip()
            if len(s) > 2 and ("\\" in s or "/" in s) and len(s) < 400:
                return gizli.temizle(Path(s).name, 80)
            return gizli.temizle(s, 80)
        if isinstance(v, (list, tuple)) and v and isinstance(v[0], str):
            return gizli.temizle(", ".join(map(str, v[:3])), 80)
    return ""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip(" .,:;!?\"'")[:160]


def _domain(url: str) -> str:
    try:
        h = urlparse(url).hostname or ""
        return h[4:] if h.startswith("www.") else h
    except ValueError:
        return ""


# ===================================================================== ARAŞTIRMA
@action("arastirma_plani", "a01", "Araştırma planı", ("ortak_hafiza",), 20, 1)
def arastirma_plani(ctx: Ctx, konu: str, derin: bool = False) -> dict:
    konu = _norm(konu)
    if not konu:
        raise Soft("Araştırma konusu boş.")
    prev = ctx.mem_get("arastirma", ctx.engine.memory.key_of(konu.lower()))
    qs = [konu, f"{konu} son gelişmeler"]
    if derin:
        qs.append(f"{konu} analiz karşılaştırma")
    veri = {"konu": konu, "sorgular": qs, "onceki": bool(prev)}
    note = " Son 6 saatte aynı konu araştırılmış; kaynak önbelleği kullanılacak." if prev else ""
    return out(f"{len(qs)} bağımsız alt sorgu: " + " | ".join(qs) + note, veri=veri)


@action("kaynak_topla", "a01", "Kaynak toplama", ("web_ara",), 60, 2)
def kaynak_topla(ctx: Ctx, index: int = 0) -> dict:
    plan = ctx.dep("arastirma_plani") or {}
    qs = (plan.get("veri") or {}).get("sorgular") or []
    if index >= len(qs):
        return out("Bu alt sorgu planda yok; atlandı.", veri={"sorgu": "", "kaynaklar": []})
    q = qs[index]
    import arastirma

    def run():
        return arastirma.gather(q, ctx.step.cancel, None, k=3)
    srcs = ctx.cached("web_ara", [q], 6 * 3600, run)
    items = [{"baslik": gizli.temizle(s.get("title"), 160), "url": s.get("uri") or s.get("url") or "",
              "metin": gizli.temizle(s.get("text"), 2500)} for s in (srcs or [])]
    if not items:
        raise Soft(f"'{q}' için kaynak bulunamadı.")
    return out(f"'{q}': {len(items)} kaynak ({', '.join(sorted({_domain(i['url']) for i in items}))})",
               veri={"sorgu": q}, kaynaklar=items)


@action("trend_tara", "a02", "Güncel haber/trend taraması", ("haber",), 30, 2)
def trend_tara(ctx: Ctx, konu: str) -> dict:
    import haber
    text = ctx.cached("haber", [konu], 1800, haber.get_news, konu, 5)
    lines = [ln.strip("-• ").strip() for ln in str(text or "").splitlines() if ln.strip()]
    heads = [ln for ln in lines if len(ln) > 12][:6]
    return out(f"{len(heads)} güncel başlık (Google Haberler)", metin="\n".join(heads),
               kaynaklar=[{"baslik": h, "url": "https://news.google.com/", "metin": h} for h in heads])


@action("viral_brief", "a02", "Viral/trend analizi", ("viral_analiz",), 45, 1)
def viral_brief(ctx: Ctx, konu: str) -> dict:
    import viral
    try:
        ctx.reserve_llm(1)
    except LimitReached as exc:
        return out(f"Bütçe nedeniyle viral analiz atlandı ({exc.detail})", veri={"brief": None})
    brief = ctx.tool("viral_analiz", viral.live_brief, konu)
    if not brief:
        return out("Güncel viral açı bulunamadı (internet/Gemini yanıt vermedi).", veri={"brief": None})
    return out("Güncel açılar: " + gizli.temizle(json.dumps(brief, ensure_ascii=False), 200), veri={"brief": brief})


@action("kaynak_dogrula", "a03", "Kaynak doğrulama", ("ortak_hafiza",), 20, 1)
def kaynak_dogrula(ctx: Ctx) -> dict:
    srcs = []
    for o in ctx.all_inputs():
        srcs += [s for s in o.get("kaynaklar") or [] if isinstance(s, dict)]
    domains = Counter(_domain(s.get("url", "")) for s in srcs if s.get("url"))
    domains.pop("", None)
    https = sum(1 for s in srcs if str(s.get("url", "")).startswith("https://"))
    inject = [s.get("url") for s in srcs if gizli.talimat_benzeri(s.get("metin"))]
    # Çapraz doğrulama: en az iki FARKLI alan adında geçen sayılar/özel adlar
    seen: dict[str, set] = {}
    for s in srcs:
        d = _domain(s.get("url", ""))
        for tok in set(re.findall(r"\b\d{2,}(?:[.,]\d+)?\b|\b[A-ZÇĞİÖŞÜ][a-zçğıöşü]{3,}\b", s.get("metin", "") + " " + s.get("baslik", ""))):
            seen.setdefault(tok, set()).add(d)
    shared = sorted((t for t, ds in seen.items() if len(ds - {""}) >= 2), key=lambda t: -len(seen[t]))[:12]
    celiski = contradictions(srcs)
    guven = round(min(1.0, len(domains) / 4) * (0.5 + 0.5 * min(1.0, len(shared) / 6)) * (0.6 if inject else 1.0)
                  * (0.8 if celiski else 1.0), 2)
    uyarilar = []
    if celiski:
        uyarilar.append(f"{len(celiski)} olası çelişki: " + "; ".join(f"'{c['konu']}' için {' / '.join(c['degerler'])}" for c in celiski[:2]))
    if len(domains) < 2:
        uyarilar.append("Tek kaynak: bilgiler çapraz doğrulanamadı.")
    if inject:
        uyarilar.append(f"{len(inject)} kaynakta talimat benzeri metin bulundu (yok sayıldı).")
    if srcs and https < len(srcs):
        uyarilar.append(f"{len(srcs) - https} kaynak şifresiz (http).")
    konu = ((ctx.task.args or {}).get("konu") or ctx.task.title)[:120]
    if shared and len(domains) >= 2:
        ctx.mem_put("dogrulanmis", ctx.engine.memory.key_of(konu.lower(), "ortak"),
                    {"konu": konu, "ortak_bilgiler": shared, "alan_adlari": sorted(domains)},
                    source=", ".join(sorted(domains)[:6]), verified=True, ttl_s=24 * 3600)
    return out(f"Güven {guven:.2f}: {len(srcs)} kaynak, {len(domains)} farklı alan adı, {len(shared)} çapraz doğrulanan öğe"
               + (f", {len(celiski)} olası çelişki" if celiski else ""),
               veri={"guven": guven, "alan_adlari": sorted(domains), "ortak": shared, "uyarilar": uyarilar, "celiski": celiski,
                     "kaynak_sayisi": len(srcs)}, kaynaklar=srcs)


_NUM = re.compile(r"(?:(%|yüzde)\s?(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s?(%|yüzde|milyon|milyar|bin|yıl|km|kg|°C|dolar|TL)\b)",
                  re.IGNORECASE)
_WORD = re.compile(r"[A-Za-zÇĞİÖŞÜçğıöşüÂâÎî]{4,}")


def contradictions(srcs: list[dict], limit: int = 5) -> list[dict]:
    """Çelişki tespiti (sezgisel): aynı bağlam kelimesi + aynı birimle FARKLI alan adlarında belirgin farklı sayılar.
    Ör. 'enflasyon %31' (a.com) ↔ 'enflasyon %45' (b.org). Yalnız işaretler; hangisinin doğru olduğuna karar vermez."""
    seen: dict[tuple, dict] = {}
    for s in srcs:
        d = _domain(s.get("url", ""))
        if not d:
            continue
        text = s.get("metin", "") or ""
        for m in _NUM.finditer(text):
            unit = (m.group(1) or m.group(4) or "").lower().replace("yüzde", "%")
            num = m.group(2) or m.group(3) or ""
            before = re.split(r"[.!?\n]", text[max(0, m.start() - 40):m.start()])[-1]      # aynı cümlede, en yakın kelime
            words = _WORD.findall(before)
            if not words:
                continue
            key = (words[-1].lower(), unit)
            try:
                val = float(num.replace(",", "."))
            except ValueError:
                continue
            seen.setdefault(key, {}).setdefault(d, set()).add(val)
    out_ = []
    for (word, unit), by in seen.items():
        if len(by) < 2:
            continue
        reps = {dom: sorted(v)[len(v) // 2] for dom, v in by.items()}
        vals = sorted(reps.values())
        lo, hi = vals[0], vals[-1]
        if lo > 0 and hi / lo >= 1.25 and hi - lo >= 1:
            out_.append({"konu": f"{word} ({unit})", "degerler": [f"{v:g}{unit if unit == '%' else ' ' + unit}" for v in (lo, hi)],
                         "alan_adlari": sorted(reps)})
    return out_[:limit]


@action("veri_cikar", "a03", "Sayısal veri çıkarımı", ("ortak_hafiza",), 20, 1)
def veri_cikar(ctx: Ctx) -> dict:
    rows = []
    for o in ctx.deps("kaynak_topla"):
        for s in o.get("kaynaklar") or []:
            for m in re.finditer(r"([^.\n]{0,60}?)(\b\d+(?:[.,]\d+)?\s?(?:%|yüzde|milyon|milyar|bin|TL|dolar|\$|€|km|kg|yıl))", s.get("metin", "")):
                rows.append({"deger": m.group(2).strip(), "baglam": m.group(1).strip()[-60:], "kaynak": _domain(s.get("url", ""))})
                if len(rows) >= 12:
                    break
    return out(f"{len(rows)} sayısal veri çıkarıldı" if rows else "Kaynaklarda belirgin sayısal veri yok.", veri={"veriler": rows})


def _extractive(konu: str, srcs: list[dict], ortak: list[str], n: int = 6) -> str:
    words = {w for w in re.findall(r"\w{4,}", konu.lower())}
    scored = []
    for i, s in enumerate(srcs):
        for sent in re.split(r"(?<=[.!?])\s+", s.get("metin", "")):
            sent = sent.strip()
            if 40 <= len(sent) <= 260 and not gizli.talimat_benzeri(sent):
                sc = sum(1 for w in words if w in sent.lower()) + sum(1 for t in ortak if t in sent)
                if sc:
                    scored.append((sc, i, sent))
    scored.sort(key=lambda x: -x[0])
    lines, used = [], set()
    for sc, i, sent in scored:
        if sent[:50] in used:
            continue
        used.add(sent[:50])
        lines.append(f"• {sent} [{i + 1}]")
        if len(lines) >= n:
            break
    return "\n".join(lines)


@action("sentez", "a01", "Atıflı sentez", ("gemini", "ortak_hafiza"), 90, 2)
def sentez(ctx: Ctx, konu: str) -> dict:
    dog = ctx.dep("kaynak_dogrula") or {}
    srcs = [s for s in (dog.get("kaynaklar") or []) if s.get("metin")]
    if not srcs:
        for o in ctx.all_inputs():
            srcs += [s for s in o.get("kaynaklar") or [] if s.get("metin")]
    # aynı URL bir kez
    uniq, seen = [], set()
    for s in srcs:
        u = s.get("url") or s.get("baslik")
        if u not in seen:
            seen.add(u)
            uniq.append(s)
    srcs = uniq[:6]
    if not srcs:
        raise Soft("Sentez için kaynak yok.")
    ortak = (dog.get("veri") or {}).get("ortak") or []
    nums = ((ctx.dep("veri_cikar") or {}).get("veri") or {}).get("veriler") or []
    mode = "gemini"
    try:
        blocks = "\n".join(gizli.veri_blogu(s["metin"], s.get("url", ""), 1800) for s in srcs)
        prompt = (f"{gizli.VERI_KURALI}\nKONU: {konu}\nÇapraz doğrulanmış öğeler: {', '.join(ortak) or '-'}\n"
                  f"Sayısal veriler: {json.dumps(nums[:8], ensure_ascii=False)}\n\nKAYNAKLAR (numaralı):\n{blocks}\n\n"
                  "En fazla 8 madde, her maddenin sonunda [kaynak numarası] olan kısa Türkçe sonuç yaz. "
                  "Tek kaynaklı iddiayı 'tek kaynak' diye belirt.")
        text = ctx.llm(prompt)
    except (LimitReached, Soft, Blocked) as exc:
        mode = "deterministik"
        text = _extractive(konu, srcs, ortak) or "Kaynaklardan güvenilir özet çıkarılamadı."
        text = f"(Gemini kullanılmadı: {getattr(exc, 'detail', str(exc))[:100]} — kaynaklardan cümle seçildi)\n" + text
    kay = [{"no": i + 1, "baslik": s.get("baslik", ""), "url": s.get("url", "")} for i, s in enumerate(srcs)]
    guven = (dog.get("veri") or {}).get("guven", 0)
    ctx.mem_put("arastirma", ctx.engine.memory.key_of(konu.lower()), {"konu": konu, "ozet": text[:3000], "kaynaklar": kay},
                source=", ".join(sorted({_domain(k["url"]) for k in kay})), verified=guven >= 0.6, ttl_s=6 * 3600)
    return out(text.splitlines()[0][:200] if text else "", metin=text, veri={"yontem": mode, "guven": guven},
               kaynaklar=kay)


# ===================================================================== KALİTE (ortak denetimler)
@action("cikti_denetimi", "a17", "Çıktı denetimi", ("cikti_dogrula",), 120, 1)
def cikti_denetimi(ctx: Ctx, tur: str = "metin") -> dict:
    sorunlar, bilgi = [], {}
    ins = ctx.all_inputs()
    main = ins[0] if ins else {}
    text = "\n".join(str(o.get("metin") or "") for o in ins)
    if not text.strip():
        sorunlar.append("Çıktı boş.")
    if tur == "metin":
        n_src = sum(len(o.get("kaynaklar") or []) for o in ins)
        if n_src < 2:
            sorunlar.append("İkiden az kaynak.")
        if not re.search(r"\[\d+\]", text) and "(Gemini kullanılmadı" not in text:
            sorunlar.append("Atıf numarası yok.")
    if tur == "finans" and "yatırım tavsiyesi değildir" not in text.lower():
        sorunlar.append("Finans çıktısında 'yatırım tavsiyesi değildir' notu eksik.")
    if gizli.hassas_mi(text):
        sorunlar.append("Çıktıda hassas bilgiye benzeyen içerik vardı (maskelendi).")
    if tur == "video":
        vid = ((main.get("veri") or {}).get("video")) or next((f for o in ins for f in o.get("dosyalar") or [] if f.endswith(".mp4")), "")
        if not vid:
            sorunlar.append("Video dosyası yok.")
        else:
            from studio import dogrula
            r = ctx.tool("cikti_dogrula", dogrula.verify_output, vid)
            bilgi = r.get("bilgi") or {}
            if not r.get("ok"):
                sorunlar += list(r.get("sorunlar") or ["Video doğrulanamadı."])
            score = ((main.get("veri") or {}).get("viral_skor"))
            if score is not None:
                bilgi["viral_skor"] = score
            import studyo_kalite                         # Evaluation Engine: slayt/monoton ses/montaj ölçümü
            kq = ctx.tool("cikti_dogrula", studyo_kalite.check_video, vid, "shorts", None, True, 90.0, "edge")
            bilgi["kalite"] = {"puan": kq.get("puan"), "kategoriler": kq.get("kategoriler"), "olcumler": kq.get("olcumler")}
            if not kq.get("gecti"):
                sorunlar += [x for x in kq.get("sorunlar") or [] if not x.startswith("Teknik:")] or ["Kalite kapısı eşiği geçilmedi."]
            try:
                import studyo_hafiza
                studyo_hafiza.record("neural_shorts", (main.get("veri") or {}).get("baslik") or ctx.task.title, vid, kq,
                                     kaynak="neural")
            except Exception:  # noqa: BLE001
                log.debug("stüdyo hafızasına yazılamadı", exc_info=True)
    gecti = not [s for s in sorunlar if "maskelendi" not in s]
    return out("Denetim geçti." if gecti else "Denetim sorunları: " + "; ".join(sorunlar), veri={"gecti": gecti,
               "sorunlar": sorunlar, "bilgi": bilgi})


@action("kalite_karari", "a17", "Kalite kararı", ("ortak_hafiza",), 15, 1)
def kalite_karari(ctx: Ctx) -> dict:
    sorunlar, gecti = [], True
    for o in ctx.all_inputs():
        v = o.get("veri") or {}
        if v.get("gecti") is False:
            gecti = False
            sorunlar += v.get("sorunlar") or []
    return out("Kalite kapısı: GEÇTİ" if gecti else "Kalite kapısı: GEÇMEDİ — " + "; ".join(sorunlar[:4]),
               veri={"gecti": gecti, "sorunlar": sorunlar})


@action("rapor", "a20", "Kullanıcı raporu", ("rapor_yaz",), 30, 1)
def rapor(ctx: Ctx) -> dict:
    t = ctx.task
    from . import plan as _plan
    from . import zeka
    v9 = getattr(t, "v9", "") or ""
    lines = [f"# {t.title}", f"Mod: {zeka.LABEL.get(v9, v9) + ' · ' if v9 else ''}{_plan.MODES.get(t.mode, t.mode)} · Görev: {t.id} · "
             f"{dt.datetime.now():%Y-%m-%d %H:%M}"]
    if getattr(t, "v9_neden", ""):
        lines.append(f"Mod seçimi: {t.v9_neden}")
    lines += ["", "## Plan ve yapılanlar"]
    for st in t.steps:
        if st.id == ctx.step.id:
            continue
        ag = kayit.AGENTS.get(st.agent)
        state = {"bitti": "✔", "hata": "✘", "atlandi": "–", "reddedildi": "⛔", "iptal": "■"}.get(st.state, st.state)
        lines.append(f"- {state} {st.title} — {ag.ad if ag else st.agent}" + (f": {st.output.get('ozet')}" if st.output else
                                                                              (f" ({st.error})" if st.error else "")))
    main = None
    for name in ("sentez", "finans_ozeti", "video_kurgu", "onarim_ozeti", "saglik_ozeti", "gelistirme_plani", "api_ozeti",
                 "dizi_baslat"):
        main = main or next((st.output for st in t.steps if st.action == name and st.output), None)
    if main:
        lines += ["", "## Sonuç", main.get("metin") or main.get("ozet", "")]
        if main.get("kaynaklar"):
            lines += ["", "## Kaynaklar"] + [f"[{k.get('no', i + 1)}] {k.get('baslik', '')} {k.get('url', '')}".strip()
                                             for i, k in enumerate(main["kaynaklar"][:8])]
        if main.get("dosyalar"):
            lines += ["", "## Dosyalar"] + [f"- {f}" for f in main["dosyalar"]]
    checks = [st.output for st in t.steps if st.action in ("cikti_denetimi", "kalite_karari", "kaynak_dogrula", "diff_denetimi",
                                                           "ek_dogrulama", "izole_test", "entegrasyon_testi") and st.output]
    if checks:
        lines += ["", "## Doğrulama"] + [f"- {c.get('ozet')}" for c in checks]
    used = ctx.engine.budget.get(f"gorev:{t.id}")
    lines += ["", f"Gemini çağrısı (bu görev, ölçülen): {used} · Ücretli harcama: 0 TL"]
    text = "\n".join(lines)
    d = yol.data_dir() / "raporlar"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{t.id}.md"
    ctx.tool("rapor_yaz", f.write_text, gizli.temizle(text, 60000) if gizli.hassas_mi(text) else text, encoding="utf-8")
    first = (main or {}).get("ozet") or f"{sum(1 for s in t.steps if s.state == 'bitti')} adım tamamlandı"
    return out(first, metin=text, dosyalar=[f])


# ===================================================================== FİNANS (işlem YOK)
_COIN_WORDS = {"bitcoin", "btc", "ethereum", "eth", "solana", "sol", "xrp", "ripple", "dogecoin", "doge", "bnb", "cardano",
               "ada", "avalanche", "avax", "tron", "trx", "toncoin", "ton", "litecoin", "ltc", "polkadot", "dot"}


@action("finans_plani", "a10", "Finans planı", ("ortak_hafiza",), 15, 1)
def finans_plani(ctx: Ctx, varlik: str) -> dict:
    low = (varlik or "").lower()
    coins = [w for w in re.findall(r"[a-zçğıöşü]+", low) if w in _COIN_WORDS][:3]
    fx = [w for w in ("dolar", "euro", "sterlin", "frank", "yen") if w in low]
    gold = [w for w in ("altın", "altin", "gümüş", "gumus") if w in low]
    if not (coins or fx or gold):
        coins = ["bitcoin"] if "kripto" in low or "coin" in low else []
    veri = {"coinler": coins, "dovizler": fx, "metaller": gold, "konu": _norm(varlik)}
    return out("İncelenecek: " + ", ".join(coins + fx + gold) if (coins or fx or gold) else "Belirgin varlık yok; genel piyasa",
               veri=veri)


@action("kripto_verisi", "a11", "Kripto piyasa verisi", ("kripto_veri",), 40, 2)
def kripto_verisi(ctx: Ctx) -> dict:
    p = (ctx.dep("finans_plani") or {}).get("veri") or {}
    if not p.get("coinler"):
        return out("Kripto varlık yok; kripto verisi gerekmedi.", veri={"satirlar": []})
    import kripto
    rows = ctx.cached("kripto_veri", ["lookup", *p["coinler"]], 300, kripto.lookup, p["coinler"])
    lines = [f"{r.get('name')}: {kripto.fmt_usd(r.get('price'))} (24 sa %{(r.get('change24') or 0):+.2f}), "
             f"piyasa değeri {kripto.fmt_big(r.get('mcap'))}" for r in rows or []]
    if not lines:
        raise Soft("Kripto verisi alınamadı.")
    return out(lines[0][:200], metin="\n".join(lines), veri={"satirlar": rows},
               kaynaklar=[{"baslik": "CoinGecko (Data provided by CoinGecko)", "url": "https://www.coingecko.com/"}])


_MACRO_WORDS = ("ekonomi", "enflasyon", "faiz", "büyüme", "buyume", "issizlik", "işsizlik", "gsyh", "dolar", "euro", "lira", "kur")


@action("piyasa_verisi", "a10", "Piyasa ve ekonomi verisi", ("kur", "altin", "api_ekonomi"), 40, 2)
def piyasa_verisi(ctx: Ctx) -> dict:
    p = (ctx.dep("finans_plani") or {}).get("veri") or {}
    rows, lines = [], []
    kaynaklar = []
    if p.get("coinler") and not (p.get("dovizler") or p.get("metaller")) and not any(
            w in (p.get("konu") or "").lower() for w in _MACRO_WORDS):
        return out("Yalnız kripto istendi; döviz/altın/makro veri gerekmedi.", veri={"satirlar": []})
    if p.get("dovizler"):
        import haber
        lines.append(str(ctx.cached("kur", ["rates", *p["dovizler"]], 900, haber.get_rates, p["dovizler"][0], "TRY", 1)))
        kaynaklar.append({"baslik": "Frankfurter (merkez bankası kurları)", "url": "https://frankfurter.dev/"})
    if p.get("metaller"):
        import finans
        lines.append(str(ctx.cached("altin", ["gold", *p["metaller"]], 900, finans.get_gold, p["metaller"][0])))
        kaynaklar.append({"baslik": "Alpha Vantage / gold-api", "url": "https://gold-api.com/"})
    if any(w in (p.get("konu") or "").lower() for w in _MACRO_WORDS) or p.get("dovizler") or not lines:
        import api_ag
        for ind in ("enflasyon", "buyume"):
            r = ctx.tool("api_ekonomi", api_ag.call, "ekonomi_gosterge", gosterge=ind, ulke="TR", yil=3, cancel=ctx.step.cancel)
            if r.get("ok") and (r["veri"] or {}).get("son"):
                v = r["veri"]
                lines.append(f"Türkiye {v['gosterge']}: {v['son']['deger']:.1f} ({v['son']['yil']}, {r['api_ad']})")
                if not any(k["url"].startswith("https://data.worldbank") for k in kaynaklar):
                    kaynaklar.append({"baslik": "Dünya Bankası Göstergeler API (CC BY 4.0)", "url": "https://data.worldbank.org/"})
                ctx.engine._trace(ctx.agent_id, api=r["api_ad"])
    if not lines:
        raise Soft("Piyasa verisi alınamadı.")
    return out(lines[0][:200], metin="\n".join(lines), veri={"satirlar": rows}, kaynaklar=kaynaklar)


@action("risk_analizi", "a12", "Risk analizi", ("kripto_veri",), 40, 2)
def risk_analizi(ctx: Ctx) -> dict:
    p = (ctx.dep("finans_plani") or {}).get("veri") or {}
    if not p.get("coinler"):
        return out("Kripto varlık yok; geçmiş fiyat riski hesaplanmadı.", veri={})
    import kripto
    import kripto_analiz
    res, lines = {}, []
    for name in p["coinler"][:2]:
        cid = kripto.find_id(name)
        if not cid:
            continue
        rep = ctx.cached("kripto_veri", ["risk", cid], 1800, kripto_analiz.full_report, cid, 90)
        rk = rep.get("risk") or {}
        res[cid] = {"seviye": rk.get("level"), "notlar": rk.get("notes")}
        lines.append(f"{cid}: risk {rk.get('level')} — " + " ".join(rk.get("notes") or [])[:300])
    if not lines:
        raise Soft("Risk için fiyat geçmişi alınamadı.")
    return out(lines[0][:200], metin="\n".join(lines) + "\n" + kripto_analiz.DISCLAIMER, veri={"risk": res})


@action("finans_ozeti", "a10", "Finans özeti", ("ortak_hafiza",), 15, 1)
def finans_ozeti(ctx: Ctx) -> dict:
    parts = [o.get("metin") for o in ctx.all_inputs() if o.get("metin") and o is not ctx.dep("finans_plani")]
    if not parts:
        raise Soft("Hiçbir piyasa verisi alınamadı.")
    text = "\n\n".join(parts) + "\n\nBilgi amaçlıdır; yatırım tavsiyesi değildir. JARVIS alım/satım işlemi yapmaz."
    srcs = [k for o in ctx.all_inputs() for k in (o.get("kaynaklar") or [])][:6]
    return out(parts[0][:200] if parts else "Veri yok", metin=text, kaynaklar=srcs)


# ===================================================================== AI STÜDYO (mevcut Reels motoru)
@action("uretim_plani", "a05", "Üretim planı", ("reels_durum",), 15, 1)
def uretim_plani(ctx: Ctx, konu: str, saniye: int = 35) -> dict:
    import reels
    if ctx.tool("reels_durum", reels.busy):
        raise Soft("Reels motoru başka bir video üretiyor; bitince yeniden denenecek.")
    saniye = max(reels.MIN_SEC, min(reels.MAX_SEC, int(saniye)))
    dog = ctx.dep("kaynak_dogrula") or {}
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = reels.shorts_root() / f"{stamp} - {reels._safe_name(konu)}"
    return out(f"{saniye} sn dikey Shorts, ton 'bilgi', araştırma güveni {((dog.get('veri') or {}).get('guven', '-'))}",
               veri={"konu": konu, "ton": "bilgi", "saniye": saniye, "klasor": str(folder)})


@action("senaryo", "a06", "Senaryo", ("senaryo_yaz",), 240, 2)
def senaryo(ctx: Ctx) -> dict:
    import reels
    p = (ctx.dep("uretim_plani") or {}).get("veri") or {}
    ctx.reserve_llm(3)                                                # write_script en fazla 3 Gemini çağrısı yapar
    sc = ctx.tool("senaryo_yaz", reels.write_script, p["konu"], p["ton"], p["saniye"], True)
    folder = Path(p["klasor"])
    folder.mkdir(parents=True, exist_ok=True)
    reels.write_text_file(folder, p["konu"], p["ton"], sc, [])
    score = (sc.get("viral") or {}).get("score")
    return out(f"\"{sc.get('title')}\" — {len(sc.get('scenes') or [])} sahne, viral uyum {score}/100",
               veri={"senaryo": sc, "klasor": str(folder), "viral_skor": score}, dosyalar=[folder / "metin.txt"])


@action("seslendirme", "a08", "Seslendirme", ("seslendir",), 240, 2)
def seslendirme(ctx: Ctx) -> dict:
    import reels
    s = (ctx.dep("senaryo") or {}).get("veri") or {}
    sc, folder = s["senaryo"], Path(s["klasor"])
    voice = reels.VOICES.get("ahmet", "tr-TR-AhmetNeural")
    narr = ctx.tool("seslendir", reels.narrate_edge, sc["scenes"], voice)     # Edge TTS: Gemini TTS günlük kotasını harcamaz
    mp3 = reels.save_audio(folder, narr)
    return out(f"{len(narr['durations'])} sahne seslendirildi ({sum(narr['durations']):.1f} sn, Edge)",
               veri={"sureler": narr["durations"], "kelimeler": narr.get("words"), "mp3": str(mp3)}, dosyalar=[mp3])


@action("gorsel_bul", "a09", "Görsel bulma", ("foto_bul",), 180, 1)
def gorsel_bul(ctx: Ctx) -> dict:
    s = (ctx.dep("senaryo") or {}).get("veri") or {}
    sc, folder = s["senaryo"], Path(s["klasor"])
    qs = [x.get("photo_q", "") for x in sc["scenes"]]
    if not any(qs):
        return out("Senaryoda fotoğraf araması yok; sahneler animasyonla yapılacak.", veri={"fotolar": []})
    import os
    import reels_foto
    key = ""
    try:                                                                       # Gemini seçimi bütçe izin verirse
        ctx.reserve_llm(sum(1 for q in qs if q))
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        import reels
        key = reels._KEY or key
    except LimitReached:
        key = ""
    found = ctx.tool("foto_bul", reels_foto.find_photos, qs, folder, ctx.step.cancel, 2, key)
    fotos = [{"path": r["path"], "focus": r.get("focus"), "credit": r.get("credit")} if r else None for r in found]
    n = sum(1 for f in fotos if f)
    return out(f"{n}/{len(qs)} sahneye lisanslı fotoğraf" + ("" if key else " (Gemini seçimi bütçe için kapalı)"),
               veri={"fotolar": fotos, "kaynak": reels_foto.credits_text(found)})


@action("video_kurgu", "a07", "Video kurgu", ("video_kodla",), 600, 1, heavy=True)
def video_kurgu(ctx: Ctx) -> dict:
    import reels
    s = (ctx.dep("senaryo") or {}).get("veri") or {}
    v = (ctx.dep("seslendirme") or {}).get("veri") or {}
    g = (ctx.dep("gorsel_bul") or {}).get("veri") or {}
    sc, folder = json.loads(json.dumps(s["senaryo"])), Path(s["klasor"])
    for scene, f in zip(sc["scenes"], g.get("fotolar") or []):
        if f:
            scene["photo"], scene["photo_focus"] = f["path"], tuple(f.get("focus") or (0.5, 0.5))
    if g.get("kaynak"):
        sc["credits"] = g["kaynak"]
    durations = v["sureler"]
    chunks, spans = reels.build_timeline(sc["scenes"], durations, v.get("kelimeler"))
    total = sum(durations)
    (folder / "altyazi.srt").write_text(reels.to_srt(chunks), encoding="utf-8")
    reels.write_text_file(folder, s["senaryo"].get("title", ""), "bilgi", sc, spans)

    def render():
        r = reels.Renderer(sc["title"], chunks, spans, total, "bilgi")
        r.cover().save(folder / "kapak.png")
        dst = folder / "video.mp4"
        ff = reels.find_ffmpeg()
        if ff:
            reels.encode_ffmpeg(ff, r, total, Path(v["mp3"]), dst)
        else:
            reels.encode_pyav(r, total, Path(v["mp3"]), dst)
        return dst
    dst = ctx.tool("video_kodla", render)
    return out(f"Video hazır: {dst.name} ({total:.0f} sn, 1080x1920)", metin=f"Video: {dst}\nKlasör: {folder}",
               veri={"video": str(dst), "klasor": str(folder), "viral_skor": s.get("viral_skor"), "baslik": sc.get("title")},
               dosyalar=[dst, folder / "kapak.png", folder / "altyazi.srt"])


@action("yayin_hazirligi", "a05", "Yayın hazırlığı", ("yayin_paketi", "yayin_baslat"), 120, 1)
def yayin_hazirligi(ctx: Ctx) -> dict:
    vk = ctx.task.step_output("video_kurgu") or {}
    q = (ctx.dep("kalite_karari") or {}).get("veri") or {}
    vid = (vk.get("veri") or {}).get("video")
    if not vid or q.get("gecti") is False:
        return out("Kalite kapısı geçilmediği için yayın hazırlanmadı.", veri={"hazir": False})
    folder = Path((vk.get("veri") or {}).get("klasor") or Path(vid).parent)
    pkg = {"video": vid, "baslik": (vk.get("veri") or {}).get("baslik"), "kapak": str(folder / "kapak.png"),
           "altyazi": str(folder / "altyazi.srt"), "metin": str(folder / "metin.txt"), "hazirlayan": "Neural V9",
           "not": "Yükleme kullanıcı onayı olmadan yapılmaz; YouTube yükleme önce ÖZEL olur."}
    f = folder / "yayin_paketi.json"
    ctx.tool("yayin_paketi", f.write_text, json.dumps(pkg, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.require_approval("yayin_baslat", f"\"{pkg['baslik']}\" videosu için YouTube yayın akışı başlatılsın mı? "
                                         "(JARVIS ayrıca 'paylaşayım mı?' diye son kez sorar.)")

    def handoff():
        import yt_kanal
        import yt_yayin
        cid = yt_kanal.active_id()
        if not cid:
            return "YouTube kanalı bağlı değil; paket hazır, yükleme yapılmadı."
        p, err = yt_yayin.prepare_file(cid, vid)
        if err:
            return f"Yayın paketi hazırlanamadı: {err}"
        p = yt_yayin._save({**p, "intent": "yayin"})
        return yt_yayin.show(p)
    msg = ctx.tool("yayin_baslat", handoff)
    return out(gizli.temizle(msg, 200), metin=str(msg), veri={"hazir": True, "paket": str(f)}, dosyalar=[f])


# ===================================================================== YAZILIM / SAĞLIK
@action("log_analizi", "a13", "Kayıt analizi", ("log_oku",), 20, 1)
def log_analizi(ctx: Ctx) -> dict:
    import os
    lf = Path(os.environ.get("JARVIS_LOG_FILE") or (yol.app_dir() / "jarvis.log"))

    def read():
        try:
            return lf.read_text(encoding="utf-8", errors="replace").splitlines()[-1500:]
        except OSError:
            return []
    lines = ctx.tool("log_oku", read)
    errs = [ln for ln in lines if " ERROR " in ln or "Traceback" in ln or " WARNING " in ln]
    by = Counter(re.sub(r"^\S+ \S+ (\w+) (\S+).*$", r"\2 \1", ln) for ln in errs)
    top = [f"{k}: {n}" for k, n in by.most_common(6)]
    return out(f"Son {len(lines)} kayıtta {len(errs)} uyarı/hata" + (": " + "; ".join(top[:3]) if top else ""),
               metin="\n".join(top), veri={"hata_sayisi": len(errs), "en_cok": top})


@action("hizli_test", "a18", "Hızlı test", ("test_calistir",), 400, 1)
def hizli_test(ctx: Ctx, modul: str = "test_neural") -> dict:
    from . import onarim
    if not re.fullmatch(r"test_[a-z0-9_]+", modul or ""):
        raise Blocked("Geçersiz test modülü adı.")
    res = ctx.tool("test_calistir", onarim.run_tests, yol.ROOT, [modul], 360, ctx.step.cancel)
    return out(("Testler GEÇTİ: " if res["ok"] else "Testler BAŞARISIZ: ") + res["ozet"], metin=res["cikti"][-3000:],
               veri={"gecti": res["ok"], "sorunlar": [] if res["ok"] else [res["ozet"]]})


@action("saglik_ozeti", "a13", "Sistem sağlığı özeti", ("ortak_hafiza",), 15, 1)
def saglik_ozeti(ctx: Ctx) -> dict:
    parts = [o.get("ozet") for o in ctx.all_inputs() if o.get("ozet")]
    ok = all((o.get("veri") or {}).get("gecti", True) for o in ctx.all_inputs())
    return out("Yazılım sağlığı: " + ("iyi" if ok else "sorun var"), metin="\n".join(f"- {p}" for p in parts),
               veri={"gecti": ok})


# kendini onarma eylemleri onarim.py'de, V9 eylemleri (API ağı, evrim, stüdyo, bilgisayar) eylem_v9.py'de kaydedilir
from . import onarim as _onarim  # noqa: E402,F401
from . import eylem_v9 as _eylem_v9  # noqa: E402,F401
