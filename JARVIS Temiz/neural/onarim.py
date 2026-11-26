"""Kendini onarma: hata → kayıt → kök neden → Yazılım departmanı → İZOLE git çalışma kopyası → test → güvenlik/kalite → rapor
→ yalnız KULLANICI ONAYIYLA ana sisteme aktarım.

Sınırlar (kodla zorlanır, ajan talimatına bırakılmaz):
* Düzeltme yalnız `%APPDATA%\\JARVIS Temiz\\neural\\onarim\\<kimlik>` altındaki ayrı git çalışma kopyasında ve `onarim/<kimlik>`
  dalında yapılır; çalışan JARVIS klasörüne dokunulmaz.
* Korunan dosyalar (güvenlik, bütçe, onay, ses altyapısı, testler...) değiştirilemez (guvenlik.PROTECTED + audit_diff).
* Testler başarısızsa ya da diff denetimi sorun bulursa aktarım adımı ÇALIŞMAZ.
* Aktarım (`kod_aktar`) "onayli" kategoridedir: kullanıcı Sistem ekranından ya da sesle onaylamadan uygulanmaz; uygulanınca
  yalnız çalışma ağacına `git apply` yapılır (commit yok); JARVIS yeniden başlatılınca geçerli olur.
* Yeni bağımlılık kurulmaz; aynı kök nedene günde en fazla bir onarım görevi açılır.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from . import gizli, guvenlik, yol

log = logging.getLogger("jarvis.neural.onarim")
_NOWIN = 0x08000000 if os.name == "nt" else 0
MAX_PER_DAY = 3


def _git(root: Path, *args, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=str(root), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, creationflags=_NOWIN)


def _python() -> str:
    exe = Path(sys.executable)
    alt = exe.with_name("python.exe")
    return str(alt if exe.name.lower() == "pythonw.exe" and alt.exists() else exe)


def run_tests(root: Path, modules: list, timeout: float = 360, cancel: Optional[threading.Event] = None) -> dict:
    """Testleri ayrı süreçte, gerçek veriden yalıtılmış ortamda çalıştırır (ses/ağ/GUI yok)."""
    import tempfile
    root = Path(root)
    env = dict(os.environ)
    tmp = tempfile.mkdtemp(prefix="jarvis_onarim_test_")
    env.update({"JARVIS_NO_SOUND": "1", "JARVIS_NO_ANIM": "1", "JARVIS_TEST_GUI": "0", "JARVIS_NO_SCHEDULER": "1",
                "JARVIS_NEURAL_DIR": os.path.join(tmp, "neural"), "JARVIS_NO_VIRAL_WEB": "1",
                "JARVIS_YT_FILE": os.path.join(tmp, "yt.dpapi"), "JARVIS_PROJE_DIR": os.path.join(tmp, "kanallar"),
                "PYTHONDONTWRITEBYTECODE": "1"})
    outputs, ok = [], True
    for mod in modules:
        if not re.fullmatch(r"test_[A-Za-z0-9_]+", mod):
            return {"ok": False, "ozet": f"geçersiz modül {mod}", "cikti": ""}
        p = subprocess.Popen([_python(), "-m", "unittest", "discover", "-s", "tests", "-p", f"{mod}.py"], cwd=str(root),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=_NOWIN)
        t0 = time.time()
        while p.poll() is None:
            if (cancel is not None and cancel.is_set()) or time.time() - t0 > timeout:
                p.kill()
                return {"ok": False, "ozet": "iptal" if cancel is not None and cancel.is_set() else "zaman aşımı",
                        "cikti": ""}
            time.sleep(0.2)
        text = (p.stdout.read() if p.stdout else b"").decode("utf-8", "replace")
        outputs.append(text)
        if p.returncode != 0 or not re.search(r"\nOK\b", text):
            ok = False
    joined = "\n".join(outputs)
    m = re.findall(r"Ran (\d+) tests?", joined)
    ran = sum(int(x) for x in m)
    fails = re.findall(r"FAILED \(([^)]*)\)", joined)
    ozet = f"{ran} test çalıştı" + (f", {'; '.join(fails)}" if fails else "") + (" — hepsi geçti" if ok else "")
    if ran == 0:
        ok = False
        ozet = "hiç test çalışmadı"
    return {"ok": ok, "ozet": ozet, "cikti": gizli.temizle(joined, 20000)}


def parse_traceback(tb: str, root: Path) -> dict:
    """Proje içindeki EN SON çerçeve: dosya (köke göre), satır, fonksiyon."""
    root = Path(root).resolve()
    best = {}
    for m in re.finditer(r'File "([^"]+)", line (\d+), in (\S+)', tb or ""):
        f = Path(m.group(1))
        try:
            rel = f.resolve().relative_to(root)
        except (ValueError, OSError):
            continue
        if any(p in ("site-packages", ".venv", "tests") for p in rel.parts):
            continue
        best = {"dosya": rel.as_posix(), "satir": int(m.group(2)), "fonksiyon": m.group(3)}
    last = (tb or "").strip().splitlines()[-1:] or [""]
    best["hata"] = gizli.temizle(last[0], 200)
    return best


def function_span(src: str, line: int) -> tuple[int, int]:
    """Satırı kapsayan en içteki def'in (başlangıç, bitiş) satırları (1 tabanlı, dahil)."""
    import ast
    tree = ast.parse(src)
    best = (0, 0)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.lineno <= line <= (node.end_lineno or node.lineno):
            if best == (0, 0) or node.lineno >= best[0]:
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                best = (start, node.end_lineno or node.lineno)
    return best


