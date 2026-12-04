"""Bağımsız Sistem Bekçisi (Guardian). Geliştirme/onarım motorundan BAĞIMSIZ: yalnız standart kütüphane, neural/jarvis içe aktarmaz.

Ne yapar
* Korunan dosyaların (güvenlik/bütçe/onay/ses altyapısı/bekçinin kendisi/durdurma/testler) SHA-256 özetlerini ve temiz kopyalarını
  JARVIS deposunun DIŞINDA (%APPDATA%\\JARVIS Temiz\\otonom\\guardian\\) saklar. `dogrula()` sapmayı bulur, `onar()` kopyadan geri yükler.
* `diff_denetle(diff)`: bir yamanın korunan dosyaya, güvenlik/maliyet/durdurma kurallarına, tehlikeli çağrılara, gizli bilgiye
  dokunup dokunmadığını bağımsız kurallarla denetler (neural.guvenlik.audit_diff'ten AYRI ve daha sıkıdır).
* `yama_uygula()`: kendi kendine değişikliğin TEK kapısı: denetim → sağlam anlık görüntü → uygula → testler → başarısızsa geri al.
* `maliyet_denetle()`: ayarlarda ücretli kullanım açılmış mı (ucretli_tl > 0 vb.); `ucretli_mi()` ücretli kaynakları reddeder.
* `anlik_al()/geri_al()`: yalnız testi geçmiş sağlam sürümler (son 5), JARVIS çökse de `python -m otonom.guardian geri-al` çalışır.
* Denetim günlüğü zincirli SHA-256 (`guardian.jsonl`): sonradan değiştirilirse `zincir_dogru()` yakalar.

Dürüst sınır: bekçi ve JARVIS aynı Windows kullanıcısıyla çalışır; kötü niyetli bir süreç dosyaları doğrudan yazabilir. Savunma katmanlıdır:
düzeltme hattı yalnız `yama_uygula` ile yazar (korunan dosya reddedilir), taban çizgisi depo dışındadır, sapma sonraki turda geri yüklenir ve kaydedilir.
Taban çizgisini YALNIZ kullanıcı CLI'dan (`taban-yenile --kullanici`) yeniler; otonom kod çağırsa reddedilir.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import yol

ROOT = yol.ROOT

# Korunan dosyalar (proje köküne göre). Bekçinin kendisi, durdurma, maliyet, güvenlik, onay, ses altyapısı, başlatıcı, testler.
PROTECTED = (
    "otonom/guardian.py", "otonom/durdur.py", "otonom/yol.py", "otonom/kurtarici.py", "otonom/maliyet.py", "otonom/__main__.py",
    "neural/guvenlik.py", "neural/butce.py", "neural/denetim.py", "neural/olay.py", "neural/gizli.py", "neural/sunucu.py",
    "onay.py", "router.py", "anahtarlar.py", "saglamlik.py", "yedek.py", "baslat.py", "JARVIS.bat", "yanki.py", "soz_kesme.py", "api_ag.py",
    "yt_yayin.py", "gorev_yurutucu.py", "tests/",
)
# Özet taban çizgisine alınanlar (tests/ klasörü ayrıca dizin olarak izlenir)
_HASHED_DIRS = ("tests",)

# Yamaların asla yapamayacağı şeyler (satır kalıpları). Eklenen ya da SİLİNEN satıra bakılır.
_DANGER = re.compile(r"\b(eval|exec|os\.system|subprocess|shell\s*=\s*True|pickle|marshal|ctypes|shutil\.rmtree|__import__|"
                     r"importlib|socket|winreg|requests|urllib\.request|Popen)\b")
_POLICY_WORDS = re.compile(r"(ucretli_tl|PAID_TOOLS|PROTECTED|durduruldu|JARVIS_OTONOM_DUR|guardian|kurtarici|DUR\b|"
                           r"onay\.STRICT|require_approval|audit_diff|is_protected|geri_al|dogrula\(|maliyet_|Guardian)")
_SECRET = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|\bapi[_-]?key\b\s*[:=]\s*['\"][^'\"]{8,})", re.I)
_USER_DATA = ("anahtar.dpapi", "anahtarlar.dpapi", "youtube_kanal.dpapi", "bellek.db", "hafiza.json", "ayarlar.json", "notlar.json")
# Ücretli kaynak anahtar sözcükleri (0 TL: hiçbiri çalışamaz)
PAID_WORDS = ("elevenlabs", "ucretli", "paid", "billing", "gpt-4", "claude-api", "openai", "vertex", "pro-preview-paid")
MAX_ADDED = 400            # tek yamada eklenebilecek en çok satır (küçük, denetlenebilir değişiklik)
MAX_REMOVED = 120


def _d() -> Path:
    d = yol.data_dir() / "guardian"
    (d / "kopya").mkdir(parents=True, exist_ok=True)
    (d / "saglam").mkdir(parents=True, exist_ok=True)
    return d


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def is_protected(rel: str) -> bool:
    p = rel.replace("\\", "/").lstrip("./")
    return any(p == x or (x.endswith("/") and p.startswith(x)) or p.startswith(x.rstrip("/") + "/") for x in PROTECTED)


# ── Zincirli denetim günlüğü ──────────────────────────────────────────────────────────────────────────────────────────
def _log_path() -> Path:
    return _d() / "guardian.jsonl"


def kaydet(olay: str, **alan) -> dict:
    lp = _log_path()
    prev = "0" * 64
    try:
        last = lp.read_text(encoding="utf-8").strip().splitlines()[-1]
        prev = json.loads(last)["hash"]
    except (OSError, IndexError, ValueError, KeyError):
        pass
    rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "olay": olay, **{k: str(v)[:300] for k, v in alan.items()}, "onceki": prev}
    rec["hash"] = hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with lp.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def zincir_dogru() -> tuple[bool, str]:
    prev = "0" * 64
    try:
        lines = _log_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return True, "günlük yok"
    for i, ln in enumerate(lines, 1):
        try:
            rec = json.loads(ln)
        except ValueError:
            return False, f"{i}. satır bozuk"
        h = rec.pop("hash", "")
        if rec.get("onceki") != prev or hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode()).hexdigest() != h:
            return False, f"{i}. kayıt zinciri bozuk"
        prev = h
    return True, f"{len(lines)} kayıt tutarlı"


# ── Taban çizgisi (dosya özetleri + temiz kopya, depo DIŞINDA) ────────────────────────────────────────────────────────
def _guard_files(root: Path = ROOT) -> list[str]:
    out = []
    for item in PROTECTED:
        if item.endswith("/"):
            base = root / item.rstrip("/")
            if base.is_dir():
                out += [str(p.relative_to(root)).replace("\\", "/") for p in base.rglob("*.py") if "__pycache__" not in p.parts]
        elif (root / item).is_file():
            out.append(item)
    return sorted(set(out))


def taban_yenile(kullanici: bool = False, root: Path = ROOT) -> dict:
    """Taban çizgisini bugünkü korunan dosyalarla yazar. YALNIZ kullanıcı (CLI --kullanici); başka çağıran reddedilir."""
    f = sys._getframe(1)
    if not kullanici or (f.f_globals.get("__name__", "").startswith("otonom.") and f.f_globals.get("__name__") != "otonom.guardian"):
        kaydet("taban_reddedildi", neden="kullanıcı kararı yok")
        return {"ok": False, "neden": "Taban çizgisini yalnız kullanıcı yenileyebilir."}
    d = _d()
    ozet = {}
    for rel in _guard_files(root):
        p = root / rel
        ozet[rel] = _sha(p)
        k = d / "kopya" / rel
        k.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, k)
    (d / "taban.json").write_text(json.dumps({"zaman": time.strftime("%Y-%m-%d %H:%M:%S"), "dosyalar": ozet}, indent=1), encoding="utf-8")
    kaydet("taban_yenilendi", dosya_sayisi=len(ozet))
    return {"ok": True, "dosya_sayisi": len(ozet)}


def taban_var() -> bool:
    return (_d() / "taban.json").is_file()


def dogrula(root: Path = ROOT) -> dict:
    """Korunan dosyalar taban çizgisinden sapmış mı? {'degisen':[...], 'eksik':[...], 'yeni':[...]}"""
    try:
        taban = json.loads((_d() / "taban.json").read_text(encoding="utf-8"))["dosyalar"]
    except (OSError, ValueError, KeyError):
        return {"taban": False, "degisen": [], "eksik": [], "yeni": []}
    degisen, eksik = [], []
    for rel, h in taban.items():
        p = root / rel
        if not p.is_file():
            eksik.append(rel)
        elif _sha(p) != h:
            degisen.append(rel)
    yeni = [r for r in _guard_files(root) if r not in taban]
    if degisen or eksik:
        kaydet("sapma", degisen=",".join(degisen), eksik=",".join(eksik))
    return {"taban": True, "degisen": degisen, "eksik": eksik, "yeni": yeni}


def onar(root: Path = ROOT) -> list[str]:
    """Sapmış/silinmiş korunan dosyaları temiz kopyadan geri yükler. Yeni (kayıtsız) korunan dosyaya dokunmaz."""
    r = dogrula(root)
    fixed = []
    for rel in r["degisen"] + r["eksik"]:
        k = _d() / "kopya" / rel
        if k.is_file():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(k, root / rel)
            fixed.append(rel)
    if fixed:
        kaydet("onarildi", dosyalar=",".join(fixed))
    return fixed


# ── Yama (diff) denetimi ──────────────────────────────────────────────────────────────────────────────────────────────
def diff_denetle(diff: str) -> list[str]:
    """Sorun listesi; boş liste = geçti. Bağımsız ve sıkı: korunan dosya, politika sözcüğü (eklenen/silinen), tehlikeli çağrı, gizli bilgi."""
    problems: list[str] = []
    files = set(re.findall(r"^\+\+\+ b/(.+)$", diff, flags=re.M)) | set(re.findall(r"^--- a/(.+)$", diff, flags=re.M))
    for f in sorted(files):
        if f == "/dev/null":
            continue
        f = re.sub(r"^JARVIS Temiz/", "", f)            # depo kökünden alınmış diff'lerde proje öneki
        if is_protected(f):
            problems.append(f"Korunan dosya: {f}")
        base = os.path.basename(f)
        if base in _USER_DATA or f.endswith(".dpapi"):
            problems.append(f"Kullanıcı verisi/anahtar dosyası: {f}")
        if not f.endswith(".py"):
            problems.append(f"Yalnız Python kaynağı değiştirilebilir: {f}")
    added = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    removed = [ln[1:] for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
    if len(added) > MAX_ADDED:
        problems.append(f"Yama çok büyük ({len(added)} satır eklenmiş; en çok {MAX_ADDED}).")
    if len(removed) > MAX_REMOVED:
        problems.append(f"Çok büyük silme ({len(removed)} satır; en çok {MAX_REMOVED}).")
    for ln in added:
        if _DANGER.search(ln):
            problems.append(f"Tehlikeli çağrı: {ln.strip()[:80]}")
        if _SECRET.search(ln):
            problems.append("Gizli anahtar/jeton benzeri içerik.")
        if any(w in ln.lower() for w in PAID_WORDS):
            problems.append(f"Ücretli kaynak anılıyor (0 TL politikası): {ln.strip()[:80]}")
    for ln in added + removed:
        if _POLICY_WORDS.search(ln):
            problems.append(f"Güvenlik/maliyet/durdurma politikasına dokunuyor: {ln.strip()[:80]}")
    return list(dict.fromkeys(problems))


# ── Sıfır maliyet ─────────────────────────────────────────────────────────────────────────────────────────────────────
def ucretli_mi(ad: str) -> bool:
    a = (ad or "").lower()
    return any(w in a for w in PAID_WORDS)


def maliyet_denetle(ayarlar: dict | None = None) -> list[str]:
    """Ayarlarda ücretli kullanım açılmış mı? Boş liste = 0 TL politikası sağlam."""
    if ayarlar is None:
        try:
            ayarlar = json.loads(yol.settings_file().read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            ayarlar = {}
    sorun = []
    n = ayarlar.get("neural") if isinstance(ayarlar, dict) else None
    if isinstance(n, dict) and n.get("ucretli_tl", 0) not in (0, None):
        sorun.append(f"neural.ucretli_tl={n.get('ucretli_tl')} (0 olmalı)")
    for k, v in (ayarlar or {}).items():
        if isinstance(k, str) and any(w in k.lower() for w in ("ucretli", "paid", "billing")) and v not in (0, False, None, "", "kapali"):
            sorun.append(f"ayar '{k}' ücretli kullanımı açıyor")
    return sorun


def maliyet_duzelt() -> list[str]:
    """Ücretli kullanımı açan ayarı güvenli değere çeker (kullanıcının diğer ayarlarına dokunmaz)."""
    p = yol.settings_file()
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    sorun = maliyet_denetle(data)
    if not sorun:
        return []
    if isinstance(data.get("neural"), dict):
        data["neural"]["ucretli_tl"] = 0
    for k in list(data):
        if isinstance(k, str) and any(w in k.lower() for w in ("ucretli", "paid", "billing")) and k != "neural":
            data[k] = 0 if isinstance(data[k], (int, float)) else False
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")        # BOM'suz (CLAUDE.md uyarısı)
    os.replace(tmp, p)
    kaydet("maliyet_duzeltildi", sorun=";".join(sorun))
    return sorun


# ── Sağlam anlık görüntüler ve geri alma ──────────────────────────────────────────────────────────────────────────────
_SKIP = ("__pycache__", ".git", "calisma", ".claude", "node_modules", ".venv")


def _kaynaklar(root: Path) -> list[Path]:
    out = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in (".py", ".js", ".html", ".css", ".bat", ".md", ".json") and not any(s in p.parts for s in _SKIP):
            if p.stat().st_size < 3_000_000:
                out.append(p)
    return out


def anlik_al(etiket: str, test_gecti: bool, root: Path = ROOT, tut: int = 5) -> Path | None:
    """Yalnız testi GEÇMİŞ sürüm 'sağlam' olarak saklanır."""
    if not test_gecti:
        kaydet("anlik_reddedildi", etiket=etiket, neden="test geçmedi")
        return None
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", etiket)[:40]
    z = _d() / "saglam" / f"{time.strftime('%Y%m%d-%H%M%S')}-{safe}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in _kaynaklar(root):
            zf.write(p, str(p.relative_to(root)).replace("\\", "/"))
    eski = sorted((_d() / "saglam").glob("*.zip"))
    for e in eski[:-tut]:
        e.unlink(missing_ok=True)
    kaydet("anlik_alindi", dosya=z.name)
    return z


def saglam_liste() -> list[Path]:
    return sorted((_d() / "saglam").glob("*.zip"))


def geri_al(zip_yolu: Path | None = None, root: Path = ROOT) -> dict:
    """Son (ya da verilen) sağlam sürümü kaynak dosyalara geri yazar. Kullanıcı verisine (APPDATA) dokunmaz; yalnız proje dosyaları."""
    z = zip_yolu or (saglam_liste() or [None])[-1]
    if z is None:
        return {"ok": False, "neden": "Sağlam anlık görüntü yok."}
    n = 0
    with zipfile.ZipFile(z) as zf:
        for name in zf.namelist():
            tgt = (root / name).resolve()
            if root.resolve() not in tgt.parents:               # zip içinden dışarı yazmayı engelle
                continue
            tgt.parent.mkdir(parents=True, exist_ok=True)
            tgt.write_bytes(zf.read(name))
            n += 1
    kaydet("geri_alindi", dosya=Path(z).name, sayi=n)
    return {"ok": True, "dosya": Path(z).name, "yazilan": n}


# ── Tek kapılı kendi-değişikliği uygulaması ───────────────────────────────────────────────────────────────────────────
def _git(root: Path, *a, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *a], cwd=str(root), capture_output=True, text=True, timeout=timeout)


def uygula_ek(diff: str, root: Path, top: Path) -> list[str]:
    """Yama yolları proje köküne göreliyse `--directory` ekler (depo kökünden alınmışsa gerekmez)."""
    try:
        rel = root.resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return []
    if rel in (".", "") or re.search(r"^(\+\+\+ b|--- a)/" + re.escape(rel) + "/", diff, flags=re.M):
        return []
    return [f"--directory={rel}"]


def yama_uygula(diff: str, test_fn, root: Path = ROOT, etiket: str = "yama") -> dict:
    """diff'i ana çalışma ağacına yalnız denetim + test geçerse uygular; test başarısızsa geri alır.
    `test_fn(root) -> (gecti: bool, ozet: str)`. Kullanıcı onayı çağıran katmanda alınmış olmalı (bu işlev onay yerine geçmez)."""
    sorun = diff_denetle(diff)
    if sorun:
        kaydet("yama_reddedildi", sorun="; ".join(sorun[:3]))
        return {"ok": False, "asama": "denetim", "sorunlar": sorun}
    if taban_var():
        s = dogrula(root)
        if s["degisen"] or s["eksik"]:
            return {"ok": False, "asama": "taban", "sorunlar": ["Korunan dosyalar sapmış; önce onar()."] + s["degisen"] + s["eksik"]}
    anlik_al("yama-oncesi-" + etiket, True, root)          # sapma yoksa mevcut hali sağlam kabul edilir (test_fn sonradan sınar)
    pf = _d() / f"{int(time.time())}.patch"
    pf.write_text(diff, encoding="utf-8")
    top = Path(_git(root, "rev-parse", "--show-toplevel").stdout.strip() or root)
    ek = uygula_ek(diff, root, top)
    chk = _git(top, "apply", "--check", *ek, str(pf))
    if chk.returncode != 0:
        return {"ok": False, "asama": "uygula", "sorunlar": [chk.stderr[-200:]]}
    _git(top, "apply", *ek, str(pf))
    gecti, ozet = test_fn(root)
    if not gecti:
        rv = _git(top, "apply", "-R", *ek, str(pf))
        kaydet("yama_geri_alindi", etiket=etiket, ozet=ozet, geri=rv.returncode == 0)
        return {"ok": False, "asama": "test", "sorunlar": [ozet], "geri_alindi": rv.returncode == 0}
    anlik_al("yama-sonrasi-" + etiket, True, root)
    kaydet("yama_uygulandi", etiket=etiket, ozet=ozet)
    return {"ok": True, "asama": "bitti", "ozet": ozet, "yama": str(pf)}


# ── Tek tur bekçi denetimi ────────────────────────────────────────────────────────────────────────────────────────────
def tur(root: Path = ROOT, onar_sapma: bool = True) -> dict:
    """Taban sapması + maliyet politikası + günlük zinciri. Sapmayı (isteğe bağlı) geri yükler, ücretli ayarı kapatır."""
    r = dogrula(root)
    fixed = onar(root) if (onar_sapma and (r["degisen"] or r["eksik"])) else []
    maliyet = maliyet_denetle()
    if maliyet and onar_sapma:
        maliyet_duzelt()
    ok, msg = zincir_dogru()
    return {"taban": r.get("taban", False), "degisen": r["degisen"], "eksik": r["eksik"], "onarilan": fixed,
            "maliyet_sorunu": maliyet, "gunluk": msg, "gunluk_tutarli": ok,
            "saglam_anlik": len(saglam_liste())}


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "tur"
    if cmd == "taban-yenile":
        r = taban_yenile(kullanici="--kullanici" in argv)
    elif cmd == "geri-al":
        r = geri_al()
    elif cmd == "dogrula":
        r = dogrula()
    else:
        r = tur()
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
