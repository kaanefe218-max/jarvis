"""Sürekli gelişim: boştayken ÖLÇÜLEBİLİR fırsat bul, önceliklendir; fırsat yoksa BEKLEME moduna geç (gereksiz kod değişikliği yok).

Ölçüm kaynakları MEVCUT `neural.evrim` taramalarıdır (kod AST, jarvis.log hata imzaları, performans.jsonl p95/hata oranı, OSV bağımlılık
güvenliği — son ikisi yalnız ağ/log varsa) + öğrenme hafızasındaki tekrarlayan başarısız yöntemler. Her fırsat: önem, fayda, risk, kaynak (1-5).
Puan = önem × fayda / (risk × kaynak). Eşik altı = fırsat değil. Hiçbir şey otomatik değiştirilmez: bu modül yalnız BULUR ve RAPORLAR;
düzeltme isteği izole onarım hattına (neural) ya da `kendi_kod.izole_dene` + kullanıcı onayına gider.
"""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from . import guardian, kaynak, ogrenme, yol

ESIK = 2.0              # puan eşiği: altı "fırsat değil"


def _skala(it: dict) -> dict:
    sid = it.get("siddet", 2)
    adet = it.get("adet", 1)
    onem = min(5, max(1, sid + (1 if adet >= 5 else 0)))
    fayda = 4 if it.get("tur") in ("hata", "guvenlik") else 3
    risk = 4 if it.get("dosya") and guardian.is_protected(it["dosya"]) else (2 if it.get("otomatik") else 3)
    kaynak_ = 2 if it.get("otomatik") else 3
    puan = round(onem * fayda / (risk * kaynak_), 2)
    return {**it, "onem": onem, "fayda": fayda, "risk": risk, "kaynak_maliyeti": kaynak_, "fp": puan}


def bul(root: Path | None = None, log: Path | None = None, perf: Path | None = None, bagimlilik: bool = False) -> dict:
    """{'firsatlar':[...öncelik sırasıyla...], 'mod':'calis'|'bekleme', 'olcum':{...}}"""
    root = root or yol.ROOT
    from neural import evrim
    yollar = evrim.default_paths()
    log = log or yollar["log"]
    perf = perf or yollar["perf"]
    kod = evrim.code_scan(root)
    logs = evrim.log_scan(Path(log), root)
    pf = evrim.perf_scan(Path(perf))
    deps = evrim.dependency_scan() if bagimlilik else {"acik": []}
    items = evrim.prioritize(kod, logs, pf, deps, [], [])
    for x in ogrenme.ara("basarisiz_yontem", n=100):
        if x["sayi"] >= 3:
            items.append({"tur": "yontem", "baslik": f"Tekrarlayan başarısız yöntem ({x['sayi']}×): {x['anahtar']}", "siddet": 3,
                          "adet": x["sayi"], "otomatik": False, "kanit": x["icerik"][:120]})
    firsat = sorted((_skala(i) for i in items), key=lambda x: -x["fp"])
    firsat = [f for f in firsat if f["fp"] >= ESIK]
    return {"firsatlar": firsat, "mod": "calis" if firsat else "bekleme",
            "olcum": {"log_imza": len(logs.get("imzalar") or []), "yavas_arac": len(pf.get("araclar") or []),
                      "kod_bulgusu": len(kod.get("bulgular") or []), "ham_madde": len(items)}}


def rapor_yaz(tur: str = "gunluk", sonuc: dict | None = None, hedef: Path | None = None) -> Path:
    """Günlük/haftalık gelişim raporu (data_dir/raporlar/). Yalnız GERÇEK ölçümler; veri yoksa 'veri yok'."""
    sonuc = sonuc if sonuc is not None else bul()
    kimlik = dt.date.today().isoformat() if tur == "gunluk" else dt.date.today().strftime("%G-H%V")
    d = hedef or (yol.data_dir() / "raporlar")
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{tur}-{kimlik}.md"
    b = guardian.tur(onar_sapma=False)
    ob = ogrenme.butunluk()
    cut = time.time() - (86400 if tur == "gunluk" else 7 * 86400)
    basari = [x for x in ogrenme.ara("basari", n=200) if x["son"] >= cut]
    hata = [x for x in ogrenme.ara("hata", n=200) if x["son"] >= cut]
    satir = [f"# JARVIS {tur} gelişim raporu — {kimlik}", "",
             f"- Mod: **{sonuc['mod']}** ({'ölçülebilir fırsat var' if sonuc['firsatlar'] else 'fırsat yok: gereksiz kod değiştirilmiyor'})",
             f"- Ölçüm: {sonuc['olcum']}",
             f"- Bekçi: taban={'var' if b['taban'] else 'YOK'}, sapma={b['degisen'] + b['eksik'] or 'yok'}, maliyet sorunu={b['maliyet_sorunu'] or 'yok'}, "
             f"günlük={b['gunluk']}, sağlam anlık görüntü={b['saglam_anlik']}",
             f"- Öğrenme hafızası: {ob['kayit']} kayıt, bütünlük={'tamam' if ob['tamam'] else 'BOZUK ' + str(ob['bozuk'][:3])}",
             f"- Dönemde başarı: {len(basari)}, hata: {len(hata)}", "", "## Fırsatlar (puan = önem×fayda/(risk×kaynak))"]
    for f in sonuc["firsatlar"][:10]:
        satir.append(f"- [{f['fp']}] {f['baslik']} — {f.get('not') or f.get('kanit', '')[:100]}")
    if not sonuc["firsatlar"]:
        satir.append("- Yok (bekleme modu).")
    satir += ["", "## Kaynak durumu", f"- {kaynak.olc()}"]
    p.write_text("\n".join(satir) + "\n", encoding="utf-8")
    return p
