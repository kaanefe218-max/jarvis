"""Yapımcı: iş kuyruğu, işçi süreci (düşük öncelik), kaldığı yerden devam, iptal, Neural ajan ağına canlı bildirim, yayın devri.

- Aynı anda tek ağır iş (render GPU/CPU'yu yer; sesli sohbet akıcı kalsın). Diğerleri kuyruğa girer (`kuyruk.json`).
- İşçi `python -m dizi.isci` olarak AYRI süreçte, BELOW_NORMAL önceliğiyle çalışır.
- Pilot kuralı: 1. bölüm kalite kontrolünü GEÇMEDEN 2+. bölüm üretilmez (şartname: "pilot başarıyla tamamlanmadan sezona geçme").
- Kaynak kontrolü: boş RAM < 2 GB ya da boş disk < 3 GB ise iş başlamaz (açık mesaj).
- Yayın: hiçbir şey kendiliğinden yüklenmez. `publish()` mevcut onaylı `yt_yayin` akışına devreder ("paylaşayım mı?" sorusu).
Gözlemciler (Neural köprüsü): fn(jeton, olay, **alanlar) — olay: start | phase | progress | end; phase alanında `agent` vardır.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from . import bible as B
from . import yol

log = logging.getLogger("jarvis.dizi.yapim")
ROOT = Path(__file__).resolve().parent.parent
OBSERVERS: list = []
NOTIFY: Optional[Callable[[str], None]] = None      # JARVIS'in sesli/ekran bildirimi (Core.reels_notify benzeri)
MIN_RAM_GB, MIN_DISK_GB = 2.0, 3.0


def _tell(token: str, event: str, **f) -> None:
    for fn in list(OBSERVERS):
        try:
            fn(token, event, **f)
        except Exception:  # noqa: BLE001
            log.debug("dizi gözlemcisi hata verdi", exc_info=True)


def python_exe() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def resources_ok() -> str:
    try:
        import psutil
        ram = psutil.virtual_memory().available / 2 ** 30
        if ram < MIN_RAM_GB:
            return f"Boş bellek az ({ram:.1f} GB); en az {MIN_RAM_GB:.0f} GB gerekir. Birkaç uygulamayı kapatınca tekrar dene."
    except Exception:  # noqa: BLE001
        pass
    disk = shutil.disk_usage(yol.root()).free / 2 ** 30
    if disk < MIN_DISK_GB:
        return f"Diskte yer az ({disk:.1f} GB); en az {MIN_DISK_GB:.0f} GB gerekir."
    return ""


class Studio:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.proc: Optional[subprocess.Popen] = None
        self.job: Optional[dict] = None
        self.stage = "Boşta."
        self.pct = 0.0
        self.agent = ""
        self.role = ""
        self.last: Optional[dict] = None
        self.message = ""
        self.history: list[dict] = []          # aşama geçmişi (arayüzde "canlı üretim")
        self.queue_file = yol.root() / "kuyruk.json"
        self.token = ""

    # ------------------------------------------------------------ kuyruk
    def _queue(self) -> list:
        return yol.read(self.queue_file, []) or []

    def _save_queue(self, q: list) -> None:
        yol.write(self.queue_file, q)

    def busy(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def submit(self, job: dict) -> str:
        """İşi başlatır ya da kuyruğa koyar. Dönüş: kullanıcıya kısa cümle."""
        bad = self._check(job)
        if bad:
            return bad
        job.setdefault("id", time.strftime("%Y%m%d-%H%M%S"))
        job.setdefault("created", time.strftime("%Y-%m-%d %H:%M"))
        with self.lock:
            if self.busy():
                q = self._queue()
                q.append(job)
                self._save_queue(q)
                return f"Şu an başka bir bölüm üretiliyor; isteğin sıraya girdi ({len(q)}. sırada)."
            self._start(job)
        return self._start_text(job)

    def _check(self, job: dict) -> str:
        if job["kind"] == "bolum":
            b = B.load(job["series"])
            if not b:
                return "O diziyi bulamadım."
            ep = int(job.get("ep") or 1)
            if ep > 1 and not self.pilot_passed(job["series"]):
                return ("Önce pilot (1. bölüm) kalite kontrolünden geçmeli; sezon üretimine pilot başarılı olmadan geçmiyorum. "
                        "Pilotu yeniden üretmemi ister misin?")
            if ep > len(b["season"]["episodes"]):
                return f"Bu dizide {len(b['season']['episodes'])} bölüm planlı."
        return resources_ok()

    def pilot_passed(self, sid: str) -> bool:
        qc = yol.read(yol.series_dir(sid) / "bolumler" / "B01" / "kalite.json") or {}
        return bool(qc.get("gecti"))

    def _start_text(self, job: dict) -> str:
        if job["kind"] == "yeni_dizi":
            return ("Tamam, yapım ekibini topladım: önce hedef kitleyi ve trendleri araştırıp özgün fikirler çıkaracağım, en iyisini "
                    "seçip karakterleri ve sezonu planlayacağım, sonra pilot bölümü üretip kalite kontrolünden geçireceğim. "
                    "Bitince haber veririm; bu sırada konuşmaya devam edebiliriz.")
        return f"{job.get('ep', 1)}. bölümün yapımına başladım; bitince haber veririm."

    def _start(self, job: dict) -> None:
        jobs = yol.root() / "isler"
        jobs.mkdir(parents=True, exist_ok=True)
        jp = jobs / f"{job['id']}.json"
        job["cancel_file"] = str(jobs / f"{job['id']}.iptal")
        Path(job["cancel_file"]).unlink(missing_ok=True)
        yol.write(jp, job)
        env = dict(os.environ)
        try:
            from studio import llm
            key = llm._KEY or env.get("GEMINI_API_KEY", "")
        except Exception:  # noqa: BLE001
            key = env.get("GEMINI_API_KEY", "")
        if key:
            env["GEMINI_API_KEY"] = key
        env["PYTHONIOENCODING"] = "utf-8"
        flags = (0x00004000 | 0x08000000) if os.name == "nt" else 0
        self.proc = subprocess.Popen([python_exe(), "-X", "utf8", "-m", "dizi.isci", str(jp)], cwd=str(ROOT), env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags, text=True,
                                     encoding="utf-8")
        self.job, self.stage, self.pct, self.message, self.history = job, "Başlıyor…", 0.0, "", []
        self.token = f"dizi-{job['id']}"
        what = "Yeni animasyon dizisi + pilot" if job["kind"] == "yeni_dizi" else f"Dizi bölümü {job.get('ep')}"
        _tell(self.token, "start", what=what, detail=str(job.get("request") or job.get("series") or "")[:80], cancel=self.cancel)
        threading.Thread(target=self._read, args=(self.proc, job, jp), daemon=True, name="dizi-isci").start()

    def _read(self, proc: subprocess.Popen, job: dict, jp: Path) -> None:
        end: Optional[dict] = None
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            e = ev.get("ev")
            if e == "phase":
                with self.lock:
                    self.stage, self.pct, self.agent, self.role = ev["stage"], ev.get("pct", self.pct), ev.get("agent", ""), ev.get("role", "")
                    self.history.append({"t": time.strftime("%H:%M:%S"), "stage": ev["stage"], "role": self.role, "agent": self.agent})
                _tell(self.token, "phase", stage=ev["stage"], pct=ev.get("pct"), agent=ev.get("agent"), role=ev.get("role"))
            elif e == "progress":
                with self.lock:
                    self.stage, self.pct = ev["stage"], ev.get("pct", self.pct)
                _tell(self.token, "progress", stage=ev["stage"], pct=ev.get("pct"))
            elif e == "series":
                job["series"] = ev["id"]
            elif e == "end":
                end = ev
        proc.wait()
        if end is None:
            end = {"state": "hata", "message": f"Yapım süreci beklenmedik biçimde kapandı (kod {proc.returncode})."}
        self._finish(job, end)

    def _finish(self, job: dict, end: dict) -> None:
        st = end.get("state")
        if st == "bitti":
            r = end["result"]
            qc = r["qc"]
            msg = self.result_text(r)
            self.last = r
        elif st == "iptal":
            msg = end.get("message") or "İptal edildi."
        else:
            msg = "Bölüm üretilemedi: " + (end.get("message") or "bilinmeyen hata")
            log.warning("dizi hatası: %s", end.get("trace", "")[-600:])
        with self.lock:
            self.message, self.stage = msg, ("Hazır." if st == "bitti" else msg)
            self.pct = 100.0 if st == "bitti" else self.pct
            self.proc = None
        r_ = end.get("result") or {} if st == "bitti" else {}
        _tell(self.token, "end", state=st, message=msg, file=str(r_.get("file") or ""), series=r_.get("series"),
              tts="kokoro" if r_.get("tts") else "")
        if NOTIFY:
            try:
                NOTIFY(msg)
            except Exception:  # noqa: BLE001
                pass
        if st == "bitti" and not os.environ.get("JARVIS_DIZI_NO_OPEN"):
            try:
                os.startfile(end["result"]["file"])   # noqa: S606 - önizleme: yerel dosya
            except Exception:  # noqa: BLE001
                pass
        q = self._queue()
        if q and st != "iptal":
            nxt = q.pop(0)
            self._save_queue(q)
            with self.lock:
                if self._check(nxt) == "":
                    self._start(nxt)

    @staticmethod
    def result_text(r: dict) -> str:
        qc = r["qc"]
        b = B.load(r["series"]) or {}
        low = [dk for dk, v in qc["puanlar"].items() if v is not None and v < 6]
        names = {k: v for k, v in qc.get("adlar", {}).items()}
        parts = [f"{b.get('title', 'Dizi')} — {r['ep']}. bölüm hazır ({r['duration']:.0f} sn)."]
        parts.append(f"Tahmini dikkat puanı {qc['toplam']:.1f}/10" + (" ve kalite kontrolünü geçti." if qc.get("gecti") else
                                                                      ", kalite eşiğinin altında kaldı."))
        if low:
            parts.append("Zayıf kalanlar: " + ", ".join(names.get(k, k) for k in low[:3]) + ".")
        if r.get("source") == "yedek":
            parts.append("Not: Gemini cevap vermediği için yerleşik yedek pilot senaryosu kullanıldı.")
        if not r.get("tts", True):
            parts.append("Uyarı: Kokoro sesleri bulunamadı, diyalog sessiz.")
        parts.append("Önizlemeyi açtım. Beğenirsen 'yayınla' de, YouTube'a yükleme akışını başlatayım; onayın olmadan hiçbir şey yüklenmez.")
        return " ".join(parts)

    def cancel(self) -> str:
        with self.lock:
            if not self.busy() or not self.job:
                return "Şu an süren bir yapım yok."
            Path(self.job["cancel_file"]).write_text("1", encoding="utf-8")
            proc = self.proc
        def hard():
            time.sleep(8)
            if proc and proc.poll() is None:
                proc.terminate()
        threading.Thread(target=hard, daemon=True).start()
        return "Yapımı durduruyorum; biten aşamalar kayıtlı, istersen kaldığı yerden sürdürürüm."

    def status(self) -> str:
        with self.lock:
            if self.busy():
                return f"Yapım sürüyor: %{self.pct:.0f} — {self.stage}" + (f" ({self.role})" if self.role else "")
            q = self._queue()
            base = self.message or "Dizi stüdyosu boşta."
            return base + (f" Kuyrukta {len(q)} iş var." if q else "")

    def resume_info(self) -> list[dict]:
        """Yarım kalmış bölümler (render ya da denetim bitmemiş)."""
        out = []
        for s in yol.list_series():
            for d in sorted((yol.series_dir(s["id"]) / "bolumler").glob("B*")):
                st = yol.read(d / "durum.json", {}) or {}
                if (d / "senaryo.json").exists() and "bitti" not in (st.get("done") or {}):
                    out.append({"series": s["id"], "title": s["title"], "ep": int(d.name[1:])})
        return out

    # ------------------------------------------------------------ yayın devri (onaylı akış)
    def publish(self, sid: str, ep: int) -> str:
        ep_dir = yol.series_dir(sid) / "bolumler" / f"B{int(ep):02d}"
        pkg = yol.read(ep_dir / "yayin.json")
        qc = yol.read(ep_dir / "kalite.json") or {}
        if not pkg or not Path(pkg.get("file", "")).exists():
            return "Bu bölümün videosu hazır değil."
        if not qc.get("gecti"):
            return "Bu bölüm kalite kontrolünü geçmedi; yayın akışını başlatmıyorum. Önce yeniden üretelim."
        try:
            import yt_kanal
            import yt_yayin
        except Exception:  # noqa: BLE001
            return "YouTube modülü yüklenemedi; paket hazır, yükleme yapılmadı."
        cid = yt_kanal.active_id()
        if not cid:
            return "YouTube kanalı bağlı değil; yayın paketi hazır ama yükleme yapılmadı. Önce kanalı bağlayalım."
        p, err = yt_yayin.prepare_file(cid, pkg["file"])
        if err:
            return f"Yayın paketi hazırlanamadı: {err}"
        tags = [t.strip("#") for t in pkg.get("tags") or []][:12]
        p.update(title=pkg["title"], text=pkg["description"], tags=tags or p.get("tags"),
                 hashtags=pkg.get("hashtags") or p.get("hashtags"), category=pkg.get("category", "1"), synthetic=False, intent="yayin")
        if pkg.get("cover") and Path(pkg["cover"]).exists():
            p["cover"] = pkg["cover"]
            p["covers"] = [pkg["cover"], *[c for c in p.get("covers") or [] if c != pkg["cover"]]][:3]
        p["description"] = yt_yayin.compose(p)
        p = yt_yayin._save(p)
        return yt_yayin.show(p)


STUDIO = Studio()


def new_series(request: str, episodes: int = 9, fmt: str = "shorts", seconds: int = 45, audience: str = "") -> str:
    return STUDIO.submit({"kind": "yeni_dizi", "request": request, "episodes": max(1, min(24, int(episodes or 9))),
                          "format": fmt if fmt in B.FORMATS else "shorts", "seconds": max(25, min(600, int(seconds or 45))),
                          "audience": audience})


def make_episode(sid: str, ep: int, rewrite: bool = False) -> str:
    return STUDIO.submit({"kind": "bolum", "series": sid, "ep": int(ep), "rewrite": bool(rewrite)})


def latest_series() -> Optional[dict]:
    s = yol.list_series()
    if not s:
        return None
    return max(s, key=lambda x: x.get("updated", ""))
