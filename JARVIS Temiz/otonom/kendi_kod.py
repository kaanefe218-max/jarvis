"""Self-Coding: kendi kodunu okuma/analiz/etki analizi/test iskeleti + İZOLE değişiklik (git worktree).

Hiçbir değişiklik ana çalışma ağacında başlamaz: `izole_dene(diff, test_modulleri)` ayrı bir worktree açar, yamayı orada uygular,
testleri AYRI süreçte koşar ve sonucu döner; ana ağaca dokunmaz. Ana ağaca aktarım yalnız `guardian.yama_uygula` ile (bağımsız denetim +
sağlam anlık görüntü + test + başarısızsa geri alma) ve kullanıcı onayıyla yapılır. Kodun doğruluğu yalnız modelin kendi değerlendirmesine
bırakılmaz: bağımsız test + `guardian.diff_denetle` ikisi de geçmeden `gecti=True` dönmez.
Yeni kod için model/insan farketmez: `test_iskelesi` yalnız GERÇEK imzalardan çağrı testi taslağı üretir (assertion uydurmaz → insan/model doldurur).
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import guardian, indeks, yol


def _git(cwd: Path, *a, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *a], cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def oku_fonksiyon(rel: str, ad: str, root: Path | None = None) -> str | None:
    """Yalnız tek fonksiyonun kaynağı (dosyanın tamamı değil: token tasarrufu)."""
    root = root or yol.ROOT
    p = root / rel
    try:
        src = p.read_text(encoding="utf-8-sig")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == ad:
            return "\n".join(src.splitlines()[n.lineno - 1:n.end_lineno])
    return None


def etki_analizi(rel: str, idx: indeks.Indeks | None = None) -> dict:
    """Bu dosya değişirse kimler etkilenir + hangi testler ilgili + korunan mı."""
    idx = idx or indeks.Indeks()
    if not idx.veri:
        idx.yenile()
    modul = Path(rel).stem
    kullananlar = idx.kullananlar(modul)
    testler = sorted({k for k in kullananlar if k.startswith("tests/")} | {f"tests/test_{modul}.py"} & set(idx.veri))
    return {"dosya": rel, "korunan": guardian.is_protected(rel), "kullananlar": kullananlar[:30], "kullanan_sayisi": len(kullananlar),
            "ilgili_testler": testler, "risk": "yuksek" if guardian.is_protected(rel) else ("orta" if len(kullananlar) > 8 else "dusuk")}


def test_iskelesi(rel: str, root: Path | None = None) -> str:
    """Gerçek genel fonksiyonlardan 'içe aktarılır ve çağrılabilir' testi taslağı. Beklenen değer UYDURULMAZ (TODO bırakılır)."""
    root = root or yol.ROOT
    p = root / rel
    tree = ast.parse(p.read_text(encoding="utf-8-sig"))
    mod = Path(rel).with_suffix("").as_posix().replace("/", ".")
    satir = ["import unittest", f"import {mod} as hedef", "", "", f"class Test{Path(rel).stem.title().replace('_', '')}(unittest.TestCase):"]
    n = 0
    for f in tree.body:
        if isinstance(f, ast.FunctionDef) and not f.name.startswith("_"):
            n += 1
            satir += [f"    def test_{f.name}_var(self):", f"        self.assertTrue(callable(hedef.{f.name}))        # TODO: gerçek girdi/çıktı doğrulaması ekle", ""]
    if not n:
        satir += ["    def test_modul_yuklenir(self):", "        self.assertIsNotNone(hedef)", ""]
    return "\n".join(satir) + "\n"


def _python() -> str:
    return os.environ.get("JARVIS_PYTHON") or sys.executable


def test_calistir(kok: Path, modulller: list[str], timeout: float = 400) -> tuple[bool, str]:
    env = {**os.environ, "JARVIS_NO_SOUND": "1", "JARVIS_NO_ANIM": "1", "JARVIS_COKLU": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        r = subprocess.run([_python(), "-m", "unittest", *modulller], cwd=str(kok), capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return False, "test zaman aşımı"
    son = (r.stderr or r.stdout).strip().splitlines()[-3:]
    return r.returncode == 0, " | ".join(son)[:300]


def izole_dene(diff: str, test_modulleri: list[str], root: Path | None = None, test_fn=test_calistir, temizle: bool = True) -> dict:
    """Yamayı AYRI git worktree'de uygular ve test eder. Ana çalışma ağacı değişmez. gecti=True ancak denetim + test ikisi de geçerse."""
    root = root or yol.ROOT
    sorun = guardian.diff_denetle(diff)
    if sorun:
        return {"gecti": False, "asama": "guardian", "sorunlar": sorun}
    top = Path(_git(root, "rev-parse", "--show-toplevel").stdout.strip())
    rel_root = root.resolve().relative_to(top.resolve())
    wt = Path(tempfile.mkdtemp(prefix="jarvis_izole_"))
    shutil.rmtree(wt)
    dal = f"izole/{int(time.time())}"
    r = _git(top, "worktree", "add", "-b", dal, str(wt), "HEAD")
    if r.returncode != 0:
        return {"gecti": False, "asama": "worktree", "sorunlar": [r.stderr[-200:]]}
    try:
        pf = wt / "izole.patch"
        pf.write_text(diff, encoding="utf-8")
        a = _git(wt, "apply", *guardian.uygula_ek(diff, wt / rel_root, wt), str(pf))
        if a.returncode != 0:
            return {"gecti": False, "asama": "uygula", "sorunlar": [a.stderr[-200:]], "worktree": str(wt)}
        gecti, ozet = test_fn(wt / rel_root, test_modulleri)
        return {"gecti": gecti, "asama": "test", "ozet": ozet, "sorunlar": [] if gecti else [ozet], "worktree": str(wt), "dal": dal}
    finally:
        if temizle:
            _git(top, "worktree", "remove", "--force", str(wt))
            _git(top, "branch", "-D", dal)
