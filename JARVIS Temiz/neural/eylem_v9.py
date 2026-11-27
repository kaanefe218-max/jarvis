"""V9 ajan eylemleri: Evrensel API Ağı ile araştırma/doğrulama, Self-Evolution analizleri, bilgisayar/araç durumu, deneyim
hafızası, dizi stüdyosu. Sözleşme ajanlar.py ile aynıdır: araç yalnız `ctx.tool` (izin politikası + olay), Gemini yalnız
`ctx.llm` (bütçe). İnternetten gelen her şey VERİDİR (başlık, bağlantı, özet); kod olarak çalıştırılmaz.
"""
from __future__ import annotations

import json
import logging
import re
import time

from . import gizli, guvenlik, kayit
from .ajanlar import Blocked, Ctx, Soft, _domain, action, out

log = logging.getLogger("jarvis.neural.eylem_v9")


def _api(ctx: Ctx, tool: str, cap: str, **params) -> dict:
    """API ağı çağrısı: ajanın araç grubu yeteneği kapsamalı (backend), gerçek kullanılan API ajan kartına yazılır."""
    import api_ag
    if cap not in api_ag.TOOL_CAPS.get(tool, ()):
        raise Blocked(f"'{cap}' yeteneği '{tool}' araç grubunda değil.")
    r = ctx.tool(tool, api_ag.call, cap, cancel=ctx.step.cancel, **params)
    if r.get("api_ad"):
        ctx.engine._trace(ctx.agent_id, api=r["api_ad"])
    return r


def _items_to_sources(items: list, n: int = 5) -> list[dict]:
    out_ = []
    for it in items[:n]:
        url = it.get("url") or it.get("tartisma") or ""
        if not url:
            continue
        meta = " · ".join(str(x) for x in (it.get("kaynak"), it.get("tarih"), it.get("lisans")) if x)
        text = it.get("ozet") or it.get("baslik") or ""
        out_.append({"baslik": gizli.temizle(it.get("baslik"), 160), "url": url, "metin": gizli.temizle(f"{text} ({meta})", 2500)})
    return out_


_TECH = re.compile(r"(?i)(yapay zek|\bai\b|yazılım|yazilim|kod|python|model|llm|gemini|algoritma|teknoloj|robot|bilgisayar|"
                   r"donanım|donanim|gpu|çip|cip|internet|siber|uygulama|api|veri bilim|makine öğren|ses tanıma|asistan)")


# ===================================================================== ARAŞTIRMA (API ağı)
@action("ansiklopedi_tara", "a03", "Ansiklopedik kaynak (Wikipedia)", ("api_bilgi",), 30, 2)
def ansiklopedi_tara(ctx: Ctx, konu: str) -> dict:
    r = _api(ctx, "api_bilgi", "ansiklopedi", q=konu, dil="tr", n=2)
    if not r.get("ok"):
        return out(f"Ansiklopedik kaynak alınamadı ({r.get('mesaj', '')[:80]}).", veri={"ok": False})
    srcs = _items_to_sources(r["veri"])
    return out(f"Wikipedia: {len(srcs)} madde" + (f" ({srcs[0]['baslik']})" if srcs else " (sonuç yok)"),
               veri={"api": r["api"], "atif": r.get("atif")}, kaynaklar=srcs)


@action("teknoloji_tara", "a04", "Teknoloji kaynakları (GitHub/HN/arXiv)", ("api_teknoloji", "api_bilim"), 60, 2)
def teknoloji_tara(ctx: Ctx, konu: str) -> dict:
    srcs, used = [], []
    for tool, cap, kw in (("api_teknoloji", "teknoloji_haber", {"q": konu, "n": 3}),
                          ("api_teknoloji", "kod_deposu", {"q": konu, "n": 3}),
                          ("api_bilim", "bilim_makale", {"q": konu, "n": 3})):
        ctx.check()
        r = _api(ctx, tool, cap, **kw)
        if r.get("ok") and r.get("veri"):
            srcs += _items_to_sources(r["veri"], 3)
            used.append(r["api_ad"])
    if not srcs:
        return out("Teknoloji kaynaklarında sonuç yok (ya da servisler cevap vermedi).", veri={"apiler": used})
    return out(f"{len(srcs)} teknik kaynak ({', '.join(used)})", veri={"apiler": used}, kaynaklar=srcs)