class Incidents:
    def __init__(self, db: sqlite3.Connection, lock: threading.RLock, bus) -> None:
        self.db, self.lock, self.bus = db, lock, bus
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("""CREATE TABLE IF NOT EXISTS incidents (id TEXT PRIMARY KEY, ts REAL, task_id TEXT, step_id TEXT,
                agent_id TEXT, signature TEXT, error TEXT, tb TEXT, file TEXT, line INTEGER, func TEXT, state TEXT,
                branch TEXT, worktree TEXT, patch TEXT, repair_task TEXT, report TEXT)""")
            self.db.commit()

    def open(self, task_id: str, step_id: str, agent_id: str, exc: BaseException, tb: str, root: Path) -> Optional[str]:
        info = parse_traceback(tb, root)
        sig = f"{type(exc).__name__}:{info.get('dosya', '?')}:{info.get('fonksiyon', '?')}"
        day0 = time.time() - 24 * 3600
        with self.lock:
            dup = self.db.execute("SELECT id FROM incidents WHERE signature=? AND ts>?", (sig, day0)).fetchone()
            today = self.db.execute("SELECT COUNT(*) FROM incidents WHERE ts>?", (day0,)).fetchone()[0]
            if dup:
                return None
            iid = "hata-" + uuid.uuid4().hex[:8]
            self.db.execute("INSERT INTO incidents (id, ts, task_id, step_id, agent_id, signature, error, tb, file, line, func,"
                            " state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (iid, time.time(), task_id, step_id, agent_id, sig, gizli.temizle(str(exc), 300),
                             gizli.temizle(tb, 6000), info.get("dosya"), info.get("satir"), info.get("fonksiyon"),
                             "acik" if today < MAX_PER_DAY else "sinir"))
            self.db.commit()
        self.bus.emit("incident.opened", task_id=task_id, agent_id=agent_id, status="acik",
                      payload_summary=f"{iid}: {type(exc).__name__} — {info.get('dosya', '?')}:{info.get('satir', '?')}")
        return iid if today < MAX_PER_DAY else None

    def get(self, iid: str) -> Optional[dict]:
        with self.lock:
            r = self.db.execute("SELECT * FROM incidents WHERE id=?", (iid,)).fetchone()
        return dict(r) if r else None

    def update(self, iid: str, **f) -> None:
        if not f:
            return
        cols = ", ".join(f"{k}=?" for k in f)
        with self.lock:
            self.db.execute(f"UPDATE incidents SET {cols} WHERE id=?", (*f.values(), iid))
            self.db.commit()
        if "state" in f:
            self.bus.emit("incident.updated", status=f["state"], payload_summary=f"{iid}: {f['state']}")

    def listing(self, n: int = 30) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT id, ts, task_id, agent_id, signature, error, file, line, func, state, branch, "
                                   "repair_task FROM incidents ORDER BY ts DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]


