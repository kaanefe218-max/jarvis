"""Claude oturumundan bagimsiz yerel gorev yurutucu: kalici kuyruk, ilerleme/karar kaydi, limit dolunca EVREN'e gecis,
Claude yenilenince geri donus, izole git worktree, dogrulama + performans kapisi, onayli birlestirme.

Ne yapar
- Kuyruk `%APPDATA%\\JARVIS Temiz\\gelistirme\\kuyruk.json` (env JARVIS_GOREV_DIR). Her gorev: kimlik, baslik, istem, oncelik,
  calisma dizini, durum, oturumlar (Claude: `oturum`, EVREN: `oturum_evren`), son adim, test, siradaki, kararlar, gecmis.
- Her calistirmadan ONCE gorev + dizin + saglayici + "calisiyor" diske yazilir; sonra `claude -p ... --output-format json`.
  Ayni saglayicida `--resume <oturum>` (kaldigi yerden). Saglayici DEGISINCE o saglayicinin kendi oturumu kullanilir ve istemin
  basina DEVIR notu (ilerleme kaydi + kararlar + git durumu) eklenir; iki saglayicinin konusma kayitlari birbirine karistirilmaz.
- Claude cevabin sonunda DURUM/SON_ADIM/TEST/SIRADAKI (+ istege bagli KARAR) yazar; TAMAM degilse gorev bitmis SAYILMAZ.
- Saglayici: varsayilan Claude (kullanicinin kendi aboneligi). Claude limit/kota (ya da CLI oturum acmamis) -> EVREN
  kullanilabiliyorsa (anahtar var + `evren_api.free_ok()` = ucretsiz dogrulandi) kuyruk EVREN ile SURER; Claude'un yenilenme
  zamani diske yazilir. O zaman gelince sonraki gorev turu Claude ile baslar (guvenli devir: hicbir tur yarida birakilmaz).
  EVREN de limitteyse ya da ucretsiz dogrulanamazsa beklenir (eski davranis). Ucretli kullanima otomatik gecis YOK.
- Izolasyon: dizin bir git deposundaysa (ve --izole-degil verilmediyse) gorev `calisma/gorev-<id>` worktree'sinde,
  `gorev/<id>` dalinda calisir; ana calisma kopyasina dokunulmaz.
- Kapilar: `dogrulama` komutu TAMAM'dan sonra worktree'de kosulur; basarisizsa gorev bitmis sayilmaz (cikti bir sonraki tura
  verilir). `olcum` komutu ("OLCUM: <sayi>", dusuk = iyi) taban surumde ve sonucta olculur; tolerans asilirsa "reddedildi".
- Birlestirme YALNIZ `birlestir <id>` komutuyla (kullanici onayi): dogrulama yeniden kosulur, `yedek/...` etiketi atilir,
  `git merge --no-ff`; birlesmeden sonra dogrulama/olcum basarisizsa `git revert` ile geri alinir.
Komutlar: ekle | liste | durum | calis | durdur | sifirla <id> | birlestir <id>
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

DIR = Path(os.environ.get("JARVIS_GOREV_DIR") or (Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz" / "gelistirme"))
QUEUE = DIR / "kuyruk.json"
PROGRESS = DIR / "ilerleme.md"
LOCK = DIR / "yurutucu.lock"
STOP = DIR / "DUR"
WT_ROOT = DIR / "calisma"
EVREN_DIR = Path(os.environ.get("JARVIS_EVREN_DIR") or (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "EVREN-Claude"))
MAX_FAIL = 3
BACKOFF_MIN = [10, 20, 40, 80, 120]
OPEN = ("bekliyor", "calisiyor", "limit_bekliyor", "kesildi")
_BASH = ["git status:*", "git diff:*", "git log:*", "git add:*", "git commit:*", "*python.exe -m unittest:*",
         "*python.exe -W ignore -m unittest:*", "python -m unittest:*", "py -m unittest:*"]
# Kullanicinin genel PreToolUse kancasi (`rtk hook claude`) Bash komutlarini "rtk <komut>" bicimine cevirir; ayni komutlarin
# rtk onekli hali de izinli olmali (2026-11-28 canli testte EVREN ajaninin git komutlari bu yuzden reddedildi).
DEFAULT_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep"] + [f"Bash({b})" for b in _BASH] + [f"Bash(rtk {b})" for b in _BASH]

FOOTER = ("\n\nKURALLAR: Yalniz bu calisma dizinindeki proje kodu ve yerel testlerle calis; ucretli API, yayin, mesaj gonderme, "
          "kalici silme YOK (dis etkili akislarda sahte servis/test verisi kullan). Her gecen duzeltme ayri commit. Ayni hata 3 kez "
          "tekrar ederse gorevi BEKLEMEDE birak. Bastan butun depoyu okuma: once ilerleme kaydi ve ilgili dosyalar.\n"
          "CEVABININ EN SONUNA su satirlari yaz:\nDURUM: TAMAM | DEVAM | BEKLEMEDE <neden>\nSON_ADIM: <ne yaptin>\n"
          "TEST: <hangi test, sonuc>\nSIRADAKI: <bir sonraki adim>\n(varsa, her biri ayri satir) KARAR: <alinan onemli karar ve nedeni>")


# ---------------------------------------------------------------- kalici durum
def _now() -> float:
    return time.time()


def load() -> dict:
    try:
        return json.loads(QUEUE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"gorevler": [], "bekle_ta": 0.0, "limit_deneme": 0}
    except ValueError:
        bad = QUEUE.with_name(f"kuyruk.bozuk-{int(_now())}.json")
        QUEUE.replace(bad)
        return {"gorevler": [], "bekle_ta": 0.0, "limit_deneme": 0}


def save(q: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = QUEUE.with_suffix(".tmp")
    tmp.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, QUEUE)


def note(msg: str) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    with open(PROGRESS, "a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now():%Y-%m-%d %H:%M} {msg}\n")


def progress_tail(n: int = 25) -> str:
    try:
        return "\n".join(PROGRESS.read_text(encoding="utf-8").splitlines()[-n:])
    except FileNotFoundError:
        return "(ilerleme kaydi bos)"


def _git(*args, cwd) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace")


def _repo_of(path: str) -> str:
    try:
        r = _git("rev-parse", "--show-toplevel", cwd=path)
    except (OSError, NotADirectoryError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def add(title: str, prompt: str, workdir: str, priority: int = 5, izole: bool | None = None, dogrulama: str = "",
        olcum: str = "", tolerans: float = 10.0) -> dict:
    q = load()
    wd = str(Path(workdir).resolve())
    if izole is None:
        izole = bool(_repo_of(wd))
    t = {"id": (max([g["id"] for g in q["gorevler"]], default=0) + 1), "baslik": title, "istem": prompt, "oncelik": int(priority),
         "dizin": wd, "durum": "bekliyor", "oturum": "", "oturum_evren": "", "deneme": 0, "basarisiz_art_arda": 0,
         "son_adim": "", "test": "", "siradaki": "", "kararlar": [], "gecmis": [], "olusturma": _now(),
         "izole": bool(izole), "dogrulama": dogrulama, "olcum": olcum, "tolerans": float(tolerans)}
    q["gorevler"].append(t)
    save(q)
    note(f"#{t['id']} eklendi: {title}" + (" (izole worktree)" if izole else ""))
    return t


# ---------------------------------------------------------------- saglayicilar
_EV: dict = {}


def evren():
    """EVREN istemci modulu (yoksa None)."""
    if "m" not in _EV:
        _EV["m"] = None
        try:
            if (EVREN_DIR / "evren_api.py").exists():
                sys.path.insert(0, str(EVREN_DIR))
                import evren_api  # noqa: PLC0415
                _EV["m"] = evren_api
        except Exception:  # noqa: BLE001
            _EV["m"] = None
    return _EV["m"]


def evren_ready() -> tuple[bool, str]:
    """(kullanilabilir, neden). Ucretsiz oldugu canli fiyatlardan dogrulanamazsa False."""
    if os.environ.get("JARVIS_GOREV_EVREN", "1") == "0":
        return False, "EVREN gecisi kapali (JARVIS_GOREV_EVREN=0)"
    ev = evren()
    if not ev:
        return False, f"EVREN modulu yok ({EVREN_DIR})"
    if not ev.KEY_FILE.exists() and not os.environ.get("EVREN_API_KEY"):
        return False, "EVREN anahtari kayitli degil"
    try:
        return ev.free_ok()
    except Exception as e:  # noqa: BLE001
        return False, f"EVREN denetimi hata verdi: {e}"


_STRIP = ("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDE_AGENT_SDK_", "CLAUDE_PREVIEW_")


def _clean_env() -> dict:
    e = dict(os.environ)
    for k in list(e):
        if k.startswith(_STRIP) or k in ("CLAUDECODE", "CLAUDE_PID", "API_TIMEOUT_MS", "EVREN_API_KEY"):
            e.pop(k, None)
    return e


def evren_fallback() -> str:
    ev = evren()
    try:
        r = ev.roles() if ev else {}
    except Exception:  # noqa: BLE001
        return ""
    fb = r.get("yedek") or ""
    return fb if fb and fb != r.get("ajan") else ""


def provider_env(prov: str) -> dict:
    """Alt surecin ortami: claude = saglayici degiskenleri temizlenmis (kullanicinin kendi Claude girisi);
    evren = EVREN adresi + anahtar YALNIZ bu alt surecte."""
    if prov == "evren":
        return evren().cc_env()
    return _clean_env()


def _ts(t: float) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%d.%m %H:%M")


# ---------------------------------------------------------------- claude cevabi
LIMIT_RX = re.compile(r"(usage limit|rate.?limit|limit reached|hit your limit|out of (extra )?usage|quota|kullanim limit|"
                      r"daily_token_limit|concurrency_limit|fair_share|429|overloaded)", re.I)


def parse_reset(text: str, now: float | None = None) -> float | None:
    """Limit mesajindaki yenilenme ani (epoch); bulunamazsa None."""
    now = _now() if now is None else now
    m = re.search(r"\|(\d{10})\b", text) or re.search(r"\breset[s]?\D{0,20}?(\d{10})\b", text)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:?\d\d)?)", text)
    if m:
        try:
            return dt.datetime.fromisoformat(m.group(1).replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    m = re.search(r"(?:reset[s]?|yenilen\w*|try again)\D{0,15}?(\d{1,2})(?::(\d\d))?\s*(am|pm)?\b", text, re.I)
    if m:
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        if h < 24 and mi < 60:
            base = dt.datetime.fromtimestamp(now)
            cand = base.replace(hour=h, minute=mi, second=0, microsecond=0)
            if cand.timestamp() <= now:
                cand += dt.timedelta(days=1)
            return cand.timestamp()
    m = re.search(r"in (\d+)\s*(minute|min|hour|saat|dakika)", text, re.I)
    if m:
        k = int(m.group(1))
        return now + k * (3600 if m.group(2).lower() in ("hour", "saat") else 60)
    return None


def classify(out: str, code: int) -> dict:
    """claude -p --output-format json ciktisi -> {tur: tamam|devam|beklemede|limit|giris|hata, metin, oturum, ...}."""
    try:
        start = out.index("{")
        data = json.loads(out[start:out.rindex("}") + 1])
    except ValueError:
        data = {"is_error": True, "result": out.strip()[-2000:]}
    text = str(data.get("result") or "")
    res = {"metin": text, "oturum": data.get("session_id") or "", "ham": {k: data.get(k) for k in
                                                                         ("is_error", "terminal_reason", "api_error_status", "subtype")}}
    u = data.get("usage") or {}
    if u:
        res["token"] = {"girdi": u.get("input_tokens"), "cikti": u.get("output_tokens"), "onbellek": u.get("cache_read_input_tokens")}
    if data.get("is_error") or code != 0:
        if LIMIT_RX.search(text) or str(data.get("api_error_status")) == "429":
            res["tur"] = "limit"
            res["reset"] = parse_reset(text)
        elif re.search(r"not logged in|/login", text, re.I):
            res["tur"] = "giris"
        else:
            res["tur"] = "hata"
        return res
    def line(key):
        m = re.findall(rf"^\s*{key}\s*:\s*(.+)$", text, re.M | re.I)
        return m[-1].strip() if m else ""
    st = line("DURUM").upper()
    res.update(son_adim=line("SON_ADIM"), test=line("TEST"), siradaki=line("SIRADAKI"))
    res["kararlar"] = [k.strip() for k in re.findall(r"^\s*KARAR\s*:\s*(.+)$", text, re.M | re.I)][:10]
    res["tur"] = "tamam" if st.startswith("TAMAM") else ("beklemede" if st.startswith("BEKLEMEDE") else "devam")
    res["neden"] = line("DURUM")[9:].strip() if st.startswith("BEKLEMEDE") else ""
    return res


# ---------------------------------------------------------------- yurutme
def claude_cmd() -> list[str]:
    c = os.environ.get("JARVIS_CLAUDE_CMD")
    if c:
        return c.split("|")                     # testler: "python|sahte_claude.py"
    for p in sorted(Path(os.environ.get("APPDATA", "")).glob("Claude/claude-code/*/*/claude.exe"),
                    key=lambda p: p.stat().st_mtime, reverse=True):
        return [str(p)]
    return ["claude"]


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, timeout=10).stdout
        return str(pid) in out
    except Exception:  # noqa: BLE001
        return False


def acquire_lock() -> bool:
    DIR.mkdir(parents=True, exist_ok=True)
    try:
        old = json.loads(LOCK.read_text(encoding="utf-8"))
        if old.get("pid") != os.getpid() and _pid_alive(int(old.get("pid", 0))):
            return False
    except (FileNotFoundError, ValueError):
        pass
    LOCK.write_text(json.dumps({"pid": os.getpid(), "t": _now()}), encoding="utf-8")
    return True


def release_lock() -> None:
    try:
        if json.loads(LOCK.read_text(encoding="utf-8")).get("pid") == os.getpid():
            LOCK.unlink()
    except (FileNotFoundError, ValueError):
        pass


def pick(q: dict) -> dict | None:
    cand = [t for t in q["gorevler"] if t["durum"] in OPEN]
    return sorted(cand, key=lambda t: (-t["oncelik"], t["id"]))[0] if cand else None


def choose_provider(q: dict) -> str:
    """Varsayilan Claude. EVREN'deyken Claude'un yenilenme zamani geldiyse gorev sinirinda Claude'a doner."""
    cur = q.get("saglayici") or "claude"
    if cur == "evren" and _now() >= q.get("claude_bekle_ta", 0):
        q["saglayici"] = cur = "claude"
        note("Claude kotasi yenilenmis olmali: ana yonetici yeniden Claude (gorev sinirinda guvenli devir)")
        save(q)
    return cur