@action("ek_dogrulama", "a03", "Ek doğrulama (alternatif kaynak)", ("api_bilgi",), 30, 1)
def ek_dogrulama(ctx: Ctx, konu: str) -> dict:
    """DEEP THINKING: güven düşük ya da çelişki varsa alternatif kaynakla yeniden doğrular; gerekmiyorsa söyler."""
    dog = ctx.dep("kaynak_dogrula") or {}
    v = dog.get("veri") or {}
    guven, celiski = v.get("guven", 0) or 0, v.get("celiski") or []
    if guven >= 0.5 and not celiski:
        return out(f"Ek doğrulama gerekmedi (güven {guven:.2f}, çelişki yok).", veri={"gerekti": False, "guven": guven})
    have = {s.get("url") for s in dog.get("kaynaklar") or []}
    r = _api(ctx, "api_bilgi", "ansiklopedi", q=konu, dil="tr", n=2)
    extra = [s for s in _items_to_sources(r.get("veri") or []) if s["url"] not in have] if r.get("ok") else []
    domains = {_domain(s.get("url", "")) for s in (dog.get("kaynaklar") or []) + extra} - {""}
    yeni = round(min(1.0, guven + 0.15 * len(extra) + (0.1 if len(domains) >= 3 else 0)), 2)
    why = ("çelişki: " + "; ".join(c["konu"] for c in celiski[:2])) if celiski else f"düşük güven {guven:.2f}"
    return out(f"Ek doğrulama ({why}): {len(extra)} alternatif kaynak, güven {guven:.2f} → {yeni:.2f}"
               + ("; çelişki kullanıcıya bildirilecek" if celiski else ""),
               veri={"gerekti": True, "guven": yeni, "onceki_guven": guven, "celiski": celiski}, kaynaklar=extra)


# ===================================================================== API AĞI (keşif + canlı test)
@action("api_kesif", "a04", "Yeni ücretsiz API keşfi (public-apis)", ("api_kesif",), 60, 2)
def api_kesif(ctx: Ctx, kategoriler: list | None = None) -> dict:
    r = _api(ctx, "api_kesif", "api_kesif", kategoriler=kategoriler, n=4)
    if not r.get("ok"):
        raise Soft("public-apis listesi okunamadı: " + r.get("mesaj", ""))
    v = r["veri"]
    lines = []
    for cat, lst in v["adaylar"].items():
        if lst:
            lines.append(f"{cat}: " + "; ".join(f"{x['ad']} ({x['aciklama'][:60]})" for x in lst))
    el = v["elenen"]
    return out(f"{sum(len(x) for x in v['adaylar'].values())} aday (anahtarsız+https); elenen: {el['anahtar_gerekli']} anahtarlı, "
               f"{el['ucretli_benzeri']} ücretli benzeri, {el['zaten_kayitli']} zaten kayıtlı",
               metin="\n".join(lines) + "\n\n" + v["not"], veri=v,
               kaynaklar=[{"baslik": "public-apis/public-apis", "url": "https://github.com/public-apis/public-apis"}])


