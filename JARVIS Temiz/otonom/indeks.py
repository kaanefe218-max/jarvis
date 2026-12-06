"""Kod indeksi (token/kaynak tasarrufu): her .py dosyası için AST ile fonksiyon/sınıf/içe aktarma özeti, mtime+boyut önbelleği.

Amaç: bir hata/etki analizi için dosyayı TAMAMEN okumak yerine sembol haritasına bakmak; değişmeyen dosya yeniden ayrıştırılmaz.
`sembol_bul(ad)`, `kullananlar(modul)` (kim bu modülü içe aktarıyor), `ozet(dosya)`. Önbellek `<otonom veri>/indeks.json`.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

from . import yol

_SKIP = ("__pycache__", ".git", "calisma", ".claude", ".venv", "node_modules", "tasarim_ornekleri", "tests.test_sesler")


def _dosyalar(root: Path):
    for p in root.rglob("*.py"):
        if not any(s in p.parts for s in _SKIP):
            yield p


def _cozumle(p: Path) -> dict:
    try:
        tree = ast.parse(p.read_text(encoding="utf-8-sig"))
    except (SyntaxError, OSError, ValueError) as e:
        return {"hata": str(e)[:80]}
    fonk, sinif, imp = [], [], set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fonk.append([n.name, n.lineno, n.end_lineno])
        elif isinstance(n, ast.ClassDef):
            sinif.append([n.name, n.lineno, n.end_lineno])
        elif isinstance(n, ast.Import):
            imp.update(a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            imp.add(n.module.split(".")[0])
    return {"fonk": fonk, "sinif": sinif, "imp": sorted(imp), "doc": (ast.get_docstring(tree) or "")[:160]}


class Indeks:
    def __init__(self, root: Path | None = None, onbellek: Path | None = None) -> None:
        self.root = root or yol.ROOT
        self.onbellek = onbellek or (yol.data_dir() / "indeks.json")
        try:
            self.veri = json.loads(self.onbellek.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.veri = {}
        self.ayristirilan = 0          # son yenilemede gerçekten ayrıştırılan dosya sayısı (önbellek verimi ölçüsü)

    def yenile(self) -> dict:
        yeni, self.ayristirilan = {}, 0
        for p in _dosyalar(self.root):
            rel = str(p.relative_to(self.root)).replace("\\", "/")
            st = p.stat()
            anahtar = [int(st.st_mtime), st.st_size]
            eski = self.veri.get(rel)
            if eski and eski.get("k") == anahtar:
                yeni[rel] = eski
            else:
                yeni[rel] = {"k": anahtar, **_cozumle(p)}
                self.ayristirilan += 1
        self.veri = yeni
        tmp = self.onbellek.with_suffix(".tmp")
        tmp.write_text(json.dumps(yeni), encoding="utf-8")
        tmp.replace(self.onbellek)
        return {"dosya": len(yeni), "ayristirilan": self.ayristirilan}

    def sembol_bul(self, ad: str) -> list[dict]:
        out = []
        for rel, d in self.veri.items():
            for tur, key in (("fonksiyon", "fonk"), ("sinif", "sinif")):
                for n, a, b in d.get(key, []):
                    if n == ad:
                        out.append({"dosya": rel, "tur": tur, "satir": a, "bitis": b})
        return out

    def kullananlar(self, modul: str) -> list[str]:
        """`modul` (örn. 'niyet' ya da 'neural') adını içe aktaran dosyalar."""
        return sorted(rel for rel, d in self.veri.items() if modul in d.get("imp", []) and rel != f"{modul}.py")

    def ozet(self, rel: str) -> dict:
        d = self.veri.get(rel.replace("\\", "/"), {})
        return {"dosya": rel, "doc": d.get("doc", ""), "fonksiyon_sayisi": len(d.get("fonk", [])), "sinif_sayisi": len(d.get("sinif", [])),
                "imp": d.get("imp", [])}