def ensure_worktree(t: dict) -> str:
    """Izole gorevin calisma dizini (yoksa olusturur). Izole degilse asil dizin."""
    if not t.get("izole"):
        return t["dizin"]
    if t.get("calisma") and Path(t["calisma"]).is_dir():
        return t["calisma"]
    repo = _repo_of(t["dizin"])
    if not repo:
        raise RuntimeError("izole gorev icin dizin bir git deposu olmali")
    rel = os.path.relpath(t["dizin"], repo)
    wt = WT_ROOT / f"gorev-{t['id']}"
    branch = f"gorev/{t['id']}"
    base = _git("rev-parse", "HEAD", cwd=repo).stdout.strip()
    r = _git("worktree", "add", "-b", branch, str(wt), base, cwd=repo)
    if r.returncode != 0:
        r = _git("worktree", "add", str(wt), branch, cwd=repo)          # dal zaten var (yeniden olusturma)
        if r.returncode != 0:
            raise RuntimeError("worktree olusturulamadi: " + r.stderr.strip()[:300])
    work = (wt / rel).resolve() if rel != "." else wt.resolve()
    t.update(calisma=str(work), dal=branch, taban=t.get("taban") or base, repo=repo)
    note(f"#{t['id']} izole calisma alani: {work} (dal {branch}, taban {base[:8]})")
    return str(work)