@action("api_testi", "a18", "API ağı canlı bağlantı testi", ("api_saglik",), 120, 1)
def api_testi(ctx: Ctx) -> dict:
    import api_ag
    rows = ctx.tool("api_saglik", api_ag.health, None, ctx.step.cancel)
    ok = [r for r in rows if r["ok"]]
    bad = [r for r in rows if not r["ok"]]
    lines = [f"{'✔' if r['ok'] else '✘'} {r['ad']} ({r['yetenek']}): {r['ms']} ms" + (f" — {r['mesaj']}" if r["mesaj"] else "")
             for r in rows]
    return out(f"Canlı test: {len(ok)}/{len(rows)} API çalışıyor" + (f"; sorunlu: {', '.join(r['id'] for r in bad)}" if bad else ""),
               metin="\n".join(lines), veri={"gecti": not bad or len(ok) >= len(rows) - 2, "sonuclar": rows,
                                             "sorunlar": [f"{r['id']}: {r['mesaj']}" for r in bad]})


@action("api_ozeti", "a04", "API ağı raporu", ("ortak_hafiza",), 20, 1)
def api_ozeti(ctx: Ctx) -> dict:
    import api_ag
    k = ctx.dep("api_kesif") or {}
    t = ctx.dep("api_testi") or {}
    reg = api_ag.registry_table()
    lines = ["Kayıtlı ücretsiz API'ler (" + str(len(reg)) + "): " + ", ".join(a["ad"] for a in reg), "",
             "Canlı test:", t.get("metin") or "(test çalışmadı)", "", "Yeni adaylar (otomatik EKLENMEZ, şartları okunmalı):",
             k.get("metin") or "(keşif çalışmadı)"]
    ctx.mem_put("arac", ctx.engine.memory.key_of("api_ag", time.strftime("%Y-%m-%d")),
                {"test": (t.get("veri") or {}).get("sonuclar"), "adaylar": (k.get("veri") or {}).get("adaylar")},
                source="api_ag + public-apis", verified=True, ttl_s=7 * 24 * 3600)
    return out(t.get("ozet") or k.get("ozet") or "API raporu", metin="\n".join(lines), kaynaklar=k.get("kaynaklar") or [])


# ===================================================================== OPERASYON: bilgisayar/araç + deneyim
@action("pc_durumu", "a21", "Bilgisayar ve araç durumu", ("pc_durum",), 30, 1)
def pc_durumu(ctx: Ctx) -> dict:
    from . import baglanti, zeka

    def read():
        r = zeka.resources()
        tools = baglanti.status(ctx.engine)
        return r, tools
    r, tools = ctx.tool("pc_durum", read)
    local = [t for t in tools if t.get("tur") in ("yerel", "anahtar", "hesap")]
    off = [t["ad"] for t in local if t.get("bagli") is False]
    warn = zeka.warnings(ctx.engine)
    text = (f"CPU %{r.get('cpu')}, RAM %{r.get('ram_yuzde')} ({r.get('ram_bos_gb')} GB boş), disk %{r.get('disk_yuzde')} "
            f"({r.get('disk_bos_gb')} GB boş)")
    return out(text, metin=text + ("\nBağlı olmayan araçlar: " + ", ".join(off) if off else "") +
               ("\nUyarılar:\n" + "\n".join(f"- {w}" for w in warn) if warn else ""),
               veri={"kaynaklar": r, "bagli_degil": off, "uyarilar": warn, "gecti": not [w for w in warn if "Disk" in w]})


def _experiences(ctx: Ctx, n: int = 40) -> list[dict]:
    m = ctx.engine.memory
    with m.lock:
        rows = m.db.execute("SELECT key, value, updated FROM memory WHERE kind='deneyim' ORDER BY updated DESC LIMIT ?",
                            (n,)).fetchall()
    out_ = []
    for r in rows:
        try:
            v = json.loads(r["value"])
        except (ValueError, TypeError):
            continue
        if isinstance(v, dict):
            out_.append(v)
    return out_


