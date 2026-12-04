"""Güvenlik: en düşük yetki, BACKEND'de zorlanan izin politikası, onay kuyruğu, korunan dosyalar, diff denetimi.

Kurallar ajan talimatına bırakılmaz; `Ctx.tool()` her araç çağrısında `check()`'ten geçer:
* Ajanın `araclar` listesinde olmayan araç → ENGEL (yetki dışı).
* Kategori "yasak" → ENGEL (finansal işlem, ödeme, paket kurma, güvenlik/bütçe ayarı, kalıcı silme... hiçbir ajana verilmez).
* Ücretli araç + 0 TL bütçe → ENGEL.
* Kategori "onayli" (içerik yayınlama, ana sistem koduna aktarma, mesaj gönderme...) → kullanıcı ONAYI olmadan çalışmaz.
Onay yalnız kullanıcıdan gelir: Sistem penceresindeki düğme (yerel jetonlu istek) ya da sesli `neural_kontrol` + duyulan
"evet" (onay.STRICT). Model ya da internet içeriği onay veremez; otomatik onay yoktur.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
import uuid
from typing import Optional

from . import gizli, kayit

CATEGORY = {
    "web_ara": "ag_okuma", "haber": "ag_okuma", "viral_analiz": "ag_okuma", "yt_referans": "ag_okuma", "kur": "ag_okuma",
    "kripto_veri": "ag_okuma", "hisse": "ag_okuma", "altin": "ag_okuma", "seslendir": "ag_okuma", "foto_bul": "ag_okuma",
    "hafiza_ara": "okuma", "ortak_hafiza": "okuma", "log_oku": "okuma", "kod_oku": "okuma", "cikti_dogrula": "okuma",
    "reels_durum": "okuma", "pc_durum": "okuma",
    "api_bilgi": "ag_okuma", "api_bilim": "ag_okuma", "api_teknoloji": "ag_okuma", "api_ekonomi": "ag_okuma",
    "api_guvenlik": "ag_okuma", "api_kesif": "ag_okuma", "api_saglik": "ag_okuma",
    "gemini": "llm", "senaryo_yaz": "llm",
    "video_kodla": "yerel_yazma", "yayin_paketi": "yerel_yazma", "git_calisma_kopyasi": "yerel_yazma",
    "test_calistir": "yerel_yazma", "rapor_yaz": "yerel_yazma", "deneyim_yaz": "yerel_yazma", "dizi_uretim": "yerel_yazma",
    # kod_geri_al: YALNIZ JARVIS'in kendi uyguladığı ve entegrasyon testinden kalan yamayı tersine çevirir (kararlı hâle dönüş)
    "kod_geri_al": "geri_alma",
    "yayin_baslat": "onayli", "kod_aktar": "onayli", "mesaj_gonder": "onayli", "disari_aktar": "onayli",
    "finansal_islem": "yasak", "odeme": "yasak", "paket_kur": "yasak", "guvenlik_ayari": "yasak", "butce_ayari": "yasak",
    "kalici_sil": "yasak", "komut_calistir": "yasak",
}
# Kendini onarma/geliştirme bu dosyaları ASLA değiştiremez (güvenlik sınırı, bütçe, onay, ses altyapısı, testler).
# Güvenlik katmanı (onay/bütçe/izin/acil durdurma/denetim günlüğü/API bütçe kapısı) AYRI ve DOKUNULMAZ: Self-Evolution
# ajanları bu dosyaları değiştiremez, kendi izinlerini (kayit.py araç listeleri) genişletemez, acil durdurmayı (motor.py) bozamaz.
PROTECTED = (
    "neural/guvenlik.py", "neural/butce.py", "neural/sunucu.py", "onay.py", "router.py", "anahtarlar.py", "saglamlik.py",
    "yanki.py", "jarvis.py", "baslat.py", "JARVIS.bat", "tests/", "neural/onarim.py", ".git", "araclar.py",
    "neural/motor.py", "neural/kayit.py", "neural/ajanlar.py", "neural/olay.py", "neural/gizli.py", "neural/denetim.py",
    "neural/evrim.py", "neural/plan.py", "neural/ses.py", "neural/zeka.py", "neural/eylem_v9.py", "api_ag.py", "yt_yayin.py",
    # Otonom zeka cekirdegi (bekci, durdurma, sifir maliyet, kurtarici...) + bagimsiz ses/soz kesme/yedek/yurutucu
    "otonom/", "soz_kesme.py", "yedek.py", "gorev_yurutucu.py",
)
_ALLOWED_IMPORTS = {"os", "re", "json", "time", "math", "logging", "threading", "pathlib", "datetime", "typing", "collections",
                    "dataclasses", "functools", "itertools", "random", "statistics", "html", "textwrap", "difflib",
                    "urllib", "string", "numpy", "PIL"}
_DANGER = re.compile(r"\b(eval|exec|os\.system|subprocess|shell\s*=\s*True|pickle|marshal|ctypes|shutil\.rmtree|"
                     r"__import__|importlib|socket|winreg|requests)\b")


def check(agent_id: str, tool: str, budget=None) -> tuple[str, str]:
    """('allow'|'approve'|'block', gerekçe)"""
    ag = kayit.AGENTS.get(agent_id)
    if ag is None:
        return "block", "Kayıtlı olmayan ajan."
    cat = CATEGORY.get(tool)
    if cat is None:
        return "block", f"'{tool}' politika listesinde yok (bilinmeyen araç çalışmaz)."
    if cat == "yasak":
        return "block", f"'{tool}' hiçbir ajana verilmeyen yasak bir işlem."
    if tool not in ag.araclar:
        return "block", f"{ag.ad} için '{tool}' yetki dışı."
    if budget is not None:
        paid = budget.check_paid(tool)
        if paid:
            return "block", paid
    if cat == "onayli":
        return "approve", "Bu işlem kullanıcı onayı gerektirir."
    return "allow", ""


def audit_plan(steps: list) -> list[str]:
    """a19 Güvenlik denetçisinin plan denetimi: her adımın ajanı ve eylemi kayıtlı mı, yasak eylem var mı."""
    from . import ajanlar
    problems = []
    for st in steps:
        ag = kayit.AGENTS.get(st.agent)
        act = ajanlar.ACTIONS.get(st.action)
        if ag is None:
            problems.append(f"{st.id}: kayıtlı olmayan ajan {st.agent}")
            continue
        if act is None:
            problems.append(f"{st.id}: bilinmeyen eylem {st.action}")
            continue
        if act.agent != st.agent:
            problems.append(f"{st.id}: '{st.action}' eylemi {act.agent} ajanına ait, {st.agent} çalıştıramaz")
        for tool in act.tools:
            verdict, why = check(st.agent, tool)
            if verdict == "block":
                problems.append(f"{st.id}: {why}")
    return problems


def is_protected(path: str) -> bool:
    p = path.replace("\\", "/").lstrip("./")
    if p.startswith("JARVIS Temiz/"):
        p = p[len("JARVIS Temiz/"):]
    return any(p == x or p.startswith(x.rstrip("/") + "/") or (x.endswith("/") and p.startswith(x)) for x in PROTECTED)


def audit_diff(diff: str) -> list[str]:
    """Kendini onarma düzeltmesinin denetimi: korunan dosya, tehlikeli çağrı, yeni bağımlılık, büyük silme, gizli bilgi."""
    problems = []
    files = re.findall(r"^\+\+\+ b/(.+)$", diff, flags=re.M) + re.findall(r"^--- a/(.+)$", diff, flags=re.M)
    for f in sorted(set(files)):
        if is_protected(f):
            problems.append(f"Korunan dosyaya dokunuyor: {f}")
        if not f.endswith(".py"):
            problems.append(f"Yalnız Python kaynak dosyası değiştirilebilir: {f}")
    added = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    removed = [ln for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
    for ln in added:
        if _DANGER.search(ln):
            problems.append(f"Tehlikeli çağrı ekleniyor: {ln.strip()[:80]}")
        m = re.match(r"\s*(?:from\s+(\S+)\s+import|import\s+(\S+))", ln)
        if m:
            mod = (m.group(1) or m.group(2) or "").split(".")[0].strip(",")
            if mod and mod not in _ALLOWED_IMPORTS and not mod.startswith("_"):
                problems.append(f"Onaysız yeni bağımlılık/modül: {mod}")
        if gizli.hassas_mi(ln):
            problems.append("Değişiklikte hassas bilgiye benzeyen içerik var.")
    if len(removed) > 60:
        problems.append(f"Çok büyük silme ({len(removed)} satır): küçük düzeltme beklenir.")
    if not files:
        problems.append("Değişiklik boş ya da okunamadı.")
    try:                                         # İKİNCİ, bağımsız denetim: otonom/guardian (aynı kurallara bağlı değil, daha sıkı)
        from otonom import guardian
        problems += [p for p in guardian.diff_denetle(diff) if p not in problems]
    except Exception as e:  # noqa: BLE001
        problems.append(f"Bekçi denetimi çalışmadı ({type(e).__name__}); güvenli tarafta reddedildi.")
    return problems


class Approvals:
    """Kalıcı onay kuyruğu. Karar yalnız decide() ile ve kim verdiği ('arayuz' | 'ses') kaydedilerek verilir."""

    def __init__(self, db: sqlite3.Connection, lock: threading.RLock, bus) -> None:
        self.db, self.lock, self.bus = db, lock, bus
        self.db.row_factory = sqlite3.Row
        self.changed = threading.Event()
        with self.lock:
            self.db.execute("""CREATE TABLE IF NOT EXISTS approvals (id TEXT PRIMARY KEY, task_id TEXT, step_id TEXT,
                agent_id TEXT, action TEXT, summary TEXT, state TEXT, created REAL, decided REAL, by TEXT)""")
            self.db.commit()

    def request(self, task_id: str, step_id: str, agent_id: str, action: str, summary: str, trace_id: str = "",
                span_id: str = "") -> str:
        with self.lock:
            r = self.db.execute("SELECT id FROM approvals WHERE task_id=? AND step_id=? AND state='bekliyor'",
                                (task_id, step_id)).fetchone()
            if r:
                return r[0]
            aid = "onay-" + uuid.uuid4().hex[:8]
            self.db.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (aid, task_id, step_id, agent_id, action, gizli.temizle(summary, 300), "bekliyor", time.time(), None, None))
            self.db.commit()
        self.bus.emit("approval.requested", task_id=task_id, trace_id=trace_id, span_id=span_id, agent_id=agent_id,
                      status="bekliyor", payload_summary=f"{aid}: {summary}")
        return aid

    def get(self, aid: str) -> Optional[dict]:
        with self.lock:
            r = self.db.execute("SELECT * FROM approvals WHERE id=?", (aid,)).fetchone()
        return dict(r) if r else None

    def state_of(self, task_id: str, step_id: str) -> Optional[str]:
        with self.lock:
            r = self.db.execute("SELECT state FROM approvals WHERE task_id=? AND step_id=? ORDER BY created DESC LIMIT 1",
                                (task_id, step_id)).fetchone()
        return r[0] if r else None

    def decide(self, aid: str, yes: bool, by: str) -> str:
        if by not in ("arayuz", "ses"):
            return "Onay yalnız kullanıcıdan (Sistem ekranı ya da sesli onay) gelebilir."
        a = self.get(aid)
        if a is None:
            return "Böyle bir onay isteği yok."
        if a["state"] != "bekliyor":
            return f"Bu istek zaten {a['state']}."
        state = "onaylandi" if yes else "reddedildi"
        with self.lock:
            self.db.execute("UPDATE approvals SET state=?, decided=?, by=? WHERE id=?", (state, time.time(), by, aid))
            self.db.commit()
        self.bus.emit("approval.granted" if yes else "approval.denied", task_id=a["task_id"], agent_id=a["agent_id"],
                      status=state, payload_summary=f"{aid}: {a['summary']} ({'Sistem ekranı' if by == 'arayuz' else 'sesli'})")
        self.changed.set()
        return "Onaylandı." if yes else "Reddedildi; işlem yapılmayacak."

    def cancel_task(self, task_id: str) -> None:
        with self.lock:
            self.db.execute("UPDATE approvals SET state='iptal', decided=? WHERE task_id=? AND state='bekliyor'",
                            (time.time(), task_id))
            self.db.commit()

    def cancel_all(self) -> int:
        with self.lock:
            n = self.db.execute("UPDATE approvals SET state='iptal', decided=? WHERE state='bekliyor'", (time.time(),)).rowcount
            self.db.commit()
        return n

    def pending(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM approvals WHERE state='bekliyor' ORDER BY created").fetchall()
        return [dict(r) for r in rows]

    def recent(self, n: int = 30) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM approvals ORDER BY created DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]
