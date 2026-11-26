"""Gunun videosu: kanal konusu -> YouTube taramasi -> videolarin icindeki anlarin karsilastirilmasi -> en guclu KULLANILABILIR andan TEK dikey Shorts.

Kurgu kurali: secilen anin zirvesi toplam surenin TAM ORTASINDA (kare hassasiyetinde); oncesi merak + baglam + yukselis, sonrasi tepki/sonuc.
Zirve acilista gosterilmez. Sure malzemeden gelir; ortayi tutturmak icin bekleme/donuk kare/yavaslatma eklenmez, olu araliklar iki yandan da atilir.
Goruntu: kendi kayitlarin ya da lisansi platformdan dogrulanan CC BY + icinde ucuncu taraf goruntusu gorulmeyen videolar. Olmuyorsa uretim YAPILMAZ.
Cikti, son dosyada OLCULEREK dogrulanir (ses capraz korelasyonu + kare eslesmesi; ayrica ikinci goz olarak Gemini son videoyu izler).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import an_ara, asr, common, edit, izle, kapak, kaynak, konu_uyum

log = logging.getLogger("jarvis.studio.gunluk")

HZ = 100                       # zaman cizgisi cozunurlugu
R_MIN, R_MAX = 4.0, 20.0       # zirvenin her iki yanindaki canli sure (toplam 8-40 sn)
FPS = edit.FPS
MIN_GUC, MIN_LUMA = 55, 34     # ikinci izlemede en az guc; zirve cevresinde en az ortalama parlaklik (karanlik an secilmez)
TOL = 0.20                     # son dosyada zirvenin ortadan izin verilen sapmasi (sn)


# ---------------------------------------------------------------- konu

def infer_topic(d: dict) -> str:
    """Projede konu kayitli degilse kanal aciklamasi/adindan (surumlu ad: 'GTA 6'). Emin degilse bos."""
    for text in (d.get("description", ""), d.get("title", ""), d.get("handle", "")):
        s = konu_uyum.subject(text)
        if s["num"] and s["words"]:
            return s["name"]
    return ""


def language(d: dict) -> str:
    l = (d.get("language") or "").lower()
    if l:
        return "tr" if l.startswith("t") else "en" if l.startswith(("en", "ing")) else l[:2]
    desc = d.get("description") or ""
    if re.search(r"[çğışöüÇĞİŞÖÜ]", desc):
        return "tr"
    return "en" if desc.strip() else "tr"


def history(pid: str) -> dict:
    """Kanalin kendi gecmisi (gercek Analytics). Yeterli veri yoksa {'enough': False}."""
    import yt_kanal as yk
    try:
        if yk.active_id() != pid:
            return {"enough": False, "note": "kanal geçmişi okunmadı"}
        r = yk.analyze(90, 10)
    except Exception as exc:  # noqa: BLE001
        return {"enough": False, "note": "kanal geçmişi okunamadı: " + type(exc).__name__}
    vs = [v for v in r.get("videos") or [] if v.get("views", 0) >= 50]
    if len(vs) < 5:
        return {"enough": False, "note": f"kanal geçmişi yetersiz ({len(vs)} video); format tercihi uygulanmadı"}
    top = sorted(vs, key=lambda v: -v["avg_pct"])[:max(2, len(vs) // 3)]
    secs = sorted(v["secs"] for v in top if v.get("secs"))
    words = " ".join(konu_uyum.norm(v["title"]) for v in top)
    kinds = {"yayinci_tepkisi": r"tepki|react", "sasirtici_detay": r"detay|detail|secret|gizli", "komik": r"komik|funny|wtf", "beklenmedik_gelisme": r"beklenme|unexpected|wait"}
    fav = [k for k, rx in kinds.items() if re.search(rx, words)]
    return {"enough": True, "secs": secs[len(secs) // 2] if secs else 0, "kinds": fav,
            "note": f"{len(vs)} videonun izlenme yüzdesine göre öne çıkan: {', '.join(v['title'][:30] for v in top[:2])}"}


# ---------------------------------------------------------------- daha once kullanilan anlar

def _log_file(pid: str) -> Path:
    import proje
    return proje.sub(pid, "gecmis") / "gunluk.json"


def done(pid: str) -> list[dict]:
    import proje
    return proje._rd(_log_file(pid), [])


def used(pid: str) -> dict:
    out: dict = {}
    for x in done(pid):
        out.setdefault(x["vid"], []).append((x["a"], x["b"]))
    return out


# ---------------------------------------------------------------- kaynak

def ledger_gate(pid: str, sub: dict) -> tuple[list[dict], list[dict]]:
    """Defterdeki kaynaklar -> (bu konuda kullanilabilir, elenen+neden). Baska proje/konu dosyasi render'a ULASAMAZ."""
    ok, gone = [], []
    for e in kaynak.load():
        why = ""
        if not e.get("verified") or not Path(e.get("path", "")).is_file():
            why = "dosya yok ya da hakkı doğrulanmadı"
        elif e.get("project", pid) != pid:
            why = "başka kanal projesine ait"
        elif e.get("upload_block"):
            why = "üçüncü taraf içerik: " + e["upload_block"]
        elif not konu_uyum.match(sub, e.get("title", "")) and not (e.get("kind") == "user" and e.get("project") == pid):
            why = "konu dışı"
        (gone.append({"title": e.get("title", ""), "path": e.get("path", ""), "why": why}) if why else ok.append(e))
    return ok, gone


def _own_video(e: dict) -> dict:
    ff = common.find_ffmpeg()
    i = common.probe(ff, Path(e["path"]))
    return {"id": common.video_key(Path(e["path"])), "title": e.get("title", ""), "channel": "kendi kaydın", "url": "", "duration": i["duration"], "cc": False, "usable": True,
            "doubt": "", "stamps": [], "heatmap": [], "caps_url": "", "license": e.get("license", ""), "views": None, "lang": "", "path": e["path"]}


def own_moments(entries: list[dict], sub: dict, prog: common.Progress, used_: dict) -> list[dict]:
    """Kullanicinin KENDI kayitlari: en hareketli/sesli pencereler Gemini'ye izletilir (dosya adi konuyu soylemese de goruntu dogrular)."""
    out = []
    for e in entries[:4]:
        try:
            v = _own_video(e)
            key = v["id"]
            wav = common.extract_audio(common.find_ffmpeg(), Path(e["path"]), common.cache_path(key, "audio16k.wav"))
            env = envelope(common.load_wav_f32(wav), 1)
            picks, order = [], np.argsort(-env)
            for s in order:
                if all(abs(int(s) - p) > 120 for p in picks):
                    picks.append(int(s))
                if len(picks) >= 2:
                    break
            for p in picks:
                w = {"a": max(0.0, p - 45.0), "b": min(v["duration"], p + 45.0), "t": float(p), "ev": {}}
                if w["b"] - w["a"] < 12 or any(min(w["b"], y) - max(w["a"], x) > 25 for x, y in used_.get(v["id"], ())):
                    continue
                prog.set("kendi kaydın izleniyor: " + v["title"][:30], 34)
                px = izle.proxy(Path(e["path"]), common.cache_path(key, f"izle_{int(w['a'])}.mp4"), w["a"], w["b"] - w["a"])
                r = izle.watch_file(px, an_ara.PROMPT.format(konu=sub["name"], title=v["title"][:90], kanal="kullanıcının kendisi", a=0, b=int(w["b"] - w["a"]), d=int(w["b"] - w["a"])), an_ara.PROPS)
                m = an_ara.moment(v, w, r, 8.0) if r else None
                if m and m["konu"]:
                    out.append({**m, "path": e["path"], "link": "", "usable": m["usable"]})
        except common.Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            log.info("kendi kaydi incelenemedi: %s", exc)
    return out


