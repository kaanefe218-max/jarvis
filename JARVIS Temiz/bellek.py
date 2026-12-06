"""JARVIS kalici hafizasi (yerel SQLite). Gemini konusma altyapisindan BAGIMSIZ calisan bir arac modulu.

Veri: %APPDATA%\\JARVIS Temiz\\bellek.db  (yalnizca bu bilgisayarda; disari gonderilmez)
Turler: fact (bilgi) | preference (tercih) | project (devam eden proje) | task (gorev) | note | episode (konusma ozeti)

Gecikme: konusma sirasinda hicbir ag/model cagrisi yapilmaz. Hafiza, baglanti kurulurken kisa bir "profil"
olarak sistem talimatina eklenir (profile_text); gerekirse Gemini memory_search aracini cagirir (yerel, ms).
Otomatik cikarim konusma bittikten SONRA arka planda calisir (yalniz Gemini), gecikme eklemez.

Arama: FTS5 + bm25. Turkce ekler icin kelimeler ASCII'ye cevrilir ve on ek ile aranir (fenerbahceli ~ fenerbahce).
Anlamsal (embedding) arama bilincli olarak eklenmedi: agir bagimlilik gerektirir; FTS5 bu olcekte (yuzlerce kayit)
yeterli. Gerekirse ayri bir gomme katmani eklenebilir.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.bellek")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
DB_PATH = Path(os.environ.get("JARVIS_BELLEK_DB") or (APP_DIR / "bellek.db"))
PENDING = Path(os.environ.get("JARVIS_BELLEK_PENDING") or (APP_DIR / "bellek_bekleyen.json"))
KINDS = ("fact", "preference", "project", "task", "note", "episode")
KIND_TR = {"fact": "bilgi", "preference": "tercih", "project": "proje", "task": "görev", "note": "not",
           "episode": "özet"}
MAX_ACTIVE = 400          # bundan fazlasi dusuk onemlilerden temizlenir
MAX_EPISODES = 20
MAX_TEXT = 300

_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None
_fts = True

_TR = str.maketrans("çğıöşüÇĞİÖŞÜâîûÂÎÛ", "cgiosucgiosuaiuaiu")
_SENS = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|\bsk-[A-Za-z0-9]{16,}|\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b|\b\d{11}\b|"
                   r"şifre|sifre|parola|password|passwd|\bcvv\b|\biban\b|\bTR\d{2}\s?\d{4}|api\s*key|api\s*anahtar|token)",
                   re.I)
_TRANSIENT = re.compile(r"^(su an|şu an|simdi|şimdi|bugun|bugün|az once|az önce|yarin|yarın|bu sabah|bu aksam|"
                        r"merhaba|selam|naber|nasilsin|nasılsın)\b", re.I)


# ================================================================ temel

def norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "ı").lower().translate(_TR)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def _tokens(s: str) -> list[str]:
    return [t for t in norm(s).split() if len(t) >= 2]


def _stem(t: str) -> str:
    n = len(t)
    return t if n <= 4 else t[: n - 1] if n <= 6 else t[: n - 2]


def _open_checked() -> sqlite3.Connection:
    """Veritabanini acar ve saglamligini denetler; bozuksa karantinaya alip son yedekten geri yukler, olmazsa temiz baslar."""
    import saglamlik
    for attempt in range(3):
        c = None
        try:
            c = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=5)
            if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
                res = c.execute("PRAGMA quick_check").fetchone()
                if not res or res[0] != "ok":
                    raise sqlite3.DatabaseError("quick_check: " + str(res and res[0]))
            return c
        except sqlite3.DatabaseError as exc:
            log.error("hafiza veritabani bozuk (%s); kurtarma deneniyor (%d)", exc, attempt + 1)
            if c is not None:
                try:
                    c.close()
                except sqlite3.Error:
                    pass
            saglamlik.karantina(DB_PATH)
            if attempt == 0:
                saglamlik.geri_yukle(DB_PATH)         # son otomatik yedek varsa
            # attempt 1+: yedek de bozuksa temiz veritabani ile devam
    return sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=5)


def _db() -> sqlite3.Connection:
    global _conn, _fts
    with _lock:
        if _conn is not None:
            return _conn
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        c = _open_checked()
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS mem(
          id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, text TEXT NOT NULL, norm TEXT NOT NULL,
          importance INTEGER NOT NULL DEFAULT 3, status TEXT NOT NULL DEFAULT 'active',
          source TEXT NOT NULL DEFAULT 'user', due TEXT, created REAL NOT NULL, updated REAL NOT NULL,
          last_used REAL, uses INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS mem_kind ON mem(kind, status);
        CREATE TABLE IF NOT EXISTS trash(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, row TEXT NOT NULL);
        """)
        try:
            c.executescript("""
            CREATE VIRTUAL TABLE IF NOT EXISTS mem_fts USING fts5(norm, content='mem', content_rowid='id');
            CREATE TRIGGER IF NOT EXISTS mem_ai AFTER INSERT ON mem BEGIN
              INSERT INTO mem_fts(rowid, norm) VALUES (new.id, new.norm); END;
            CREATE TRIGGER IF NOT EXISTS mem_ad AFTER DELETE ON mem BEGIN
              INSERT INTO mem_fts(mem_fts, rowid, norm) VALUES('delete', old.id, old.norm); END;
            CREATE TRIGGER IF NOT EXISTS mem_au AFTER UPDATE OF norm ON mem BEGIN
              INSERT INTO mem_fts(mem_fts, rowid, norm) VALUES('delete', old.id, old.norm);
              INSERT INTO mem_fts(rowid, norm) VALUES (new.id, new.norm); END;
            """)
        except sqlite3.OperationalError as exc:      # FTS5 yoksa LIKE ile devam
            _fts = False
            log.warning("FTS5 yok, LIKE aramasi kullanilacak: %s", exc)
        c.commit()
        _conn = c
        _migrate_json(c)
        return c