# ===================================================================== eylemler (Yazılım departmanı)
from .ajanlar import Blocked, Ctx, Soft, action, out  # noqa: E402


def _inc(ctx: Ctx) -> dict:
    iid = (ctx.task.args or {}).get("olay")
    inc = ctx.engine.incidents.get(iid) if iid else None
    if not inc:
        raise Soft("Onarılacak hata kaydı bulunamadı.")
    return inc


@action("onarim_plani", "a13", "Onarım planı", ("log_oku",), 20, 1)
def onarim_plani(ctx: Ctx) -> dict:
    inc = _inc(ctx)
    ctx.engine.incidents.update(inc["id"], state="onarimda", repair_task=ctx.task.id)
    return out(f"{inc['signature']} için izole onarım: kök neden → çözüm araştırması → düzeltme → test → denetim → onay",
               veri={"olay": inc["id"], "hata": inc["error"]})


@action("kok_neden", "a15", "Kök neden analizi", ("log_oku", "kod_oku"), 20, 1)
def kok_neden(ctx: Ctx) -> dict:
    inc = _inc(ctx)
    root = ctx.engine.repo_root
    f = inc.get("file")
    if not f:
        raise Blocked("Hata proje dosyasında değil (kütüphane/ağ kaynaklı); kod düzeltmesi önerilmez.")
    if guvenlik.is_protected(f):
        raise Blocked(f"{f} korunan bir dosya; otomatik düzeltme yapılmaz, elle incelenmeli.")
    src = ctx.tool("kod_oku", (Path(root) / f).read_text, encoding="utf-8")
    a, b = function_span(src, int(inc.get("line") or 0))
    if not a:
        raise Blocked("Hatalı satır bir fonksiyonun içinde değil; otomatik düzeltme kapsamı dışında.")
    return out(f"Kök neden: {inc['error']} — {f}:{inc.get('line')} ({inc.get('func')}, satır {a}-{b})",
               veri={"dosya": f, "satir": inc.get("line"), "bas": a, "son": b, "hata": inc["error"],
                     "kod": "\n".join(src.splitlines()[a - 1:b])[:6000]})


@action("cozum_arastir", "a01", "Çözüm araştırması", ("ortak_hafiza",), 20, 1)
def cozum_arastir(ctx: Ctx) -> dict:
    k = (ctx.dep("kok_neden") or {}).get("veri") or {}
    inc = _inc(ctx)
    known = ctx.mem_get("cozum", ctx.engine.memory.key_of(inc["signature"]))
    if known:
        return out("Ortak hafızada bu hata için daha önce test edilmiş çözüm var.", veri={"bilinen": known})
    return out(f"Ortak hafızada kayıtlı çözüm yok; düzeltme kök nedene göre önerilecek ({k.get('hata', '')[:80]}).",
               veri={"bilinen": None})