def fetch(m: dict, prog: common.Progress, opener: Optional[Callable] = None) -> dict:
    """Secilen anin cevresini (en cok 150 sn) yerel dosyaya alir. {'path','a','b','entry'}
    YouTube: lisans INDIRME ANINDA yeniden okunur; CC BY degilse reddedilir. Kullanicinin kaydi/eldeki kopya varsa ondan kesilir."""
    import proje
    a = max(0.0, min(m["ctx"], m["t"] - 40) - 10)
    b = min(m["duration"], max(m["end"], m["t"] + 25) + 15, a + 150)
    pid = proje.job_pid()
    folder = proje.sub(pid, "kaynaklar") if pid else common.CACHE_DIR / "bulunan"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{m['vid']}_{int(a)}-{int(b)}.mp4"
    a, b = float(int(a)), float(int(b))
    prog.set("seçilen anın görüntüsü alınıyor", 58)
    ff = common.find_ffmpeg()
    entry = next((e for e in kaynak.load() if e.get("page", "").endswith("=" + m["vid"]) and Path(e["path"]).is_file() and not e.get("section")), None)
    local = m.get("path") or (entry or {}).get("path")
    enc = ["-c:v", "h264_nvenc", "-cq", "19"] if edit.nvenc_ok(ff) else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    if local:
        if not out.is_file():
            _ff([ff, "-y", "-v", "error", "-ss", f"{a}", "-t", f"{b - a}", "-i", local, *enc, "-c:a", "aac", "-b:a", "192k", str(out)], out, prog, 200)
        base = entry or kaynak.find(local) or {}
    else:
        info, urls = (opener or _yt_urls)(m["vid"])
        if "creative commons" not in str(info.get("license") or "").lower():
            raise RuntimeError("lisansı artık CC BY görünmüyor")
        if not out.is_file():
            cmd = [ff, "-y", "-v", "error"]
            for f in urls:
                host = re.sub(r"^https://([^/:]+).*", r"\1", f["url"])
                if not f["url"].startswith("https://") or not host.endswith((".googlevideo.com", ".youtube.com")):
                    raise RuntimeError("indirme adresi izinli değil")
                hd = "".join(f"{k}: {v}\r\n" for k, v in (f.get("http_headers") or {}).items())
                cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-rw_timeout", "20000000", "-headers", hd, "-ss", f"{a}", "-t", f"{b - a}", "-i", f["url"]]
            maps = ["-map", "0:v:0", "-map", ("1:a:0" if len(urls) > 1 else "0:a:0")]
            _ff([*cmd, *maps, *enc, "-c:a", "aac", "-b:a", "192k", str(out)], out, prog, 260)
        from . import bul
        base = {"kind": "cc-by", "license": str(info.get("license"))[:80], "page": f"https://www.youtube.com/watch?v={m['vid']}", "author": str(info.get("uploader") or "")[:60]}
        base["attribution"] = bul.attribution({"title": m["title"], "author": base["author"], "source": "YouTube (CC BY)", "license": base["license"],
                                               "page": base["page"], "attribution_needed": True})
    p = common.probe(ff, out)
    if p["duration"] < 10 or not p["width"]:
        out.unlink(missing_ok=True)
        raise RuntimeError("alınan kesit geçerli bir video değil")
    e = {**{k: base.get(k, "") for k in ("kind", "license", "page", "author", "attribution")}, "path": str(out), "title": m["title"], "verified": True,
         "added_by": "gunluk", "section": [a, b], **({"project": pid} if pid else {})}
    kaynak._upsert(e)
    return {"path": out, "a": a, "b": b, "entry": e, "info": p}


def _yt_urls(vid: str) -> tuple[dict, list[dict]]:
    import yt_dlp
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 20,
                           "format": "bv*[height<=1080][vcodec^=avc1][protocol^=https]+ba[ext=m4a]/b[height<=1080][protocol^=https]"}) as y:
        i = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    return i, i.get("requested_formats") or [i]


def _ff(cmd: list[str], out: Path, prog: common.Progress, limit: float) -> None:
    tmp = out.with_name(out.stem + ".part.mp4")
    cmd = [*cmd[:-1], str(tmp)]
    pr = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=common.NO_WINDOW)
    t0 = time.time()
    try:
        while pr.poll() is None:
            prog.check()
            if time.time() - t0 > limit:
                raise RuntimeError("görüntü zamanında alınamadı")
            time.sleep(0.3)
        if pr.returncode != 0 or not tmp.is_file():
            raise RuntimeError("görüntü alınamadı: " + pr.stderr.read().decode("utf-8", "replace")[-120:])  # type: ignore[union-attr]
        tmp.replace(out)
    finally:
        if pr.poll() is None:
            pr.kill()
            pr.wait(10)
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- yerel ayrinti

def envelope(x: np.ndarray, hz: int = 20, sr: int = 16000) -> np.ndarray:
    n = sr // hz
    k = len(x) // n
    return 20 * np.log10(np.sqrt((x[:k * n].reshape(k, n) ** 2).mean(axis=1)) + 1e-5)


def motion(video: Path, info: dict, hz: int = 10) -> np.ndarray:
    ff = common.find_ffmpeg()
    prev, out = None, []
    for fr in edit.decode(ff, video, 0, info["duration"], info["width"], info["height"], hz, (160, 90)):
        g = fr.mean(axis=2)
        out.append(0.0 if prev is None else float(np.abs(g - prev).mean()))
        prev = g
    return np.array(out, np.float32)


def refine_peak(p: float, env: np.ndarray, mot: np.ndarray, reach: float = 2.0) -> tuple[float, str]:
    """Gemini'nin ~1 sn'lik zirvesini sesteki/goruntudeki ani degisime oturtur (belirgin degisim yoksa dokunmaz)."""
    best, bt = 0.0, p
    for i in range(int(max(0, (p - reach) * 20)), int((p + reach) * 20)):
        t = i / 20
        pre, post = env[max(0, i - 12):i], env[i:i + 8]
        if len(pre) < 4 or len(post) < 4:
            continue
        rise = float(np.clip(post.mean() - pre.mean(), 0, 20)) / 10
        j = int(t * 10)
        mv = mot[max(0, j - 1):j + 3]
        base = float(np.median(mot)) + 1e-3 if len(mot) else 1.0
        m = float(np.clip((mv.max() if len(mv) else 0) / (base * 4 + 4), 0, 1.5))
        s = (rise + 0.6 * m) * float(np.exp(-((t - p) / 1.2) ** 2))
        if s > best:
            best, bt = s, t
    return (round(bt, 2), "ses/görüntüdeki ani değişime oturtuldu") if best >= 0.45 else (round(p, 2), "belirgin ani değişim yok; izlenen zirve kullanıldı")


