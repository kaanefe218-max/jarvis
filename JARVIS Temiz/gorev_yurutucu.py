"""Claude oturumundan bagimsiz yerel gorev yurutucu: kalici kuyruk, ilerleme kaydi, limit dolunca bekle -> kaldigi yerden devam.

Ne yapar
- Kuyruk `%APPDATA%\\JARVIS Temiz\\gelistirme\\kuyruk.json` (env JARVIS_GOREV_DIR). Her gorev: kimlik, baslik, istem, oncelik,
  calisma dizini, durum, Claude oturum kimligi, son adim, test durumu, siradaki adim, gecmis. Yazimlar atomik.
- Her Claude calistirmasindan ONCE gorev kimligi + calisma dizini + "calisiyor" diske yazilir; sonra `claude -p ... --output-format json`.
  Ilk calistirma `--session-id <uuid>`, sonrakiler `--resume <uuid>` (ayni konusma: kaldigi yerden).
- Claude her cevabin sonunda su satirlari yazar (istemde istenir): DURUM: TAMAM|DEVAM|BEKLEMEDE <neden>, SON_ADIM:, TEST:, SIRADAKI:.
  Bunlar kayda gecer. TAMAM degilse gorev bitmis SAYILMAZ.
- Limit: sonuc is_error ve metin limit/kota/rate iceriyorsa kuyruk DURAKLAR. Metinde yenilenme zamani varsa (epoch, "resets 3pm",
  "15:00", ISO) o zamana +60 sn kadar beklenir; yoksa 10 dk, 20, 40, 80, en cok 120 dk arayla yeniden denenir. Bekleme zamani
  diske yazilir: surec/bilgisayar yeniden baslarsa ayni zamandan devam eder. Limitte kesilen gorev "limit_bekliyor" olur, tamamlandi olmaz.
- Ayni gorev iki kez baslamaz: kilit dosyasi (pid) + "calisiyor" durumundaki gorevin sureci olduyse "kesildi" sayilip --resume ile surdurulur.
- Ayni hata tekrar ederse (art arda MAX_FAIL basarisiz/ilerlemesiz tur) gorev "beklemede" olur, gerekcesi yazilir, sonraki goreve gecilir.
- Tek durdurma komutu: `python gorev_yurutucu.py durdur` -> DUR dosyasi; dongu mevcut adimdan sonra durur, calisan claude sureci kapatilir.
- Ucretli API'ye otomatik gecis YOK: yalniz kurulu `claude` CLI'si (kullanicinin kendi aboneligi) cagrilir.
Komutlar: ekle | liste | durum | calis | durdur | sifirla <id>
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
MAX_FAIL = 3
BACKOFF_MIN = [10, 20, 40, 80, 120]
OPEN = ("bekliyor", "calisiyor", "limit_bekliyor", "kesildi")
DEFAULT_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)",
                 "Bash(git add:*)", "Bash(git commit:*)", "Bash(*python.exe -m unittest:*)", "Bash(*python.exe -W ignore -m unittest:*)"]

FOOTER = ("\n\nKURALLAR: Yalniz bu calisma dizinindeki proje kodu ve yerel testlerle calis; ucretli API, yayin, mesaj gonderme, "
          "kalici silme YOK (dis etkili akislarda sahte servis/test verisi kullan). Her gecen duzeltme ayri commit. Ayni hata 3 kez "
          "tekrar ederse gorevi BEKLEMEDE birak. Bastan butun depoyu okuma: once ilerleme kaydi ve ilgili dosyalar.\n"
          "CEVABININ EN SONUNA su 4 satiri yaz:\nDURUM: TAMAM | DEVAM | BEKLEMEDE <neden>\nSON_ADIM: <ne yaptin>\n"
          "TEST: <hangi test, sonuc>\nSIRADAKI: <bir sonraki adim>")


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


def add(title: str, prompt: str, workdir: str, priority: int = 5) -> dict:
    q = load()
    t = {"id": (max([g["id"] for g in q["gorevler"]], default=0) + 1), "baslik": title, "istem": prompt, "oncelik": int(priority),
         "dizin": str(Path(workdir).resolve()), "durum": "bekliyor", "oturum": "", "deneme": 0, "basarisiz_art_arda": 0,
         "son_adim": "", "test": "", "siradaki": "", "gecmis": [], "olusturma": _now()}
    q["gorevler"].append(t)
    save(q)
    note(f"#{t['id']} eklendi: {title}")
    return t


# ---------------------------------------------------------------- claude cevabi
LIMIT_RX = re.compile(r"(usage limit|rate.?limit|limit reached|hit your limit|out of (extra )?usage|quota|kullanim limit|429|overloaded)", re.I)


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
    """claude -p --output-format json ciktisi -> {tur: tamam|devam|beklemede|limit|hata, metin, oturum, ...}."""
    try:
        start = out.index("{")
        data = json.loads(out[start:out.rindex("}") + 1])
    except ValueError:
        data = {"is_error": True, "result": out.strip()[-2000:]}
    text = str(data.get("result") or "")
    res = {"metin": text, "oturum": data.get("session_id") or "", "ham": {k: data.get(k) for k in
                                                                         ("is_error", "terminal_reason", "api_error_status", "subtype")}}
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
    res["tur"] = "tamam" if st.startswith("TAMAM") else ("beklemede" if st.startswith("BEKLEMEDE") else "devam")
    res["neden"] = line("DURUM")[9:].strip() if st.startswith("BEKLEMEDE") else ""
    return res


# ---------------------------------------------------------------- yurutme
def claude_cmd() -> list[str]:
    c = os.environ.get("JARVIS_CLAUDE_CMD")
    if c:
        return c.split("|")                     # testler: "python|sahte_claude.py"
    for p in sorted(Path(os.environ.get("APPDATA", "")).glob("Claude/claude-code/*/*/claude.exe"), reverse=True):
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


def build_prompt(t: dict, resume: bool) -> str:
    if resume:
        head = ("Daha once bu gorevde calisiyordun ve calismaniz kesildi (limit ya da yeniden baslatma). Once yarim kalan adimin "
                "durumunu kontrol et (git status, son commit, son test), TAMAMLANMIS saymadan kaldigin yerden surdur.\n")
    else:
        head = ""
    return (head + f"GOREV #{t['id']}: {t['baslik']}\n{t['istem']}\n\nSON ILERLEME KAYDI:\n{progress_tail()}\n"
            f"Son bilinen: adim={t['son_adim'] or '-'}; test={t['test'] or '-'}; siradaki={t['siradaki'] or '-'}" + FOOTER)


def run_once(t: dict, q: dict, timeout: float = 3600) -> dict:
    resume = bool(t["oturum"])
    if not t["oturum"]:
        t["oturum"] = str(uuid.uuid4())
    t["durum"], t["deneme"], t["baslangic"] = "calisiyor", t["deneme"] + 1, _now()
    t["pid"] = os.getpid()
    save(q)                                                     # BASLAMADAN once diske: kimlik + dizin + durum
    note(f"#{t['id']} calistiriliyor (deneme {t['deneme']}, {'devam' if resume else 'yeni'} oturum {t['oturum'][:8]}) dizin={t['dizin']}")
    cmd = claude_cmd() + ["-p", build_prompt(t, resume), "--output-format", "json"]
    cmd += ["--resume", t["oturum"]] if resume else ["--session-id", t["oturum"]]
    cmd += ["--permission-mode", "acceptEdits", "--allowedTools", *(t.get("araclar") or DEFAULT_TOOLS)]
    try:
        p = subprocess.Popen(cmd, cwd=t["dizin"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace")
        end = _now() + timeout
        while p.poll() is None:
            if STOP.exists() or _now() > end:
                p.terminate()
                try:
                    p.wait(15)
                except subprocess.TimeoutExpired:
                    p.kill()
                return {"tur": "durduruldu" if STOP.exists() else "hata", "metin": "durduruldu / zaman asimi"}
            time.sleep(1)
        out = p.stdout.read() if p.stdout else ""
        return classify(out, p.returncode)
    except FileNotFoundError:
        return {"tur": "giris", "metin": "claude CLI bulunamadi"}


def apply_result(t: dict, q: dict, r: dict) -> None:
    t["gecmis"] = (t["gecmis"] + [{"t": round(_now()), "tur": r["tur"], "ozet": (r.get("son_adim") or r.get("metin", ""))[:200]}])[-30:]
    for k in ("son_adim", "test", "siradaki"):
        if r.get(k):
            t[k] = r[k]
    if r["tur"] == "tamam":
        t["durum"], t["basarisiz_art_arda"] = "tamamlandi", 0
        q["limit_deneme"] = 0
    elif r["tur"] == "devam":
        t["durum"], t["basarisiz_art_arda"] = "bekliyor", 0
        q["limit_deneme"] = 0
    elif r["tur"] == "beklemede":
        t["durum"], t["neden"] = "beklemede", r.get("neden") or "Claude beklemeye aldi"
    elif r["tur"] == "limit":
        t["durum"] = "limit_bekliyor"                          # TAMAMLANDI DEGIL: limit gecince --resume ile surer
        n = q.get("limit_deneme", 0)
        wait_to = (r["reset"] + 60) if r.get("reset") else _now() + 60 * BACKOFF_MIN[min(n, len(BACKOFF_MIN) - 1)]
        q["bekle_ta"], q["limit_deneme"] = wait_to, n + 1
        note(f"#{t['id']} LIMIT: kuyruk duraklatildi, {dt.datetime.fromtimestamp(wait_to):%d.%m %H:%M}'e kadar bekleniyor "
             f"({'yenilenme zamani mesajda' if r.get('reset') else 'zaman bilinmiyor, artan aralik'})")
    elif r["tur"] == "durduruldu":
        t["durum"] = "kesildi"
    elif r["tur"] == "giris":
        t["durum"] = "kesildi"
        q["bekle_ta"] = _now() + 3600
        note("claude CLI oturum acmamis (claude -> /login gerekir) ya da bulunamadi; 1 saat sonra yeniden denenecek")
    else:
        t["basarisiz_art_arda"] += 1
        t["durum"] = "bekliyor"
        if t["basarisiz_art_arda"] >= MAX_FAIL:
            t["durum"], t["neden"] = "beklemede", f"{MAX_FAIL} kez ust uste hata: {r.get('metin', '')[:160]}"
    if r["tur"] not in ("limit",):
        note(f"#{t['id']} -> {r['tur']}" + (f" | adim: {r.get('son_adim')}" if r.get("son_adim") else "")
             + (f" | test: {r.get('test')}" if r.get("test") else "") + (f" | neden: {t.get('neden')}" if t["durum"] == "beklemede" else ""))
    save(q)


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
            t = pick(q)
            if t is None:
                note("kuyruk bos")
                return "kuyruk bos"
            r = run_once(t, q, timeout)
            q2 = load()
            t2 = next(x for x in q2["gorevler"] if x["id"] == t["id"])
            t2.update({k: t[k] for k in ("oturum", "deneme", "baslangic", "pid")})
            apply_result(t2, q2, r)
            runs += 1
        return "en fazla calistirma sayisina ulasildi"
    finally:
        release_lock()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="k", required=True)
    a = sub.add_parser("ekle")
    a.add_argument("baslik")
    a.add_argument("istem")
    a.add_argument("--dizin", default=str(Path(__file__).resolve().parent))
    a.add_argument("--oncelik", type=int, default=5)
    sub.add_parser("liste")
    sub.add_parser("durum")
    sub.add_parser("calis")
    sub.add_parser("durdur")
    s = sub.add_parser("sifirla")
    s.add_argument("id", type=int)
    x = ap.parse_args()
    if x.k == "ekle":
        print(add(x.baslik, x.istem, x.dizin, x.oncelik)["id"])
    elif x.k in ("liste", "durum"):
        q = load()
        w = q.get("bekle_ta", 0) - _now()
        print(f"Limit beklemesi: {dt.datetime.fromtimestamp(q['bekle_ta']):%d.%m %H:%M}'e kadar" if w > 0 else "Limit beklemesi yok")
        for t in sorted(q["gorevler"], key=lambda t: t["id"]):
            print(f"#{t['id']} [{t['durum']}] (oncelik {t['oncelik']}, deneme {t['deneme']}) {t['baslik']}"
                  + (f" | neden: {t.get('neden')}" if t["durum"] == "beklemede" else "")
                  + (f" | siradaki: {t['siradaki']}" if t["siradaki"] else ""))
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


if __name__ == "__main__":
    main()
