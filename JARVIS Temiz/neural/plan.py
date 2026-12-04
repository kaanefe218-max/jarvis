"""Planlayıcı: gerçek amacı ve karmaşıklığı değerlendirir, muhakeme modunu seçer, işi alt görevlere (DAG) böler.

* Basit soru (tek bilgi, sohbet, tek araç) → ajan sistemi ÇALIŞMAZ ("basit"): Gemini Live doğrudan cevaplar.
* Bilinen iş türleri DETERMİNİSTİK şablonla planlanır (Gemini kotası harcanmaz): araştırma, Shorts üretimi, finans, kendini
  geliştirme araştırması, yazılım sağlığı, kendini onarma. Birden çok alan aynı görevde → çok adımlı birleşik plan.
* Şablona uymayan karmaşık hedefte TEK Gemini çağrısı yalnız şablon seçer ({tur, konu}); serbest araç çağrısı üretemez.
* Bağımsız adımlar paralel çalışır (bağımlılık yoksa), bağımlılar sırayla; her adımın ajanı ve eylemi kayıtlıdır.
* V9: her plan dört çalışma modundan birini (FAST / DEEP THINKING / MULTI-AGENT / AUTONOMOUS EVOLUTION) gerekçesiyle taşır
  (zeka.select_mode). Yeni şablonlar: evrim (kendini analiz/geliştirme), api (ücretsiz API keşfi + canlı test), dizi
  (animasyon dizisi yapımı); araştırma şablonu API ağıyla ansiklopedi/teknoloji kaynakları ve ek doğrulama içerir.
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
    v9: str = "FAST"               # FAST | DEEP | MULTI | EVOLUTION
    v9_neden: str = ""


def _fold(s: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return re.sub(r"\s+", " ", (s or "").translate(tr).lower()).strip()


_W = {
    "evrim": r"(kendini (analiz|incele|denetle|tara)|gelistirebilecegin|iyilestirebilecegin|kendi (kodunu|yazilimini|hatalarini)|"
             r"sistem(in|indeki) (hata|sorun)\w*|(hatalarini|sorunlarini) (tespit|bul|coz|raporla)|kendi (hatalar|sorunlar)\w*|"
             r"yazilimini (analiz|gelistir)|(kendi )?sistemini (analiz|incele|denetle|tara))",   # 2026-11-28: model 'sistemini analiz et' diye aktardi
    "api": r"\b(ucretsiz |yeni |acik )*api(ler|leri|lar|lari)?\b.*\b(arastir|bul|test|dene|kesfet|incele)\w*|\bapi ag",
    "dizi": r"(animasyon dizi|animasyon serisi|(yeni )?bir dizi (hazirla|uret|olustur|yap)|dizi (hazirla|uret|olustur)|kisa film|"
            r"sinematik hikaye|animasyon film)",
    "shorts": r"\b(shorts?|reels?|kisa video|video (hazirla|uret|yap|olustur)|youtube (icin )?video)",
    "finans": r"\b(kripto|bitcoin|btc|ethereum|eth|solana|xrp|ripple|dogecoin|doge|bnb|cardano|avax|tron|litecoin|toncoin|coin|borsa|hisse|doviz|dolar|euro|altin|gumus|piyasa\w*|finans)\b",
    "gelistir": r"(kendini gelistir|kendini iyilestir|gelistirmek icin arastir|kendini nasil gelistir|yeni ozellik fikir)",
    "yazilim": r"\b(testleri? calistir|test et|sistem sagligi|hata kayitlari|loglari? (incele|analiz)|yazilim\w* (sagli\w*|kontrol\w*|denetim\w*))",   # 2026-12-04 sesli test
    "arastirma": r"\b(arastir|arastirma|incele|analiz|karsilastir|rapor|kaynak|derle|ozetle|bul ve)\b",
}
_SIMPLE = r"^(merhaba|selam|nasilsin|saat kac|hava|tesekkur|sagol|eyvallah|tamam|evet|hayir)\b"


def classify(goal: str) -> tuple[str, list[str]]:
    g = _fold(goal)
    kinds = [k for k, rx in _W.items() if re.search(rx, g)]
    if "evrim" in kinds:
        kinds = [k for k in kinds if k not in ("arastirma", "yazilim", "gelistir")]
    if "dizi" in kinds:
        kinds = [k for k in kinds if k not in ("shorts", "arastirma")]
    if "api" in kinds:
        kinds = [k for k in kinds if k not in ("arastirma", "yazilim")]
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


_TECHY = re.compile(r"(yapay zek|\bai\b|yazilim|kod|python|model|llm|gemini|algoritma|teknoloj|robot|bilgisayar|donanim|gpu|"
                    r"cip|siber|uygulama|\bapi\b|veri bilim|makine ogren|ses tanima|asistan|bilim|fizik|uzay|kuantum)")


# ---------------------------------------------------------------- şablonlar
def research(konu: str, derin: bool = False, p: str = "") -> list[StepSpec]:
    s = [StepSpec(p + "plan", "arastirma_plani", {"konu": konu, "derin": derin}),
         StepSpec(p + "kaynak1", "kaynak_topla", {"index": 0}, [p + "plan"]),
         StepSpec(p + "kaynak2", "kaynak_topla", {"index": 1}, [p + "plan"]),
         StepSpec(p + "trend", "trend_tara", {"konu": konu}, [p + "plan"]),
         StepSpec(p + "ansiklopedi", "ansiklopedi_tara", {"konu": konu}, [p + "plan"])]
    src = [p + "kaynak1", p + "kaynak2", p + "trend", p + "ansiklopedi"]
    web = [p + "kaynak1", p + "kaynak2"]
    if derin:
        s.append(StepSpec(p + "kaynak3", "kaynak_topla", {"index": 2}, [p + "plan"]))
        src.append(p + "kaynak3")
        web.append(p + "kaynak3")
    if derin or _TECHY.search(_fold(konu)):
        s.append(StepSpec(p + "teknoloji", "teknoloji_tara", {"konu": konu}, [p + "plan"]))
        src.append(p + "teknoloji")
    s += [StepSpec(p + "dogrula", "kaynak_dogrula", {}, src, always=True),
          StepSpec(p + "veri", "veri_cikar", {}, web, always=True),
          StepSpec(p + "ek", "ek_dogrulama", {"konu": konu}, [p + "dogrula"], always=True),
          StepSpec(p + "sentez", "sentez", {"konu": konu}, [p + "dogrula", p + "veri", p + "ek"]),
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
            StepSpec(p + "kripto", "kripto_verisi", {}, [p + "plan"]),
            StepSpec(p + "piyasa", "piyasa_verisi", {}, [p + "plan"]),
            StepSpec(p + "risk", "risk_analizi", {}, [p + "plan"]),
            StepSpec(p + "haber", "trend_tara", {"konu": varlik}, [p + "plan"]),
            StepSpec(p + "ozet", "finans_ozeti", {}, [p + "kripto", p + "piyasa", p + "risk", p + "haber"], always=True),
            StepSpec(p + "denetim", "cikti_denetimi", {"tur": "finans"}, [p + "ozet"])]


def software(p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "log", "log_analizi", {}),
            StepSpec(p + "test", "hizli_test", {"modul": "test_neural"}),
            StepSpec(p + "pc", "pc_durumu", {}),
            StepSpec(p + "ozet", "saglik_ozeti", {}, [p + "log", p + "test", p + "pc"], always=True),
            StepSpec(p + "denetim", "cikti_denetimi", {"tur": "yazilim"}, [p + "ozet"])]


def evolution(konu: str, uygula: bool = False, p: str = "") -> list[StepSpec]:
    """AUTONOMOUS EVOLUTION: ölç → önceliklendir → araştır → planla → (istenirse izole onarım) → kalite → deneyim → rapor."""
    scans = [p + "kod", p + "log", p + "perf", p + "bagimlilik", p + "deneyim_oku"]
    return [StepSpec(p + "kod", "kod_analizi", {}),
            StepSpec(p + "log", "kayit_taramasi", {}),
            StepSpec(p + "perf", "performans_analizi", {}),
            StepSpec(p + "bagimlilik", "bagimlilik_denetimi", {}),
            StepSpec(p + "deneyim_oku", "deneyim_oku", {}),
            StepSpec(p + "oncelik", "evrim_oncelik", {}, scans, always=True),
            StepSpec(p + "cozum", "cozum_arastirma", {}, [p + "oncelik"], always=True),
            StepSpec(p + "plan", "gelistirme_plani", {"uygula": uygula}, [p + "oncelik", p + "cozum", p + "log"], always=True),
            StepSpec(p + "kalite", "kalite_karari", {}, [p + "plan", p + "bagimlilik"], always=True),
            StepSpec(p + "deneyim", "deneyim_kaydi", {}, [p + "kalite"], always=True)]


def api_network(p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "kesif", "api_kesif", {}),
            StepSpec(p + "test", "api_testi", {}),
            StepSpec(p + "ozet", "api_ozeti", {}, [p + "kesif", p + "test"], always=True),
            StepSpec(p + "deneyim", "deneyim_kaydi", {}, [p + "ozet"], always=True)]


def series(istek: str, p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "dizi", "dizi_baslat", {"istek": istek})]


def repair(p: str = "") -> list[StepSpec]:
    return [StepSpec(p + "plan", "onarim_plani", {}),
            StepSpec(p + "kok", "kok_neden", {}, [p + "plan"]),
            StepSpec(p + "cozum", "cozum_arastir", {}, [p + "kok"]),
            StepSpec(p + "kopya", "calisma_kopyasi", {}, [p + "kok"]),
            StepSpec(p + "temel", "temel_olcum", {}, [p + "kopya", p + "kok"]),
            StepSpec(p + "duzelt", "duzeltme", {}, [p + "kok", p + "cozum", p + "temel"]),
            StepSpec(p + "test", "izole_test", {}, [p + "duzelt"]),
            StepSpec(p + "diff", "diff_denetimi", {}, [p + "duzelt"]),
            StepSpec(p + "kalite", "kalite_karari", {}, [p + "test", p + "diff"]),
            StepSpec(p + "aktar", "aktarim", {}, [p + "kalite"]),
            StepSpec(p + "entegrasyon", "entegrasyon_testi", {}, [p + "aktar"]),
            StepSpec(p + "ozet", "onarim_ozeti", {}, [p + "plan", p + "kok", p + "duzelt", p + "test", p + "diff", p + "aktar",
                                                     p + "entegrasyon"], always=True),
            StepSpec(p + "deneyim", "deneyim_kaydi", {}, [p + "ozet"], always=True)]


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
    "evrim": lambda konu, p="": evolution(konu, bool(re.search(r"(coz|duzelt|onar|gider|cozum gelistir)", _fold(konu))), p),
    "api": lambda konu, p="": api_network(p),
    "dizi": lambda konu, p="": series(konu, p),
}
TITLES = {"arastirma": "Araştırma", "derin": "Derin araştırma", "shorts": "YouTube Shorts üretimi", "finans": "Piyasa analizi",
          "gelistir": "Kendini geliştirme araştırması", "yazilim": "Yazılım sağlığı", "onarim": "Kendini onarma",
          "evrim": "Kendini analiz ve geliştirme", "api": "Ücretsiz API araştırması ve testi", "dizi": "Animasyon dizisi yapımı"}


def build(goal: str, llm_pick: Optional[Callable[[str], Optional[list]]] = None) -> Plan:
    pl = _build(goal, llm_pick)
    from . import zeka
    kinds = (pl.args or {}).get("turler") or ([pl.kind] if pl.kind not in ("basit",) else [])
    pl.v9, pl.v9_neden = zeka.select_mode(pl.level, kinds)
    return pl


def _build(goal: str, llm_pick: Optional[Callable[[str], Optional[list]]] = None) -> Plan:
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
        arg = (_topic(goal, kinds[0]) if kinds[0] not in ("gelistir", "evrim", "dizi") else goal if kinds[0] != "gelistir" else
               ("kişisel sesli yapay zeka asistanı yeni özellik ve iyileştirme fikirleri " + re.sub(r"\s+", " ", extra)).strip())
        steps = BUILDERS[kinds[0]](arg)
        mode = {"arastirma": "paralel", "derin": "derin", "shorts": "uzman", "finans": "uzman", "gelistir": "derin",
                "yazilim": "dogrulama", "evrim": "cok_adimli", "api": "arac", "dizi": "uzman"}[kinds[0]]
    else:
        for i, k in enumerate(kinds):
            steps += BUILDERS[k](_topic(goal, k), p=f"{k}.")
        mode = "cok_adimli"
    steps = _finish(steps)
    title = TITLES.get(kinds[0], "Görev") + ("" if len(kinds) == 1 else " + " + " + ".join(TITLES[k] for k in kinds[1:]))
    return Plan(level, mode, "+".join(kinds), f"{title}: {_topic(goal, kinds[0])[:60]}", steps,
                {"konu": _topic(goal, kinds[0]), "turler": kinds})


def build_repair(incident_id: str, signature: str) -> Plan:
    from . import zeka
    pl = Plan("orta", "yeniden_plan", "onarim", f"Kendini onarma: {signature[:60]}", _finish(repair()),
              {"olay": incident_id, "konu": signature})
    pl.v9, pl.v9_neden = zeka.select_mode("orta", ["onarim"])
    return pl


def llm_pick_prompt(goal: str) -> str:
    return ("Kullanıcı hedefini aşağıdaki iş türlerinden en fazla 3'üne eşle. Uymuyorsa boş liste döndür.\n"
            "Türler: arastirma (internette araştırıp atıflı rapor), shorts (kısa video üretimi), finans (piyasa verisi ve risk, "
            "işlem yok), yazilim (test/kayıt sağlığı), gelistir (JARVIS'i geliştirme fikirleri araştırması), evrim (JARVIS kendi "
            "kodunu/hatalarını analiz eder), api (ücretsiz API araştırıp test etme), dizi (animasyon dizisi yapımı).\n"
            f"HEDEF: {goal[:400]}\nSADECE JSON: {{\"turler\": [\"...\"]}}")
