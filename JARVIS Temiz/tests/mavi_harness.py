"""Mavi arayüz tarayıcı testleri için GERÇEK Python sunucusunu (State + Hub + Server) başlatır ve bir kontrol portu açar.
Playwright betikleri kontrol portuna {"fn": ..., "args": [...]} POST eder (ör. durum.feed). Yalnız test aracıdır.
Kullanım: python tests/mavi_harness.py  → ilk satır: JSON {url, control}"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

td = tempfile.mkdtemp(prefix="mavi_h_")
os.environ.setdefault("JARVIS_MAVI_DIR", td + "/mavi")
os.environ.setdefault("JARVIS_NEURAL_DIR", td + "/neural")
os.environ.setdefault("JARVIS_SETTINGS_FILE", td + "/ayarlar.json")
os.environ["JARVIS_NO_WEATHER"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mavi import ayarlar_api, durum, komutlar, sunucu  # noqa: E402

said = []
sent = []
state = durum.State()
hub = komutlar.Hub(state, {"say": said.append, "send_text": lambda t: sent.append(t) or True, "set_mic": lambda v: (not state.data["mik_sessiz"]) if v is None else v,
                           "set_camera": lambda v: bool(v) if v is not None else not state.data["kamera"], "quit_later": lambda s: None,
                           "sleep": lambda on: None})
if os.environ.get("MAVI_ENGINE"):
    from neural import motor
    eng = motor.Engine(path=Path(td) / "n.db", start=False)
    hub.engine_fn = lambda: eng
state.set(ayar=ayarlar_api.get_all())


studio_cfg = {"is": None}
hub.host["studio_info"] = lambda: studio_cfg


class T:
    """Test yardımcıları (yalnız harness): gerçek motorda ajan durumu ayarla."""
    def set_agent(self, aid, status, step="", tool=""):
        st = eng.agents[aid]
        st.status, st.step, st.tool = status, step, tool
        eng.bus.emit("agent.activated" if status == "active" else "agent.idle", agent_id=aid)
        return True

    def set_studio(self, cfg, media_path=None):
        global studio_cfg
        studio_cfg = dict(cfg)
        if media_path:
            studio_cfg["medya"] = hub.media_id(media_path)
        hub.host["studio_info"] = lambda: studio_cfg
        return studio_cfg.get("medya")

    def make_media(self, path):
        return hub.media_id(path)

    def message(self, a, b):
        eng.bus.emit("message.sent", source_agent_id=a, target_agent_id=b)
        return True

srv = sunucu.Server(state, hub)


class C(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        b = json.loads(self.rfile.read(n) or b"{}")
        obj = {"state": state, "ring": state.ring, "hub": hub, "t": T()}[b.get("obj", "state")]
        try:
            r = getattr(obj, b["fn"])(*b.get("args", []), **b.get("kw", {}))
            out = {"ok": True, "r": r if isinstance(r, (int, float, str, bool, type(None), dict, list)) else None, "said": said[-5:], "sent": sent[-5:]}
        except Exception as exc:  # noqa: BLE001
            out = {"ok": False, "err": repr(exc)}
        body = json.dumps(out, default=str).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


ctl = HTTPServer(("127.0.0.1", 0), C)
threading.Thread(target=ctl.serve_forever, daemon=True).start()
print(json.dumps({"url": srv.url, "control": f"http://127.0.0.1:{ctl.server_address[1]}"}), flush=True)
sys.stdin.read()