def close() -> None:
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


def _migrate_json(c: sqlite3.Connection) -> None:
    """Eski hafiza.json kayitlarini bir kez aktarir (dosya silinmez)."""
    try:
        if c.execute("SELECT 1 FROM mem LIMIT 1").fetchone() or os.environ.get("JARVIS_BELLEK_DB"):
            return
        old = APP_DIR / "hafiza.json"
        if not old.is_file():
            return
        items = json.loads(old.read_text(encoding="utf-8"))
        now = time.time()
        for i in items if isinstance(items, list) else []:
            t = str(i.get("text", "")).strip()
            if t:
                c.execute("INSERT INTO mem(kind,text,norm,importance,source,created,updated) VALUES(?,?,?,?,?,?,?)",
                          ("preference" if re.search(r"hitap|sev|sevmez|tercih|istiyor", t, re.I) else "fact",
                           t[:MAX_TEXT], norm(t), 3, "import", now, now))
        c.commit()
        log.info("hafiza.json aktarildi: %d kayit", len(items))
    except Exception:  # noqa: BLE001
        log.exception("hafiza.json aktarimi")


# ================================================================ kaydet / ara / duzenle

def _row(r: sqlite3.Row) -> dict:
    return {k: r[k] for k in r.keys()}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def is_sensitive(text: str) -> bool:
    return bool(_SENS.search(text or ""))


def save(text: str, kind: str = "fact", importance: int = 3, source: str = "user", due: Optional[str] = None,
         strict: bool = False) -> tuple[Optional[int], str]:
    """(id, durum). durum: 'yeni' | 'var' | 'guncellendi' | 'reddedildi: neden'."""
    text = re.sub(r"\s+", " ", (text or "")).strip(" .")
    kind = kind if kind in KINDS else "fact"
    if len(text) < 3:
        return None, "reddedildi: cok kisa"
    if is_sensitive(text):
        return None, "reddedildi: gizli bilgi gibi gorunuyor"
    if strict and _TRANSIENT.search(text):
        return None, "reddedildi: gecici bilgi"
    text = text[:MAX_TEXT]
    n = norm(text)
    imp = max(1, min(5, int(importance or 3)))
    with _lock:
        c = _db()
        now = time.time()
        row = c.execute("SELECT id FROM mem WHERE norm=? AND kind=? AND status!='deleted'", (n, kind)).fetchone()
        if row:
            c.execute("UPDATE mem SET updated=?, importance=MAX(importance,?), status='active' WHERE id=?",
                      (now, imp, row["id"]))
            c.commit()
            return row["id"], "var"
        toks = set(_tokens(text))
        for r in _candidates(c, text, kind, 6):               # yakin kopya: ayni sey farkli sozle
            if _jaccard(toks, set(_tokens(r["text"]))) >= 0.75:
                c.execute("UPDATE mem SET text=?, norm=?, updated=?, importance=MAX(importance,?) WHERE id=?",
                          (text if len(text) >= len(r["text"]) else r["text"],
                           n if len(text) >= len(r["text"]) else r["norm"], now, imp, r["id"]))
                c.commit()
                return r["id"], "guncellendi"
        cur = c.execute("INSERT INTO mem(kind,text,norm,importance,source,due,created,updated) VALUES(?,?,?,?,?,?,?,?)",
                        (kind, text, n, imp, source, due, now, now))
        c.commit()
        _trim(c)
        return cur.lastrowid, "yeni"