def _run_cmd(cmd: str, cwd: str, timeout: float = 1800) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=_clean_env())
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "zaman asimi"


def measure(t: dict, where: str) -> float | None:
    if not t.get("olcum"):
        return None
    code, out = _run_cmd(t["olcum"], where)
    m = re.findall(r"OLCUM:\s*([-\d.]+)", out)
    return float(m[-1]) if code == 0 and m else None


def git_summary(where: str, base: str = "") -> str:
    log_ = _git("log", "--oneline", "-5", cwd=where).stdout.strip()
    st = _git("status", "--short", cwd=where).stdout.strip()
    diff = _git("diff", "--stat", f"{base}..HEAD", cwd=where).stdout.strip() if base else ""
    return f"son commitler:\n{log_ or '-'}\ncommit edilmemis:\n{st or '-'}" + (f"\ntabana gore degisen:\n{diff[-1200:]}" if diff else "")


def build_prompt(t: dict, resume: bool, handoff_from: str = "", where: str = "") -> str:
    if handoff_from:
        names = {"claude": "Claude (ana yonetici)", "evren": "EVREN yardimci modeli"}
        head = (f"GOREV DEVRI: Bu gorevi su ana kadar {names.get(handoff_from, handoff_from)} yurutuyordu; saglayici degisti "
                "(kota doldu ya da yenilendi). Asagidaki ilerleme kaydi, kararlar ve git durumu TEK DOGRU KAYNAKTIR; ozetin "
                "dogru oldugunu varsayma, once git status/log ve son testle dogrula, yapilmis isi tekrarlama, TAMAMLANMIS saymadan "
                f"kaldigin yerden surdur.\nGIT DURUMU:\n{git_summary(where, t.get('taban', '')) if where and t.get('izole') else '-'}\n")
    elif resume:
        head = ("Daha once bu gorevde calisiyordun ve calismaniz kesildi (limit ya da yeniden baslatma). Once yarim kalan adimin "
                "durumunu kontrol et (git status, son commit, son test), TAMAMLANMIS saymadan kaldigin yerden surdur.\n")
    else:
        head = ""
    extra = ""
    if t.get("kararlar"):
        extra += "\nALINAN KARARLAR:\n" + "\n".join(f"- {k}" for k in t["kararlar"][-10:])
    if t.get("son_dogrulama"):
        extra += f"\nSON DOGRULAMA BASARISIZ ({t.get('dogrulama')}):\n{t['son_dogrulama'][-1500:]}\nBunu duzeltmeden TAMAM deme."
    if t.get("dogrulama"):
        extra += f"\nBITTI demeden once su dogrulama gecmeli: {t['dogrulama']}"
    return (head + f"GOREV #{t['id']}: {t['baslik']}\n{t['istem']}\n\nSON ILERLEME KAYDI:\n{progress_tail()}\n"
            f"Son bilinen: adim={t['son_adim'] or '-'}; test={t['test'] or '-'}; siradaki={t['siradaki'] or '-'}" + extra + FOOTER)


