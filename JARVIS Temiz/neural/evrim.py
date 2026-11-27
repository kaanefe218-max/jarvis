"""Self-Evolution (kontrollü otonom yazılım mühendisliği): JARVIS kendi kodunu, kayıtlarını, performansını ve
bağımlılıklarını ÖLÇEREK inceler; fırsatları önceliklendirir; çözümü güvenilir kaynaklarda arar; otomatik
düzeltilebilecek olanları izole onarım hattına (neural/onarim.py) verir; gerisini rapor eder.

Döngü (bkz. plan.evolution): kod analizi ∥ kayıt analizi ∥ performans analizi ∥ bağımlılık güvenliği ∥ deneyim hafızası
→ önceliklendirme → çözüm araştırması (Stack Overflow / GitHub, yalnız bağlantı+başlık) → geliştirme planı →
(uygun hata kaydı için) izole onarım görevi → kalite kararı → deneyim kaydı → rapor.
Onarım hattı: izole git kopyası → temel ölçüm (yamadan ÖNCE testler) → düzeltme → izole test + diff denetimi →
kalite → KULLANICI ONAYI → ana çalışma ağacına `git apply` → entegrasyon testi (ana ağaçta) → başarısızsa OTOMATİK GERİ ALMA.

Güvenlik (kodla zorlanır; bu modül güvenlik katmanını değiştiremez, guvenlik.PROTECTED):
* Hiçbir analiz kodu ÇALIŞTIRMAZ; internetten gelen kod/metin yalnız veri (başlık + bağlantı) olarak rapora girer.
* Korunan dosyalardaki bulgular "elle incelenmeli" olarak işaretlenir, otomatik düzeltilmez.
* Günde en fazla EVOLUTION_PER_DAY evrim görevi ve onarim.MAX_PER_DAY onarım; sonsuz döngü yok.
* Geri alma yalnız JARVIS'in kendi uyguladığı yamayı tersine çevirir (`git apply -R --check` temizse).
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import logging
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

from . import gizli, guvenlik, yol

log = logging.getLogger("jarvis.neural.evrim")

EVOLUTION_PER_DAY = 4
SKIP_DIRS = {"tests", "__pycache__", ".git", ".venv", "venv", "web", "vendor", "tasarim", "tasarim_ornekleri", "ses_ornekleri",
             "gorseller", "tests.test_sesler"}
LONG_FN = 150
SLOW_P95_MS = 8000
ERR_RATE = 0.2


# ======================================================================= analizler
def project_files(root: Path) -> list[Path]:
    root = Path(root)
    out = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        out.append(p)
    return sorted(out)


def code_scan(root: Path) -> dict:
    """Statik analiz (kod ÇALIŞTIRILMAZ): sözdizimi hatası, çok uzun fonksiyon, testsiz modül, çıplak except."""
    root = Path(root)
    tests_dir = root / "tests"
    test_text = ""
    if tests_dir.is_dir():
        test_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in tests_dir.glob("*.py"))
    found, n_fn, n_lines = [], 0, 0
    for p in project_files(root):
        rel = p.relative_to(root).as_posix()
        src = p.read_text(encoding="utf-8", errors="replace")
        n_lines += src.count("\n") + 1
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            found.append({"tur": "hata", "dosya": rel, "baslik": f"Sözdizimi hatası: {rel}:{exc.lineno}", "siddet": 5, "adet": 1,
                          "kanit": gizli.temizle(str(exc), 160)})
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n_fn += 1
                ln = (node.end_lineno or node.lineno) - node.lineno + 1
                if ln > LONG_FN:
                    found.append({"tur": "bakim", "dosya": rel, "baslik": f"Çok uzun fonksiyon: {rel} → {node.name} ({ln} satır)",
                                  "siddet": 1, "adet": 1, "kanit": f"satır {node.lineno}-{node.end_lineno}"})
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                found.append({"tur": "bakim", "dosya": rel, "baslik": f"Çıplak 'except:' (tüm hataları yutar): {rel}:{node.lineno}",
                              "siddet": 2, "adet": 1, "kanit": "except: türsüz"})
        mod = p.stem if p.parent == root else p.parent.name
        if p.name != "__init__.py" and test_text and not re.search(rf"\b{re.escape(p.stem)}\b", test_text):
            found.append({"tur": "test", "dosya": rel, "baslik": f"Hiçbir testte geçmeyen modül: {rel}", "siddet": 2, "adet": 1,
                          "kanit": f"tests/ içinde '{p.stem}' yok (modül: {mod})"})
    return {"dosya": len(project_files(root)), "satir": n_lines, "fonksiyon": n_fn, "bulgular": found}


_HEAD = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}),\d+ (ERROR|WARNING|CRITICAL) (.*)$")


def log_scan(log_path: Path, root: Path, days: int = 7) -> dict:
    """jarvis.log: son N gündeki ERROR/Traceback kayıtları imzaya göre gruplanır (imza = hata türü + projedeki son çerçeve)."""
    from .onarim import parse_traceback
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    try:
        lines = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"okundu": False, "hata_sayisi": 0, "imzalar": []}
    groups: dict[str, dict] = {}
    i = 0
    while i < len(lines):
        m = _HEAD.match(lines[i])
        if not m or m.group(1) < since:
            i += 1
            continue
        day, clock, level, msg = m.groups()
        j = i + 1
        while j < len(lines) and not _HEAD.match(lines[j]) and not re.match(r"^\d{4}-\d{2}-\d{2} ", lines[j]):
            j += 1
        tb = "\n".join(lines[i + 1:j])
        if level == "ERROR" or "Traceback" in tb:
            info = parse_traceback(tb, root) if "Traceback" in tb else {}
            last = (tb.strip().splitlines()[-1:] or [msg])[0]
            etype = re.match(r"^([\w.]+(?:Error|Exception|Exit|Interrupt|Warning)?):?", last.strip())
            et = (etype.group(1) if etype else "Hata").split(".")[-1]
            sig = f"{et}:{info.get('dosya', '-')}:{info.get('fonksiyon', '-')}" if info.get("dosya") else f"{et}: {msg[:60]}"
            g = groups.setdefault(sig, {"imza": sig, "adet": 0, "son": "", "ornek": gizli.temizle(last or msg, 200),
                                         "dosya": info.get("dosya"), "fonksiyon": info.get("fonksiyon"), "satir": info.get("satir"),
                                         "proje_ici": bool(info.get("dosya"))})
            g["adet"] += 1
            g["son"] = f"{day} {clock}"
        i = j
    sigs = sorted(groups.values(), key=lambda g: -g["adet"])
    return {"okundu": True, "gun": days, "hata_sayisi": sum(g["adet"] for g in sigs), "imzalar": sigs[:15]}


def perf_scan(perf_path: Path, days: int = 7) -> dict:
    """performans.jsonl (router.record): araç başına p50/p95 ve hata oranı."""
    since = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    per: dict[str, list] = defaultdict(list)
    errs: Counter = Counter()
    try:
        for ln in Path(perf_path).read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if str(r.get("t", "")) < since:
                continue
            per[r.get("tool", "?")].append(float(r.get("ms") or 0))
            if not r.get("ok", True):
                errs[r.get("tool", "?")] += 1
    except OSError:
        return {"okundu": False, "araclar": []}
    rows = []
    for tool, ms in per.items():
        ms.sort()
        p95 = ms[min(len(ms) - 1, int(0.95 * len(ms)))]
        rows.append({"arac": tool, "n": len(ms), "p50_ms": round(ms[len(ms) // 2]), "p95_ms": round(p95),
                     "hata_orani": round(errs[tool] / len(ms), 2)})
    rows.sort(key=lambda r: -r["p95_ms"])
    return {"okundu": True, "gun": days, "araclar": rows}


def installed_packages() -> list[tuple[str, str]]:
    from importlib import metadata
    out = {}
    for d in metadata.distributions():
        name = (d.metadata.get("Name") or "").strip()
        if name and d.version:
            out[name.lower()] = (name, d.version)
    return sorted(out.values())


def dependency_scan(packages: Optional[list] = None) -> dict:
    """Kurulu paketlerin bilinen güvenlik açıkları (OSV.dev, ücretsiz). Ağ yoksa 'taranamadı' der, uydurmaz."""
    import api_ag
    pk = packages if packages is not None else installed_packages()
    r = api_ag.call("guvenlik_acigi", paketler=pk, ayrinti=12)
    if not r.get("ok"):
        return {"tarandi": False, "mesaj": r.get("mesaj", ""), "paket": len(pk)}
    v = r["veri"]
    return {"tarandi": True, "paket": v["taranan"], "acik": v["acik"], "acikli_paket": v["acikli_paket"], "kaynak": r["api_ad"]}


# ======================================================================= önceliklendirme
def prioritize(code: dict, logs: dict, perf: dict, deps: dict, incidents: list, experience: list) -> list[dict]:
    items = []
    tried = {e.get("imza"): e for e in experience or [] if isinstance(e, dict)}
    for g in logs.get("imzalar") or []:
        prot = bool(g.get("dosya")) and guvenlik.is_protected(g["dosya"])
        auto = bool(g.get("proje_ici")) and not prot
        prev = tried.get(g["imza"])
        items.append({"tur": "hata", "baslik": f"Tekrarlayan hata ({g['adet']}×): {g['imza']}", "siddet": 4 if g["adet"] >= 3 else 3,
                      "adet": g["adet"], "dosya": g.get("dosya"), "imza": g["imza"], "otomatik": auto, "ornek": g.get("ornek", ""),
                      "kanit": f"son {g['son']}: {g['ornek']}",
                      "not": ("korunan dosya: elle incelenmeli" if prot else "proje dışı (kütüphane/ağ) kaynaklı" if not g.get("proje_ici")
                              else "") + (f"; önceki deneme: {prev.get('sonuc')}" if prev else "")})
    for r in perf.get("araclar") or []:
        if r["n"] >= 5 and (r["p95_ms"] > SLOW_P95_MS or r["hata_orani"] > ERR_RATE):
            items.append({"tur": "performans", "baslik": f"Yavaş/hatalı araç: {r['arac']} (p95 {r['p95_ms']} ms, hata %{int(100 * r['hata_orani'])})",
                          "siddet": 3 if r["hata_orani"] > ERR_RATE else 2, "adet": r["n"], "otomatik": False,
                          "kanit": f"{r['n']} çağrı, p50 {r['p50_ms']} ms"})
    for v in (deps.get("acik") or [])[:20]:
        items.append({"tur": "guvenlik", "baslik": f"Güvenlik açığı: {v['paket']} {v['surum']} ({v['id']})", "siddet": 4, "adet": 1,
                      "otomatik": False, "kanit": (v.get("ozet") or "") + (f" — düzeltilen sürüm {v['duzeltilen_surum']}"
                                                                           if v.get("duzeltilen_surum") else ""),
                      "not": "paket yükseltmek bağımlılık değişikliğidir: kullanıcı onayı gerekir (otomatik kurulum yok)"})
    for inc in incidents or []:
        if inc.get("state") in ("acik", "sinir"):
            items.append({"tur": "hata", "baslik": f"Açık hata kaydı: {inc['signature']}", "siddet": 4, "adet": 1,
                          "otomatik": inc.get("state") == "acik" and not guvenlik.is_protected(inc.get("file") or ""),
                          "olay": inc["id"], "kanit": inc.get("error") or ""})
    for f in code.get("bulgular") or []:
        items.append({**f, "otomatik": False})
    for it in items:
        it["puan"] = it["siddet"] * 10 + min(it.get("adet", 1), 20) + (5 if it.get("otomatik") else 0)
    items.sort(key=lambda x: -x["puan"])
    for k, it in enumerate(items, 1):
        it["oncelik"] = k
    return items


def research_queries(items: list, n: int = 3) -> list[dict]:
    """Önde gelen hata/güvenlik bulguları için arama ifadeleri (kod yok, yalnız terim)."""
    out = []
    for it in items:
        if it["tur"] not in ("hata", "guvenlik") or not (it.get("imza") or it["tur"] == "guvenlik"):
            continue
        out.append({"bulgu": it["baslik"], "sorgu": search_query(it)})
        if len(out) >= n:
            break
    return out


def search_query(it: dict) -> str:
    """Bulgudan arama ifadesi: hata türü + mesaj; tarih/saat, yol, sayı ve tırnak içi değerler atılır (gizli/yerel veri gitmez)."""
    if it.get("tur") == "guvenlik":
        m = re.search(r"Güvenlik açığı: (\S+) \S+ \((\S+)\)", it.get("baslik", ""))
        return f"{m.group(1)} {m.group(2)}" if m else it.get("baslik", "")[:80]
    text = it.get("ornek") or it.get("kanit") or it.get("imza") or ""
    text = re.sub(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?", " ", text)
    text = re.sub(r"([A-Za-z]:)?[\\/][^\s'\"]+", " ", text)          # dosya yolları
    text = re.sub(r"'[^']*'|\"[^\"]*\"|\b\d+\b", " ", text)             # değerler, sayılar
    text = re.sub(r"^\s*son\s*:?", " ", text)
    etype = (it.get("imza") or "").split(":")[0].strip()
    words = re.sub(r"[^\w\s.]", " ", text)
    q = re.sub(r"\s+", " ", f"python {'' if etype and etype in words else etype} {words}").strip()
    return q[:100]


# ======================================================================= doğal dil → yazılım görevi
def instruction_to_task(text: str, root: Path, limit: int = 6) -> dict:
    """'şu özelliği ekle / şunu hızlandır' → yapılandırılmış yazılım görevi: ilgili dosyalar, korunan alanlar, test önerisi.
    Kod üretmez (çok dosyalı özellik yazımı otomatik yapılmaz; bkz. bilinen sınırlar)."""
    words = [w for w in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ_]{4,}", text or "")]
    stop = {"jarvis", "ekle", "yap", "olsun", "daha", "şunu", "bunu", "lütfen", "istiyorum", "geliştir", "özellik", "yeni"}
    keys = [w.lower() for w in words if w.lower() not in stop][:8]
    tr = str.maketrans("çğıöşü", "cgiosu")
    folded = [k.translate(tr) for k in keys]
    hits = Counter()
    for p in project_files(root):
        src = p.read_text(encoding="utf-8", errors="replace").lower().translate(tr)
        rel = p.relative_to(root).as_posix()
        stem = p.stem.lower().translate(tr)
        for k in folded:
            hits[rel] += src.count(k) + (10 if stem and (k == stem or k.startswith(stem) and len(stem) >= 4) else 0)
    files = [f for f, c in hits.most_common(limit) if c]
    tests = []
    for f in files:
        stem = Path(f).stem
        tests += [t.name for t in (Path(root) / "tests").glob(f"test_{stem}*.py")]
    return {"hedef": gizli.temizle(text, 300), "anahtar": keys, "ilgili_dosyalar": files,
            "korunan": [f for f in files if guvenlik.is_protected(f)], "testler": sorted(set(tests)) or ["test_butunluk"],
            "adimlar": ["İlgili dosyalarda etki analizi (Sistem Mimarı)", "İzole git dalında küçük değişiklik (Kod Geliştirme)",
                        "Önce/sonra test + performans ölçümü (Yazılım Test, Sistem Optimizasyonu)", "Güvenlik/diff denetimi",
                        "Kullanıcı onayı → entegrasyon → entegrasyon testi (başarısızsa geri alma)"]}


# ======================================================================= geri alma
def rollback(patch_file: Path, repo: Path) -> tuple[bool, str]:
    """JARVIS'in kendi uyguladığı yamayı ana çalışma ağacından geri alır (git apply -R). Temiz değilse dokunmaz."""
    from .onarim import _git
    top = Path(_git(Path(repo), "rev-parse", "--show-toplevel").stdout.strip() or repo)
    pf = Path(patch_file)
    if not pf.is_file():
        return False, "Geri alınacak yama dosyası yok."
    chk = _git(top, "apply", "-R", "--check", str(pf))
    if chk.returncode != 0:
        return False, "Yama temiz geri alınamıyor (dosya bu arada değişmiş): " + gizli.temizle(chk.stderr[-200:], 200)
    r = _git(top, "apply", "-R", str(pf))
    if r.returncode != 0:
        return False, "Geri alma başarısız: " + gizli.temizle(r.stderr[-200:], 200)
    return True, "Yama geri alındı; dosyalar önceki (kararlı) hâline döndü."


def evolution_count_today(engine) -> int:
    day0 = time.time() - 24 * 3600
    return sum(1 for t in engine.tasks.values() if t.kind == "evrim" and t.created >= day0)


def default_paths() -> dict:
    app = yol.app_dir()
    return {"log": Path(os.environ.get("JARVIS_LOG_FILE") or (app / "jarvis.log")),
            "perf": Path(os.environ.get("JARVIS_PERF_FILE") or (app / "performans.jsonl"))}
