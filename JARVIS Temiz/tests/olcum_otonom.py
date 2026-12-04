"""Otonom çekirdek GERÇEK proje üzerinde ölçüm (elle): önce/sonra sayıları. Kullanım: python tests/olcum_otonom.py
Yalnız geçici klasöre yazar; gerçek %APPDATA% verisine dokunmaz. Çıktı: sayılar (içerik yazdırılmaz)."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp(prefix="olcum_otonom_"))
os.environ["JARVIS_OTONOM_DIR"] = str(tmp / "veri")
os.environ["JARVIS_SETTINGS_FILE"] = str(tmp / "ayarlar.json")

from otonom import cekirdek, firsat, guardian, indeks, kendi_kod, ogrenme  # noqa: E402

out = {}
t = time.perf_counter()
r = guardian.taban_yenile(True, ROOT)
out["taban_yenile_s"] = round(time.perf_counter() - t, 3)
out["korunan_dosya"] = r["dosya_sayisi"]
t = time.perf_counter()
d = guardian.dogrula(ROOT)
out["dogrula_s"] = round(time.perf_counter() - t, 3)
out["sapma"] = len(d["degisen"]) + len(d["eksik"])
t = time.perf_counter()
z = guardian.anlik_al("olcum", True, ROOT)
out["anlik_s"] = round(time.perf_counter() - t, 2)
out["anlik_mb"] = round(z.stat().st_size / 2 ** 20, 1)

ix = indeks.Indeks(ROOT, tmp / "ix.json")
t = time.perf_counter()
a = ix.yenile()
out["indeks_ilk_s"] = round(time.perf_counter() - t, 2)
out["indeks_dosya"] = a["dosya"]
t = time.perf_counter()
b = indeks.Indeks(ROOT, tmp / "ix.json").yenile()
out["indeks_ikinci_s"] = round(time.perf_counter() - t, 2)
out["indeks_ikinci_ayristirilan"] = b["ayristirilan"]
fn = kendi_kod.oku_fonksiyon("niyet.py", "classify", ROOT) or ""
out["tek_fonksiyon_okuma_karakter"] = len(fn)
out["tum_dosya_karakter"] = len((ROOT / "niyet.py").read_text(encoding="utf-8"))
e = kendi_kod.etki_analizi("niyet.py", ix)
out["niyet_kullanan_dosya"] = e["kullanan_sayisi"]
out["niyet_risk"] = e["risk"]
t = time.perf_counter()
f = firsat.bul(ROOT)
out["firsat_s"] = round(time.perf_counter() - t, 2)
out["firsat_adet"] = len(f["firsatlar"])
out["firsat_mod"] = f["mod"]
out["firsat_turleri"] = sorted({x["tur"] for x in f["firsatlar"]})
t = time.perf_counter()
rp = cekirdek.Cekirdek().calistir("sistem sağlık durumu kontrol et")
out["saglik_gorevi"] = rp.ozet()
out["saglik_sure_s"] = round(time.perf_counter() - t, 2)
out["saglik_adimlari"] = [(a.ad, a.durum) for a in rp.adimlar]
out["ogrenme_butunluk"] = ogrenme.butunluk()
print(json.dumps(out, ensure_ascii=False, indent=1))