def dead_mask(n: int, words: list[dict], env: np.ndarray, mot: np.ndarray, keep: tuple[float, float], min_run: float = 1.5) -> np.ndarray:
    """HZ cozunurlukte True = olu (konusma yok + sessiz + hareketsiz, >=1,5 sn). keep araligi (zirve cevresi) asla olu degildir."""
    d = np.ones(n, bool)
    for w in words:
        d[max(0, int((w["s"] - 0.25) * HZ)):int((w["e"] + 0.25) * HZ)] = False
    loud = env > max(-50.0, float(np.median(env)) - 10)
    d &= ~np.repeat(loud, HZ // 20)[:n] if len(loud) * (HZ // 20) >= n else ~np.pad(np.repeat(loud, HZ // 20), (0, n - len(loud) * (HZ // 20)), constant_values=False)
    mv = np.repeat(mot > 1.2, HZ // 10)
    mv = np.pad(mv, (0, max(0, n - len(mv))), constant_values=False)[:n]
    d &= ~mv
    d[max(0, int(keep[0] * HZ)):int(keep[1] * HZ)] = False
    i = 0
    while i < n:
        if d[i]:
            j = i
            while j < n and d[j]:
                j += 1
            if j - i < min_run * HZ:
                d[i:j] = False
            else:
                d[i:i + 20] = False
                d[max(i, j - 20):j] = False
            i = j
        else:
            i += 1
    return d


_END = re.compile(r"[.!?…][\"')\]]*$")


def _quality(words: list[dict], t: float, start: bool) -> Optional[float]:
    """Kesim noktasi puani: kelime ortasi None (yasak); cumle siniri 0, kelime arasi -1,5."""
    prev = nxt = None
    for w in words:
        if w["s"] + 0.04 < t < w["e"] - 0.02:
            return None
        if w["e"] - 0.02 <= t:
            prev = w
        elif nxt is None and w["s"] + 0.04 >= t:
            nxt = w
    gap = (nxt["s"] if nxt else 1e9) - (prev["e"] if prev else -1e9)
    q = 0.0 if prev is None or nxt is None or _END.search(prev["w"]) or gap >= 0.6 else -0.7 if gap >= 0.3 else -1.8
    if start:
        if nxt is not None and nxt["s"] - t < 0.05:
            q -= 0.2
    else:
        q *= 1.5                                           # yarim cumleyle bitmek, yarim cumleyle baslamaktan daha kotu
        if prev is not None and t - prev["e"] < 0.2:
            q -= 0.5
    return q


def plan(words: list[dict], peak: float, ctx: float, end: float, dead: np.ndarray, dur: float, prefer: float = 0.0, cuts: tuple = ()) -> Optional[dict]:
    """Kesit plani: zirvenin oncesi ve sonrasi AYNI canli uzunlukta. {'keeps': [(a,b)], 'pre','total','notes'}"""
    n = len(dead)
    live = np.concatenate([[0], np.cumsum(~dead)]) / HZ              # kaynak zaman -> canli zaman
    L = lambda t: float(live[min(n, max(0, int(round(t * HZ))))])    # noqa: E731
    LP = L(peak)
    after = min((c for c in cuts if c > max(peak + 1.2, end - 1.5)), default=1e9)      # sonuctan sonra kaynak baska sahneye geciyor
    before = max((c for c in cuts if c < min(peak - 4.0, ctx + 1.0)), default=-1e9)    # baglamdan once baska sahne

    def at(v: float) -> float:
        return int(np.searchsorted(live, v, side="left")) / HZ
    opts: list[tuple] = [(None, 0.0)]
    if ctx < peak - 9:                                               # uzak baglam: kisa bir cumle one alinabilir
        ws = [w for w in words if w["s"] >= ctx - 0.5 and w["e"] < peak - 6]
        qs = [_quality(words, w["s"], True) for w in ws]
        ws = ws[next((i for i, q in enumerate(qs) if q is not None and q >= -0.3), len(ws)):]      # cumle basindan
        for i in range(len(ws)):
            c = ws[:i + 1]
            prev = max((w["e"] for w in words if w["e"] <= c[0]["s"] + 0.02), default=0.0)
            nxt = min((w["s"] for w in words if w["s"] >= c[-1]["e"] - 0.02), default=1e9)
            a0, b0 = max(prev, c[0]["s"] - 0.1, 0.0), min(c[-1]["e"] + 0.15, nxt)
            if 1.8 <= b0 - a0 <= 5.0 and _END.search(c[-1]["w"]) and not dead[int(a0 * HZ):int(b0 * HZ)].any():
                opts.append(((a0, b0), b0 - a0))
                break
    best = None
    mids = np.array([[w["s"] + 0.04, w["e"] - 0.02] for w in words]) if words else np.zeros((0, 2))
    inside = lambda t: bool(len(mids) and ((mids[:, 0] < t) & (t < mids[:, 1])).any())   # noqa: E731
    for clip, _ln in opts:
        cl = round(round((clip[1] - clip[0]) * FPS) / FPS, 4) if clip else 0.0
        for r in np.arange(R_MIN, R_MAX + 0.005, 0.01):               # 10 ms: hizli konusmada da iki uc birden kelime arasina denk gelsin
            need = r - cl
            if need < 4.0 or LP - need < 0 or LP + r > live[-1]:
                continue
            s, e = at(LP - need), at(LP + r)
            if clip and s < clip[1] + 0.5:
                continue
            if inside(s) or inside(e):
                continue
            qs, qe = _quality(words, s, True), _quality(words, e, False)
            if qs is None or qe is None:
                continue
            score = qs + qe - 0.45 * abs(e - end) - (0.25 if e < end - 0.5 else 0) - 1.2 * max(0.0, e - after - 0.15) - 0.15 * max(0.0, before - s)
            first = clip[0] if clip else s
            score -= 0.22 * min(10.0, max(0.0, first - ctx)) + 0.04 * max(0.0, ctx - first)
            score -= 0.6 if clip else 0.0                             # sicramali kesim ancak baglam kazandiriyorsa
            score -= 0.05 * abs(2 * r - prefer) if prefer else 0.0
            score -= 0.05 * max(0.0, 2 * r - 32) + 1.1 * max(0.0, 5.5 - r)      # cok kisa: acilis yazisi okunamaz
            if best is None or score > best[0]:
                best = (score, r, s, e, clip)
    if best is None:
        return None
    _sc, r, s, e, clip = best

    def runs(a: float, b: float) -> list[list[float]]:
        i0, i1, out, cur = int(round(a * HZ)), int(round(b * HZ)), [], None
        for i in range(i0, min(i1, n)):
            if not dead[i] and cur is None:
                cur = i
            elif dead[i] and cur is not None:
                out.append([cur / HZ, i / HZ])
                cur = None
        if cur is not None:
            out.append([cur / HZ, min(i1, n) / HZ])
        return out
    pre, post = ([list(clip)] if clip else []) + runs(s, peak), runs(peak, e)
    fr = lambda seg: sum(int(round((b - a) * FPS)) for a, b in seg)   # noqa: E731
    for seg in (pre, post):                                           # kare izgarasi: her parca tam kare
        for x in seg:
            x[1] = x[0] + int(round((x[1] - x[0]) * FPS)) / FPS
    pre[-1] = [peak - int(round((pre[-1][1] - pre[-1][0]) * FPS)) / FPS, peak]
    post[0][0] = peak
    N = fr(pre)
    diff = N - fr(post)                                               # sondaki tek kare farklari son parcanin ucundan
    post[-1][1] += diff / FPS
    keeps = [tuple(x) for x in pre + post]
    if abs(keeps[len(pre) - 1][1] - keeps[len(pre)][0]) < 1e-6:       # zirvede kesim yok: tek parca
        keeps[len(pre) - 1:len(pre) + 1] = [(keeps[len(pre) - 1][0], keeps[len(pre)][1])]
    total = 2 * N / FPS
    cut = round((peak - s) + (e - peak) + ((clip[1] - clip[0]) if clip else 0) - total, 2)
    return {"keeps": [(round(a, 4), round(b, 4)) for a, b in keeps], "pre": round(N / FPS, 4), "total": round(total, 4), "jump": bool(clip),
            "removed": max(0.0, cut), "span": [keeps[0][0], keeps[-1][1]], "score": round(best[0], 2)}


DETAIL = {"gorulen": {"type": "STRING", "description": "görünen oyun/konu, birkaç kelime"},
          "baska_konu": {"type": "STRING", "description": "görüntü açıkça BAŞKA bir oyuna/konuya aitse onun adı; emin değilsen boş"},
          "zirve_sn": {"type": "NUMBER"}, "baglam_sn": {"type": "NUMBER"}, "son_sn": {"type": "NUMBER"},
          "gizli": {"type": "STRING", "description": "zirvede ortaya çıkan, önceden SÖYLENMEMESİ gereken somut şey, 1-3 kelime (ör. 'ölü martı'); tepki/şaşırma yazma"},
          "kanca": {"type": "STRING", "description": "açılış yazısı, en çok 7 kelime: merak uyandırır, durumu anlatır ama sürprizi (gizli) SÖYLEMEZ; yalnız görülen, abartı ('asla', 'inanamazsınız') yok"},
          "baglam": {"type": "STRING", "description": "zirveden ÖNCEKİ durum, tek kısa cümle, en çok 9 kelime (zirvede olan şey ya da hata söylenmez)"},
          "baslik": {"type": "STRING", "description": "YouTube başlığı, en çok 60 karakter, doğru, sonucu bozmaz"},
          "odak_x": {"type": "NUMBER", "description": "zirvede önemli olan şeyin yatay konumu 0 (sol) - 1 (sağ)"},
          "guc": {"type": "INTEGER", "description": "0-100: bu an, hiçbir şey bilmeyen izleyiciyi durdurur mu? olaysız/karanlık/anlaşılmaz ise 40 altı"},
          "goruntu": an_ara.GORUNTU, "ucuncu_taraf": {"type": "STRING", "description": "YÜKLEYENİN DIŞINDA adı belli yayıncı, TV/haber, film, resmi fragman, yabancı filigran; yoksa boş"},
          "muzik": {"type": "STRING", "enum": ["yok", "hafif", "belirgin"]}}
RIGHTS = {"goruntu": an_ara.GORUNTU, "ucuncu_taraf": DETAIL["ucuncu_taraf"]}
RIGHTS_P = ("Bu videonun yalnız HAK durumuna bak. Yükleyen: {kanal}, konu {konu}. Oyun oynanırken görünen tek bir yayıncı kamerası ya da kesilip arka planı silinmiş tek konuşmacı "
            "yükleyenin kendisi sayılır; oyunun kendi karakterleri ve ara sahneleri de üçüncü taraf DEĞİLDİR. Başka bir yayıncının videosu, haber, film ya da fragman var mı?")
DETAIL_P = ("Bu kısa video kesitini izle (görüntü ve ses). Konu: {konu}. Yükleyen: {kanal}. Önceki izlemede en güçlü anın yaklaşık {t:.0f}. saniyede olduğu düşünüldü: \"{olay}\". "
            "Zirvenin TAM saniyesini (ondalıklı), anlamak için gereken bağlamın başladığı ve tepkinin/sonucun bittiği saniyeyi ver. "
            "kanca, baglam ve baslik {dil} olsun. Konuşma dökümü (saniye: söz):\n{dokum}")


def scene_cuts(mot: np.ndarray, hz: int = 10) -> tuple:
    """Kaynaktaki sert kesimler (sn): kare farki cevresinin cok ustunde sicrayan yerler."""
    out = []
    for i in range(1, len(mot) - 1):
        near = np.concatenate([mot[max(0, i - 8):i], mot[i + 1:i + 9]])
        if mot[i] > 14 and len(near) and mot[i] > 4.0 * (float(np.median(near)) + 1.0) and mot[i] >= mot[i - 1:i + 2].max():
            out.append(i / hz)
    return tuple(out)


def transcript_lines(words: list[dict]) -> str:
    out, cur = [], []
    for w in words:
        cur.append(w)
        if _END.search(w["w"]) or len(cur) >= 12:
            out.append(f"{cur[0]['s']:.1f}: {' '.join(x['w'] for x in cur)}")
            cur = []
    if cur:
        out.append(f"{cur[0]['s']:.1f}: {' '.join(x['w'] for x in cur)}")
    return "\n".join(out)[:3500]


def _content(s: str) -> set:
    return {w[:5] for w in konu_uyum.norm(s).split() if len(w) >= 4 and w not in konu_uyum.GENERIC}


_PLAIN = {w[:5] for w in "izleyici yayinci oyuncu karakter sasirtti sasirma tepki verdi girmesi anda aniden surpriz beklenmedik oyunu video player streamer reaction".split()}


WRITE = {"kanca": {"type": "STRING", "description": "en çok 7 kelime, merak uyandıran soru ya da cümle; yalnız görülen; 'asla', 'inanamazsınız' gibi abartı yok"},
         "baglam": {"type": "STRING", "description": "en çok 9 kelime: nerede, kim, ne yapıyor (yalnız görülen)"},
         "baslik": {"type": "STRING", "description": "YouTube başlığı, en çok 60 karakter, doğru"}}


def rewrite(v: Path, start: float, peak: float, secret: str, sub: dict, lang: str) -> dict:
    """Yazilar surprizi ele verdiyse/yanlissa: Gemini'ye YALNIZ zirveden ONCEKI goruntu izletilir. Zirveyi gormedigi icin soyleyemez, goruntuyu gordugu icin uyduramaz."""
    a, b = max(0.0, min(start, peak - 6)), peak - 0.6
    if b - a < 2:
        return {}
    try:
        px = izle.proxy(v, v.with_name("_oncesi.mp4"), a, b - a)
        try:
            return izle.watch_file(px, f"Bu, bir {sub['name']} videosunun açılışı; birazdan bir şey olacak ama onu bilmiyorsun. {'Türkçe' if lang == 'tr' else 'İngilizce'} yaz. "
                                       f"Şu ifadeyi kullanma: \"{secret}\".", WRITE) or {}
        finally:
            px.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001
        log.info("yazi yeniden yazilamadi: %s", exc)
        return {}


def no_spoil(text: str, secret: str, sub: dict, n: int = 80, words: int = 11) -> str:
    """Yazi surprizin kelimelerini tasiyorsa (ya da cok uzunsa) bos doner: acilis zirveyi soyleyemez."""
    h = an_ara._clean(text, n)
    s = _content(secret) - _content(sub["name"]) - _PLAIN
    if not h or len(h.split()) > words or (s and len(s & _content(h)) / len(s) >= 0.5):
        return ""
    return h


def mask(words: list[dict]) -> list[dict]:
    """Altyazida agir kufur yildizlanir (ses degismez)."""
    bad = re.compile(r"(?i)\b(f+u+c+k|sh+i+t|bitch|asshole|cunt|nigg|siktir|amk|orospu|yarrak)(\w*)")
    return [{**w, "w": bad.sub(lambda x: x[1][0] + "***" + (x[2] if len(x[2]) <= 3 else ""), w["w"])} for w in words]


def facecam(video: Path, info: dict, span: tuple[float, float]) -> Optional[list[int]]:
    """Yayinci kamerasi: kare koselerinde sabit duran yuz (>= %60 karede, konumu oynamayan). [x,y,w,h] 16:9 kirpma ya da None."""
    from . import vision
    W0, H0 = info["width"], info["height"]
    if W0 < H0:
        return None
    det = vision.FaceDetector(0.6)
    tw, th = 640, int(round(640 * H0 / W0 / 2)) * 2
    pts, n = [], 0
    for fr in edit.decode(common.find_ffmpeg(), video, span[0], span[1] - span[0], W0, H0, 2, (tw, th)):
        n += 1
        pts += [((f["x"] + f["w"] / 2) / tw, (f["y"] + f["h"] / 2) / th, f["w"] / tw, n) for f in det.detect(fr)]
    best = None
    for x, y, w, _k in pts[:400]:
        g = [q for q in pts if abs(q[0] - x) < 0.035 and abs(q[1] - y) < 0.05]
        frames = len({q[3] for q in g})
        if best is None or frames > best[0]:
            best = (frames, g)
    if not best or n < 6 or best[0] / n < 0.6:
        return None
    cx, cy, fw = (float(np.median([q[i] for q in best[1]])) for i in range(3))
    if 0.36 < cx < 0.64 or fw > 0.16:                   # ortadaki yuz: kose kamerasi degil (oyun karakteri / tam ekran konusan)
        return None
    bw = int(min(W0 * 0.34, max(fw * W0 * 3.0, 220)))
    bh = int(bw * edit.CAM_H / edit.OW)
    bx = int(np.clip(cx * W0 - bw / 2, 0, W0 - bw))
    by = int(np.clip(cy * H0 - bh * 0.45, 0, H0 - bh))
    return [bx, by, bw, bh]


# ---------------------------------------------------------------- dogrulama (son dosya)

def verify(out: Path, src: Path, info: dict, peak: float, pl: dict, layout: str, view: dict, folder: Path) -> dict:
    """Zirvenin SON MP4'teki yeri: kaynak sesin zirve cevresi cikti sesinde aranir; ayrica zirve karesi cikti kareleriyle eslenir."""
    import cv2
    ff = common.find_ffmpeg()
    p = common.probe(ff, out)
    mid = p["duration"] / 2
    res: dict = {"sure": round(p["duration"], 2), "orta": round(mid, 2), "plan": round(pl["pre"], 2)}
    tmp = folder / "_dogrula.wav"
    try:
        tmp.unlink(missing_ok=True)
        o = common.load_wav_f32(common.extract_audio(ff, out, tmp))
        tmp.unlink(missing_ok=True)
        s = common.load_wav_f32(common.extract_audio(ff, src, common.cache_path(common.video_key(src), "audio16k.wav")))
        a0 = max(pl["keeps"][0][0], peak - 1.5)
        seg = s[int(a0 * 16000):int((peak + 1.5) * 16000)]
        seg, oo = seg - seg.mean(), o - o.mean()
        n = len(oo) + len(seg)
        c = np.fft.irfft(np.fft.rfft(oo, n) * np.conj(np.fft.rfft(seg, n)), n)[:len(oo) - len(seg) + 1]
        cs = np.concatenate([[0], np.cumsum(oo ** 2)])
        en = np.sqrt((cs[len(seg):] - cs[:-len(seg)])[:len(c)] * (seg ** 2).sum()) + 1e-6
        k = int(np.argmax(c / en))
        res["ses_sn"], res["ses_benzerlik"] = round(k / 16000 + (peak - a0), 2), round(float((c / en)[k]), 2)
    except Exception as exc:  # noqa: BLE001
        log.info("ses dogrulamasi olmadi: %s", exc)
    try:
        ref = next(iter(edit.decode(ff, src, peak, 0.2, info["width"], info["height"], FPS)))
        zf = np.ones(4)
        if layout in ("kare", "cam", "fit"):
            can, _ = edit._compose(cv2, ref, 0, layout, None, zf, 1.0, info["width"], info["height"], view)
            y0, y1 = (edit.SQ_TOP + 60, edit.SQ_TOP + 1000) if layout == "kare" else (edit.CAM_H + 260, 1380) if layout == "cam" else (700, 1250)
            small = lambda f: cv2.resize(f[y0:y1], (160, 140), interpolation=cv2.INTER_AREA).astype(np.float32)   # noqa: E731
            rs, best, near = small(can), None, 99.0
            t0 = max(0.0, mid - 2)
            for i, fr in enumerate(edit.decode(ff, out, t0, 4.0, 1080, 1920, FPS)):
                d = float(np.abs(small(fr) - rs).mean())
                if abs(t0 + i / FPS - pl["pre"]) <= 0.1:
                    near = min(near, d)
                if best is None or d < best[0] - 1e-6:
                    best = (d, t0 + i / FPS)
            if best:
                still = near <= best[0] + 1.5                     # goruntu duragan: kare tek basina yer belirlemez, planlanan yerle uyumlu
                res["kare_sn"], res["kare_fark"] = round(pl["pre"] if still else best[1], 2), round(near if still else best[0], 1)
            ok, buf = cv2.imencode(".jpg", can)
            if ok:
                (folder / "zirve_karesi.jpg").write_bytes(buf.tobytes())
    except Exception as exc:  # noqa: BLE001
        log.info("kare dogrulamasi olmadi: %s", exc)
    res["yontem"] = [k for k, q in (("ses_sn", res.get("ses_benzerlik", 0) >= 0.5), ("kare_sn", res.get("kare_fark", 99) <= 14)) if k in res and q]
    got = [res[k] for k in res["yontem"]]
    res["olculen"] = got[0] if got else None
    res["sapma"] = round(abs(res["olculen"] - mid), 2) if got else None
    res["ok"] = bool(got) and all(abs(g - mid) <= TOL for g in got)
    return res


SECOND = {"zirve_sn": {"type": "NUMBER", "description": "videonun en güçlü anının saniyesi"}, "gorulen": {"type": "STRING", "description": "görünen oyun/konu, birkaç kelime"},
          "baska_konu": {"type": "STRING", "description": "görüntü açıkça BAŞKA bir oyuna/konuya aitse onun adı; emin değilsen boş"}, "acilis_bozdu": {"type": "BOOLEAN", "description": "ilk 3 saniye en güçlü anı/sonucu önceden gösteriyor ya da söylüyor mu"},
          "bos_bekleme": {"type": "BOOLEAN", "description": "hiçbir şeyin olmadığı 2 saniyeden uzun boşluk var mı"},
          "yazi_uygun": {"type": "BOOLEAN", "description": "verilen açılış yazıları ve başlık anlamlı ve videoda olanla uyumlu mu (uydurma/yanlış iddia ya da anlamsız cümle varsa false)"}}


def off_topic(look: Optional[dict], sub: dict) -> bool:
    """Izleme ACIKCA bambaska bir konu adlandirdiysa. Modelin bilgisi eski olabilir: GTA 6 goruntusune 'GTA V' diyebiliyor (olculdu), bu yuzden ayni
    serinin baska surumunu soylemesi tek basina ret sebebi degildir; surumu kaynak videonun basligi/etiketleri belirler (konu_uyum.check)."""
    x = an_ara._clean((look or {}).get("baska_konu"), 60)
    if konu_uyum.norm(x) in ("", "yok", "none", "bos", "hayir"):
        return False
    return not any(konu_uyum.same_series(sub, t) for t in (x, str((look or {}).get("gorulen") or "")))


def second_look(out: Path, sub: dict, texts: str = "") -> Optional[dict]:
    """Bagimsiz goz: Gemini yalniz SON videoyu izler (nerede olmasi gerektigi soylenmez)."""
    try:
        px = izle.proxy(out, out.with_name("_izle.mp4"), height=480)
        try:
            return izle.watch_file(px, f"Bu dikey kısa videoyu izle (görüntü ve ses). Kanalın konusu {sub['name']}. Videonun en güçlü/şaşırtıcı anı kaçıncı saniyede? Diğer alanları da doldur. "
                                   f"Yazılar (veri): {texts}", SECOND)
        finally:
            px.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001
        log.info("ikinci bakis olmadi: %s", exc)
        return None


# ---------------------------------------------------------------- tek adaydan video

class Skip(RuntimeError):
    """Bu aday olmuyor; siradaki denenir (neden kullaniciya yazilir)."""


def build(m: dict, sub: dict, lang: str, folder: Path, prog: common.Progress, prefer: float = 0.0) -> dict:
    if not konu_uyum.match(sub, m["title"]) and not m.get("path"):
        raise Skip("konu dışı")
    sec = fetch(m, prog)
    v, info = sec["path"], sec["info"]
    key = common.video_key(v)
    prog.set("konuşma yazıya çevriliyor", 64)
    tr = asr.transcribe(v, key, None)
    asr.release_model()
    words = tr["words"]
    p0 = float(np.clip(m["t"] - sec["a"], 1, info["duration"] - 1))
    prog.set("zirve anı kare kare inceleniyor", 68)
    px = izle.proxy(v, common.cache_path(key, "izle.mp4"))
    d = izle.watch_file(px, DETAIL_P.format(konu=sub["name"], kanal=m["channel"][:40], t=p0, olay=m["olay"].replace('"', "'"), dil="Türkçe" if lang == "tr" else "İngilizce",
                                            dokum=transcript_lines(words) or "(konuşma yok)"), DETAIL)
    if not d:
        raise Skip("görüntü ve ses ikinci kez izlenemedi (Gemini meşgul); hakkı ve konusu yerel görüntüde doğrulanamadı")
    if off_topic(d, sub):
        kaynak.set_block(str(v), f"görüntü başka konuda: {an_ara._clean(d.get('baska_konu'), 40)}")
        raise Skip("görüntü konu dışı çıktı: " + an_ara._clean(d.get("baska_konu"), 40))
    third = an_ara._clean(d.get("ucuncu_taraf"), 90)
    if not m.get("path"):
        bad = ("üçüncü taraf görüntüsü: " + third) if not konu_uyum.own_name(third, m["channel"]) else an_ara.NOT_OWN[d["goruntu"]] if d.get("goruntu") in an_ara.NOT_OWN \
            else "belirgin müzik; kullanım hakkı doğrulanmadı" if d.get("muzik") == "belirgin" else ""
        if bad and d.get("goruntu") in an_ara.NOT_OWN and bad == an_ara.NOT_OWN[d["goruntu"]]:      # onceki izleme 'kendi' demisti, bu 'degil': ucuncu, yalniz bu soruya bakan izleme
            t3 = izle.watch_file(px, RIGHTS_P.format(kanal=m["channel"][:40], konu=sub["name"]), RIGHTS)
            if t3 and t3.get("goruntu") == "kendi_oynayisi" and konu_uyum.own_name(an_ara._clean(t3.get("ucuncu_taraf"), 90), m["channel"]):
                bad = "belirgin müzik; kullanım hakkı doğrulanmadı" if d.get("muzik") == "belirgin" else ""
        if bad:
            kaynak.set_block(str(v), bad)
            raise Skip(bad)
    if an_ara._f(d.get("guc"), 0, 100, 60) < MIN_GUC:
        raise Skip(f"yakından izlenince an zayıf çıktı (güç {int(d['guc'])})")
    wav = common.extract_audio(common.find_ffmpeg(), v, common.cache_path(key, "audio16k.wav"))
    env, mot = envelope(common.load_wav_f32(wav)), motion(v, info)
    pk = an_ara._f(d.get("zirve_sn"), 0.5, info["duration"] - 0.5, p0)
    if abs(pk - p0) > 8:
        pk = p0                                            # ikinci izleme baska bir ani gosteriyorsa ilan edilen ana sadik kal
    peak, how = refine_peak(pk, env, mot)
    peak = round(round(peak * FPS) / FPS, 4)
    luma = [float(f.mean()) for f in edit.decode(common.find_ffmpeg(), v, max(0, peak - 3), 6.0, info["width"], info["height"], 2, (160, 90))]
    if luma and float(np.median(luma)) < MIN_LUMA:
        raise Skip(f"görüntü çok karanlık (parlaklık {np.median(luma):.0f})")
    ctx = an_ara._f(d.get("baglam_sn"), 0, peak, max(0.0, peak - 12))
    end = an_ara._f(d.get("son_sn"), peak + 1, info["duration"], min(info["duration"], peak + 12))
    n = int(info["duration"] * HZ)
    pl = plan(words, peak, ctx, end, dead_mask(n, words, env, mot, (peak - 2, peak + 2)), info["duration"], prefer, scene_cuts(mot))
    if pl is None:
        raise Skip("zirvenin iki yanında yeterli kesintisiz görüntü yok")
    prog.set("kurgu hazırlanıyor", 74)
    cam = facecam(v, info, (pl["span"][0], pl["span"][1]))
    layout = "fill" if info["width"] < info["height"] else "cam" if cam else "kare"
    view = {"cx": float(np.clip(an_ara._f(d.get("odak_x"), 0, 1, 0.5), 0.33, 0.67)), **({"cam": cam} if cam else {})}
    if cam:                                               # oyun penceresi yayinci kamerasini ikinci kez gostermesin
        gw = min(info["width"], info["height"] * edit.OW / (edit.OH - edit.CAM_H)) / info["width"]
        c0, c1 = cam[0] / info["width"], (cam[0] + cam[2]) / info["width"]
        lo, hi = gw / 2, 1 - gw / 2
        if c0 + c1 < 1:
            lo = min(hi, max(lo, c1 - 0.04 + gw / 2))
        else:
            hi = max(lo, min(hi, c0 + 0.04 - gw / 2))
        view["cx"] = float(np.clip(view["cx"], lo, hi))
    secret = an_ara._clean(d.get("gizli"), 60)
    if not all(no_spoil(d.get(k), secret, sub, 80, 14) for k in ("kanca", "baglam", "baslik")):
        again = rewrite(v, pl["span"][0], peak, secret, sub, lang)
        for k in ("kanca", "baglam", "baslik"):
            if not no_spoil(d.get(k), secret, sub, 80, 14) and again.get(k):
                d[k] = again[k]
    hook = no_spoil(d.get("kanca"), secret, sub) or ("Sonunu bekle…" if lang == "tr" else "Wait for it…")
    ctx_t = no_spoil(d.get("baglam"), secret, sub) or f"{m['channel'][:28]} · {sub['name']}"
    neutral = ("Bir saniye… sonunu bekle" if lang == "tr" else "Hold on… wait for it", f"{m['channel'][:28]} · {sub['name']}")
    h_end = round(min(3.0, pl["pre"] * 0.5), 2)
    c_end = round(min(h_end + 4.5, pl["pre"] - 0.6), 2)
    title = no_spoil(d.get("baslik"), secret, sub, 70, 14) or f"{sub['name']}: {hook.rstrip('…. ')}"
    if not konu_uyum.match(sub, title):
        title = f"{sub['name']}: {title}"
    name = re.sub(r"[^A-Za-z0-9]+", "_", konu_uyum.norm(title))[:48].strip("_") or "short"
    out = folder / f"short_{name}.mp4"

    def render() -> dict:
        texts = [(0.0, h_end, hook)] + ([(h_end, c_end, ctx_t)] if ctx_t and c_end - h_end >= 1.2 else [])
        mom = {"words": mask(words), "s": pl["span"][0], "e": pl["span"][1], "keeps": pl["keeps"], "texts": texts, "view": view}
        return edit.render_moment(v, info, mom, out, edit.EditOptions(layout=layout, zoom=False, captions=bool(words), show_title=False, lang=tr.get("language") or "en"),
                                  lambda f: prog.set("video oluşturuluyor", 75 + 15 * f), prog.check)
    rep = render()
    look = second_look(out, sub, f"açılış: {hook} / bağlam: {ctx_t} / başlık: {title}")
    if look and (look.get("yazi_uygun") is False or look.get("acilis_bozdu")) and hook != neutral[0]:      # yazi yanlis/anlamsiz/ele veriyor: notr yaziyla yeniden
        log.info("yazilar degistirildi: %s | %s | %s", hook, ctx_t, title)
        again = rewrite(v, pl["span"][0], peak, secret, sub, lang)
        hook, ctx_t = no_spoil(again.get("kanca"), secret, sub) or neutral[0], no_spoil(again.get("baglam"), secret, sub) or neutral[1]
        title = no_spoil(again.get("baslik"), secret, sub, 70, 14) or f"{sub['name']}: {hook}"
        if not konu_uyum.match(sub, title):
            title = f"{sub['name']}: {title}"
        rep = render()
        look = second_look(out, sub, f"açılış: {hook} / bağlam: {ctx_t}") or look
    prog.set("zirvenin yeri son videoda ölçülüyor", 93)
    ver = verify(out, v, info, peak, pl, layout, view, folder)
    from . import dogrula
    q = dogrula.verify_output(out, max_len=60)
    issues = list(q["sorunlar"])
    if not ver["ok"]:
        issues.append(f"Zirve ortada doğrulanamadı (ses {ver.get('ses_sn')}, kare {ver.get('kare_sn')}, orta {ver['orta']}).")
    warn = []
    off = off_topic(look, sub) and not konu_uyum.same_series(sub, str(d.get("gorulen") or ""))      # ayni kesitin ilk izlemesi konuyu acikca gorduyse tek belirsiz soz videoyu silmez
    if look:
        ver["gemini_sn"] = round(an_ara._f(look.get("zirve_sn"), 0, pl["total"], 0), 1)
        if off_topic(look, sub):
            (issues if off else warn).append(f"Son izlemede başka konu sözü geçti: {an_ara._clean(look.get('baska_konu'), 40)}.")
        if abs(ver["gemini_sn"] - ver["orta"]) > 3:
            warn.append(f"İkinci izlemede en güçlü an {ver['gemini_sn']:.0f}. saniyede algılandı (orta {ver['orta']:.0f}).")
        if look.get("acilis_bozdu"):
            warn.append("Açılış sürprizi önceden ele veriyor olabilir.")
        if look.get("bos_bekleme"):
            warn.append("İkinci izlemede boş bekleme algılandı.")
    else:
        warn.append("Son video ikinci kez izletilemedi (Gemini meşgul).")
    if q["ok"] is False or not ver["ok"] or off:
        log.info("cikti reddedildi: %s | %s | %s", issues, ver, look)
        out.unlink(missing_ok=True)
        raise Skip("; ".join(issues) or "çıktı doğrulanamadı")
    src_t = sec["a"] + peak
    return {"file": str(out), "title": title, "duration": ver["sure"], "peak_out": ver["olculen"], "src_t": round(src_t, 1), "src_stamp": an_ara.mmss(src_t),
            "link": an_ara.link(m["vid"], src_t) if not m.get("path") else "", "layout": rep["layout"], "hook": hook, "context": ctx_t, "verify": ver, "peak_how": how,
            "text_end": c_end if ctx_t and c_end - h_end >= 1.2 else h_end, "secret": secret, "raw": {k: d.get(k) for k in ("zirve_sn", "baglam_sn", "son_sn", "kanca", "baglam", "baslik", "gorulen")}, "warn": warn, "issues": issues, "ranges": [[round(sec["a"] + a, 2), round(sec["a"] + b, 2)] for a, b in pl["keeps"]], "removed": pl["removed"], "jump": pl["jump"],
            "entry": sec["entry"], "speech": tr.get("language") or "", "music": d.get("muzik", ""), "words": len(words)}


# ---------------------------------------------------------------- ana akis

def run(pid: str, topic: str, prog: common.Progress, tell: Callable[[str], None], out_root: Path) -> dict:
    """{'ok': bool, 'message': str, 'short': {...}|None, 'research': {...}}"""
    import proje
    d = proje.get(pid)
    sub = konu_uyum.subject(topic)
    if not sub["words"]:
        return {"ok": False, "message": f"Kanalın konusunu ({topic}) arama yapılacak kadar belirgin bulamadım. Konuyu kısa söyler misin, örneğin 'GTA 6'?", "short": None, "research": {}}
    lang = language(d)
    prog.set(f"{sub['name']} için bugünün araştırması başlıyor", 2)
    hist = history(pid)
    led, gone = ledger_gate(pid, sub)
    used_ = used(pid)
    ck = checkpoint(pid, sub["name"])
    if ck:                                                  # yarim kalan/yeniden istenen gunun isi: dogrulanmis arastirma yeniden kullanilir
        prog.set(f"{sub['name']}: bugünkü araştırmayı yeniden kullanıyorum ({len(ck['moments'])} an)", 40)
        sc = ck["scan"]
    blocks = [e for e in kaynak.load() if e.get("upload_block") and e.get("page")]
    blocked = {e["page"][-11:]: e["upload_block"] for e in blocks if not e.get("section")}

    def bonus(m: dict) -> float:
        b = 0.0
        if hist["enough"] and m["tur"] in hist["kinds"]:
            b += 5
        if (m["lang"] and m["lang"][:2] not in ("en", "tr", lang)) or re.search(r"[\u0400-\u04ff\u0600-\u06ff\u0900-\u0dff\u3040-\u9fff\uac00-\ud7af]", m["title"]):      # izleyicinin anlamayacagi dil
            b -= 12
        return b
    if ck:
        ms = [m for m in ck["moments"] if not an_ara.taken(m, used_)]
    else:
        sc = an_ara.scan(sub, prog, lang)
        for v in sc["videos"]:
            if v["id"] in blocked:
                v["usable"], v["doubt"] = False, blocked[v["id"]]
        ms = an_ara.compare(sc["videos"], sub, prog, used_, bonus)
        ms += own_moments([e for e in led if e.get("kind") == "user"], sub, prog, used_)
        if ms:
            save_checkpoint(pid, sub["name"], sc, ms)
    for m in ms:                                           # kesit engeli yalniz o kesit icindir (video butunu degil)
        b = next((e for e in blocks if e.get("section") and e["page"].endswith("=" + m["vid"]) and e["section"][0] <= m["t"] <= e["section"][1]), None)
        if b:
            m["usable"], m["doubt"] = False, b["upload_block"]
        elif m["vid"] in blocked:
            m["usable"], m["doubt"] = False, blocked[m["vid"]]
    ms.sort(key=lambda m: -m["score"])
    research = {"v": 1, "date": an_ara.today(), "channel_id": pid, "topic": sub["name"], "queries": sc["queries"], "found": sc["found"], "read": len(sc["videos"]),
                "eliminated": sc["eliminated"][:60], "eliminated_files": gone, "history": hist["note"], "moments": ms[:20], "tried": []}
    refs = [_ref(v) for v in sorted(sc["videos"], key=lambda v: -(v["views"] or 0))[:16]]
    research["refs"] = refs
    if not ms:
        why = "Gemini videoları şu an izleyemedi (yoğunluk ya da kota)" if sc["videos"] else "YouTube araması sonuç vermedi"
        return {"ok": False, "message": f"{sub['name']} için {len(sc['videos'])} video buldum ama içlerindeki anları karşılaştıramadım: {why}. Video üretmedim; biraz sonra yeniden dene.",
                "short": None, "research": research}
    best = ms[0]
    cand = [m for m in ms if m["usable"] and m["guc"] >= 60]

    def say(m: dict) -> str:
        return f"'{m['title'][:70]}' videosunun {m['stamp']}'{_ek(m['stamp'])} an iyi bir aday, çünkü {(m['neden'] or m['olay']).rstrip('.')} ({an_ara.evidence(m)})."
    prog.set("en güçlü an yeniden izleniyor", 56)
    confirm(best, sub)
    miss = missing(sub, best)
    if not cand:
        return {"ok": False, "message": f"En iyi referans: {say(best)} Ama görüntüsü kullanılamıyor: {best['doubt']}. {miss} Alakasız video üretmedim. {best['link']}",
                "short": None, "research": research}
    intro = "" if best["usable"] else f"En güçlü referans: {say(best)} Görüntüsü kurguya uygun değil: {best['doubt']}. Aynı konudaki kullanılabilir adaya geçiyorum. "
    folder = out_root / f"{dt.datetime.now().strftime('%Y-%m-%d_%H-%M')} - {sub['name']} - Günün videosu"
    prefer = float(hist.get("secs") or 0) if hist["enough"] else 0.0
    for m in cand[:6]:
        prog.check()
        confirm(m, sub)
        tell((f"Önceki adayı bıraktım: {research['tried'][-1]['why']}. Onun yerine: " if research["tried"] else intro) + say(m) + " Tek videoyu bu andan kurguluyorum.")
        folder.mkdir(parents=True, exist_ok=True)
        try:
            b = build(m, sub, lang, folder, prog, prefer if 12 <= prefer <= 40 else 0.0)
        except common.Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            why = str(exc) if isinstance(exc, Skip) else f"{type(exc).__name__}: {str(exc)[:120]}"
            log.info("aday olmadi (%s %s): %s", m["vid"], m["stamp"], why)
            research["tried"].append({"title": m["title"], "stamp": m["stamp"], "link": m["link"], "why": why})
            continue
        short = card(m, b, sub, best)
        research["tried"].append({"title": m["title"], "stamp": m["stamp"], "link": m["link"], "why": "SEÇİLDİ"})
        log_ = done(pid)
        log_.append({"date": an_ara.today(), "vid": m["vid"], "title": m["title"], "a": b["ranges"][0][0], "b": b["ranges"][-1][1], "t": b["src_t"], "file": b["file"]})
        proje._wr(_log_file(pid), log_[-200:])
        _notes(folder, short, research, b)
        return {"ok": True, "message": f"Günün videosu hazır: {b['title']}. {b['duration']:.0f} saniye; en güçlü an {b['peak_out']:.1f}. saniyede, yani tam ortada. "
                                       f"Kaynak {m['channel']}, {b['src_stamp']}. Shorts Stüdyosu'nda açtım.",
                "short": short, "research": research, "folder": str(folder), "topic": {"label": sub["name"], "query": sub["name"], "topic_id": ""}, "refs": refs}
    try:
        folder.rmdir()
    except OSError:
        pass
    last = "; ".join(f"{x['title'][:40]} {x['stamp']}: {x['why']}" for x in research["tried"][:3])
    return {"ok": False, "message": f"En iyi referans: {say(best)} Kullanılabilir adaylar kurguya uymadı ({last}). {miss} Alakasız video üretmedim.", "short": None, "research": research}


CK_TTL = 6 * 3600          # sn: ayni gunun arastirmasi bu sure icinde yeniden kullanilir


def _ck_file(pid: str) -> Path:
    import proje
    return proje.sub(pid, "arastirma") / "gunluk_ara.json"


def save_checkpoint(pid: str, topic: str, sc: dict, ms: list) -> None:
    import proje
    try:
        keep = {k: sc[k] for k in ("eliminated", "queries", "found")}
        keep["videos"] = [{k: v[k] for k in ("id", "title", "channel", "url", "views", "vpd", "is_short", "duration", "access", "access_note", "date", "doubt", "usable")
                           if k in v} for v in sc["videos"]]
        proje._wr(_ck_file(pid), {"v": 1, "t": time.time(), "date": an_ara.today(), "topic": topic, "scan": keep, "moments": ms})
    except Exception:  # noqa: BLE001
        log.exception("arastirma kaydi yazilamadi")


def checkpoint(pid: str, topic: str) -> Optional[dict]:
    import proje
    d = proje._rd(_ck_file(pid), {})
    if d.get("v") != 1 or d.get("topic") != topic or d.get("date") != an_ara.today() or time.time() - float(d.get("t") or 0) > CK_TTL or not d.get("moments"):
        return None
    return d


def _ek(stamp: str) -> str:
    """12:34'ündeki / 1:05'indeki: okunan son sayiya gore ek."""
    last = stamp[-1] if stamp[-1] != "0" else stamp[-2:]
    return {"1": "indeki", "2": "sindeki", "3": "ündeki", "4": "ündeki", "5": "indeki", "6": "sındaki", "7": "sindeki", "8": "indeki", "9": "undaki", "00": "ındaki", "10": "undaki",
            "20": "sindeki", "30": "undaki", "40": "ındaki", "50": "sindeki"}.get(last, "indeki")


CONFIRM = {"olay": {"type": "STRING", "description": "bu birkaç saniyede gerçekten ne oluyor, Türkçe, en çok 20 kelime"},
           "neden": {"type": "STRING", "description": "izleyici için neden ilginç, Türkçe, küçük harfle başlayan tek cümle, en çok 18 kelime; yalnız görülen/duyulan"}}


def confirm(m: dict, sub: dict) -> None:
    """Soylenmeden once anin cevresi (±9 sn) yeniden izlenir; aciklama YALNIZ bu dar kesitte gorulenden yazilir (hizli model uzun kesitte olay karistirabiliyor)."""
    if m.get("path") or m.get("confirmed"):
        return
    a, b = max(0.0, m["t"] - 9), min(m["duration"], m["t"] + 9)
    r = izle.watch_url(m["vid"], a, b, f"Konu {sub['name']}. Bu kısa kesiti izle (görüntü ve ses); ortasında (yaklaşık {m['t'] - a:.0f}. saniye) en güçlü an var. Ne oluyor?", CONFIRM)
    if r and r.get("olay"):
        m.update(olay=an_ara._clean(r["olay"], 220), neden=an_ara._clean(r.get("neden"), 170) or m["neden"], confirmed=True)


def missing(sub: dict, best: dict) -> str:
    return (f"Eksik olan: bu tür bir an ({best['olay'][:90] or best['tur']}) için hakkı sende olan {sub['name']} kaydı, yani kendi oynayışın/ekran kaydın "
            "ya da sahibinin izin verdiği görüntü.")


def _ref(v: dict) -> dict:
    return {**{k: v.get(k) for k in ("title", "channel", "url", "date", "views", "vpd", "is_short", "duration", "access", "access_note")},
            "tier": "toplam izlenme videoya aittir, ana değil", "access": "CC BY: kullanılabilir" if v["usable"] else v.get("access"),
            "access_note": v["doubt"] or v.get("access_note", "")}


def card(m: dict, b: dict, sub: dict, best: dict) -> dict:
    """Studio karti (bes_shorts.json bicimi) + gunluk alanlari."""
    e = b["entry"]
    s = {"n": 1, "template": "gunluk", "ad": "Günün videosu (zirve ortada)", "title": b["title"], "file": b["file"], "duration": round(b["duration"], 1),
         "reason": f"{m['stamp']}: {m['neden'] or m['olay']} ({an_ara.evidence(m)})", "opening_2s": f"\"{b['hook']}\"" + (f", sonra \"{b['context']}\"" if b["context"] else ""),
         "result": m["olay"], "potential": {"seviye": "yüksek" if m["score"] >= 75 else "orta" if m["score"] >= 55 else "düşük", "neden": f"an puanı {m['score']:.0f}/100; tahmindir"},
         "rights_note": "", "sources": [{"title": m["title"], "url": b["link"], "license": e.get("license", ""), "attribution": e.get("attribution", ""), "kind": e.get("kind", ""), "path": e["path"]}],
         "ranges": [{"clip": i, "role": "zirve" if x[0] <= b["src_t"] < x[1] else "oncesi" if x[1] <= b["src_t"] else "sonrasi", "s": x[0], "e": x[1], "layout": b["layout"]}
                    for i, x in enumerate(b["ranges"], 1)],
         "gunluk": {"link": b["link"], "stamp": b["src_stamp"], "src_t": b["src_t"], "peak_out": b["peak_out"], "mid": b["verify"]["orta"], "verify": b["verify"], "channel": m["channel"], "text_end": b.get("text_end", 0.0),
                    "best_ref": {"title": best["title"], "stamp": best["stamp"], "link": best["link"], "why": best["doubt"]} if best is not m else None},
         "qc": {"ok": True, "sorunlar": b["issues"], "uyarilar": b["warn"], "olcumler": b["verify"]}}
    kapak.enrich(s, ["".join(sub["name"].split())])
    return s


def _notes(folder: Path, s: dict, research: dict, b: dict) -> None:
    from . import bul
    g = s["gunluk"]
    src = s["sources"][0]
    L = [f"GÜNÜN VİDEOSU — {s['title']}", f"Kaynak: {src['title']} — {g['channel']} — {src['license']}", f"Bağlantı: {g['link'] or src['path']}  (an: {g['stamp']})",
         f"Çıktı: {s['duration']} sn; en güçlü an {g['peak_out']:.2f}. saniyede (orta {g['mid']:.2f}; ses eşleşmesi {g['verify'].get('ses_sn')}, kare eşleşmesi {g['verify'].get('kare_sn')})",
         f"Neden bu an: {s['reason']}", "Kullanılan kaynak aralıkları: " + ", ".join(f"{x[0]:.1f}-{x[1]:.1f}" for x in b["ranges"]), "",
         "KAYNAK VE ATIF", src["attribution"] or "Kendi kaydın.", *(["", bul.RISK_NOTE] if src["attribution"] else []), "",
         f"Araştırma: {research['read']} video okundu ({len(research['queries'])} sorgu); kanal geçmişi: {research['history']}.", "Hiçbir şey otomatik yüklenmedi."]
    (folder / "kaynaklar.txt").write_text("\n".join(L), encoding="utf-8")
    (folder / "gunluk.json").write_text(json.dumps({"short": s, "research": research, "izleme": b["raw"], "gizli": b["secret"], "zirve": b["peak_how"]}, ensure_ascii=False, indent=1), encoding="utf-8")