def run_once(t: dict, q: dict, timeout: float = 3600, prov: str = "claude") -> dict:
    if prov == "evren":
        ok, why = evren_ready()
        if not ok:
            return {"tur": "evren_yok", "metin": why}
    key = "oturum" if prov == "claude" else "oturum_evren"
    resume = bool(t.get(key))
    prev = t.get("son_saglayici") or ""
    handoff = prev if (prev and prev != prov) else ""
    try:
        where = ensure_worktree(t)
    except RuntimeError as e:
        return {"tur": "hata", "metin": str(e)}
    if t.get("olcum") and t.get("olcum_taban") is None and t.get("izole") and t["deneme"] == 0:
        t["olcum_taban"] = measure(t, where)                         # taban surumde (worktree henuz degismedi)
    if not t.get(key):
        t[key] = str(uuid.uuid4())
    t["durum"], t["deneme"], t["baslangic"] = "calisiyor", t["deneme"] + 1, _now()
    t["pid"], t["saglayici"] = os.getpid(), prov
    save(q)                                                     # BASLAMADAN once diske: kimlik + dizin + durum + saglayici
    note(f"#{t['id']} calistiriliyor [{prov}] (deneme {t['deneme']}, {'devam' if resume else 'yeni'} oturum {t[key][:8]}"
         + (f", DEVIR {handoff}->{prov}" if handoff else "") + f") dizin={where}")
    cmd = claude_cmd() + ["-p", build_prompt(t, resume and not handoff, handoff, where), "--output-format", "json"]
    cmd += ["--resume", t[key]] if resume else ["--session-id", t[key]]
    cmd += ["--permission-mode", "acceptEdits", "--allowedTools", *(t.get("araclar") or DEFAULT_TOOLS)]
    if prov == "evren":
        fb = evren_fallback()
        if fb:
            cmd += ["--fallback-model", fb]                      # EVREN modeli "dolu" (503) olunca ikinci EVREN modeli
    try:
        p = subprocess.Popen(cmd, cwd=where, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=provider_env(prov))
        end = _now() + timeout
        while p.poll() is None:
            if STOP.exists() or _now() > end:
                p.terminate()
                try:
                    p.wait(15)
                except subprocess.TimeoutExpired:
                    p.kill()
                return {"tur": "durduruldu" if STOP.exists() else "hata", "metin": "durduruldu / zaman asimi"}
            time.sleep(0.2)
        out = p.stdout.read() if p.stdout else ""
        r = classify(out, p.returncode)
    except FileNotFoundError:
        return {"tur": "giris", "metin": "claude CLI bulunamadi"}
    if r["tur"] == "tamam":
        r.update(gate(t, where))
    return r