def _fts_query(text: str) -> str:
    toks = [_stem(t) for t in _tokens(text) if t not in _STOP]
    return " OR ".join(f'"{t}"*' for t in dict.fromkeys(toks)) if toks else ""


_STOP = set("ve ile bir bu su o icin ama de da mi mu mi ne nasil ben sen biz siz var yok gibi daha cok en".split())


def _candidates(c: sqlite3.Connection, query: str, kind: Optional[str], limit: int) -> list[sqlite3.Row]:
    q = _fts_query(query)
    if not q:
        return []
    args: list = []
    kind_sql = ""
    if kind:
        kind_sql, args = " AND m.kind=?", [kind]
    if _fts:
        try:
            return c.execute(
                "SELECT m.*, bm25(mem_fts) AS sc FROM mem_fts JOIN mem m ON m.id=mem_fts.rowid "
                "WHERE mem_fts MATCH ? AND m.status='active'" + kind_sql + " ORDER BY sc LIMIT ?",
                [q] + args + [limit]).fetchall()
        except sqlite3.OperationalError:
            pass
    toks = [_stem(t) for t in _tokens(query) if t not in _STOP]
    if not toks:
        return []
    cond = " OR ".join("norm LIKE ?" for _ in toks)
    return c.execute(f"SELECT *, 0 AS sc FROM mem WHERE status='active' AND ({cond})" + kind_sql.replace("m.", "")
                     + " LIMIT ?", [f"%{t}%" for t in toks] + args + [limit]).fetchall()


def search(query: str, kinds: Optional[list[str]] = None, limit: int = 6, touch: bool = True) -> list[dict]:
    with _lock:
        c = _db()
        rows = _candidates(c, query, None, 40)
        if kinds:
            rows = [r for r in rows if r["kind"] in kinds]
        now = time.time()
        scored = []
        for r in rows:
            age_days = (now - (r["updated"] or now)) / 86400
            s = -float(r["sc"]) + 0.35 * r["importance"] + min(0.5, 0.1 * r["uses"]) - min(0.6, age_days / 365)
            scored.append((s, r))
        scored.sort(key=lambda x: x[0], reverse=True)
        out = [_row(r) for _, r in scored[:limit]]
        if touch and out:
            c.executemany("UPDATE mem SET uses=uses+1, last_used=? WHERE id=?", [(now, o["id"]) for o in out])
            c.commit()
        return out


def forget_about(about: str) -> int:
    """Eski 'forget' aracinin karsiligi: tum kelimeleri iceren aktif kayitlari (cop kutusuna alarak) siler."""
    words = [w for w in _tokens(about) if len(w) > 2]
    if not words:
        return 0
    n = 0
    with _lock:
        rows = _db().execute("SELECT id, norm FROM mem WHERE status='active' AND kind!='episode'").fetchall()
    for r in rows:
        if all(w[:5] in r["norm"] for w in words):
            delete(r["id"])
            n += 1
    return n


def get(mid: int) -> Optional[dict]:
    with _lock:
        r = _db().execute("SELECT * FROM mem WHERE id=?", (mid,)).fetchone()
        return _row(r) if r else None


def list_items(kind: Optional[str] = None, status: str = "active", limit: int = 200) -> list[dict]:
    with _lock:
        c = _db()
        sql, args = "SELECT * FROM mem WHERE status=?", [status]
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY importance DESC, updated DESC LIMIT ?"
        return [_row(r) for r in c.execute(sql, args + [limit]).fetchall()]


def update(mid: int, text: Optional[str] = None, importance: Optional[int] = None, status: Optional[str] = None,
           kind: Optional[str] = None, due: Optional[str] = None) -> str:
    with _lock:
        c = _db()
        r = c.execute("SELECT * FROM mem WHERE id=?", (mid,)).fetchone()
        if not r:
            return "Böyle bir kayıt yok."
        sets, args = [], []
        if text is not None:
            text = re.sub(r"\s+", " ", text).strip(" .")[:MAX_TEXT]
            if len(text) < 3 or is_sensitive(text):
                return "Bu metni kaydetmedim (çok kısa ya da gizli bilgi gibi)."
            sets += ["text=?", "norm=?"]
            args += [text, norm(text)]
        if importance is not None:
            sets.append("importance=?")
            args.append(max(1, min(5, int(importance))))
        if status in ("active", "done"):
            sets.append("status=?")
            args.append(status)
        if kind in KINDS:
            sets.append("kind=?")
            args.append(kind)
        if due is not None:
            sets.append("due=?")
            args.append(due)
        if not sets:
            return "Değiştirilecek bir şey verilmedi."
        c.execute(f"UPDATE mem SET {', '.join(sets)}, updated=? WHERE id=?", args + [time.time(), mid])
        c.commit()
        return "Güncelledim."


