"""Planlayıcı: gerçek amacı ve karmaşıklığı değerlendirir, muhakeme modunu seçer, işi alt görevlere (DAG) böler.

* Basit soru (tek bilgi, sohbet, tek araç) → ajan sistemi ÇALIŞMAZ ("basit"): Gemini Live doğrudan cevaplar.
* Bilinen iş türleri DETERMİNİSTİK şablonla planlanır (Gemini kotası harcanmaz): araştırma, Shorts üretimi, finans, kendini
  geliştirme araştırması, yazılım sağlığı, kendini onarma. Birden çok alan aynı görevde → çok adımlı birleşik plan.
* Şablona uymayan karmaşık hedefte TEK Gemini çağrısı yalnız şablon seçer ({tur, konu}); serbest araç çağrısı üretemez.
* Bağımsız adımlar paralel çalışır (bağımlılık yoksa), bağımlılar sırayla; her adımın ajanı ve eylemi kayıtlıdır.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import ajanlar

MODES = {
    "hizli": "Hızlı yanıt", "derin": "Derin araştırma", "cok_adimli": "Çok adımlı plan", "uzman": "Uzman ajan",
    "paralel": "Paralel araştırma", "alternatif": "Alternatif çözüm", "dogrulama": "Çıktı doğrulama",
    "arac": "Araç kullanımı", "yeniden_plan": "Hata sonrası yeniden plan", "baglam": "Uzun görevde bağlam yönetimi",
    "checkpoint": "Checkpoint ile devam", "izleme": "JARVIS işi (canlı izleme)",
}


@dataclass
class StepSpec:
    id: str
    action: str
    args: dict = field(default_factory=dict)
    deps: list = field(default_factory=list)
    always: bool = False           # bağımlılıkları başarısız olsa da çalışır (rapor)
    alt: Optional[dict] = None     # başarısızlıkta alternatif eylem {"action":..., "args":...}

    @property
    def agent(self) -> str:
        return ajanlar.ACTIONS[self.action].agent


@dataclass
class Plan:
    level: str                     # basit | orta | karmasik
    mode: str
    kind: str
    title: str
    steps: list = field(default_factory=list)
    args: dict = field(default_factory=dict)
    note: str = ""


def _fold(s: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return re.sub(r"\s+", " ", (s or "").translate(tr).lower()).strip()


_W = {
    "shorts": r"\b(shorts?|reels?|kisa video|video (hazirla|uret|yap|olustur)|youtube (icin )?video)",
    "finans": r"\b(kripto|bitcoin|btc|ethereum|eth|solana|xrp|ripple|dogecoin|doge|bnb|cardano|avax|tron|litecoin|toncoin|coin|borsa|hisse|doviz|dolar|euro|altin|gumus|piyasa\w*|finans)\b",
    "gelistir": r"(kendini gelistir|kendini iyilestir|gelistirmek icin arastir|kendini nasil gelistir|yeni ozellik fikir)",
    "yazilim": r"\b(testleri? calistir|test et|sistem sagligi|hata kayitlari|loglari? (incele|analiz)|yazilim (kontrol|denetim))",
    "arastirma": r"\b(arastir|arastirma|incele|analiz|karsilastir|rapor|kaynak|derle|ozetle|bul ve)\b",
}
_SIMPLE = r"^(merhaba|selam|nasilsin|saat kac|hava|tesekkur|sagol|eyvallah|tamam|evet|hayir)\b"


def classify(goal: str) -> tuple[str, list[str]]:
    g = _fold(goal)
    kinds = [k for k, rx in _W.items() if re.search(rx, g)]
    if "gelistir" in kinds:
        kinds = [k for k in kinds if k not in ("arastirma", "yazilim")]
    if "shorts" in kinds and "arastirma" in kinds:
        kinds.remove("arastirma")                   # Shorts şablonu kendi araştırmasını içerir
    if "arastirma" in kinds and len(kinds) > 1 and not re.search(r"\b(arastir\w*|rapor\w*|kaynak\w*|derle\w*)", g):
        kinds.remove("arastirma")                   # yalnız "analiz/incele" geçiyorsa uzman şablon yeter (finans haberi içerir)
    words = len(g.split())
    if not kinds:
        if re.search(_SIMPLE, g) or words <= 5:
            return "basit", []
        return "belirsiz", []
    return ("karmasik" if len(kinds) > 1 else "orta"), kinds


def _topic(goal: str, kind: str) -> str:
    g = re.sub(r"\s+", " ", goal or "").strip(" .!?")
    g = re.sub(r"(?i)\b(bana|benim için|lütfen|hakkında|ile ilgili|bir|bi|şimdi|hemen|jarvis|kanka)\b", " ", g)
    g = re.sub(r"(?i)\b(araştır(ma)?(sı)?|araştırıp|incele|analiz( et)?|rapor(u)?( hazırla| ver)?|hazırla|üret|yap|oluştur|"
               r"kısa video|shorts?|reels?|video(su)?|youtube için|ve|sonra|göster|bul|derle|özetle)\b", " ", g)
    g = re.sub(r"\s+", " ", g).strip(" ,.;:-")
    return g[:120] or (goal or "").strip()[:120]


# ---------------------------------------------------------------- şablonlar
def research(konu: str, derin: bool = False, p: str = "") -> list[StepSpec]:
    s = [StepSpec(p + "plan", "arastirma_plani", {"konu": konu, "derin": derin}),
         StepSpec(p + "kaynak1", "kaynak_topla", {"index": 0}, [p + "plan"]),
         StepSpec(p + "kaynak2", "kaynak_topla", {"index": 1}, [p + "plan"]),
         StepSpec(p + "trend", "trend_tara", {"konu": konu}, [p + "plan"])]
    src = [p + "kaynak1", p + "kaynak2", p + "trend"]
    if derin:
        s.append(StepSpec(p + "kaynak3", "kaynak_topla", {"index": 2}, [p + "plan"]))
        src.append(p + "kaynak3")
    s += [StepSpec(p + "dogrula", "kaynak_dogrula", {}, src, always=True),
          StepSpec(p + "veri", "veri_cikar", {}, src[:-1] if not derin else src, always=True),
          StepSpec(p + "sentez", "sentez", {"konu": konu}, [p + "dogrula", p + "veri"]),
          StepSpec(p + "denetim", "cikti_denetimi", {"tur": "metin"}, [p + "sentez"])]
    return s


def shorts(konu: str, p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "plan", "arastirma_plani", {"konu": konu}),
            StepSpec(p + "trend", "trend_tara", {"konu": konu}, [p + "plan"]),
            StepSpec(p + "viral", "viral_brief", {"konu": konu}, [p + "plan"]),
            StepSpec(p + "dogrula", "kaynak_dogrula", {}, [p + "trend", p + "viral"], always=True),
            StepSpec(p + "uretim", "uretim_plani", {"konu": konu}, [p + "dogrula"]),
            StepSpec(p + "senaryo", "senaryo", {}, [p + "uretim"]),
            StepSpec(p + "ses", "seslendirme", {}, [p + "senaryo"]),
            StepSpec(p + "gorsel", "gorsel_bul", {}, [p + "senaryo"]),
            StepSpec(p + "kurgu", "video_kurgu", {}, [p + "senaryo", p + "ses", p + "gorsel"]),
            StepSpec(p + "denetim", "cikti_denetimi", {"tur": "video"}, [p + "kurgu"]),
            StepSpec(p + "kalite", "kalite_karari", {}, [p + "denetim"]),
            StepSpec(p + "yayin", "yayin_hazirligi", {}, [p + "kalite"])]


def finance(varlik: str, p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "plan", "finans_plani", {"varlik": varlik}),
            StepSpec(p + "piyasa", "piyasa_verisi", {}, [p + "plan"]),
            StepSpec(p + "risk", "risk_analizi", {}, [p + "plan"]),
            StepSpec(p + "haber", "trend_tara", {"konu": varlik}, [p + "plan"]),
            StepSpec(p + "ozet", "finans_ozeti", {}, [p + "piyasa", p + "risk", p + "haber"], always=True),
            StepSpec(p + "denetim", "cikti_denetimi", {"tur": "finans"}, [p + "ozet"])]


def software(p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "log", "log_analizi", {}),
            StepSpec(p + "test", "hizli_test", {"modul": "test_neural"}),
            StepSpec(p + "ozet", "saglik_ozeti", {}, [p + "log", p + "test"], always=True),
            StepSpec(p + "denetim", "cikti_denetimi", {"tur": "yazilim"}, [p + "ozet"])]


def repair(p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "plan", "onarim_plani", {}),
            StepSpec(p + "kok", "kok_neden", {}, [p + "plan"]),
            StepSpec(p + "cozum", "cozum_arastir", {}, [p + "kok"]),
            StepSpec(p + "duzelt", "duzeltme", {}, [p + "kok", p + "cozum"]),
            StepSpec(p + "test", "izole_test", {}, [p + "duzelt"]),
            StepSpec(p + "diff", "diff_denetimi", {}, [p + "duzelt"]),
            StepSpec(p + "kalite", "kalite_karari", {}, [p + "test", p + "diff"]),
            StepSpec(p + "aktar", "aktarim", {}, [p + "kalite"]),
            StepSpec(p + "ozet", "onarim_ozeti", {}, [p + "plan", p + "kok", p + "duzelt", p + "test", p + "diff", p + "aktar"],
                     always=True)]


def _finish(steps: list[StepSpec]) -> list[StepSpec]:
    leaves = [s.id for s in steps if not any(s.id in o.deps for o in steps)]
    steps.append(StepSpec("rapor", "rapor", {}, leaves, always=True))
    return steps


BUILDERS: dict[str, Callable] = {
    "arastirma": lambda konu, p="": research(konu, False, p),
    "derin": lambda konu, p="": research(konu, True, p),
    "shorts": lambda konu, p="": shorts(konu, p),
    "finans": lambda konu, p="": finance(konu, p),
    "gelistir": lambda konu, p="": research(konu, True, p),
    "yazilim": lambda konu, p="": software(p),
}
TITLES = {"arastirma": "Araştırma", "derin": "Derin araştırma", "shorts": "YouTube Shorts üretimi", "finans": "Piyasa analizi",
          "gelistir": "Kendini geliştirme araştırması", "yazilim": "Yazılım sağlığı", "onarim": "Kendini onarma"}


def build(goal: str, llm_pick: Optional[Callable[[str], Optional[list]]] = None) -> Plan:
    goal = (goal or "").strip()
    level, kinds = classify(goal)
    if level == "basit":
        return Plan("basit", "hizli", "basit", goal[:80], note="Basit istek: ajan sistemi çalıştırılmadı, doğrudan cevaplanmalı.")
    if level == "belirsiz":
        picked = llm_pick(goal) if llm_pick else None
        if not picked:
            return Plan("basit", "hizli", "basit", goal[:80],
                        note="Hedef ajan gerektiren bir iş türüne uymadı; doğrudan cevaplanmalı ya da netleştirilmeli.")
        kinds = [k for k in picked if k in BUILDERS][:3]
        level = "karmasik" if len(kinds) > 1 else "orta"
        if not kinds:
            return Plan("basit", "hizli", "basit", goal[:80], note="Plan seçilemedi.")
    derin = bool(re.search(r"(derin|detayl|kapsaml|ayrintili)", _fold(goal)))
    if derin and "arastirma" in kinds:
        kinds = ["derin" if k == "arastirma" else k for k in kinds]
    steps: list[StepSpec] = []
    if len(kinds) == 1:
        extra = re.sub(r"(?i)\b(kendini|geliştirmek|geliştir|iyileştir\w*|için|nasıl|fikir\w*|yeni|özellik\w*|araştırma|yap)\b", " ",
                       _topic(goal, "gelistir"))
        steps = BUILDERS[kinds[0]](_topic(goal, kinds[0]) if kinds[0] != "gelistir" else
                                   ("kişisel sesli yapay zeka asistanı yeni özellik ve iyileştirme fikirleri " +
                                    re.sub(r"\s+", " ", extra)).strip())
        mode = {"arastirma": "paralel", "derin": "derin", "shorts": "uzman", "finans": "uzman", "gelistir": "derin",
                "yazilim": "dogrulama"}[kinds[0]]
    else:
        for i, k in enumerate(kinds):
            steps += BUILDERS[k](_topic(goal, k), p=f"{k}.")
        mode = "cok_adimli"
    steps = _finish(steps)
    title = TITLES.get(kinds[0], "Görev") + ("" if len(kinds) == 1 else " + " + " + ".join(TITLES[k] for k in kinds[1:]))
    return Plan(level, mode, "+".join(kinds), f"{title}: {_topic(goal, kinds[0])[:60]}", steps,
                {"konu": _topic(goal, kinds[0]), "turler": kinds})


def build_repair(incident_id: str, signature: str) -> Plan:
    return Plan("orta", "yeniden_plan", "onarim", f"Kendini onarma: {signature[:60]}", _finish(repair()),
                {"olay": incident_id, "konu": signature})


def llm_pick_prompt(goal: str) -> str:
    return ("Kullanıcı hedefini aşağıdaki iş türlerinden en fazla 3'üne eşle. Uymuyorsa boş liste döndür.\n"
            "Türler: arastirma (internette araştırıp atıflı rapor), shorts (kısa video üretimi), finans (piyasa verisi ve risk, "
            "işlem yok), yazilim (test/kayıt sağlığı), gelistir (JARVIS'i geliştirme fikirleri araştırması).\n"
            f"HEDEF: {goal[:400]}\nSADECE JSON: {{\"turler\": [\"...\"]}}")
