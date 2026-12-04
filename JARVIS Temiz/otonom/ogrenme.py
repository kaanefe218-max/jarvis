"""Kalıcı öğrenme hafızası (SQLite): başarılar, hatalar, BAŞARISIZ YÖNTEMLER, algoritmalar, tercihler, mimari, teknolojiler, yarım işler.

Kullanıcı hafızasından (bellek.db) AYRI: burada yalnız sistemin kendi çalışma deneyimi tutulur. Kullanıcı bilgisi, anahtar, parola yazılmaz
(gizli bilgi filtresi). Her satırın özeti (`sag`) vardır: `butunluk()` kurcalanmış/bozuk satırı bulur; bozuk veritabanı karantinaya alınıp
son yedekten geri yüklenir. `yedekle()` en çok 5 yedek tutar, `temizle()` eski/aşırı kayıtları süpürür (yarım işler ve başarısız yöntemler korunur).
Aynı hatayı tekrarlamama: `kacin(tur, yontem)` — art arda başarısız yöntemi önerme.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from . import yol

TURLER = ("basari", "hata", "basarisiz_yontem", "algoritma", "tercih", "mimari", "teknoloji", "yarim_is")
_SECRET = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|parola\s*[:=]\s*\S+|password\s*[:=]\s*\S+|"
                     r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b)", re.I)
_lock = threading.RLock()


def _db_path() -> Path:
    return yol.data_dir() / "ogrenme.db"


def _sag(tur: str, anahtar: str, icerik: str) -> str:
    return hashlib.sha256(f"{tur}|{anahtar}|{icerik}".encode("utf-8")).hexdigest()[:32]


def _bagla() -> sqlite3.Connection:
    p = _db_path()
    for deneme in (0, 1):
        try:
            db = sqlite3.connect(p, timeout=10)
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check başarısız")
            db.execute("CREATE TABLE IF NOT EXISTS kayit(id INTEGER PRIMARY KEY, tur TEXT, anahtar TEXT, icerik TEXT, sonuc TEXT,"
                       " sayi INTEGER DEFAULT 1, ilk REAL, son REAL, sag TEXT, UNIQUE(tur, anahtar))")
            return db
        except sqlite3.DatabaseError:
            if deneme:
                raise
            try:
                db.close()
            except Exception:  # noqa: BLE001
                pass
            p.replace(p.with_name(f"ogrenme.bozuk-{int(time.time())}.db"))        # veri silinmez, karantina
            son = sorted(_yedek_dir().glob("*.db"))
            if son:
                shutil.copy2(son[-1], p)
    raise sqlite3.DatabaseError("açılamadı")


def _yedek_dir() -> Path:
    d = yol.data_dir() / "ogrenme_yedek"
    d.mkdir(parents=True, exist_ok=True)
    return d


def temiz_metin(s: str, n: int = 600) -> str:
    return _SECRET.sub("[gizli]", str(s or ""))[:n]


def yaz(tur: str, anahtar: str, icerik=None, sonuc: str = "") -> dict:
    """Aynı (tur, anahtar) varsa sayacı artırır ve içeriği günceller (yineleme birikmez)."""
    if tur not in TURLER:
        raise ValueError(f"bilinmeyen tür: {tur}")
    anahtar = temiz_metin(anahtar, 160)
    ic = temiz_metin(json.dumps(icerik, ensure_ascii=False, default=str) if not isinstance(icerik, str) else icerik, 1500)
    now = time.time()
    with _lock:
        db = _bagla()
        try:
            row = db.execute("SELECT id,sayi FROM kayit WHERE tur=? AND anahtar=?", (tur, anahtar)).fetchone()
            if row:
                db.execute("UPDATE kayit SET icerik=?, sonuc=?, sayi=sayi+1, son=?, sag=? WHERE id=?", (ic, sonuc, now, _sag(tur, anahtar, ic), row[0]))
                n = row[1] + 1
            else:
                db.execute("INSERT INTO kayit(tur,anahtar,icerik,sonuc,ilk,son,sag) VALUES(?,?,?,?,?,?,?)",
                           (tur, anahtar, ic, sonuc, now, now, _sag(tur, anahtar, ic)))
                n = 1
            db.commit()
        finally:
            db.close()
    return {"tur": tur, "anahtar": anahtar, "sayi": n}


def sil(tur: str, anahtar: str) -> None:
    with _lock:
        db = _bagla()
        try:
            db.execute("DELETE FROM kayit WHERE tur=? AND anahtar=?", (tur, temiz_metin(anahtar, 160)))
            db.commit()
        finally:
            db.close()


def ara(tur: str | None = None, ifade: str = "", n: int = 20) -> list[dict]:
    with _lock:
        db = _bagla()
        try:
            q, a = "SELECT tur,anahtar,icerik,sonuc,sayi,son FROM kayit WHERE 1=1", []
            if tur:
                q += " AND tur=?"
                a.append(tur)
            for w in re.findall(r"\w+", ifade.lower())[:5]:
                q += " AND lower(anahtar||' '||icerik) LIKE ?"
                a.append(f"%{w}%")
            q += " ORDER BY son DESC LIMIT ?"
            a.append(n)
            return [dict(zip(("tur", "anahtar", "icerik", "sonuc", "sayi", "son"), r)) for r in db.execute(q, a)]
        finally:
            db.close()


def basari(gorev_turu: str, yontem: str, ozet: str = "") -> None:
    yaz("basari", f"{gorev_turu}::{yontem}", ozet, "ok")
    sil("basarisiz_yontem", f"{gorev_turu}::{yontem}")       # sonradan çalışan yöntem artık 'kaçınılacak' değil


def basarisiz(gorev_turu: str, yontem: str, neden: str = "") -> int:
    return yaz("basarisiz_yontem", f"{gorev_turu}::{yontem}", neden, "hata")["sayi"]


def kacin(gorev_turu: str, yontem: str, esik: int = 2, gun: float = 7.0) -> bool:
    """Bu yöntem bu tür görevde son `gun` içinde `esik` kez art arda başarısız oldu mu? (başarı kaydı sayacı sıfırlar)"""
    r = ara("basarisiz_yontem", n=200)
    for x in r:
        if x["anahtar"] == f"{gorev_turu}::{yontem}" and x["sayi"] >= esik and time.time() - x["son"] < gun * 86400:
            return True
    return False


def yarim_isler() -> list[dict]:
    return ara("yarim_is", n=50)


def butunluk() -> dict:
    """Her satırın özeti tutuyor mu + veritabanı sağlam mı."""
    with _lock:
        db = _bagla()
        try:
            bad = []
            n = 0
            for tur, ank, ic, sag in db.execute("SELECT tur,anahtar,icerik,sag FROM kayit"):
                n += 1
                if _sag(tur, ank, ic) != sag:
                    bad.append(f"{tur}:{ank}")
            return {"kayit": n, "bozuk": bad, "tamam": not bad}
        finally:
            db.close()


def yedekle(tut: int = 5) -> Path:
    with _lock:
        src = _bagla()
        dst_p = _yedek_dir() / f"{time.strftime('%Y%m%d-%H%M%S')}.db"
        dst = sqlite3.connect(dst_p)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    for e in sorted(_yedek_dir().glob("*.db"))[:-tut]:
        e.unlink(missing_ok=True)
    return dst_p


def temizle(max_gun: float = 90.0, max_kayit: int = 2000) -> int:
    """Eski, tekrarsız (sayi=1) başarı/hata/tercih dışı gürültüyü ve fazlayı siler. Yarım iş, başarısız yöntem, mimari, tercih KORUNUR."""
    korunan = ("yarim_is", "basarisiz_yontem", "mimari", "tercih", "algoritma", "teknoloji")
    sil_n = 0
    with _lock:
        db = _bagla()
        try:
            cut = time.time() - max_gun * 86400
            cur = db.execute(f"DELETE FROM kayit WHERE son<? AND sayi<=1 AND tur NOT IN ({','.join('?' * len(korunan))})", (cut, *korunan))
            sil_n += cur.rowcount
            toplam = db.execute("SELECT COUNT(*) FROM kayit").fetchone()[0]
            if toplam > max_kayit:
                cur = db.execute(f"DELETE FROM kayit WHERE id IN (SELECT id FROM kayit WHERE tur NOT IN ({','.join('?' * len(korunan))}) "
                                 "ORDER BY son ASC LIMIT ?)", (*korunan, toplam - max_kayit))
                sil_n += cur.rowcount
            db.commit()
        finally:
            db.close()
    return sil_n