def gate(t: dict, where: str) -> dict:
    """TAMAM'dan sonra: dogrulama + performans kapisi."""
    out: dict = {}
    if t.get("dogrulama"):
        code, text = _run_cmd(t["dogrulama"], where)
        out["dogrulama_cikti"] = f"(cikis kodu {code})\n" + (text.strip()[-2000:] or "(cikti yok)")
        if code != 0:
            out["tur"] = "dogrulama_basarisiz"
            return out
    if t.get("olcum") and t.get("olcum_taban") is not None:
        m = measure(t, where)
        out["olcum"] = m
        if m is None or m > t["olcum_taban"] * (1 + t.get("tolerans", 10.0) / 100):
            out["tur"] = "performans_kotu"
    return out


def apply_result(t: dict, q: dict, r: dict, prov: str = "claude") -> None:
    t["gecmis"] = (t["gecmis"] + [{"t": round(_now()), "saglayici": prov, "tur": r["tur"], "token": r.get("token"),
                                   "ozet": (r.get("son_adim") or r.get("metin", ""))[:200]}])[-40:]
    if r["tur"] != "evren_yok":
        t["son_saglayici"] = prov
    for k in ("son_adim", "test", "siradaki"):
        if r.get(k):
            t[k] = r[k]
    for k in r.get("kararlar") or []:
        t.setdefault("kararlar", []).append(f"[{prov}] {k}")
        note(f"#{t['id']} KARAR [{prov}]: {k}")
    t["kararlar"] = (t.get("kararlar") or [])[-50:]
    tur = r["tur"]
    if tur == "tamam":
        t.pop("son_dogrulama", None)
        t["basarisiz_art_arda"] = 0
        if t.get("izole") and t.get("dogrulama"):
            t["durum"] = "dogrulandi"                            # birlesmeye hazir (birlestir <id>: kullanici onayi)
        else:
            t["durum"] = "tamamlandi"
            t["dogrulandi"] = bool(t.get("dogrulama"))
        if r.get("olcum") is not None:
            t["olcum_son"] = r["olcum"]
        if prov == "claude":
            q["limit_deneme"] = 0
    elif tur == "devam":
        t["durum"], t["basarisiz_art_arda"] = "bekliyor", 0
        if prov == "claude":
            q["limit_deneme"] = 0
    elif tur == "dogrulama_basarisiz":
        t["son_dogrulama"] = r.get("dogrulama_cikti", "")
        t["basarisiz_art_arda"] += 1
        t["durum"] = "bekliyor"
        note(f"#{t['id']} [{prov}] TAMAM dedi ama dogrulama BASARISIZ ({t['dogrulama']}); bitmis sayilmadi, duzeltmeye donuyor")
        if t["basarisiz_art_arda"] >= MAX_FAIL:
            t["durum"], t["neden"] = "beklemede", f"dogrulama {MAX_FAIL} kez ust uste basarisiz"
    elif tur == "performans_kotu":
        t["durum"] = "reddedildi"
        t["neden"] = f"performans kotulesti: taban {t.get('olcum_taban')} -> {r.get('olcum')} (tolerans %{t.get('tolerans')})"
        t["olcum_son"] = r.get("olcum")
    elif tur == "beklemede":
        t["durum"], t["neden"] = "beklemede", r.get("neden") or "Claude beklemeye aldi"
    elif tur in ("limit", "giris"):
        t["durum"] = "limit_bekliyor" if tur == "limit" else "kesildi"   # TAMAMLANDI DEGIL
        _on_unavailable(q, prov, tur, r)
    elif tur == "evren_yok":
        t["durum"] = "limit_bekliyor"
        q["evren_bekle_ta"] = _now() + 3600
        q["saglayici"] = "claude"
        cta = q.get("claude_bekle_ta", 0)
        if cta > _now():
            q["bekle_ta"] = cta
        note(f"EVREN kullanilamiyor ({r.get('metin')}); Claude'a donuluyor" + (f", {_ts(cta)}'e kadar bekleniyor" if cta > _now() else ""))
    elif tur == "durduruldu":
        t["durum"] = "kesildi"
    else:
        t["basarisiz_art_arda"] += 1
        t["durum"] = "bekliyor"
        if t["basarisiz_art_arda"] >= MAX_FAIL:
            t["durum"], t["neden"] = "beklemede", f"{MAX_FAIL} kez ust uste hata: {r.get('metin', '')[:160]}"
    if tur not in ("limit", "giris", "evren_yok", "dogrulama_basarisiz"):
        note(f"#{t['id']} [{prov}] -> {tur}" + (f" | adim: {r.get('son_adim')}" if r.get("son_adim") else "")
             + (f" | test: {r.get('test')}" if r.get("test") else "")
             + (f" | neden: {t.get('neden')}" if t["durum"] in ("beklemede", "reddedildi") else "")
             + (f" | birlesmeye hazir: birlestir {t['id']}" if t["durum"] == "dogrulandi" else ""))
    save(q)


