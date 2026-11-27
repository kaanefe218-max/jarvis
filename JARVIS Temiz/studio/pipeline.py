"""AI Shorts Studio is akisi ve durum yoneticisi.

analyze(): kaynak (dosya/YouTube) -> konusma tanima -> ses/goruntu sinyalleri -> puanlama -> ust veri
render()  : secilen anlar -> kurgu -> Masaustu\\shorts\\<tarih> - <video>\\short*.mp4 + ozet.txt
Studio    : tek is calistiran, arayuz ve sesli komutlarin paylastigi durum yoneticisi (thread).
Yayinlama otomatik degildir: hicbir sey yuklenmez; kullanici onayi olmadan paylasima gitmez.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from . import asr, common, edit, meta, scoring, signals

log = logging.getLogger("jarvis.studio.pipeline")

_YT = re.compile(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", re.I)


@dataclass
class Settings:
    count: int = 5
    min_len: float = 25.0
    max_len: float = 55.0
    llm_mode: str = "auto"          # auto (Gemini) | off
    layout: str = "auto"
    caption_style: str = "vurgu"
    captions: bool = True
    zoom: bool = False              # otomatik zoom varsayilan KAPALI (nabiz gibi yakinlas-uzaklas rahatsiz ediyordu)
    remove_silence: bool = True
    show_title: bool = True
    language: str = ""              # "" = otomatik


def desktop_dir() -> Path:
    home = Path.home()
    cands = []
    od = os.environ.get("OneDrive")
    if od:
        cands += [Path(od) / "Masaüstü", Path(od) / "Desktop"]
    cands += [home / "Desktop", home / "Masaüstü", home / "OneDrive" / "Masaüstü", home / "OneDrive" / "Desktop"]
    return next((p for p in cands if p.is_dir()), home)


def out_root() -> Path:
    """Cikti kok klasoru: is bir kanal projesine bagliysa o projenin uretim klasoru, degilse Masaustu\\shorts."""
    import proje
    b = proje.output_root()
    if b is not None:
        return b
    r = desktop_dir() / "shorts"
    r.mkdir(parents=True, exist_ok=True)
    return r


def safe_name(s: str, n: int = 40) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s).strip(" .")
    return (re.sub(r"\s+", " ", s)[:n] or "video").strip(" .")


# ---------------------------------------------------------------- kaynak

def resolve_source(src: str, progress: Optional[common.Progress] = None) -> Path:
    """Yerel dosya yolu ya da YouTube linki -> yerel dosya (link ise onbellege indirilir)."""
    src = (src or "").strip().strip('"')
    if _YT.match(src):
        import yt_dlp

        ff = common.find_ffmpeg()
        import proje
        dl = proje.sub(proje.job_pid(), "kaynaklar") if proje.job_pid() else common.CACHE_DIR / "downloads"
        dl.mkdir(parents=True, exist_ok=True)
        if progress:
            progress.set("YouTube videosu indiriliyor", 1)

        def hook(d: dict) -> None:
            if progress and d.get("status") == "downloading" and d.get("total_bytes"):
                progress.set("YouTube videosu indiriliyor", 1 + 4 * d["downloaded_bytes"] / d["total_bytes"])

        opts = {"format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b[height<=1080]/b",
                "merge_output_format": "mp4", "outtmpl": str(dl / "%(id)s.%(ext)s"), "quiet": True,
                "no_warnings": True, "noplaylist": True, "retries": 3, "ffmpeg_location": ff,
                "progress_hooks": [hook]}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(src, download=True)
            path = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
        if not path.is_file():
            raise RuntimeError("Video indirilemedi.")
        return path
    p = Path(src)
    if not p.is_absolute() or not p.exists():
        for base in (desktop_dir(), Path.home() / "Downloads", Path.home() / "Videos"):
            if (base / src).exists():
                p = base / src
                break
    if not p.is_file() or p.suffix.lower() not in common.VIDEO_EXT:
        raise RuntimeError("Video dosyasını bulamadım: " + src)
    return p


# ---------------------------------------------------------------- analiz

def analyze(src: str, st: Settings, progress: Optional[common.Progress] = None) -> dict:
    progress = progress or common.Progress()
    progress.set("kaynak hazırlanıyor", 0)
    video = resolve_source(src, progress)
    ff = common.find_ffmpeg()
    info = common.probe(ff, video)
    if info["duration"] > 4 * 3600:
        raise RuntimeError("Video 4 saatten uzun; daha kısa bir kayıt dene.")
    key = common.video_key(video)
    res = asr.transcribe(video, key, progress, language=st.language or None)
    asr.release_model()                         # GPU belleğini sonraki aşamalar için bırak
    progress.set("ses ve görüntü analizi", 36)
    sig = signals.analyze(video, key, info, progress)
    found = scoring.find_moments(res, sig, info["duration"], st.count, st.min_len, st.max_len, st.llm_mode, progress)
    lang = found["language"]
    moments = found["moments"]
    for i, m in enumerate(moments, 1):
        m["id"] = i
        meta.fill_meta(m, lang)
        m.pop("cid", None)
    analysis = {"v": 1, "video": str(video), "name": video.stem, "info": info, "key": key, "language": lang,
                "llm_used": found["llm_used"], "curve": found["curve"], "n_candidates": found["n_candidates"],
                "moments": moments, "settings": asdict(st), "created": time.time()}
    common.cache_save(key, "analysis.json", analysis)
    progress.set("analiz tamam", 100)
    return analysis


# ---------------------------------------------------------------- kurgu

def make_opts(st: Settings, m: dict, lang: str) -> edit.EditOptions:
    return edit.EditOptions(layout=st.layout, zoom=st.zoom, captions=st.captions, caption_style=st.caption_style,
                            remove_silence=st.remove_silence, show_title=st.show_title, title=m.get("title", ""),
                            lang=lang)


def render_one(analysis: dict, m: dict, out: Path, st: Settings, progress: Optional[common.Progress] = None,
               on_frac: Optional[Callable[[float], None]] = None) -> dict:
    video = Path(analysis["video"])
    check = progress.check if progress else (lambda: None)
    rep = edit.render_moment(video, analysis["info"], m, out, make_opts(st, m, analysis["language"]), on_frac, check)
    out_words = rep.pop("out_words", [])
    loud = meta.measure_loudness(common.find_ffmpeg(), out)
    q = meta.quality_report(m, rep, loud)
    check_out = {"ok": True, "sorunlar": [], "bilgi": {}}
    try:        # cikti dogrulamasi bilgilendiricidir: hicbir zaman render'i bozmaz
        from . import dogrula
        check_out = dogrula.verify_output(out, common.find_ffmpeg(), max_len=float(getattr(st, "max_len", 60) or 60))
        q["sorunlar"] = list(dict.fromkeys([*q.get("sorunlar", []), *check_out["sorunlar"]]))
    except Exception:  # noqa: BLE001
        log.exception("cikti dogrulamasi calismadi")
    return {"id": m["id"], "file": str(out), "report": rep, "quality": q, "title": m["title"], "desc": m["desc"],
            "hashtags": m["hashtags"], "score": m["score"], "s": m["s"], "e": m["e"], "dogrulama": check_out}


def write_summary(folder: Path, analysis: dict, results: list[dict]) -> Path:
    L = [f"AI SHORTS STUDIO ÖZETİ — {analysis['name']}",
         f"Kaynak: {analysis['video']}",
         f"Analiz: {analysis['n_candidates']} aday bölüm değerlendirildi; puanlama: {analysis['llm_used']} + sezgisel.",
         "Puanlar (0-100) yalnızca bu videodaki klipleri karşılaştırır; izlenme/viral olma garantisi değildir.",
         "Yayınlamadan önce kaynak videonun telif/izin durumunu kontrol et. JARVIS hiçbir şeyi otomatik yüklemez.", ""]
    for r in results:
        q = r["quality"]
        L += [f"=== SHORTS {r['id']}: {r['title']}  (puan {r['score']}, başlangıç kalitesi {q['baslangic_kalitesi']})",
              f"Dosya: {Path(r['file']).name}  |  Kaynaktan: {r['s']:.0f}-{r['e']:.0f}. sn  |  Süre: {r['report']['duration']} sn  "
              f"|  Kadraj: {r['report']['layout']}  |  Sessizlik kırpma: {r['report']['removed_silence']} sn",
              f"Açıklama: {r['desc']}", "Hashtag: " + " ".join(r["hashtags"])]
        if q["sorunlar"]:
            L += ["Sorunlar: " + " | ".join(q["sorunlar"])]
        if q["oneriler"]:
            L += ["Öneriler: " + " | ".join(q["oneriler"])]
        L.append("")
    p = folder / "ozet.txt"
    p.write_text("\n".join(L), encoding="utf-8")
    return p


def render(analysis: dict, ids: Optional[list[int]], st: Settings, progress: Optional[common.Progress] = None,
           folder: Optional[Path] = None) -> dict:
    progress = progress or common.Progress()
    moms = [m for m in analysis["moments"] if (not ids or m["id"] in ids)]
    if not moms:
        raise RuntimeError("Hazırlanacak bölüm yok.")
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = folder or (out_root() / f"{stamp} - {safe_name(analysis['name'])}")
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    for k, m in enumerate(moms):
        base = 100 * k / len(moms)
        progress.set(f"Shorts {k + 1}/{len(moms)} hazırlanıyor", base)
        out = folder / f"short{m['id']}_{safe_name(m['title'], 30)}.mp4"
        r = render_one(analysis, m, out, st, progress,
                       lambda f, k=k: progress.set(f"Shorts {k + 1}/{len(moms)} hazırlanıyor",
                                                   100 * (k + f) / len(moms)))
        for old in folder.glob(f"short{m['id']}_*.mp4"):      # ayni bolumun eski (baska adli) surumu
            if old != out:
                try:
                    old.unlink()
                except OSError:
                    pass
        (folder / f"short{m['id']}.json").write_text(json.dumps(
            {**r, "text": m["text"], "kind": m.get("kind", ""), "reason": m.get("reason", "")},
            ensure_ascii=False, indent=1), encoding="utf-8")
        results.append(r)
    summ = write_summary(folder, analysis, results)
    progress.set("hazır", 100)
    return {"folder": str(folder), "results": results, "summary": str(summ)}


# ---------------------------------------------------------------- durum yoneticisi

class _PerProject:
    """Kanal projesine ait durum alani. Is parcaciginda isin baslangicindaki projeye, arayuzde aktif projeye yazilir/okunur:
    is surerken kanal degisse bile cikti yanlis projeye dusmez."""

    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, _owner, name):
        self.name = name

    def __get__(self, obj, _cls=None):
        if obj is None:
            return self
        d = obj._state()
        if self.name not in d:
            d[self.name] = self.default() if callable(self.default) else self.default
        return d[self.name]

    def __set__(self, obj, v):
        obj._state()[self.name] = v

    def __delete__(self, obj):
        obj._state().pop(self.name, None)


class Studio:
    """Arayuz ve sesli komutlarin ortak kullandigi, tek is calistiran yonetici."""

    video, analysis, folder = _PerProject(), _PerProject(), _PerProject()
    results = _PerProject(list)
    ranalysis, rfolder = _PerProject(), _PerProject()
    rresults, rfound, rfound_notes = _PerProject(list), _PerProject(list), _PerProject(list)
    byt, bes_result, bes_sel = _PerProject(), _PerProject(), _PerProject(0)

    def _state(self) -> dict:
        import proje
        b = getattr(proje._tl, "cid", None)
        return self._states.setdefault(self.pid if b is None else b, {})

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._states: dict[str, dict] = {}
        self.pid = ""                # arayuzde gosterilen kanal projesi ('' = proje yok)
        self.settings = Settings()
        self.busy = False
        self.stage = ""
        self.pct = 0.0
        self.message = ""
        self.error = ""
        self.progress: Optional[common.Progress] = None
        self.notifier: Optional[Callable[[str], None]] = None   # JARVIS'e (ve sesle) haber verir
        self.version = 0     # arayuz degisiklik algilar
        self.ui_mode = ""    # arayuzden istenen mod ("bes"): pencere bir kez uygular
        self.opener: Optional[Callable[[], None]] = None        # Studio penceresini acar (voice baglar)
        # restorasyon / ASMR modu (konusmasiz kaynaklar; yerel analiz) -- bkz. restorasyon.py
        from .restorasyon import RestoreSettings
        self.rsettings = RestoreSettings()

    # -- kanal projesi
    def project_changed(self, cid: str) -> None:
        """Aktif kanal degisti: o projenin kayitli taslak grubu ve arastirmasi gosterilir (suren is etkilenmez)."""
        import proje
        with self.lock:
            self.pid = cid
            if cid and cid not in self._states:
                st: dict = {}
                try:
                    g = proje.group(cid)
                    if g:
                        st["bes_result"] = {"unavailable": [], "moments": [], "refs": [], **g}
                    r = proje._rd(proje.folder(cid) / "arastirma" / "son.json", {})
                    if r.get("topic"):
                        st["byt"] = r
                    elif g:
                        st["byt"] = {"topic": g.get("topic") or {"label": "", "query": ""}, "refs": g.get("refs") or [], "vocab": [], "count": 5}
                except Exception:  # noqa: BLE001
                    log.exception("proje durumu okunamadi")
                self._states[cid] = st
        self._bump()

    def restore_project(self) -> None:
        """Acilista: aktif proje ve kayitli taslaklar geri gelir."""
        import proje
        cid = proje.active()
        if cid and cid != self.pid:
            self.project_changed(cid)

    # -- yardimcilar
    def _out_folder(self) -> str:
        """Son işin çıktı klasörü (Neural kalite kapısı yalnız bu iş başladıktan sonra yazılan videoları denetler)."""
        try:
            return str(self.folder or (self.bes_result or {}).get("folder") or "")
        except Exception:  # noqa: BLE001
            return ""

    def _bump(self) -> None:
        self.version += 1

    def notify(self, text: str) -> None:
        log.info("studio: %s", text)
        if self.notifier:
            try:
                self.notifier(text)
            except Exception:  # noqa: BLE001
                pass

    def _on_progress(self, stage: str, pct: float) -> None:
        self.stage, self.pct = stage, pct
        self._bump()

    def _run(self, fn: Callable[[common.Progress], str], what: str, detail: str = "") -> str:
        """Is, BASLADIGI andaki aktif kanal projesine baglanir (bitene kadar degismez)."""
        import proje
        with self.lock:
            if self.busy:
                return f"Şu an bir Studio işi sürüyor ({self.stage}). Bitince yenisine geçerim."
            try:
                pid = proje.active()
                if pid != self.pid and (pid or self.pid):
                    self.project_changed(pid)
                jid = proje.job_start(pid, what, detail) if pid else ""
            except Exception:  # noqa: BLE001
                log.exception("is projeye baglanamadi")
                return "Bu işi bir kanal projesine bağlayamadım; başlatmadım."
            self.busy, self.error, self.message = True, "", ""
            last = {"t": 0.0}
            times = {"_t": time.monotonic(), "_p": "başlangıç"}         # asama sureleri (sn): olcum ve 'nerede kaldin' icin
            token = f"studio-{time.time_ns()}"
            t_start = time.time()
            _tell(token, "start", what=what, detail=detail)

            def on_progress(stage: str, pct: float) -> None:
                self._on_progress(stage, pct)
                ph, now = phase(stage), time.monotonic()
                if ph != times["_p"]:
                    times[times["_p"]] = round(times.get(times["_p"], 0) + now - times["_t"], 1)
                    times["_p"], times["_t"] = ph, now
                    _tell(token, "phase", phase=ph, stage=stage, pct=pct)
                else:
                    _tell(token, "progress", stage=stage, pct=pct)
                if jid and (time.monotonic() - last["t"] > 5 or ph != times.get("_kayit")):      # yarim kalirsa nerede kaldigi bilinsin
                    last["t"], times["_kayit"] = time.monotonic(), ph
                    proje.job_set(pid, jid, stage=f"{stage} (%{pct:.0f})", phase=ph)
            self.progress = common.Progress(on_progress)
            prog = self.progress
        self._bump()

        def end(state: str) -> None:
            times[times["_p"]] = round(times.get(times["_p"], 0) + time.monotonic() - times["_t"], 1)
            _tell(token, "end", state=state, message=self.message, folder=self._out_folder(), since=t_start)
            if jid:
                try:
                    proje.job_set(pid, jid, state=state, end=time.strftime("%Y-%m-%d %H:%M"), message=self.message[:300],
                                  sureler={k: v for k, v in times.items() if not k.startswith("_")})
                except Exception:  # noqa: BLE001
                    log.exception("is kaydi yazilamadi")

        def say(msg: str) -> None:
            try:
                other = pid and proje.active() != pid
            except Exception:  # noqa: BLE001
                other = False
            self.notify(f"{proje.title(pid)} kanalı için: {msg}" if other else msg)

        def work() -> None:
            try:    # dusuk oncelik: JARVIS'in mikrofon/ses dongusu her zaman once calissin
                import ctypes
                ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), -1)
            except Exception:  # noqa: BLE001
                pass
            try:
                with proje.bound(pid):
                    msg = fn(prog)
                self.message = msg
                self.stage, self.pct = "hazır", 100
                end("bitti")
                say(msg)
            except common.Cancelled:
                self.message = f"{what} iptal edildi."
                self.stage = "iptal edildi"
                end("iptal edildi")
            except Exception as exc:  # noqa: BLE001
                log.exception("studio isi basarisiz")
                self.error = str(exc)
                self.message = f"{what} başarısız: {exc}"
                self.stage = "hata"
                end("hata")
                say(self.message)
            finally:
                self.busy = False
                self._bump()

        threading.Thread(target=work, daemon=True, name="studio-job").start()
        return ""

    # -- genel arayuz
    def load_cached(self, src: str) -> bool:
        """Daha once analiz edilmis videoyu onbellekten yukle (tekrar analiz gerektirmez)."""
        try:
            p = resolve_source(src) if not _YT.match(src) else None
            if p is None:
                return False
            a = common.cache_load(common.video_key(p), "analysis.json")
            if a and a.get("v") == 1:
                with self.lock:
                    self.video, self.analysis, self.results = str(p), a, []
                self._bump()
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def analyze_async(self, src: Optional[str] = None, **opts) -> str:
        src = src or self.video
        if not src:
            return "Önce bir video seç ya da YouTube linkini ver."
        st = Settings(**{**asdict(self.settings), **{k: v for k, v in opts.items() if v is not None}})
        self.settings = st

        def job(prog: common.Progress) -> str:
            a = analyze(src, st, prog)
            with self.lock:
                self.video, self.analysis, self.results, self.folder = a["video"], a, [], None
            top = a["moments"][:3]
            tail = "; ".join(f"{m['s'] // 60:.0f}:{m['s'] % 60:02.0f} ({m['score']} puan)" for m in top)
            return (f"Analiz bitti: {len(a['moments'])} önemli an buldum. En güçlüleri {tail}. "
                    "Studio penceresinden seçip Shorts hazırlayabilirsin.")
        r = self._run(job, "Analiz")
        return r or "Videoyu analiz etmeye başladım. Uzun videolarda birkaç dakika sürebilir; bitince haber veririm."

    def render_async(self, ids: Optional[list[int]] = None, **opts) -> str:
        if not self.analysis:
            return "Önce videoyu analiz etmem gerekiyor."
        st = Settings(**{**asdict(self.settings), **{k: v for k, v in opts.items() if v is not None}})
        self.settings = st

        def job(prog: common.Progress) -> str:
            # ayni klipler yeniden yapiliyorsa (ornegin altyazi stili degisti) ayni klasorun ustune yaz
            have = {r["id"] for r in self.results}
            reuse = Path(self.folder) if (self.folder and ids and set(ids) <= have and Path(self.folder).is_dir()) else None
            res = render(self.analysis, ids, st, prog, reuse)  # type: ignore[arg-type]
            with self.lock:
                self.results, self.folder = res["results"], res["folder"]
            return (f"{len(res['results'])} Shorts videosu hazır. Masaüstündeki shorts klasöründe; "
                    "ozet.txt dosyasında başlık, açıklama ve hashtagler var.")
        r = self._run(job, "Shorts hazırlama")
        return r or "Shorts videolarını hazırlamaya başladım; bitince haber veririm."

    def make_async(self, src: Optional[str] = None, count: Optional[int] = None, **opts) -> str:
        """Tam otomatik: analiz + secilen tum anlari Shorts'a cevir."""
        src = src or self.video
        if not src:
            return "Önce bir video seç ya da YouTube linkini ver."
        st = Settings(**{**asdict(self.settings), **{k: v for k, v in opts.items() if v is not None}})
        if count:
            st.count = max(1, min(10, int(count)))
        self.settings = st

        def job(prog: common.Progress) -> str:
            a = analyze(src, st, prog)
            with self.lock:
                self.video, self.analysis, self.results = a["video"], a, []
            res = render(a, None, st, prog)
            with self.lock:
                self.results, self.folder = res["results"], res["folder"]
            return (f"{len(res['results'])} Shorts videon hazır: masaüstündeki shorts klasöründe. "
                    "ozet.txt dosyasında başlık, açıklama ve hashtagler var.")
        r = self._run(job, "Shorts hazırlama")
        return r or (f"Videoyu analiz edip en iyi {st.count} Shorts'u hazırlıyorum. "
                     "Uzun videolarda birkaç dakika sürebilir; bitince haber veririm.")

    def rerender_async(self, mid: int, new_text: Optional[str] = None, **opts) -> str:
        """Tek klibi (ornegin duzenlenen altyazi/baslikla) yeniden olusturur; mevcut dosyanin ustune yazar."""
        if not self.analysis:
            return "Önce videoyu analiz etmem gerekiyor."
        m = next((x for x in self.analysis["moments"] if x["id"] == mid), None)
        if m is None:
            return "Böyle bir bölüm yok."
        if new_text is not None and new_text.strip():
            from . import captions
            m["words"] = captions.apply_text_edit(m["words"], new_text)
            m["text"] = " ".join(w["w"] for w in m["words"])
        st = Settings(**{**asdict(self.settings), **{k: v for k, v in opts.items() if v is not None}})
        self.settings = st
        a = self.analysis

        def job(prog: common.Progress) -> str:
            common.cache_save(a["key"], "analysis.json", a)
            prev = next((r for r in self.results if r["id"] == mid), None)
            if prev:
                out = Path(prev["file"])
            else:
                folder = Path(self.folder) if self.folder else out_root() / (
                    dt.datetime.now().strftime("%Y-%m-%d_%H-%M") + " - " + safe_name(a["name"]))
                folder.mkdir(parents=True, exist_ok=True)
                self.folder = str(folder)
                out = folder / f"short{mid}_{safe_name(m['title'], 30)}.mp4"
            prog.set(f"Shorts {mid} yeniden oluşturuluyor", 5)
            r = render_one(a, m, out, st, prog, lambda f: prog.set(f"Shorts {mid} yeniden oluşturuluyor", 5 + 90 * f))
            with self.lock:
                self.results = [x for x in self.results if x["id"] != mid] + [r]
            write_summary(out.parent, a, sorted(self.results, key=lambda x: x["id"]))
            return f"Shorts {mid} güncellendi."
        r = self._run(job, "Yeniden oluşturma")
        return r or f"Shorts {mid} yeniden oluşturuluyor."

    # -- restorasyon / ASMR modu
    def restore_analyze_async(self, src: Optional[str] = None, **opts) -> str:
        """Sahne analizi + kurgu plani (konusma gerekmez, yerel). Render yapmaz; plan onizlemede duzenlenebilir."""
        from . import restorasyon
        src = src or self.video
        if not src:
            return "Önce bir video (ya da önce–sonra için fotoğraflar) seç."
        rs = self._rs(**opts)

        def job(prog: common.Progress) -> str:
            a = restorasyon.analyze(src, rs, prog)
            with self.lock:
                self.ranalysis, self.rresults, self.rfolder = a, [], None
                if a.get("video"):
                    self.video = a["video"]
            p = a["plan"]
            miss = f" Eksik: {p['missing'][0]}" if p.get("missing") else ""
            return f"Kurgu planı hazır: {len(p['clips'])} kesit, {p['total']} sn.{miss}"
        r = self._run(job, "Restorasyon analizi")
        return r or "Videoyu sahnelere ayırıp kurgu planı çıkarıyorum; bitince haber veririm."

    def restore_find_async(self, topic: Optional[str] = None) -> str:
        """Ornek video vermeden: serbest lisansli (Pixabay / YouTube CC BY) restorasyon klibi ARAR. Indirmez."""
        from . import bul
        q = (topic if topic is not None else self.rsettings.topic) or ""

        def job(prog: common.Progress) -> str:
            c, notes = bul.search(q, 8, True, prog)
            with self.lock:
                self.rfound, self.rfound_notes = c, notes
            if not c:
                return "Uygun ücretsiz klip bulamadım. " + " ".join(notes)
            top = "; ".join(f"{i}. {x['title'][:40]} ({x['source']}, {x['duration']:.0f} sn)" for i, x in enumerate(c[:3], 1))
            return (f"{len(c)} serbest lisanslı klip buldum: {top}. İndirmeden önce onayını bekliyorum: "
                    "Studio'da 'seçilenleri indir' de ya da numarasını söyle.")
        r = self._run(job, "Klip arama")
        return r or "Ücretsiz restorasyon klibi arıyorum (indirmeden önce sana soracağım)."

    def restore_fetch_async(self, ids: list[int]) -> str:
        """ONAYLANAN adaylari indirir, her biri icin analiz + kurgu + render + kontrol yapar (klip basina bir Shorts)."""
        from . import bul, restorasyon
        picks = [self.rfound[i - 1] for i in ids if 1 <= i <= len(self.rfound)]
        if not picks:
            return "Önce 'ücretsiz klip bul' ile aday listesini çıkar, sonra numara seç."
        rs = self._rs()

        def job(prog: common.Progress) -> str:
            done = []
            for k, c in enumerate(picks):
                prog.set(f"{k + 1}/{len(picks)} indiriliyor: {c['title'][:30]}", 100 * k / len(picks) + 2)
                p = bul.download(c, common.CACHE_DIR / "bulunan", prog)
                a = restorasyon.analyze(str(p), rs, prog)
                a["name"] = pipeline_safe(c["title"] or p.stem)
                res = restorasyon.render(a, rs, prog, credit=bul.attribution(c))
                with self.lock:
                    self.ranalysis, self.rresults, self.rfolder, self.video = a, res["results"], res["folder"], str(p)
                done.append(res)
            n = sum(len(r["results"]) for r in done)
            bad = sum(1 for r in done for x in r["results"] if not x["qc"]["ok"])
            return f"{len(done)} klipten {n} Shorts hazır (masaüstü/shorts, kaynaklar.txt'de lisans)." + (" Kontrolde sorun çıkan var." if bad else "")
        r = self._run(job, "Klip indirme + Shorts")
        return r or "Onayladığın klipleri indirip Shorts'a çeviriyorum; bitince haber veririm."

    # -- konu sec -> YouTube arastir -> bes Shorts
    def bes_run_async(self, topic_text: str, count: int = 5) -> str:
        """Konuyu cozer, YouTube'da gercek referanslari arar, hakki dogrulanmis kaynaklardan en guclu anlari bulup `count` Shorts uretir."""
        from . import bes, konu, kaynak, yt_ara
        topic = konu.resolve(topic_text)
        count = max(1, min(5, int(count or 5)))
        import proje

        def job(prog: common.Progress) -> str:
            prog.set(f"araştırma başlıyor: {topic['query']}", 3)
            refs, st = yt_ara.search(topic["query"], prog)
            yt_ara.add_transcripts(refs, 4, prog)
            with self.lock:
                self.byt = {"topic": topic, "refs": refs, "vocab": yt_ara.title_vocab(refs), "stats": st, "count": count}
                self.bes_result, self.bes_sel = None, 0
            self._save_research()
            self._bump()
            return self._bes_produce(prog)
        r = self._run(job, "Shorts üretimi", topic["label"])
        who = f"{proje.title(self.pid)} kanalı: " if self.pid else ""
        return r or f"{who}'{topic['label']}' için YouTube'da araştırıp en güçlü anlardan {count} Shorts hazırlıyorum; bitince haber veririm."

    # -- gunun videosu (tek Shorts, zirve ortada)
    def daily_async(self, topic_text: str, intent: str = "yayin") -> str:
        """Aktif kanalin konusunu arastirir, videolarin icindeki anlari karsilastirir, en guclu kullanilabilir andan TEK Shorts uretir."""
        import proje
        from . import gunluk

        def job(prog: common.Progress) -> str:
            pid = proje.job_pid()

            def tell(msg: str) -> None:
                self.notify(f"{proje.title(pid)} kanalı için: {msg}" if proje.active() != pid else msg)
            self.ui_mode = "bes"
            old = self.bes_result
            res = gunluk.run(pid, topic_text, prog, tell, out_root())
            topic = res.get("topic") or {"label": topic_text, "query": topic_text, "topic_id": ""}
            with self.lock:
                self.byt = {"topic": topic, "refs": res["research"].get("refs") or [], "vocab": [], "count": 1, "need_source": False, "gunluk": res["research"]}
            if not res["ok"]:
                self._save_research()
                self.bes_result = old
                return res["message"]
            out = {"v": 1, "topic": topic, "folder": res["folder"], "shorts": [res["short"]], "unavailable": [], "moments": [], "refs": [], "overlaps": [],
                   "gunluk_date": res["research"]["date"], "created": time.strftime("%Y-%m-%d %H:%M")}
            self._bind_result(out)
            with self.lock:
                self.bes_result, self.bes_sel = out, 1
            self.ui_mode = "bes"
            if self.opener and proje.active() == pid:
                try:
                    self.opener()
                except Exception:  # noqa: BLE001
                    log.exception("studio penceresi acilamadi")
            try:                                          # yayin paketi (baslik/aciklama/kredi/kapak/beyan) hazirlanir; HICBIR SEY yuklenmez
                import yt_yayin
                prog.set("yayın paketi hazırlanıyor (başlık, açıklama, kapak)", 97)
                yt_yayin.prepare(pid, out, intent=intent)
                return res["message"] + yt_yayin.offer(pid, intent)
            except Exception:  # noqa: BLE001
                log.exception("yayin paketi hazirlanamadi")
            return res["message"]
        r = self._run(job, "Günün videosu", f"{topic_text} · {time.strftime('%Y-%m-%d')}")
        return r or (f"{proje.title(self.pid)} kanalı için bugünkü video işini başlattım. Konu {topic_text}. YouTube'daki yayınları ve tepkileri tarayıp "
                     "içlerindeki anları karşılaştırıyorum; seçtiğim anı kaynağı ve zamanıyla söyleyip kurguya geçeceğim.")

    def _save_research(self, res: Optional[dict] = None) -> None:
        """Arastirma (referanslar, izinli klip adaylari, guclu anlarin zaman damgalari) kanal projesine yazilir."""
        import proje
        pid = proje.job_pid()
        if not pid or not self.byt:
            return
        try:
            d = proje.sub(pid, "arastirma")
            proje._wr(d / "son.json", self.byt)
            name = f"{dt.datetime.now().strftime('%Y-%m-%d_%H-%M')} - {safe_name(self.byt['topic']['label'])}.json"
            proje._wr(d / name, {**self.byt, "moments": (res or {}).get("moments") or [], "shorts": [
                {"n": s["n"], "title": s["title"], "file": s["file"], "ranges": s["ranges"], "sources": s["sources"]} for s in (res or {}).get("shorts") or []]})
        except Exception:  # noqa: BLE001
            log.exception("arastirma projeye yazilamadi")

    def _bind_result(self, res: dict) -> None:
        """Paket kanal kimligiyle damgalanir ve projenin secili taslak grubu olur."""
        import proje
        pid = proje.job_pid()
        if not pid:
            return
        res["channel_id"], res["channel"] = pid, proje.title(pid)
        proje._wr(Path(res["folder"]) / "bes_shorts.json", res)
        if res.get("shorts"):
            proje.update(pid, group=res["folder"])
        self._save_research(res)

    def _bes_produce(self, prog: common.Progress) -> str:
        from . import bes, kaynak, konu
        import proje
        pid = proje.job_pid()
        from . import bul
        byt = self.byt or {}
        topic, refs, count = byt["topic"], byt["refs"], byt.get("count", 5)
        all_srcs = kaynak.usable(pid)
        srcs = [e for e in all_srcs if bes.relevant(e, topic["query"])]
        if not srcs:
            prog.set("kurguya alınabilir serbest lisanslı klip aranıyor", 40)
            try:
                cands, _notes = bul.search(topic["query"], 6, True, prog)
            except common.Cancelled:
                raise
            except Exception:  # noqa: BLE001
                cands = []
            cands = [c for c in cands if bes.relevant({"kind": "x", "title": c["title"]}, topic["query"])]
            with self.lock:
                self.byt["need_source"] = True
                self.byt["cands"] = cands
            self._save_research()
            miss = konu.missing_footage(topic).rstrip(".")
            ccs = (" Kurguya alınabilir serbest lisanslı klipler buldum: " + "; ".join(
                f"{i}. {c['title'][:40]} ({c['source']}, {c['duration']:.0f} sn)" for i, c in enumerate(cands[:3], 1))
                   + ". İndirmem için onay ver (Studio'da işaretleyip indir ya da 'şu numaraları indir de').") if cands else \
                " Serbest lisanslı uygun klip de bulamadım."
            skipped = (f" Kayıtlı {len(all_srcs)} kaynağın bu konuyla uyuşmuyor, kullanmadım ({', '.join(e['title'][:30] for e in all_srcs[:2])})."
                       if all_srcs else "")
            return (f"Araştırma tamam: {len(refs)} YouTube referansı buldum ama kurguya alınabilecek, hakkı doğrulanmış görüntün yok "
                    f"(YouTube'da herkese açık olması izin sayılmaz).{skipped} Eksik çekim: {miss}.{ccs} Kendi videolarını da Studio'dan ekleyebilirsin.")
        if not bul.restoration_topic(topic["query"]):          # oyun/haber/yayin: konusma temelli 'en iyi anlar' hatti (ASR + ses/goruntu puani)
            return self._speech_shorts(prog, topic, srcs, count)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
        folder = out_root() / f"{stamp} - {safe_name(topic['label'])} - Shorts"
        kw = {"lang": proje.get(pid).get("language", ""), "done": proje.used_ranges(pid)} if pid else {}
        res = bes.run(topic, refs, srcs, count, folder, prog, **kw)
        with self.lock:
            self.byt["need_source"] = False
        self._bind_result(res)
        with self.lock:
            self.bes_result, self.bes_sel = res, 0
        n = len(res["shorts"])
        if n == 0:
            return "Kaynaklardan Shorts çıkaramadım: " + (res["unavailable"][0]["neden"] if res["unavailable"] else "uygun eylem görüntüsü yok") + "."
        if n >= 5:
            return "Beş Shorts hazır. Hangisini beğendin?"
        return (f"{n} Shorts hazır, {count - n} tane hazırlanamadı (kaynak görüntü yetmedi; ayrıntı özet dosyasında). Hangisini beğendin?")

    def _speech_shorts(self, prog: common.Progress, topic: dict, srcs: list[dict], count: int) -> str:
        """Hakki dogrulanmis (kendi videon / onayla indirilen CC BY) konusmali kaynaktan en guclu anlari bulup Shorts uretir (klasik Studio hatti).
        Kaynak/atif ve telif riski notu `kaynaklar.txt` dosyasina yazilir."""
        from . import bul
        order = sorted(srcs, key=lambda e: (e.get("kind") != "user", -os.path.getmtime(e["path"])))
        src = order[0]
        st = Settings(**{**asdict(self.settings), "count": max(1, min(10, int(count or 5)))})
        a = analyze(src["path"], st, prog)
        with self.lock:
            self.video, self.analysis, self.results = a["video"], a, []
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M")
        res = render(a, None, st, prog, out_root() / f"{stamp} - {safe_name(topic['label'])} - Shorts")
        with self.lock:
            self.results, self.folder = res["results"], res["folder"]
        lines = ["KAYNAK VE ATIF", src.get("attribution") or f"{src.get('title')} ({src.get('kind')})", "", bul.RISK_NOTE,
                 "", "Hiçbir şey otomatik yüklenmedi. YouTube'a yüklemeden önce açıklamaya yukarıdaki atıf satırını ekle."]
        (Path(res["folder"]) / "kaynaklar.txt").write_text(chr(10).join(lines), encoding="utf-8")
        from . import bes
        by = {m["id"]: m for m in a["moments"]}
        done = bes.from_speech(topic, (self.byt or {}).get("refs") or [], src, res, by)
        self._bind_result(done)
        with self.lock:                                  # 1-5 numarali kartlar, "ucuncuyu ac/yukle" bu gruptan calisir
            self.bes_result, self.bes_sel = done, 0
            if self.byt:
                self.byt["need_source"] = False
        n = len(done["shorts"])
        if n == 0:
            return "Bu kaynaktan Shorts çıkmadı."
        return ("Beş Shorts hazır. Hangisini beğendin?" if n >= 5 else f"{n} Shorts hazır. Hangisini beğendin?")

    def bes_fetch_async(self, ids: list[int]) -> str:
        """Arastirmada bulunan CC BY referanslarini (kullanici ONAYLADI) indirir, deftere ekler ve Shorts uretimine devam eder."""
        from . import bul, kaynak
        import proje
        byt = self.byt
        if not byt:
            return "Önce bir konuyla araştırma yapalım."
        cands = byt.get("cands") or []
        picks = [cands[i - 1] for i in ids if 1 <= i <= len(cands)]
        if not picks:
            return "İndirilecek klip seçilmedi."

        def job(prog: common.Progress) -> str:
            for k, c in enumerate(picks):
                prog.set(f"{k + 1}/{len(picks)} indiriliyor: {c['title'][:30]}", 5 + 20 * k / len(picks))
                bul.download(c, proje.sub(proje.job_pid(), "kaynaklar") if proje.job_pid() else common.CACHE_DIR / "bulunan", prog)        # ONAYLANDI: indirir, lisansi deftere yazar
            return self._bes_produce(prog)
        r = self._run(job, "Klip indirme + Shorts")
        return r or "Onayladığın CC BY klipleri indirip Shorts'a çeviriyorum; bitince haber veririm."

    def bes_add_user_files(self, paths: list[str]) -> str:
        from . import kaynak
        try:
            import proje
            e = kaynak.add_user(paths, proje.active())
        except RuntimeError as exc:
            return str(exc)
        self._bump()
        return f"{len(e)} video kendi kaynağın olarak eklendi (kurguya alınabilir)."

    def bes_select(self, n: int) -> str:
        res = self.bes_result
        sh = next((s for s in (res["shorts"] if res else []) if s["n"] == n), None)
        if not sh:
            import proje
            who = f"{proje.title(self.pid)} projesinde " if self.pid else ""
            return f"{who}{n}. taslak yok." + (f" Hazır olanlar: {', '.join(str(s['n']) for s in res['shorts'])}." if res and res["shorts"] else " Henüz hazır taslak grubu yok.")
        self.bes_sel = n
        self._bump()
        try:
            os.startfile(sh["file"])  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
        import proje
        return (f"{proje.title(self.pid)} projesinin " if self.pid else "") + f"{n}. Shorts'u açtım: {sh['title']}."

    def restore_replan(self, **opts) -> str:
        from . import restorasyon
        if not self.ranalysis:
            return "Önce videoyu analiz et."
        rs = self._rs(**opts)
        restorasyon.replan(self.ranalysis, rs)
        self.rresults = []
        self._bump()
        return f"Plan yeniden kuruldu: {len(self.ranalysis['plan']['clips'])} kesit, {self.ranalysis['plan']['total']} sn."

    def restore_edit_clip(self, clip_id: int, **ch) -> str:
        from . import restorasyon
        if not self.ranalysis:
            return "Önce videoyu analiz et."
        try:
            restorasyon.apply_clip_edit(self.ranalysis["plan"], clip_id, **ch)
        except RuntimeError as exc:
            return str(exc)
        self._bump()
        return f"Kesit {clip_id} güncellendi; yeniden oluştur dediğinde yalnız değişen kesit yeniden üretilir."

    def restore_render_async(self, **opts) -> str:
        from . import restorasyon
        if not self.ranalysis:
            return "Önce videoyu analiz etmem gerekiyor."
        rs = self._rs(**opts)
        a = self.ranalysis

        def job(prog: common.Progress) -> str:
            res = restorasyon.render(a, rs, prog, Path(self.rfolder) if self.rfolder and Path(self.rfolder).is_dir() else None)
            with self.lock:
                self.rresults, self.rfolder = res["results"], res["folder"]
            bad = [r for r in res["results"] if not r["qc"]["ok"]]
            tail = " Kontrolde sorun çıktı; restorasyon_ozeti.txt'ye bak." if bad else " Kalite kontrolden geçti."
            return f"{len(res['results'])} Shorts sürümü hazır (masaüstü/shorts).{tail}"
        r = self._run(job, "Restorasyon Shorts")
        return r or "Shorts'u hazırlıyorum; bitince haber veririm."

    def restore_make_async(self, src: Optional[str] = None, **opts) -> str:
        """Analiz + plan + render + kalite kontrol (tam otomatik, yerel)."""
        from . import restorasyon
        src = src or self.video
        if not src:
            return "Önce bir video (ya da önce–sonra için fotoğraflar) seç."
        rs = self._rs(**opts)

        def job(prog: common.Progress) -> str:
            a = restorasyon.analyze(src, rs, prog)
            with self.lock:
                self.ranalysis, self.rresults = a, []
                if a.get("video"):
                    self.video = a["video"]
            res = restorasyon.render(a, rs, prog)
            with self.lock:
                self.rresults, self.rfolder = res["results"], res["folder"]
            bad = [r for r in res["results"] if not r["qc"]["ok"]]
            return (f"{len(res['results'])} Shorts sürümü hazır (masaüstü/shorts)."
                    + (" Kontrolde sorun çıktı; restorasyon_ozeti.txt'ye bak." if bad else " Kalite kontrolden geçti."))
        r = self._run(job, "Restorasyon Shorts")
        return r or "Videoyu analiz edip Shorts'u hazırlıyorum; bitince haber veririm."

    def _rs(self, **opts):
        from dataclasses import fields
        names = {f.name for f in fields(self.rsettings)}
        st = type(self.rsettings)(**{**asdict(self.rsettings), **{k: v for k, v in opts.items() if v is not None and k in names}})
        self.rsettings = st
        return st

    def cancel(self) -> str:
        with self.lock:
            if not self.busy or not self.progress:
                return "İptal edilecek bir Studio işi yok."
            self.progress.cancel_event.set()
        return "Studio işini iptal ediyorum."

    def status_text(self) -> str:
        if self.busy:
            return f"Studio: {self.stage}, yüzde {self.pct:.0f}."
        if self.message:
            return self.message
        if self.analysis:
            return f"Analiz hazır: {len(self.analysis['moments'])} önemli an var."
        return "Studio boşta; bir video bekliyor."