def delete(mid: int) -> str:
    """Kaydi siler (30 kayitlik cop kutusuna alir; geri alinabilir)."""
    with _lock:
        c = _db()
        r = c.execute("SELECT * FROM mem WHERE id=?", (mid,)).fetchone()
        if not r:
            return "Böyle bir kayıt yok."
        c.execute("INSERT INTO trash(at,row) VALUES(?,?)", (time.time(), json.dumps(_row(r), ensure_ascii=False)))
        c.execute("DELETE FROM mem WHERE id=?", (mid,))
        c.execute("DELETE FROM trash WHERE id NOT IN (SELECT id FROM trash ORDER BY id DESC LIMIT 30)")
        c.commit()
        return "Hafızadan sildim."


def restore_last() -> str:
    with _lock:
        c = _db()
        t = c.execute("SELECT * FROM trash ORDER BY id DESC LIMIT 1").fetchone()
        if not t:
            return "Geri alınacak silinmiş kayıt yok."
        r = json.loads(t["row"])
        c.execute("INSERT INTO mem(kind,text,norm,importance,status,source,due,created,updated,uses) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)", (r["kind"], r["text"], r["norm"], r["importance"], "active",
                                                   r["source"], r["due"], r["created"], time.time(), r["uses"]))
        c.execute("DELETE FROM trash WHERE id=?", (t["id"],))
        c.commit()
        return f"Geri aldım: {r['text'][:60]}"


def _trim(c: sqlite3.Connection) -> None:
    n = c.execute("SELECT COUNT(*) FROM mem WHERE status='active' AND kind!='episode'").fetchone()[0]
    if n > MAX_ACTIVE:
        over = n - MAX_ACTIVE
        ids = [r[0] for r in c.execute(
            "SELECT id FROM mem WHERE status='active' AND kind NOT IN ('episode','task','project') "
            "ORDER BY importance ASC, uses ASC, updated ASC LIMIT ?", (over,))]
        for i in ids:
            c.execute("INSERT INTO trash(at,row) SELECT ?, json_object('kind',kind,'text',text,'norm',norm,"
                      "'importance',importance,'source',source,'due',due,'created',created,'uses',uses) "
                      "FROM mem WHERE id=?", (time.time(), i))
            c.execute("DELETE FROM mem WHERE id=?", (i,))
        c.commit()
    e = c.execute("SELECT id FROM mem WHERE kind='episode' ORDER BY updated DESC LIMIT -1 OFFSET ?",
                  (MAX_EPISODES,)).fetchall()
    for r in e:
        c.execute("DELETE FROM mem WHERE id=?", (r[0],))
    if e:
        c.commit()


# ================================================================ gorev / proje

def task_add(text: str, due: Optional[str] = None, source: str = "user") -> tuple[Optional[int], str]:
    return save(text, "task", 4, source, due)


def task_done(ref: str) -> str:
    """ref: sayi (id) ya da gorevi anlatan kelimeler."""
    with _lock:
        mid = int(ref) if str(ref).strip().isdigit() else None
        if mid is None:
            hits = [r for r in _candidates(_db(), str(ref), "task", 5)]
            if not hits:
                return "Bu görevi bulamadım."
            if len(hits) > 1 and _jaccard(set(_tokens(ref)), set(_tokens(hits[0]["text"]))) < 0.5:
                return "Birden fazla görev eşleşti: " + "; ".join(f"[{h['id']}] {h['text']}" for h in hits[:4]) \
                    + ". Hangisini bitireyim?"
            mid = hits[0]["id"]
        r = get(mid)
        if not r or r["kind"] != "task":
            return "Böyle bir görev yok."
        update(mid, status="done")
        return f"Görevi tamamlandı olarak işaretledim: {r['text'][:60]}"