def _on_unavailable(q: dict, prov: str, tur: str, r: dict) -> None:
    now = _now()
    if prov == "claude":
        if tur == "giris":
            until, why = now + 3600, "Claude CLI oturum acmamis (claude -> /login)"
        else:
            n = q.get("limit_deneme", 0)
            until = (r["reset"] + 60) if r.get("reset") else now + 60 * BACKOFF_MIN[min(n, len(BACKOFF_MIN) - 1)]
            q["limit_deneme"] = n + 1
            why = "LIMIT: Claude" + (" (yenilenme zamani mesajda)" if r.get("reset") else " (zaman bilinmiyor, artan aralik)")
        q["claude_bekle_ta"] = until
        ok, ewhy = (False, "EVREN de beklemede") if q.get("evren_bekle_ta", 0) > now else evren_ready()
        if ok:
            q["saglayici"] = "evren"
            note(f"{why}: Claude {_ts(until)}'e kadar yok -> kuyruk EVREN ile SURUYOR (ucretsiz dogrulandi: {ewhy})")
        else:
            q["bekle_ta"] = until
            note(f"{why}: kuyruk duraklatildi, {_ts(until)}'e kadar bekleniyor (EVREN'e gecilmedi: {ewhy})")
    else:
        until = (r["reset"] + 30) if r.get("reset") else now + 600
        q["evren_bekle_ta"] = until
        cta = q.get("claude_bekle_ta", 0)
        if cta <= now:
            q["saglayici"] = "claude"
            note(f"LIMIT: EVREN ({_ts(until)}'e kadar); Claude kullanilabilir -> Claude'a donuldu")
        else:
            q["bekle_ta"] = min(until, cta)
            q["saglayici"] = "evren" if until <= cta else "claude"
            note(f"LIMIT: EVREN ve Claude ikisi de limitte; {_ts(q['bekle_ta'])}'e kadar bekleniyor, sonra {q['saglayici']}")