@action("deneyim_oku", "a22", "Deneyim hafızası", ("ortak_hafiza",), 15, 1)
def deneyim_oku(ctx: Ctx) -> dict:
    exp = _experiences(ctx)
    try:
        import studyo_hafiza
        st = studyo_hafiza.stats()
        dersler = studyo_hafiza.lessons()
    except Exception:  # noqa: BLE001
        st, dersler = {}, []
    ok = sum(1 for e in exp if e.get("sonuc") in ("aktarildi", "gecti", "basarili"))
    return out(f"{len(exp)} deneyim kaydı ({ok} başarılı); stüdyo hafızası {st.get('toplam', 0)} üretim",
               metin="\n".join(f"- {e.get('imza', e.get('konu', ''))}: {e.get('sonuc')}" for e in exp[:10]) +
               ("\nÜretim dersleri:\n" + "\n".join(f"- {d}" for d in dersler) if dersler else ""),
               veri={"deneyimler": exp[:20], "studyo": st, "dersler": dersler})


@action("deneyim_kaydi", "a22", "Deneyim kaydı", ("deneyim_yaz",), 15, 1)
def deneyim_kaydi(ctx: Ctx) -> dict:
    t = ctx.task
    steps = [{"adim": s.title, "ajan": s.agent, "durum": s.state, "ozet": (s.output or {}).get("ozet", "")[:160]}
             for s in t.steps if s.id != ctx.step.id]
    bad = [s for s in steps if s["durum"] in ("hata", "reddedildi")]
    sig = (t.args or {}).get("konu") or t.title
    rec = {"imza": gizli.temizle(sig, 160), "gorev": t.id, "tur": t.kind, "mod": getattr(t, "v9", ""), "zaman": time.strftime("%Y-%m-%d %H:%M"),
           "sonuc": "kismi" if bad else "basarili", "hatali_adimlar": [s["adim"] for s in bad], "adimlar": steps[:20]}
    inc = ctx.engine.incidents.get((t.args or {}).get("olay") or "") if (t.args or {}).get("olay") else None
    if inc:
        rec["imza"], rec["sonuc"] = inc["signature"], inc.get("state") or rec["sonuc"]
    ctx.tool("deneyim_yaz", ctx.mem_put, "deneyim", ctx.engine.memory.key_of(rec["imza"], t.id), rec,
             f"görev {t.id}", not bad)
    return out(f"Deneyim kaydedildi: {rec['imza'][:60]} → {rec['sonuc']}", veri=rec)


# ===================================================================== SELF-EVOLUTION (analiz)
@action("kod_analizi", "a15", "Statik kod analizi", ("kod_oku",), 60, 1)
def kod_analizi(ctx: Ctx) -> dict:
    from . import evrim
    c = ctx.tool("kod_oku", evrim.code_scan, ctx.engine.repo_root)
    by = {}
    for f in c["bulgular"]:
        by[f["tur"]] = by.get(f["tur"], 0) + 1
    return out(f"{c['dosya']} dosya, {c['satir']} satır, {c['fonksiyon']} fonksiyon tarandı; bulgu: " +
               (", ".join(f"{k} {v}" for k, v in by.items()) or "yok"), veri=c)


@action("kayit_taramasi", "a13", "Hata kaydı taraması (7 gün)", ("log_oku",), 30, 1)
def kayit_taramasi(ctx: Ctx) -> dict:
    from . import evrim
    p = evrim.default_paths()
    r = ctx.tool("log_oku", evrim.log_scan, p["log"], ctx.engine.repo_root, 7)
    top = r.get("imzalar") or []
    return out(f"Son 7 günde {r.get('hata_sayisi', 0)} hata, {len(top)} farklı imza" +
               (f"; en sık: {top[0]['imza']} ({top[0]['adet']}×)" if top else ""), veri=r)


@action("performans_analizi", "a16", "Araç performansı (7 gün)", ("log_oku",), 30, 1)
def performans_analizi(ctx: Ctx) -> dict:
    from . import evrim
    p = evrim.default_paths()
    r = ctx.tool("log_oku", evrim.perf_scan, p["perf"], 7)
    slow = [x for x in r.get("araclar") or [] if x["n"] >= 5 and (x["p95_ms"] > evrim.SLOW_P95_MS or x["hata_orani"] > evrim.ERR_RATE)]
    return out(f"{len(r.get('araclar') or [])} araç ölçüldü; {len(slow)} yavaş/hatalı" +
               (f" (ör. {slow[0]['arac']}: p95 {slow[0]['p95_ms']} ms)" if slow else ""), veri=r)