def project_update(name: str, status: str) -> str:
    """Projeyi 'ad: durum' olarak tek kayitta tutar (varsa gunceller)."""
    name = re.sub(r"\s+", " ", (name or "")).strip(" :.")
    status = re.sub(r"\s+", " ", (status or "")).strip(" .")
    if len(name) < 2:
        return "Proje adı boş."
    text = f"{name}: {status}" if status else name
    with _lock:
        c = _db()
        key = norm(name)
        for r in c.execute("SELECT * FROM mem WHERE kind='project' AND status='active'"):
            if r["norm"] == key or r["norm"].startswith(key + " "):
                if is_sensitive(text):
                    return "Gizli bilgi gibi göründüğü için kaydetmedim."
                c.execute("UPDATE mem SET text=?, norm=?, updated=? WHERE id=?",
                          (text[:MAX_TEXT], norm(text), time.time(), r["id"]))
                c.commit()
                return f"{name} projesinin durumunu güncelledim."
    mid, st = save(text, "project", 4)
    return f"{name} projesini kaydettim." if mid else f"Kaydedemedim: {st}"


# ================================================================ sistem talimati profili

def profile_text(budget: int = 1900) -> str:
    """Baglanti kurulurken sistem talimatina eklenen kisa profil. Hata olursa bos doner (konusma etkilenmez)."""
    try:
        with _lock:
            c = _db()
            now = time.time()

            def top(kinds: tuple, n: int) -> list[sqlite3.Row]:
                ph = ",".join("?" for _ in kinds)
                rows = c.execute(f"SELECT * FROM mem WHERE status='active' AND kind IN ({ph})", kinds).fetchall()
                rows.sort(key=lambda r: r["importance"] * 2 + min(r["uses"], 5) * 0.3
                          - (now - r["updated"]) / 86400 / 120, reverse=True)
                return rows[:n]

            parts = []
            facts = top(("fact", "preference", "note"), 22)
            if facts:
                parts.append("Bilgiler ve tercihler:\n" + "\n".join("- " + r["text"] for r in facts))
            proj = top(("project",), 5)
            if proj:
                parts.append("Devam eden projeler:\n" + "\n".join("- " + r["text"] for r in proj))
            tasks = top(("task",), 8)
            if tasks:
                parts.append("Açık görevler (yarım kalanlar; uygun olunca hatırlat):\n" + "\n".join(
                    "- " + r["text"] + (f" (son tarih {r['due']})" if r["due"] else "") for r in tasks))
            ep = c.execute("SELECT text, updated FROM mem WHERE kind='episode' AND text NOT LIKE ? ORDER BY updated DESC LIMIT 1",
                           (DIGEST + "%",)).fetchone()
            if ep:
                d = dt.datetime.fromtimestamp(ep["updated"]).strftime("%d.%m")
                parts.append(f"Önceki konuşmadan ({d}): {ep['text']}")
            dg = c.execute("SELECT text FROM mem WHERE kind='episode' AND text LIKE ? ORDER BY updated DESC LIMIT 1",
                           (DIGEST + "%",)).fetchone()
            if dg:
                parts.append("Eski konuşmaların özeti: " + dg["text"][len(DIGEST):][:450])
        if not parts:
            return ""
        txt = ("\n\nKALICI HAFIZAN (Kaan hakkında; bilerek kullan, durduk yere hepsini sayma, ayrıntı lazımsa "
               "memory_search aracını çağır, yeni kalıcı şey öğrenirsen memory_save kullan):\n" + "\n".join(parts))
        return txt[:budget]
    except Exception:  # noqa: BLE001
        log.exception("profil olusturulamadi")
        return ""


# ================================================================ konusma kaydi + otomatik cikarim

_turns: list[dict] = []        # bellekteki tamamlanmis/acik konusma turlari
_cur: dict = {"role": "", "text": ""}
_last_activity = 0.0
_worker_started = False
_busy = False


def note(role: str, text: str, spoken: bool = True) -> None:
    """Core'dan cagrilir (cok hafif, asla hata vermez). role: 'user' | 'jarvis'. spoken=False: yazili mesaj
    (konusma kaydina girer ama onay icin 'duyulan soz' sayilmaz)."""
    global _last_activity
    try:
        if not text or role not in ("user", "jarvis"):
            return
        if _cur["role"] != role:
            _close_turn()
            _cur["role"] = role
        _cur["text"] += text
        import onay
        if role == "user":
            if spoken:
                onay.user_spoke(text)
        else:
            onay.mark()
        _last_activity = time.time()
        _ensure_worker()
    except Exception:  # noqa: BLE001
        pass


def _close_turn() -> None:
    if _cur["role"] and _cur["text"].strip():
        t = _cur["text"].strip()
        if not is_sensitive(t):
            _turns.append({"r": _cur["role"], "t": t[:500], "at": time.time()})
    _cur["role"], _cur["text"] = "", ""


