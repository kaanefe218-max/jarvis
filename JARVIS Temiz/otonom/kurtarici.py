"""Bağımsız kurtarıcı: JARVIS çökse, başlamasa ya da bozulsa da çalışır (yalnız standart kütüphane, JARVIS kodunu içe aktarmaz).

`bir_tur()`: (1) korunan dosya sapmasını/ücretli ayarı onarır (guardian.tur), (2) kaynak dosyalar derlenebiliyor mu bakar,
(3) derlenmiyorsa son SAĞLAM anlık görüntüye döner. `baslat.py` art arda çökme döngüsünde bunu çağırır; ayrıca elle:
`python -m otonom kurtar`. Kullanıcı verisine (APPDATA) dokunmaz. Durdurma bayrağı varsa yalnız denetler, onarımı yine yapar
(durdurma otonom GELİŞTİRMEYİ durdurur, kurtarmayı değil).
"""
from __future__ import annotations

import py_compile
import tempfile
from pathlib import Path

from . import guardian, yol


def derleme_sorunlari(root: Path | None = None) -> list[str]:
    root = root or yol.ROOT
    bad = []
    for p in list(root.glob("*.py")) + list((root / "neural").glob("*.py")) + list((root / "otonom").glob("*.py")):
        try:
            py_compile.compile(str(p), cfile=str(Path(tempfile.gettempdir()) / "jarvis_kurtarici.pyc"), doraise=True)
        except (py_compile.PyCompileError, SyntaxError, ValueError) as e:
            bad.append(f"{p.name}: {str(e)[:80]}")
    return bad


def bir_tur(root: Path | None = None) -> dict:
    root = root or yol.ROOT
    sonuc = {"bekci": guardian.tur(root), "derleme": [], "geri_alindi": None}
    bad = derleme_sorunlari(root)
    sonuc["derleme"] = bad
    if bad:
        sonuc["geri_alindi"] = guardian.geri_al(root=root)
        guardian.kaydet("kurtarici_geri_aldi", sorun=";".join(bad[:3]))
        sonuc["derleme_sonra"] = derleme_sorunlari(root)
    return sonuc