@action("duzeltme", "a14", "İzole düzeltme", ("git_calisma_kopyasi", "gemini"), 240, 1)
def duzeltme(ctx: Ctx) -> dict:
    k = (ctx.dep("kok_neden") or {}).get("veri") or {}
    known = ((ctx.dep("cozum_arastir") or {}).get("veri") or {}).get("bilinen")
    inc = _inc(ctx)
    repo = Path(ctx.engine.repo_root)
    top = Path(_git(repo, "rev-parse", "--show-toplevel").stdout.strip() or repo)
    rel_root = Path(repo).resolve().relative_to(top.resolve()) if repo.resolve() != top.resolve() else Path(".")
    wt = yol.data_dir() / "onarim" / inc["id"]
    branch = f"onarim/{inc['id']}"

    def make_wt():
        if wt.exists():
            return str(wt)
        wt.parent.mkdir(parents=True, exist_ok=True)
        r = _git(top, "worktree", "add", "-b", branch, str(wt), "HEAD", timeout=120)
        if r.returncode != 0:
            raise RuntimeError("git çalışma kopyası açılamadı: " + r.stderr[-200:])
        return str(wt)
    ctx.tool("git_calisma_kopyasi", make_wt)
    ctx.engine.incidents.update(inc["id"], branch=branch, worktree=str(wt))
    target = wt / rel_root / k["dosya"]
    src = target.read_text(encoding="utf-8")
    if known and known.get("patch"):
        patch_file = wt / "bilinen.patch"
        patch_file.write_text(known["patch"], encoding="utf-8")
        r = _git(wt, "apply", str(patch_file))
        patch_file.unlink(missing_ok=True)
        if r.returncode != 0:
            raise Soft("Bilinen çözüm bu sürüme uygulanamadı.")
        how = "ortak hafızadaki bilinen çözüm"
    else:
        prompt = (f"Python fonksiyonunda hata: {k['hata']}\nDosya: {k['dosya']} satır {k['satir']}\n"
                  f"FONKSİYON (satır {k['bas']}-{k['son']}):\n```python\n{k['kod']}\n```\n"
                  "Yalnız bu fonksiyonu düzelten EN KÜÇÜK değişikliği yap. Yeni import, dosya/ağ/süreç işlemi EKLEME. "
                  'SADECE şu JSON: {"aciklama":"kısa", "yeni_kod":"fonksiyonun tamamı (aynı girinti)"}')
        from studio import llm as sllm
        text = ctx.llm(prompt, 0.1)
        obj = sllm.extract_json(text)
        new = (obj or {}).get("yeni_kod") if isinstance(obj, dict) else None
        if not new or "def " not in new:
            raise Soft("Gemini geçerli bir düzeltme önermedi.")
        lines = src.splitlines()
        lines[k["bas"] - 1:k["son"]] = str(new).rstrip("\n").splitlines()
        target.write_text("\n".join(lines) + ("\n" if src.endswith("\n") else ""), encoding="utf-8")
        how = "Gemini önerisi: " + gizli.temizle((obj or {}).get("aciklama", ""), 160)
    try:
        compile(target.read_text(encoding="utf-8"), str(target), "exec")
    except SyntaxError as exc:
        raise Soft(f"Önerilen düzeltme derlenmiyor: {exc}") from exc
    diff = _git(wt, "diff").stdout
    ctx.engine.incidents.update(inc["id"], patch=diff[:60000])
    return out(f"{branch} dalında {k['dosya']} düzeltildi ({how})", metin=diff[:4000],
               veri={"dal": branch, "calisma_kopyasi": str(wt), "dosya": k["dosya"], "diff": diff[:60000],
                     "kok": str(rel_root)})


@action("izole_test", "a16", "İzole test", ("test_calistir",), 420, 1)
def izole_test(ctx: Ctx) -> dict:
    d = (ctx.dep("duzeltme") or {}).get("veri") or {}
    wt = Path(d["calisma_kopyasi"]) / d.get("kok", ".")
    stem = Path(d["dosya"]).stem
    tests = sorted(p.stem for p in (wt / "tests").glob(f"test_{stem}*.py")) if (wt / "tests").is_dir() else []
    if not tests:
        tests = ["test_butunluk"] if (wt / "tests" / "test_butunluk.py").exists() else []
    if not tests:
        raise Soft("Bu dosya için çalıştırılacak test bulunamadı; düzeltme doğrulanamaz.")
    res = ctx.tool("test_calistir", run_tests, wt, tests[:3], 400, ctx.step.cancel)
    return out(("Testler GEÇTİ: " if res["ok"] else "Testler BAŞARISIZ: ") + res["ozet"] + f" ({', '.join(tests[:3])})",
               metin=res["cikti"][-3000:], veri={"gecti": res["ok"], "sorunlar": [] if res["ok"] else [res["ozet"]]})


