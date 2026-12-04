"""Yama ÜRETİMİ: bulunan fırsattan, İZOLE worktree'de denenmiş, ONAY BEKLEYEN yama önerisi çıkarır. Ana kodu ASLA değiştirmez.

Akış: fırsat (korunmayan dosya + satır) → o satırı içeren TEK fonksiyon (`kendi_kod.oku_fonksiyon`) → Gemini yalnız o fonksiyonun yeni halini
yazar (yerel model yok; beyin yalnız Gemini) → farkı BİZ difflib ile üretiriz (modelin diff biçimini güvenmeyiz) → `kendi_kod.izole_dene`
(guardian denetimi + ayrı worktree'de testler) → geçtiyse `oneriler/<id>.patch + .json` yazılır. Uygulamak kullanıcıya aittir:
`python -m otonom yama-uygula <id>` bile `guardian.yama_uygula` (denetim → sağlam anlık görüntü → uygula → test → başarısızsa geri al) kullanır.
Maliyet kapısı: `maliyet.izin` / `durdur` her çağrıda denetlenir; model çağrısı yalnız ücretsiz Gemini.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import re
import time
from pathlib import Path

from . import durdur, guardian, indeks, kendi_kod, maliyet, ogrenme, yol

MAX_FONKSIYON_SATIR = 120


def _oneri_dir() -> Path:
    d = yol.data_dir() / "oneriler"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _satir(f: dict) -> int | None:
    if isinstance(f.get("satir"), int):
        return f["satir"]
    m = re.search(r":(\d+)\b", f.get("baslik", ""))
    return int(m.group(1)) if m else None


def uygun_mu(f: dict) -> str | None:
    """None = uygun; aksi halde neden. Korunan dosya, satırsız ya da bakım dışı bulgu için yama üretilmez."""
    rel = f.get("dosya")
    if not rel:
        return "dosya yok"
    if guardian.is_protected(rel) or rel.startswith("tests/"):
        return "korunan/test dosyası"
    if f.get("tur") not in ("hata", "bakim"):
        return "tür yama için uygun değil"
    if "Çok uzun fonksiyon" in f.get("baslik", "") or "Hiçbir testte" in f.get("baslik", ""):
        return "yapısal bulgu: otomatik yama anlamsız"
    if _satir(f) is None:
        return "satır bilinmiyor"
    return None


def kapsayan_fonksiyon(rel: str, satir: int, root: Path | None = None) -> tuple[str, int, int] | None:
    root = root or yol.ROOT
    try:
        tree = ast.parse((root / rel).read_text(encoding="utf-8-sig"))
    except (OSError, SyntaxError):
        return None
    en = None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno <= satir <= (n.end_lineno or n.lineno):
            if en is None or n.lineno >= en.lineno:
                en = n
    return (en.name, en.lineno, en.end_lineno) if en else None


def _istem(f: dict, kaynak: str) -> str:
    return ("Aşağıdaki Python fonksiyonunda şu sorunu en KÜÇÜK değişiklikle düzelt. Davranışı koru, imzayı değiştirme, yeni import ekleme, "
            "dosya/ağ/komut işlemi ekleme. YALNIZ düzeltilmiş fonksiyonun tam kaynağını döndür (açıklama/``` yok).\n"
            f"SORUN: {f.get('baslik', '')}\nKANIT: {str(f.get('kanit', ''))[:200]}\n\nFONKSİYON:\n{kaynak}\n")


def _temizle(txt: str) -> str:
    txt = re.sub(r"^```[a-zA-Z]*\n|\n```\s*$", "", txt.strip())
    return txt.rstrip("\n")


def diff_yap(rel: str, eski_tam: str, bas: int, bit: int, yeni_fn: str) -> str:
    eski = eski_tam.splitlines()
    yeni = eski[:bas - 1] + yeni_fn.splitlines() + eski[bit:]
    return "".join(difflib.unified_diff([s + "\n" for s in eski], [s + "\n" for s in yeni], f"a/{rel}", f"b/{rel}", n=3))


def uret(f: dict, llm_fn=None, root: Path | None = None, test_fn=kendi_kod.test_calistir) -> dict:
    """Tek fırsat için öneri. Dönen: {'durum': 'hazir'|'reddedildi'|'durduruldu'|'uygun_degil'|'model_yok', ...}"""
    root = root or yol.ROOT
    if durdur.durduruldu():
        return {"durum": "durduruldu", "neden": durdur.neden()}
    neden = uygun_mu(f)
    if neden:
        return {"durum": "uygun_degil", "neden": neden}
    ok, m = maliyet.izin("gemini_metin") if hasattr(maliyet, "izin") else (True, "")
    if not ok:
        return {"durum": "model_yok", "neden": f"maliyet/kota kapısı: {m}"}
    rel = f["dosya"]
    kf = kapsayan_fonksiyon(rel, _satir(f), root)
    if not kf:
        return {"durum": "uygun_degil", "neden": "satırı kapsayan fonksiyon yok"}
    ad, bas, bit = kf
    if bit - bas + 1 > MAX_FONKSIYON_SATIR:
        return {"durum": "uygun_degil", "neden": f"fonksiyon çok uzun ({bit - bas + 1} satır)"}
    eski_tam = (root / rel).read_text(encoding="utf-8-sig")
    kaynak = "\n".join(eski_tam.splitlines()[bas - 1:bit])
    if llm_fn is None:
        try:
            from studio import llm as sllm
            llm_fn = lambda p: sllm.gemini(p, 0.1, 60_000)      # noqa: E731  — yalnız Gemini
        except Exception as e:  # noqa: BLE001
            return {"durum": "model_yok", "neden": str(e)[:120]}
    try:
        yeni = _temizle(llm_fn(_istem(f, kaynak)))
        ast.parse(yeni)
    except Exception as e:  # noqa: BLE001
        ogrenme.yaz("basarisiz_yontem", f"yama:{rel}:{ad}", f"model cevabı kullanılamadı: {str(e)[:100]}", "basarisiz")
        return {"durum": "reddedildi", "asama": "model", "neden": str(e)[:120]}
    if yeni.strip() == kaynak.strip():
        return {"durum": "reddedildi", "asama": "model", "neden": "değişiklik yok"}
    diff = diff_yap(rel, eski_tam, bas, bit, yeni)
    ilgili = kendi_kod.etki_analizi(rel, indeks.Indeks(root)) ["ilgili_testler"] or []
    moduller = [Path(t).with_suffix("").as_posix().replace("/", ".") for t in ilgili][:4]
    if not moduller:
        return {"durum": "reddedildi", "asama": "test", "neden": "ilgili test yok: doğrulanamayan yama önerilmez"}
    r = kendi_kod.izole_dene(diff, moduller, root, test_fn)
    if not r["gecti"]:
        ogrenme.yaz("basarisiz_yontem", f"yama:{rel}:{ad}", f"{r['asama']}: {'; '.join(map(str, r['sorunlar']))[:150]}", "basarisiz")
        return {"durum": "reddedildi", "asama": r["asama"], "neden": "; ".join(map(str, r["sorunlar"]))[:200]}
    kimlik = hashlib.sha256(diff.encode()).hexdigest()[:10]
    d = _oneri_dir()
    (d / f"{kimlik}.patch").write_text(diff, encoding="utf-8")
    (d / f"{kimlik}.json").write_text(json.dumps({"id": kimlik, "dosya": rel, "fonksiyon": ad, "baslik": f.get("baslik"), "testler": moduller,
                                                  "zaman": time.time(), "durum": "onay_bekliyor"}, ensure_ascii=False), encoding="utf-8")
    ogrenme.yaz("basari", f"yama:{rel}:{ad}", f"öneri {kimlik} izole testleri geçti (uygulanmadı)", "tamam")
    return {"durum": "hazir", "id": kimlik, "dosya": rel, "fonksiyon": ad, "testler": moduller}


def listele() -> list[dict]:
    out = []
    for p in sorted(_oneri_dir().glob("*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def uygula(kimlik: str, kullanici: bool = False, root: Path | None = None) -> dict:
    """Yalnız kullanıcı CLI'dan: bekçinin tek kapısı. `otonom.*` modüllerinden çağrı reddedilir (model/sürücü uygulayamaz)."""
    import sys
    if not kullanici:
        return {"ok": False, "neden": "yalnız kullanıcı komutu (--kullanici)"}
    cagiran = sys._getframe(1).f_globals.get("__name__", "")
    if cagiran.startswith("otonom.") and cagiran != "otonom.__main__":
        return {"ok": False, "neden": "otonom modülleri yama uygulayamaz"}
    if not re.fullmatch(r"[0-9a-f]{10}", kimlik or ""):
        return {"ok": False, "neden": "geçersiz kimlik"}
    p = _oneri_dir() / f"{kimlik}.patch"
    j = _oneri_dir() / f"{kimlik}.json"
    if not p.is_file() or not j.is_file():
        return {"ok": False, "neden": "öneri yok"}
    meta = json.loads(j.read_text(encoding="utf-8"))
    testler = list(meta.get("testler", []))
    r = guardian.yama_uygula(p.read_text(encoding="utf-8"), lambda k: kendi_kod.test_calistir(k, testler), root or yol.ROOT)
    meta["durum"] = "uygulandi" if r.get("ok") else "uygulanamadi"
    j.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return r