@action("bagimlilik_denetimi", "a19", "Bağımlılık güvenlik taraması (OSV)", ("api_guvenlik",), 90, 1)
def bagimlilik_denetimi(ctx: Ctx) -> dict:
    from . import evrim
    pk = evrim.installed_packages()
    r = _api(ctx, "api_guvenlik", "guvenlik_acigi", paketler=pk, ayrinti=12)
    if not r.get("ok"):
        return out(f"Bağımlılıklar taranamadı: {r.get('mesaj', '')[:100]}", veri={"tarandi": False, "paket": len(pk)})
    v = r["veri"]
    return out(f"{v['taranan']} paket tarandı ({r['api_ad']}): {len(v['acik'])} bilinen açık, {len(v['acikli_paket'])} pakette",
               veri={"tarandi": True, **v})


@action("evrim_oncelik", "a13", "Fırsatları önceliklendirme", ("ortak_hafiza",), 20, 1)
def evrim_oncelik(ctx: Ctx) -> dict:
    from . import evrim
    g = lambda name: (ctx.dep(name) or {}).get("veri") or {}  # noqa: E731
    exp = g("deneyim_oku").get("deneyimler") or []
    deps = g("bagimlilik_denetimi")
    items = evrim.prioritize(g("kod_analizi"), g("kayit_taramasi"), g("performans_analizi"),
                             deps if deps.get("tarandi") else {}, ctx.engine.incidents.listing(30), exp)
    auto = [i for i in items if i.get("otomatik")]
    return out(f"{len(items)} fırsat önceliklendirildi; {len(auto)} tanesi izole onarıma uygun",
               metin="\n".join(f"{i['oncelik']}. [{i['tur']}] {i['baslik']}" + (f" — {i['not']}" if i.get("not") else "")
                               for i in items[:15]), veri={"firsatlar": items[:40]})


@action("cozum_arastirma", "a04", "Çözüm araştırması (Stack Overflow / GitHub)", ("api_teknoloji",), 60, 1)
def cozum_arastirma(ctx: Ctx) -> dict:
    from . import evrim
    items = ((ctx.dep("evrim_oncelik") or {}).get("veri") or {}).get("firsatlar") or []
    found, srcs = [], []
    for q in evrim.research_queries(items, 3):
        ctx.check()
        r = _api(ctx, "api_teknoloji", "hata_cozumu", q=q["sorgu"], n=3)
        links = [x for x in (r.get("veri") or []) if x.get("cevaplandi")] if r.get("ok") else []
        found.append({"bulgu": q["bulgu"], "sorgu": q["sorgu"], "baglantilar": [{"baslik": x["baslik"], "url": x["url"],
                                                                                  "kabul": x.get("kabul_edilen")} for x in links]})
        srcs += _items_to_sources(links, 2)
    n = sum(len(f["baglantilar"]) for f in found)
    return out(f"{len(found)} bulgu için {n} cevaplanmış soru bulundu (yalnız bağlantı; kod çalıştırılmadı)" if found
               else "Araştırılacak hata/güvenlik bulgusu yok.", veri={"sonuclar": found}, kaynaklar=srcs)


