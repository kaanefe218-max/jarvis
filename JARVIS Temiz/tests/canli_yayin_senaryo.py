"""'Videoyu aç -> Beğendim -> Onaylıyorum, yayınla' -- GERCEK JARVIS penceresi + gercek Gemini Live (elle).
python tests\\canli_yayin_senaryo.py <hazir paket klasoru> <ekran goruntusu klasoru> ["soz 1" "soz 2" ...]
YouTube TAMAMEN SAHTE ve yalitilmis: gercek hesap deposu/proje klasoru kullanilmaz, ag istegi gitmez. Mikrofon sentetik, hoparlor taklit."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

TD = Path(tempfile.mkdtemp(prefix="canli_yayin_"))
for k, v in (("JARVIS_YT_FILE", "y.dpapi"), ("JARVIS_PROJE_DIR", "kanallar"), ("JARVIS_STUDIO_KAYNAK_FILE", "k.json"), ("JARVIS_ESKI_TASLAK", "eski"), ("JARVIS_YT_ANALIZ_FILE", "an.json")):
    os.environ[k] = str(TD / v)
os.environ.setdefault("JARVIS_NO_SOUND", "1")
os.environ.setdefault("JARVIS_NO_SCHEDULER", "1")
os.environ["JARVIS_NO_STARTFILE"] = "1"
os.environ["JARVIS_YAYIN_TEST"] = "1"                 # pencerede buyuk 'TEST' uyarisi
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canli_kanal_senaryo as ck  # noqa: E402
import canli_sohbet_senaryo as cs  # noqa: E402

import jarvis  # noqa: E402
import proje  # noqa: E402
import pyaudio  # noqa: E402
import test_yt_yayin as sahte  # noqa: E402
import yt_kanal as yk  # noqa: E402
import yt_yayin as y  # noqa: E402
from studio import kaynak, ui_yayin  # noqa: E402

_init = ui_yayin.YayinWindow.__init__


def _off(self, root):                                      # onay penceresi ekran DISINDA: gercek fare/klavye dokunamaz (dugme onayi test edilmiyor)
    _init(self, root)
    self.win.geometry("+6000+6000")


ui_yayin.YayinWindow.__init__ = _off
_click = y.click
y.click = lambda *a: (print("!!! DUGME ONAYI", a, flush=True), _click(*a))[1]


def setup(pack: Path) -> sahte.SahteYT:
    assert str(yk._store()).startswith(str(TD)) and str(proje.root()).startswith(str(TD))
    yt = sahte.SahteYT()
    yk._http = yt
    yk._access_token = lambda: "at-" + yk._cid(yk._read())
    raw = {"client_id": "c", "client_secret": "s", "active": sahte.A, "accounts": {
        sahte.A: {"refresh_token": "ra", "level": "tam", "channel": sahte.tp.ch(sahte.A, "gta6quick")}, sahte.B: {"refresh_token": "rb", "level": "tam", "channel": sahte.tp.ch(sahte.B, "Garage Reset")}}}
    yk._write(raw)
    proje.sync()
    proje.update(sahte.A, topic="GTA 6", description="GTA 6 dünyasının kapılarını aralayın. En eğlenceli yayıncı anları, dikkat çeken detaylar.")
    d = proje.sub(sahte.A, "uretim") / pack.name
    shutil.copytree(pack, d)
    j = json.loads((d / "bes_shorts.json").read_text(encoding="utf-8"))
    s = j["shorts"][0]
    s["file"] = str(d / Path(s["file"]).name)
    src = TD / "kaynak.mp4"
    src.write_bytes(b"x")
    s["sources"][0]["path"] = str(src)
    kaynak._upsert({"path": str(src), "title": s["sources"][0]["title"], "verified": True, "kind": "cc-by", "project": sahte.A})
    j.update(folder=str(d), channel_id=sahte.A)
    (d / "bes_shorts.json").write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    proje.update(sahte.A, group=str(d))
    from studio import llm
    llm.set_key(jarvis.load_key())
    with proje.bound(sahte.A):
        y.prepare(sahte.A, j)
    return yt


def main(pack: Path, shots: Path, says: list[str]) -> None:
    yt = setup(pack)
    mic, out = ck.Mic(), ck.Out()
    pyaudio.PyAudio.open = lambda self, *a, **k: mic if k.get("input") else out
    t0 = time.time()

    def p(*a):
        print(f"{time.time() - t0:6.1f}", *a, flush=True)
    real = jarvis.araclar.run

    def run(name, args):
        r = real(name, args)
        p("ARAC  ", name, args, "->", r[:420], "| yükleme isteği:", yt.n("POST", "uploadType"))
        return r
    jarvis.araclar.run = run
    import bellek
    bellek._live = {}
    for s in says:
        cs.tts_pcm(s)
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    said: list = []
    emit = jarvis.Core.emit
    turn = {"t": 0.0}

    def spy(self, kind, value=None):
        if kind == "text" and value[0] in ("user", "sys"):
            p("DUYDU " if value[0] == "user" else "EKRAN ", value[1])
        elif kind == "text":
            said.append(value[1])
        elif kind == "turn_end" and said:
            p("JARVIS", "".join(said))
            said.clear()
            turn["t"] = time.time()
        return emit(self, kind, value)
    jarvis.Core.emit = spy
    app = jarvis.App()

    def shot(name):
        def do():
            try:
                w = ui_yayin._open.win
                w.update()
                labels = []

                def walk(c):
                    for k in c.winfo_children():
                        if k.winfo_class() in ("Label", "Button") and k.cget("text"):
                            labels.append(str(k.cget("text")))
                        walk(k)
                walk(w)
                p("EKRANDA", " | ".join(labels)[:900])
            except Exception as exc:  # noqa: BLE001
                p("goruntu yok", exc)
        app.root.after(0, do)
        time.sleep(1.5)

    def quiet(limit=45.0, idle=5.0):
        start = time.time()
        turn["t"] = 0.0
        while time.time() - start < limit:
            if turn["t"] and time.time() - turn["t"] > idle and not app.core.speaker.busy():
                return
            time.sleep(0.2)

    def drive():
        try:
            steps()
        except Exception as exc:  # noqa: BLE001
            p("BETIK HATASI", repr(exc))
        finally:                                               # pencere ASLA acik kalmaz
            app.root.after(0, app.quit)
            time.sleep(6)
            os._exit(0)

    def steps():
        while app.core.session is None and time.time() - t0 < 60:
            time.sleep(0.2)
        quiet(20, 3)
        from studio.pipeline import STUDIO
        STUDIO.notify(f"Günün videosu hazır: {y.load(sahte.A)['title']}. Önizlemeyi izle; 'videoyu aç' dersen sesli açarım. Sonra yayın bilgilerini gösterip soracağım.")
        quiet(30, 4)
        for i, s in enumerate(says):
            p("SOYLE ", s)
            mic.say(s)
            quiet()
            if i == 0:
                quiet(40, 4)                                   # video suresi bitince JARVIS kendiliginden sormali
            st = y.load(sahte.A)
            p("DURUM ", st.get("state"), "| yükleme isteği:", yt.n("POST", "uploadType"), "| YouTube'daki video:", {k: v["status"]["privacyStatus"] for k, v in yt.videos.items()})
            shot(f"yayin{i}.png")
        y.wait(30)
        quiet(25, 4)
        st = y.load(sahte.A)
        p("SONUC ", st.get("state"), st.get("note"))
        p("GECMIS", proje.uploads(sahte.A))
        p("DOSYA ESLESME", bool((yk._read().get("uploads") or {}).get(f"{sahte.A}:{yk._file_hash(Path(st['file']))}")), "kanal:", [m[0] == sahte.A for m in yt.meta])
        shot("yayin_son.png")
    threading.Thread(target=drive, daemon=True).start()
    app.start()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:] or ["Videoyu aç.", "Beğendim.", "Onaylıyorum, yayınla."])
