"""Advanced Intelligence Engine V9: dört çalışma modu + otomatik mod seçimi, bileşen envanteri ve öz denetimi,
kaynak yöneticisi, bağlam yöneticisi, proaktif uyarılar, yetenek envanteri.

Gemini ana model kalır (Gemini Live sesli konuşma, metin işleri `modeller.py` sırasıyla). Bu katman ağır bir çerçeve
EKLEMEZ (LangGraph/CrewAI/OpenTelemetry SDK... değerlendirildi; gerekçe CLAUDE.md "Neural System V9"); mevcut parçaları
adlandırır, denetler ve aralarındaki eksik bağları kurar.

Modlar (planlayıcı her görevde otomatik seçer, gerekçesini söyler):
* FAST — basit/günlük istek: ajan sistemi ÇALIŞMAZ, Gemini Live doğrudan cevaplar (en düşük gecikme).
* DEEP — DEEP THINKING: tek alanlı ama düşünme isteyen iş (araştırma, piyasa analizi): plan → paralel kaynak → çapraz
  doğrulama + çelişki tespiti → güven düşükse ek doğrulama (alternatif kaynak) → atıflı sentez → çıktı denetimi.
* MULTI — MULTI-AGENT: birden çok departmanın birlikte çalıştığı büyük iş (Shorts üretimi, araştırma + finans...).
* EVOLUTION — AUTONOMOUS EVOLUTION: JARVIS'in kendi yazılımını analiz/onarım/geliştirme döngüsü (izole, onaylı).
"""
from __future__ import annotations

import importlib
import logging
import shutil
import time
from pathlib import Path
from typing import Optional

from . import yol

log = logging.getLogger("jarvis.neural.zeka")

MODES = {
    "FAST": "FAST — basit istek, ajan sistemi çalışmaz, Gemini Live doğrudan cevaplar",
    "DEEP": "DEEP THINKING — planlama, paralel araştırma, çapraz doğrulama, alternatif kaynak, atıflı sentez",
    "MULTI": "MULTI-AGENT — birden çok departman koordineli/paralel çalışır",
    "EVOLUTION": "AUTONOMOUS EVOLUTION — kendi yazılımını analiz eder, izole geliştirir, test eder, onaya sunar",
}
LABEL = {"FAST": "FAST", "DEEP": "DEEP THINKING", "MULTI": "MULTI-AGENT", "EVOLUTION": "AUTONOMOUS EVOLUTION"}
_EVOLUTION_KINDS = {"evrim", "onarim", "yazilim"}      # "gelistir" = fikir ARAŞTIRMASI (kod değişmez) → DEEP
_MULTI_KINDS = {"shorts", "dizi", "api"}
_WHY = {
    "shorts": "Kısa video üretimi 4 departmana yayılır (araştırma → stüdyo → kalite → operasyon).",
    "dizi": "Animasyon dizisi yapımı Stüdyo + Kalite + Operasyon ajanlarıyla yürür (senaryo, görüntü, ses, kalite kapısı, hafıza).",
    "api": "API keşfi (Araştırma) + canlı bağlantı testi (Kalite) + deneyim kaydı (Operasyon) birlikte çalışır.",
    "finans": "Piyasa verisi, kripto ve risk paralel toplanır, çapraz denetlenir (işlem yok).",
    "arastirma": "Tek alan ama düşünme gerektiriyor: plan, paralel kaynak, çapraz doğrulama + çelişki, gerekirse alternatif kaynak.",
    "derin": "Derin araştırma: 3 web sorgusu + teknoloji/ansiklopedi kaynakları, çelişki tespiti, düşük güvende ek doğrulama.",
    "gelistir": "JARVIS'i geliştirme fikirlerinin derin araştırması (kod DEĞİŞMEZ; kod analizi için 'kendini analiz et').",
}