@action("diff_denetimi", "a19", "Güvenlik/diff denetimi", ("kod_oku",), 20, 1)
def diff_denetimi(ctx: Ctx) -> dict:
    d = (ctx.dep("duzeltme") or {}).get("veri") or {}
    kok = d.get("kok", ".")
    diff = d.get("diff") or ""
    if kok and kok != ".":
        diff = re.sub(r"^(\+\+\+ b/|--- a/)" + re.escape(kok.replace("\\", "/")) + "/", r"\1", diff, flags=re.M)
    problems = ctx.tool("kod_oku", guvenlik.audit_diff, diff)
    return out("Diff denetimi: temiz" if not problems else "Diff denetimi: " + "; ".join(problems[:4]),
               veri={"gecti": not problems, "sorunlar": problems})


@action("aktarim", "a14", "Ana sisteme aktarım (onaylı)", ("kod_aktar",), 60, 1)
def aktarim(ctx: Ctx) -> dict:
    q = (ctx.dep("kalite_karari") or {}).get("veri") or {}
    d = (ctx.task.step_output("duzeltme") or {}).get("veri") or {}
    inc = _inc(ctx)
    if not q.get("gecti") or not d.get("diff"):
        ctx.engine.incidents.update(inc["id"], state="basarisiz")
        return out("Test ya da denetim geçmediği için ana sisteme HİÇBİR ŞEY aktarılmadı (dal korunuyor).",
                   veri={"aktarildi": False})
    ctx.require_approval("kod_aktar", f"{d['dosya']} düzeltmesi ({d['dal']}) testleri ve güvenlik denetimini geçti. "
                                      "Ana sistemin çalışma ağacına uygulansın mı? (commit edilmez)")
    repo = Path(ctx.engine.repo_root)
    top = Path(_git(repo, "rev-parse", "--show-toplevel").stdout.strip() or repo)

    def apply():
        pf = yol.data_dir() / "onarim" / f"{inc['id']}.patch"
        pf.write_text(d["diff"], encoding="utf-8")
        chk = _git(top, "apply", "--check", str(pf))
        if chk.returncode != 0:
            raise RuntimeError("Yama ana sisteme temiz uygulanamıyor (dosya bu arada değişmiş olabilir): " + chk.stderr[-200:])
        r = _git(top, "apply", str(pf))
        if r.returncode != 0:
            raise RuntimeError("Yama uygulanamadı: " + r.stderr[-200:])
        return str(pf)
    pf = ctx.tool("kod_aktar", apply)
    ctx.engine.incidents.update(inc["id"], state="aktarildi")
    ctx.mem_put("cozum", ctx.engine.memory.key_of(inc["signature"]), {"imza": inc["signature"], "patch": d["diff"][:20000],
                "dosya": d["dosya"]}, source=d["dal"], verified=True)
    return out(f"Düzeltme onayla ana sisteme uygulandı ({d['dosya']}); JARVIS yeniden başlatılınca geçerli olur.",
               veri={"aktarildi": True, "yama": pf}, dosyalar=[pf])


@action("onarim_ozeti", "a13", "Onarım özeti", ("ortak_hafiza",), 10, 1)
def onarim_ozeti(ctx: Ctx) -> dict:
    inc = _inc(ctx)
    parts = [o.get("ozet") for o in ctx.all_inputs() if o.get("ozet")]
    ctx.engine.incidents.update(inc["id"], report=json.dumps(parts, ensure_ascii=False)[:4000])
    return out(parts[-1] if parts else "Onarım sonucu yok", metin="\n".join(f"- {p}" for p in parts))