@action("gelistirme_plani", "a13", "Geliştirme planı", ("ortak_hafiza",), 30, 1)
def gelistirme_plani(ctx: Ctx, uygula: bool = False) -> dict:
    from . import evrim, motor
    items = ((ctx.dep("evrim_oncelik") or {}).get("veri") or {}).get("firsatlar") or []
    res = {x["bulgu"]: x for x in ((ctx.dep("cozum_arastirma") or {}).get("veri") or {}).get("sonuclar") or []}
    started, lines = [], []
    logs = ((ctx.dep("kayit_taramasi") or {}).get("veri") or {}).get("imzalar") or []
    for it in items[:10]:
        line = f"{it['oncelik']}. [{it['tur']}] {it['baslik']}"
        r = res.get(it["baslik"])
        if r and r["baglantilar"]:
            line += f" — kaynak: {r['baglantilar'][0]['url']}"
        if it.get("otomatik"):
            line += " → izole onarıma uygun"
        elif it.get("not"):
            line += f" → {it['not']}"
        lines.append(line)
    if uygula:
        for it in [i for i in items if i.get("otomatik")][:2]:
            iid = it.get("olay")
            if not iid:                     # kayıttaki proje içi KOD hatası → hata kaydı (yalnız kod hatası türleri)
                g = next((x for x in logs if x["imza"] == it.get("imza")), None)
                etype = (it.get("imza") or "").split(":")[0]
                if not g or etype not in {c.__name__ for c in motor.CODE_ERRORS}:
                    continue
                iid = ctx.engine.incidents.open_from_log(g, ctx.engine.repo_root)
            if iid and ctx.engine.auto_repair:
                tid = ctx.engine.submit_repair(iid)
                if tid:
                    started.append(tid)
    text = "\n".join(lines) or "Öncelikli fırsat yok."
    if uygula:
        text += ("\n\nİzole onarım başlatıldı: " + ", ".join(started) + " (ana sisteme aktarım ayrıca SENİN onayını ister)."
                 if started else "\n\nOtomatik düzeltilebilecek (proje içi, korunmayan, kod hatası) bulgu yok; hiçbir şey değiştirilmedi.")
    else:
        text += "\n\nYalnız analiz istendi: kodda hiçbir değişiklik yapılmadı."
    return out(f"{len(items)} fırsat; {len(started)} izole onarım başlatıldı" if uygula else f"{len(items)} fırsatlık geliştirme planı",
               metin=text, veri={"onarim_gorevleri": started, "firsat": len(items)})


# ===================================================================== STÜDYO: animasyon dizisi
@action("dizi_baslat", "a05", "Animasyon dizisi yapımı", ("dizi_uretim",), 60, 1, heavy=True)
def dizi_baslat(ctx: Ctx, istek: str, bolum: int = 9) -> dict:
    from dizi import yapim
    msg = ctx.tool("dizi_uretim", yapim.new_series, istek, bolum)
    lessons = []
    try:
        import studyo_hafiza
        lessons = studyo_hafiza.lessons("dizi")
    except Exception:  # noqa: BLE001
        pass
    return out(gizli.temizle(msg, 200), metin=str(msg) + ("\n\nÖnceki üretim dersleri (senaristin istemine eklenir):\n" +
                                                           "\n".join(f"- {x}" for x in lessons) if lessons else "") +
               "\n\nYapım ayrı süreçte sürer; aşamalar Sistem ekranında 'JARVIS işi' olarak, bitince kalite kapısı ve stüdyo "
               "hafızası adımlarıyla görünür. Yayın yalnız senin onayınla.", veri={"dersler": lessons})


# Bu eylemlerin ajan yetkileri kayit.py'de; burada yalnız tutarlılık denetimi (yanlış eşleme açılışta yakalansın).
for _n in ("ansiklopedi_tara", "teknoloji_tara", "ek_dogrulama", "api_kesif", "api_testi", "pc_durumu", "deneyim_kaydi",
           "kod_analizi", "kayit_taramasi", "performans_analizi", "bagimlilik_denetimi", "cozum_arastirma", "dizi_baslat"):
    from .ajanlar import ACTIONS as _A
    for _t in _A[_n].tools:
        assert _t in kayit.AGENTS[_A[_n].agent].araclar, f"{_n}: {_t} ajan yetkisinde yok"
        assert _t in guvenlik.CATEGORY, f"{_t} politika listesinde yok"