def select_mode(level: str, kinds: list) -> tuple[str, str]:
    """(mod, gerekçe). level/kinds planlayıcının sınıflandırmasıdır."""
    kinds = [k for k in (kinds or []) if k]
    if level == "basit" or not kinds:
        return "FAST", "Tek adımlı/basit istek: ajan ekibi gerekmez, en hızlı yol doğrudan sesli cevap."
    if set(kinds) & _EVOLUTION_KINDS:
        return "EVOLUTION", "İş JARVIS'in kendi yazılımıyla ilgili: izole analiz/test/onay döngüsü."
    depts = {"shorts": 4, "dizi": 4}
    if len(kinds) > 1:
        return "MULTI", f"Birden çok alan ({' + '.join(kinds)}): departmanlar paralel ve koordineli çalışır."
    if kinds[0] in _MULTI_KINDS:
        return "MULTI", _WHY.get(kinds[0], f"İş {depts.get(kinds[0], 3)} departmana yayılır.")
    return "DEEP", _WHY.get(kinds[0], _WHY["arastirma"])


# ----------------------------------------------------------------------- bileşen envanteri (16)
# (ad, modül, özellik, açıklama) — özellik "" ise yalnız modülün yüklenmesi denetlenir.
COMPONENTS = [
    ("Agent Orchestrator", "neural.motor", "Engine", "Görev DAG'ı, ajan seçimi, paralel/sıralı yürütme, ajanlar arası aktarım"),
    ("Task Manager", "neural.motor", "Task", "Kalıcı görev kuyruğu, öncelik, duraklat/devam/iptal/acil durdurma"),
    ("Tool Router", "api_ag", "call", "Yetenek → uygun API seçimi, yedek kaynak; Gemini Live araçları router.dispatch"),
    ("Model Router", "modeller", "text_models", "Gemini metin modelleri: en iyi → hızlı yedek, hata veren model soğuması"),
    ("Memory Manager", "neural.ortak", "Memory", "Ajan ortak hafızası (kapsamlı); kullanıcı hafızası bellek.db (FTS5)"),
    ("Context Manager", "neural.zeka", "fit_context", "Ajan istemlerinde bağlam sınırı; sesli oturumda Live bağlam sıkıştırma"),
    ("Permission Manager", "neural.guvenlik", "check", "BACKEND izin politikası, onay kuyruğu, korunan dosyalar"),
    ("Event Bus", "neural.olay", "Bus", "Gerçek olaylar (SQLite + canlı abonelik), trace/span kimlikleri"),
    ("API Registry", "api_ag", "REGISTRY", "Ücretsiz API kaydı: belge, lisans, kota, kimlik doğrulama, sağlık"),
    ("Knowledge Base", "neural.ortak", "KINDS", "Doğrulanmış bilgi, çözüm, deneyim kayıtları (kaynak + güncellik)"),
    ("Evaluation Engine", "studyo_kalite", "check_video", "Çıktı/kalite denetimi: video teknik + slayt + monoton ses/robotik motor + montaj + karakter kilidi"),
    ("Error Recovery Engine", "neural.onarim", "Incidents", "Yeniden deneme, alternatif yöntem, kendini onarma, geri alma"),
    ("Budget Manager", "neural.butce", "Budget", "0 TL ücretli bütçe, Gemini günlük/görev sınırı, kota beklemesi"),
    ("Resource Manager", "neural.zeka", "resources_ok", "Ağır adımdan önce RAM/disk denetimi; yetmezse sıraya alır"),
    ("Audit Logger", "neural.denetim", "Audit", "Ekle-yalnız, zincirli denetim günlüğü (onay, engel, kod aktarımı, acil durdurma)"),
    ("Checkpoint Manager", "neural.motor", "Engine.resume", "Adım çıktıları diske; yeniden başlatmada kaldığı yerden"),
]