PHASES = (("araştırma", ("taran", "okunuyor", "araştırma", "konu ", "yeniden kullan")), ("an analizi", ("izlen", "an ", "anlar")),
          ("indirme", ("görüntüsü alın", "indiril")), ("yerel analiz", ("yazıya", "zirve anı", "konuşma", "sahne", "ses ve")),
          ("render", ("kurgu", "oluşturul", "hazırlanıyor (")), ("doğrulama", ("ölçül", "kontrol")), ("yayın paketi", ("yayın paketi",)))


# Gozlemciler (or. Neural System V9 ajan agi): fn(jeton, olay, **alanlar); olay: start | phase | progress | end.
# Gozlemci hatasi Studio isini ASLA bozmaz.
OBSERVERS: list = []


def _tell(token: str, event: str, **f) -> None:
    for fn in list(OBSERVERS):
        try:
            fn(token, event, **f)
        except Exception:  # noqa: BLE001
            log.debug("studio gozlemcisi hata verdi", exc_info=True)


def phase(stage: str) -> str:
    """Asama metni -> olcum grubu."""
    s = (stage or "").lower()
    if "yayın paketi" in s:
        return "yayın paketi"
    for name, keys in PHASES:
        if any(k in s for k in keys):
            return name
    return "diğer"


def pipeline_safe(s: str) -> str:
    return safe_name(s)


STUDIO = Studio()