def turn_end() -> None:
    try:
        _close_turn()
        _persist_pending()
    except Exception:  # noqa: BLE001
        pass


def _persist_pending() -> None:
    try:
        PENDING.parent.mkdir(parents=True, exist_ok=True)
        PENDING.write_text(json.dumps(_turns[-60:], ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _ensure_worker() -> None:
    global _worker_started
    if _worker_started or os.environ.get("JARVIS_BELLEK_NO_WORKER"):
        return
    _worker_started = True
    threading.Thread(target=_worker, daemon=True, name="bellek-cikarim").start()


def _worker() -> None:
    """Konusma 2 dk sessiz kalinca ve en az 4 tur birikince ogrenilenleri cikarir."""
    # onceki oturumdan kalan konusma varsa bir sure sonra isle
    time.sleep(45)
    try:
        if PENDING.is_file():
            left = json.loads(PENDING.read_text(encoding="utf-8"))
            if isinstance(left, list) and len(left) >= 4 and not _turns:
                extract(left)
                PENDING.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        log.exception("kalan konusma islenemedi")
    global _last_consolidate
    while True:
        time.sleep(20)
        try:
            if len(_turns) >= 4 and time.time() - _last_activity > 120 and not (_cur["role"] and _cur["text"]):
                batch = _turns[:]
                del _turns[: len(batch)]
                extract(batch)
                _persist_pending()
            elif time.time() - _last_consolidate > 6 * 3600 and time.time() - _last_activity > 120:
                _last_consolidate = time.time()              # sessizken, 6 saatte en fazla bir kez (cogu zaman Gemini'ye gitmez)
                consolidate()
        except Exception:  # noqa: BLE001
            log.exception("hafiza cikarimi")


DIGEST = "[Özet] "            # birlestirilmis eski konusma ozetlerinin on eki
KEEP_RECENT = 8               # en yeni bu kadar konusma ozeti ayrintili kalir
MIN_MERGE = 6                 # en az bu kadar eski ozet birikince birlestirilir
_last_consolidate = 0.0
_CONSOLIDATE_PROMPT = """Aşağıda Kaan ile JARVIS arasındaki ESKİ konuşmaların kısa özetleri var (en eskiden yeniye).
Bunları tek bir "geçmiş özeti"nde birleştir: yalnızca ileride işe yarayacak gelişmeler (devam eden işler ve son durumları, \
verilen kararlar, yarım kalanlar, tekrar eden ilgi alanları). Geçici şeyleri, selamlaşmaları, şifre/anahtar/kart gibi gizli \
bilgileri ALMA. Türkçe, en fazla 450 karakter, düz metin.
SADECE JSON: {"ozet":"..."}
ÖZETLER:
"""
_DIGEST_SCHEMA = {"type": "object", "properties": {"ozet": {"type": "string"}}, "required": ["ozet"]}


def consolidate(ask=None, now: Optional[float] = None) -> dict:
    """Eski konusma ozetlerini (episode) silmek yerine tek bir donem ozetine birlestirir; en yeni KEEP_RECENT ayrintili kalir.
    Eskiler Cop Kutusu'na gider (geri alinabilir). Gemini yoksa/hata verirse hicbir sey degismez."""
    try:
        with _lock:
            c = _db()
            rows = [dict(r) for r in c.execute(
                "SELECT id, text, updated FROM mem WHERE kind='episode' AND status='active' AND text NOT LIKE ? "
                "ORDER BY updated DESC", (DIGEST + "%",))]
            old = rows[KEEP_RECENT:]
            if len(old) < MIN_MERGE:
                return {"merged": 0, "reason": "az"}
            old = old[-30:][::-1]                                     # en eski 30, eskiden yeniye
            prev = c.execute("SELECT id, text FROM mem WHERE kind='episode' AND text LIKE ? ORDER BY updated DESC LIMIT 1",
                             (DIGEST + "%",)).fetchone()
        parts = ([prev["text"][len(DIGEST):]] if prev else []) + [
            dt.datetime.fromtimestamp(r["updated"]).strftime("%d.%m") + ": " + r["text"] for r in old]
        if ask is None:
            from studio import llm
            ask = lambda p: llm.ask_json(p, "auto", _DIGEST_SCHEMA, fast=True)[0]    # noqa: E731
        obj = ask(_CONSOLIDATE_PROMPT + "\n".join("- " + p[:400] for p in parts))
        summary = re.sub(r"\s+", " ", str(obj.get("ozet") or "") if isinstance(obj, dict) else "").strip()
        if len(summary) < 20:
            return {"merged": 0, "reason": "ozet yok"}
        mid, st = save(DIGEST + summary[:450], "episode", 3, "auto")
        if mid is None:
            return {"merged": 0, "reason": st}
        gone = [r["id"] for r in old] + ([prev["id"]] if prev else [])
        with _lock:
            c = _db()
            for i in gone:
                if i == mid:
                    continue
                c.execute("INSERT INTO trash(at,row) SELECT ?, json_object('kind',kind,'text',text,'norm',norm,"
                          "'importance',importance,'source',source,'due',due,'created',created,'uses',uses) "
                          "FROM mem WHERE id=?", (time.time(), i))
                c.execute("DELETE FROM mem WHERE id=?", (i,))
            c.commit()
        log.info("hafiza: %d eski konusma ozeti birlestirildi", len(old))
        return {"merged": len(old), "reason": "ok"}
    except Exception:  # noqa: BLE001
        log.exception("ozet birlestirme hatasi")
        return {"merged": 0, "reason": "hata"}


_EXTRACT_PROMPT = """Aşağıda Kaan ile JARVIS arasındaki bir konuşma var. Görevin: yalnızca KALICI ve gelecekte işe \
yarayacak bilgileri çıkarmak.
ALINACAKLAR: kişisel bilgiler, tercihler ve alışkanlıklar (ör. "geceleri çalışmayı sever" → tur preference, onem 3), \
devam eden projeler (ad + son durum), söz verilen ya da yarım kalan görevler, verilen kararlar.
ALINMAYACAKLAR: geçici şeyler (hava, saat, selamlaşma, anlık ruh hâli), şifre/anahtar/kart/kimlik numarası gibi gizli \
bilgiler, JARVIS'in kendi söylediklerinden yapılan çıkarımlar, emin olmadığın şeyler.
Her madde tek kısa cümle olsun, en fazla 6 madde. Hiç kalıcı bilgi yoksa boş liste ver. Ayrıca konuşmanın 1-2 cümlelik \
özetini ver (ne konuşuldu, ne yarım kaldı); önemsizse boş bırak.
SADECE JSON: {"maddeler":[{"tur":"fact|preference|project|task","metin":"...","onem":3}],"ozet":"..."}

KONUŞMA:
"""

_SCHEMA = {"type": "object", "properties": {
    "maddeler": {"type": "array", "items": {"type": "object", "properties": {
        "tur": {"type": "string"}, "metin": {"type": "string"}, "onem": {"type": "integer"}},
        "required": ["tur", "metin"]}},
    "ozet": {"type": "string"}}, "required": ["maddeler"]}


def extract(turns: list[dict]) -> dict:
    """Konusmadan kalici bilgileri cikarip kaydeder. {'saved': n, 'rejected': n, 'summary': bool}."""
    global _busy
    if _busy or len(turns) < 2:
        return {"saved": 0, "rejected": 0, "summary": False}
    _busy = True
    try:
        from studio import llm      # yalniz Gemini (kisa zaman asimi)
        dialog = "\n".join(("Kaan: " if t["r"] == "user" else "JARVIS: ") + t["t"] for t in turns[-40:])
        obj, used = llm.ask_json(_EXTRACT_PROMPT + dialog, "auto", _SCHEMA, fast=True)
        if not isinstance(obj, dict):
            return {"saved": 0, "rejected": 0, "summary": False}
        saved = rejected = 0
        for it in (obj.get("maddeler") or [])[:6]:
            if not isinstance(it, dict):
                continue
            kind = str(it.get("tur") or "fact")
            kind = kind if kind in ("fact", "preference", "project", "task") else "fact"
            try:
                imp = int(it.get("onem") or 3)
            except (TypeError, ValueError):
                imp = 3
            if imp < 3:
                rejected += 1
                continue
            mid, st = save(str(it.get("metin") or ""), kind, imp, "auto", strict=True)
            if st in ("yeni", "guncellendi"):
                saved += 1
            else:
                rejected += 1
        ozet = str(obj.get("ozet") or "").strip()
        if len(ozet) > 15:
            save(ozet[:MAX_TEXT], "episode", 2, "auto")
        log.info("hafiza cikarimi (%s): %d kaydedildi, %d elendi", used, saved, rejected)
        return {"saved": saved, "rejected": rejected, "summary": len(ozet) > 15}
    except Exception:  # noqa: BLE001
        log.exception("cikarim hatasi")
        return {"saved": 0, "rejected": 0, "summary": False}
    finally:
        _busy = False


# ================================================================ Gemini araclari

def _fmt(r: dict) -> str:
    extra = f" (son tarih {r['due']})" if r.get("due") else ""
    done = " [bitti]" if r.get("status") == "done" else ""
    return f"[{r['id']}] {KIND_TR.get(r['kind'], r['kind'])}: {r['text']}{extra}{done}"


def memory_save(text: str = "", kind: str = "fact", importance: int = 3, **_) -> str:
    mid, st = save(text, kind, importance or 3, "user")
    if mid is None:
        return "Kaydetmedim: " + st.replace("reddedildi: ", "")
    return {"yeni": "Hafızaya kaydettim.", "var": "Bu zaten hafızadaydı.",
            "guncellendi": "Benzer bir kaydı güncelledim."}[st]


def memory_search(query: str = "", kind: str = "", **_) -> str:
    rows = search(query, [kind] if kind in KINDS else None, 5)
    if not rows:
        return "Hafızamda bununla ilgili bir şey bulamadım."
    return "Hafızamda şunlar var: " + " | ".join(_fmt(r) for r in rows)


def memory_manage(action: str = "list", id: int = 0, text: str = "", kind: str = "", **_) -> str:
    a = (action or "list").lower()
    if a == "list":
        rows = list_items(kind if kind in KINDS else None, limit=12)
        return ("Hafızamdaki kayıtlar: " + " | ".join(_fmt(r) for r in rows)) if rows else "Hafızam boş."
    if a == "update":
        return update(int(id), text=text or None, kind=kind or None) if id else "Hangi kaydı düzelteyim? Önce ara."
    if a == "forget":
        if not id:
            return "Hangi kaydı sileyim? Önce memory_search ile bul, sonra id ver."
        return delete(int(id))
    if a == "restore":
        return restore_last()
    return "Bilinmeyen işlem."


def task_manage(action: str = "list", text: str = "", id: int = 0, due: str = "", **_) -> str:
    a = (action or "list").lower()
    if a == "add":
        mid, st = task_add(text, due or None)
        return "Görevi ekledim." if st == "yeni" else ("Bu görev zaten vardı." if mid else "Ekleyemedim: " + st)
    if a == "done":
        return task_done(str(id) if id else text)
    rows = [r for r in list_items("task", limit=15)]
    return ("Açık görevlerin: " + " | ".join(_fmt(r) for r in rows)) if rows else "Açık görevin yok."


def project_tool(name: str = "", status: str = "", **_) -> str:
    return project_update(name, status)


DECLARATIONS = [
    {"name": "memory_save",
     "description": ("Kalıcı hafızaya bilgi kaydeder ('hatırla', kalıcı tercih/bilgi/karar). Geçici şeyleri ve gizli "
                    "bilgileri (şifre, anahtar, kart) kaydetme."),
     "parameters": {"type": "OBJECT", "properties": {
         "text": {"type": "STRING", "description": "Tek kısa cümle"},
         "kind": {"type": "STRING", "description": "fact, preference, project, task, note"},
         "importance": {"type": "INTEGER"}}, "required": ["text"]}},
    {"name": "memory_search",
     "description": "Hafızada arar ('ne demiştim', 'hatırlıyor musun' ya da eski bilgi gerekince).",
     "parameters": {"type": "OBJECT", "properties": {
         "query": {"type": "STRING"}, "kind": {"type": "STRING"}}, "required": ["query"]}},
    {"name": "memory_manage",
     "description": ("Hafıza kayıtlarını listeler/düzeltir/siler: action = list, update, forget, restore. "
                    "update/forget için önce memory_search ile id bul."),
     "parameters": {"type": "OBJECT", "properties": {
         "action": {"type": "STRING"}, "id": {"type": "INTEGER"}, "text": {"type": "STRING"},
         "kind": {"type": "STRING"}}, "required": ["action"]}},
    {"name": "task_manage",
     "description": "Kalıcı görev listesi: action = add, list, done ('neler yarım kaldı', 'şunu bitirdim').",
     "parameters": {"type": "OBJECT", "properties": {
         "action": {"type": "STRING"}, "text": {"type": "STRING"}, "id": {"type": "INTEGER"},
         "due": {"type": "STRING"}}, "required": ["action"]}},
    {"name": "project_update",
     "description": "Devam eden projenin son durumunu hafızaya yazar/günceller.",
     "parameters": {"type": "OBJECT", "properties": {
         "name": {"type": "STRING"}, "status": {"type": "STRING"}}, "required": ["name"]}},
]

HANDLERS = {"memory_save": memory_save, "memory_search": memory_search, "memory_manage": memory_manage,
            "task_manage": task_manage, "project_update": project_tool}