def components_check() -> list[dict]:
    out = []
    for name, mod, attr, desc in COMPONENTS:
        ok, why = True, ""
        try:
            m = importlib.import_module(mod)
            obj = m
            for part in [p for p in attr.split(".") if p]:
                obj = getattr(obj, part)
        except Exception as exc:  # noqa: BLE001
            ok, why = False, f"{type(exc).__name__}: {str(exc)[:100]}"
        out.append({"ad": name, "modul": mod + (("." + attr) if attr else ""), "aciklama": desc, "calisiyor": ok, "sorun": why})
    return out


# ----------------------------------------------------------------------- kaynak yöneticisi
MIN_RAM_GB = 1.5
MIN_DISK_GB = 3.0


def resources() -> dict:
    out: dict = {}
    try:
        import psutil
        vm = psutil.virtual_memory()
        out.update(ram_bos_gb=round(vm.available / 2 ** 30, 2), ram_yuzde=vm.percent, cpu=psutil.cpu_percent(interval=None))
    except Exception:  # noqa: BLE001
        pass
    try:
        du = shutil.disk_usage(yol.ROOT)
        out.update(disk_bos_gb=round(du.free / 2 ** 30, 1), disk_yuzde=round(100 * du.used / du.total, 1))
    except OSError:
        pass
    return out


def resources_ok(heavy: bool = True) -> tuple[bool, str]:
    """Ağır adım (video kodlama vb.) için yeterli kaynak var mı? (evet, '') ya da (hayır, neden)."""
    if not heavy:
        return True, ""
    r = resources()
    if r.get("ram_bos_gb") is not None and r["ram_bos_gb"] < MIN_RAM_GB:
        return False, f"Boş bellek az ({r['ram_bos_gb']:.1f} GB < {MIN_RAM_GB} GB)"
    if r.get("disk_bos_gb") is not None and r["disk_bos_gb"] < MIN_DISK_GB:
        return False, f"Diskte yer az ({r['disk_bos_gb']:.1f} GB < {MIN_DISK_GB} GB)"
    return True, ""


# ----------------------------------------------------------------------- bağlam yöneticisi
CONTEXT_CHARS = 24000


def fit_context(text: str, limit: int = CONTEXT_CHARS) -> str:
    """Ajan istemini sınırda tutar: baş (görev/talimat) ve son (en yeni veri) korunur, ortası kısaltıldığı AÇIKÇA yazılır."""
    text = text or ""
    if len(text) <= limit:
        return text
    head = int(limit * 0.6)
    tail = limit - head - 80
    return text[:head] + f"\n[… bağlam sınırı: {len(text) - head - tail} karakter kısaltıldı …]\n" + text[-tail:]


# ----------------------------------------------------------------------- proaktif uyarılar
def warnings(engine=None) -> list[str]:
    """Kullanıcıya kendiliğinden söylenmeye değer, GERÇEK ölçüme dayalı uyarılar."""
    out = []
    r = resources()
    if r.get("disk_bos_gb") is not None and (r["disk_bos_gb"] < 10 or r.get("disk_yuzde", 0) >= 95):
        out.append(f"Disk %{r.get('disk_yuzde')} dolu ({r['disk_bos_gb']} GB boş): video üretimi yer bulamayabilir.")
    if r.get("ram_bos_gb") is not None and r["ram_bos_gb"] < MIN_RAM_GB:
        out.append(f"Boş bellek {r['ram_bos_gb']} GB: ağır işler sıraya alınır.")
    if engine is not None:
        try:
            u = engine.budget.usage()
            lim = u.get("gunluk_sinir") or 0
            used = u.get("gemini_neural") or 0
            if lim and used >= 0.8 * lim:
                out.append(f"Ajan sisteminin günlük Gemini sınırının %{int(100 * used / lim)}'i kullanıldı ({used}/{lim}).")
            if u.get("kota_bekleme_s"):
                out.append("Gemini kotası doldu; ajan görevleri kota beklemesinde.")
        except Exception:  # noqa: BLE001
            log.debug("bütçe okunamadı", exc_info=True)
        try:
            n = len(engine.approvals.pending())
            if n:
                out.append(f"{n} işlem onayını bekliyor.")
            inc = [i for i in engine.incidents.listing(20) if i.get("state") in ("acik", "onarimda")]
            if inc:
                out.append(f"{len(inc)} açık hata kaydı var (kendini onarma).")
        except Exception:  # noqa: BLE001
            log.debug("onay/hata okunamadı", exc_info=True)
    try:
        import api_ag
        off = api_ag.summary().get("devre_disi") or []
        if off:
            out.append("Geçici olarak devre dışı API: " + ", ".join(off[:5]) + " (yedek kaynaklar kullanılıyor).")
    except Exception:  # noqa: BLE001
        pass
    return out