def recover(q: dict) -> None:
    """Yeniden baslatmada: 'calisiyor' kalan ama sureci olmus gorev 'kesildi' (TAMAMLANMADI), oturumuyla surer."""
    for t in q["gorevler"]:
        if t["durum"] == "calisiyor" and not (t.get("pid") != os.getpid() and _pid_alive(int(t.get("pid") or 0))):
            t["durum"] = "kesildi"
            note(f"#{t['id']} onceki calistirma yarida kaldi (surec yok); kaldigi yerden surdurulecek")
    save(q)


def loop(max_runs: int = 10**9, sleep=time.sleep, timeout: float = 3600) -> str:
    if not acquire_lock():
        return "Yurutucu zaten calisiyor (kilit). Ikinci kopya baslatilmadi."
    try:
        STOP.unlink(missing_ok=True)
        q = load()
        recover(q)
        runs = 0
        while runs < max_runs:
            if STOP.exists():
                note("durdur komutu: dongu durdu")
                return "durduruldu"
            q = load()
            wait = q.get("bekle_ta", 0) - _now()
            if wait > 0:
                sleep(min(wait, 30))                      # limit beklemesi (kisa adimlarla: durdur komutu duyulsun)
                continue
            prov = choose_provider(q)
            t = pick(q)
            if t is None:
                note("kuyruk bos")
                return "kuyruk bos"
            r = run_once(t, q, timeout, prov)
            q2 = load()
            t2 = next(x for x in q2["gorevler"] if x["id"] == t["id"])
            t2.update({k: t[k] for k in ("oturum", "oturum_evren", "deneme", "baslangic", "pid", "saglayici", "calisma", "dal",
                                         "taban", "repo", "olcum_taban") if k in t})
            apply_result(t2, q2, r, prov)
            runs += 1
        return "en fazla calistirma sayisina ulasildi"
    finally:
        release_lock()


# ---------------------------------------------------------------- birlestirme (yalniz kullanici komutuyla)
def merge(tid: int) -> str:
    q = load()
    t = next((x for x in q["gorevler"] if x["id"] == tid), None)
    if not t:
        return "gorev yok"
    if t.get("durum") != "dogrulandi" or not t.get("dal"):
        return f"birlestirilemez: durum {t.get('durum')} (yalniz izole + dogrulamasi gecmis gorev birlestirilir)"
    code, text = _run_cmd(t["dogrulama"], t["calisma"])
    if code != 0:
        t["durum"], t["son_dogrulama"] = "bekliyor", text[-2000:]
        save(q)
        return "dogrulama yeniden kosuldu ve BASARISIZ: birlestirilmedi, gorev kuyruga geri dondu"
    repo = t["repo"]
    if _git("status", "--porcelain", "--untracked-files=no", cwd=repo).stdout.strip():
        return "ana calisma kopyasinda commit edilmemis degisiklik var: once commit/stash edin, birlestirilmedi"
    tag = f"yedek/gorev-{tid}-oncesi-{dt.datetime.now():%Y%m%d-%H%M%S}"
    _git("tag", tag, "HEAD", cwd=repo)
    m = _git("merge", "--no-ff", "-m", f"Gorev #{tid}: {t['baslik']} (yurutucu, dogrulandi)", t["dal"], cwd=repo)
    if m.returncode != 0:
        _git("merge", "--abort", cwd=repo)
        return "cakisma: birlestirme iptal edildi, ana dal degismedi. " + m.stdout[-300:]
    code, text = _run_cmd(t["dogrulama"], t["dizin"])
    bad, reason = code != 0, "dogrulama ana dalda basarisiz"
    if not bad and t.get("olcum") and t.get("olcum_taban") is not None:
        mm = measure(t, t["dizin"])
        if mm is None or mm > t["olcum_taban"] * (1 + t.get("tolerans", 10.0) / 100):
            bad, reason = True, f"ana dalda performans kotulesti ({t['olcum_taban']} -> {mm})"
    if bad:
        _git("revert", "-m", "1", "--no-edit", "HEAD", cwd=repo)
        t["durum"], t["neden"] = "birlesme_geri_alindi", reason
        note(f"#{tid} birlestirildi ama {reason}: git revert ile geri alindi (yedek etiketi {tag})")
        save(q)
        return f"geri alindi: {reason} (etiket {tag})"
    t["durum"] = "birlesti"
    note(f"#{tid} ana dala birlestirildi (yedek etiketi {tag})")
    save(q)
    return f"birlestirildi; geri donus etiketi {tag}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="k", required=True)
    a = sub.add_parser("ekle")
    a.add_argument("baslik")
    a.add_argument("istem")
    a.add_argument("--dizin", default=str(Path(__file__).resolve().parent))
    a.add_argument("--oncelik", type=int, default=5)
    a.add_argument("--izole-degil", action="store_true", help="worktree kullanma (asil dizinde calis)")
    a.add_argument("--dogrulama", default="", help="TAMAM sonrasi kosulacak test komutu")
    a.add_argument("--olcum", default="", help="'OLCUM: <sayi>' yazan olcum komutu (dusuk = iyi)")
    a.add_argument("--tolerans", type=float, default=10.0)
    sub.add_parser("liste")
    sub.add_parser("durum")
    sub.add_parser("calis")
    sub.add_parser("durdur")
    s = sub.add_parser("sifirla")
    s.add_argument("id", type=int)
    b = sub.add_parser("birlestir")
    b.add_argument("id", type=int)
    x = ap.parse_args()
    if x.k == "ekle":
        print(add(x.baslik, x.istem, x.dizin, x.oncelik, izole=False if x.izole_degil else None, dogrulama=x.dogrulama,
                  olcum=x.olcum, tolerans=x.tolerans)["id"])
    elif x.k in ("liste", "durum"):
        q = load()
        now = _now()
        w = q.get("bekle_ta", 0) - now
        print(f"Saglayici: {q.get('saglayici') or 'claude'}"
              + (f" | Claude yenilenme: {_ts(q['claude_bekle_ta'])}" if q.get("claude_bekle_ta", 0) > now else "")
              + (f" | EVREN bekleme: {_ts(q['evren_bekle_ta'])}" if q.get("evren_bekle_ta", 0) > now else ""))
        print(f"Limit beklemesi: {_ts(q['bekle_ta'])}'e kadar" if w > 0 else "Limit beklemesi yok")
        for t in sorted(q["gorevler"], key=lambda t: t["id"]):
            print(f"#{t['id']} [{t['durum']}] (oncelik {t['oncelik']}, deneme {t['deneme']}, son {t.get('son_saglayici') or '-'}) "
                  f"{t['baslik']}" + (f" | neden: {t.get('neden')}" if t["durum"] in ("beklemede", "reddedildi") else "")
                  + (f" | siradaki: {t['siradaki']}" if t["siradaki"] else "") + (f" | dal: {t['dal']}" if t.get("dal") else ""))
        if x.k == "durum":
            print("\n" + progress_tail(15))
    elif x.k == "calis":
        print(loop())
    elif x.k == "durdur":
        DIR.mkdir(parents=True, exist_ok=True)
        STOP.write_text(str(_now()), encoding="utf-8")
        print("Durdurma istendi: yurutucu mevcut adimi kapatip duracak.")
    elif x.k == "sifirla":
        q = load()
        for t in q["gorevler"]:
            if t["id"] == x.id:
                t["durum"], t["basarisiz_art_arda"] = "bekliyor", 0
        save(q)
        print("tamam")
    elif x.k == "birlestir":
        print(merge(x.id))


if __name__ == "__main__":
    main()