# ----------------------------------------------------------------------- yetenek envanteri
def capabilities() -> dict:
    from . import ajanlar, kayit
    try:
        import api_ag
        apis = api_ag.registry_table()
    except Exception:  # noqa: BLE001
        apis = []
    tools = []
    try:
        import araclar
        tools = sorted({d.get("name") for d in araclar.DECLARATIONS if isinstance(d, dict) and d.get("name")})
    except Exception:  # noqa: BLE001
        log.debug("araç listesi okunamadı", exc_info=True)
    return {
        "ajanlar": [{"id": a.id, "ad": a.ad, "dept": a.dept, "rol": a.rol, "uzmanlik": a.uzmanlik, "araclar": list(a.araclar),
                     "eylemler": sorted(n for n, x in ajanlar.ACTIONS.items() if x.agent == a.id)} for a in kayit.AGENTS_LIST],
        "eylem_sayisi": len(ajanlar.ACTIONS), "sesli_araclar": tools, "apiler": apis, "bilesenler": components_check(),
        "modlar": MODES, "olcum": time.strftime("%Y-%m-%d %H:%M"),
    }


def capability_markdown() -> str:
    c = capabilities()
    lines = ["# JARVIS — Yetenek Envanteri (otomatik üretildi: `python -m neural.zeka`)", "",
             f"Ölçüm: {c['olcum']}. Ajan eylemi: {c['eylem_sayisi']}, sesli araç: {len(c['sesli_araclar'])}, "
             f"ücretsiz API: {len(c['apiler'])}.", "", "## Çalışma modları (otomatik seçilir)", ""]
    lines += [f"- **{LABEL[k]}**: {v.split('— ', 1)[-1]}" for k, v in c["modlar"].items()]
    lines += ["", "## V9 bileşenleri", "", "| Bileşen | Uygulama | Durum |", "|---|---|---|"]
    lines += [f"| {b['ad']} | `{b['modul']}` — {b['aciklama']} | {'çalışıyor' if b['calisiyor'] else 'SORUN: ' + b['sorun']} |"
              for b in c["bilesenler"]]
    lines += ["", "## Ajanlar (23 birim)", "", "| No | Ajan | Departman | Eylemler | Araç yetkileri |", "|---|---|---|---|---|"]
    for a in c["ajanlar"]:
        lines.append(f"| {a['id']} | {a['ad']} | {a['dept'] or 'Core'} | {', '.join(a['eylemler']) or '—'} | {', '.join(a['araclar'])} |")
    lines += ["", "## Ücretsiz API ağı", "", "| API | Kategori | Yetenek | Lisans / ticari | Kota | Kimlik |", "|---|---|---|---|---|---|"]
    for a in c["apiler"]:
        lines.append(f"| [{a['ad']}]({a['belge']}) | {a['kategori']} | {', '.join(a['yetenekler'])} | {a['lisans']} / {a['ticari']} | "
                     f"{a['kota']} | {a['auth']} |")
    lines += ["", "## Sesli araçlar (Gemini Live)", "", ", ".join(f"`{t}`" for t in c["sesli_araclar"]), ""]
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    out = capability_markdown()
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(out, encoding="utf-8")
    else:
        print(out)
