"""Sistem penceresinin yerel köprüsü: 127.0.0.1 HTTP + Server-Sent Events (yalnız standart kütüphane).

* Yalnız 127.0.0.1'e bağlanır; her istek rastgele oturum jetonu ister (sabit zamanlı karşılaştırma) ve Host başlığı
  denetlenir (DNS rebinding'e karşı). POST'ta Origin başka siteyse reddedilir. HTML'e sıkı CSP başlığı eklenir.
* /api/events: SSE. Tarayıcı bağlantı koparsa EventSource kendiliğinden yeniden bağlanır ve "Last-Event-ID" gönderir; sunucu
  aradaki olayları SQLite geçmişinden yeniden yollar (eksik olay telafisi). Fark çok büyükse "resync" der, istemci tam durumu çeker.
* Gerçek ve simülasyon kanalları AYRIDIR (kanal=gercek | sim); simülasyon olayları gerçek geçmişe girmez.
* Onay/iptal gibi komutlar yalnız bu jetonla gelir: Sistem ekranındaki düğme = kullanıcının kendi eylemi.
"""
from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import queue
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from . import kayit, yol

log = logging.getLogger("jarvis.neural.sunucu")
MAX_REPLAY = 3000
HOME_HOOK = None          # jarvis.App: ana ekrana dön


class _HTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):  # pencere kapanınca kopan bağlantılar hata değildir
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError, OSError)):
            return
        log.debug("neural sunucu isteği hatası", exc_info=True)


class Server:
    def __init__(self, engine, port: int = 0) -> None:
        self.engine = engine
        self.token = secrets.token_urlsafe(24)
        self.sim = None
        self._lock = threading.Lock()
        self.ui_boxes: set = set()
        srv = self

        class H(Handler):
            server_ref = srv
        self.httpd = _HTTPServer(("127.0.0.1", port), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True,
                                       name="neural-sunucu")
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def ui(self, msg: dict) -> int:
        """Açık Sistem ekranlarına arayüz komutu (ör. sesli 'stüdyo ekibini göster' → odak). Olay geçmişine YAZILMAZ."""
        n = 0
        for box in list(self.ui_boxes):
            try:
                box.put_nowait({"ui": dict(msg)})
                n += 1
            except queue.Full:
                pass
        return n

    def simulator(self):
        with self._lock:
            if self.sim is None:
                from . import simulasyon
                self.sim = simulasyon.Simulator()
            return self.sim

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:  # noqa: BLE001
            pass
        if self.sim is not None:
            self.sim.stop()


class Handler(BaseHTTPRequestHandler):
    server_ref: Server = None
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: D401 - erişim günlüğünü jarvis.log'a dökmeyelim
        return

    # ---------------------------------------------------------------- yardımcılar
    def _q(self) -> dict:
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _authorized(self) -> bool:
        if not self._host_ok():
            return False
        tok = self._q().get("t") or self.headers.get("X-Neural-Token") or ""
        return hmac.compare_digest(tok.encode(), self.server_ref.token.encode())

    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra: Optional[dict] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"))

    # ---------------------------------------------------------------- GET
    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if not self._host_ok():
            return self._send(403, b'{"hata":"yetkisiz"}')
        if path.startswith("/static/"):                        # açık kaynak arayüz dosyaları: veri içermez
            return self._static(path[len("/static/"):])
        if not self._authorized():                             # sayfa ve tüm API: oturum jetonu şart
            return self._send(403, b'{"hata":"yetkisiz"}')
        eng = self.server_ref.engine
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path == "/api/state":
                if self._q().get("kanal") == "sim":
                    return self._json(self.server_ref.simulator().snapshot())
                return self._json(eng.snapshot())
            if path == "/api/events":
                return self._sse()
            if path.startswith("/api/task/"):
                tid = path.rsplit("/", 1)[-1]
                t = eng.tasks.get(tid)
                evs = eng.bus.query(task_id=tid, limit=3000)
                return self._json({"task": t.brief() if t else None, "events": evs})
            if path == "/api/memory":
                q = self._q().get("q", "")
                return self._json({"kayitlar": eng.memory.search(q) if q else eng.memory.listing(),
                                   "istatistik": eng.memory.stats(), "kullanici": eng.memory.user_profile(),
                                   "izinler": {"ortak": "tüm ajanlar", "dept:<id>": "yalnız o departman",
                                               "ajan:<id>": "yalnız o ajan"}})
            if path == "/api/health":
                return self._json(eng.health())
            if path == "/api/tools":
                return self._json(self._tools(eng))
            if path == "/api/history":
                return self._json({"gorevler": [t.brief() for t in sorted(eng.tasks.values(), key=lambda t: -t.created)],
                                   "onaylar": eng.approvals.recent(40), "olaylar": eng.incidents.listing(30)})
            return self._send(404, b'{"hata":"yok"}')
        except (BrokenPipeError, ConnectionResetError):
            return None
        except Exception as exc:  # noqa: BLE001
            log.exception("neural GET %s", path)
            return self._json({"hata": str(exc)[:200]}, 500)

    def _static(self, rel: str) -> None:
        base = yol.WEB_DIR.resolve()
        f = (base / rel).resolve()
        if rel == "core.png":                                 # ana ekranın çekirdek görseli (aynı kimlik, kopya yok)
            f = (yol.ROOT / "gorseller" / "cekirdek_taban.png").resolve()
            if not f.is_file():
                return self._send(404, b"yok", "text/plain")
            return self._send(200, f.read_bytes(), "image/png")
        if base not in f.parents and f != base or not f.is_file():
            return self._send(404, b"yok", "text/plain")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript"
        extra = {}
        if f.suffix == ".html":
            import base64
            import hashlib
            import re as _re
            html = f.read_text(encoding="utf-8")
            hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(m.encode("utf-8")).digest()).decode() + "'"
                              for m in _re.findall(r'<script type="importmap">(.*?)</script>', html, flags=_re.S))
            extra["Content-Security-Policy"] = (f"default-src 'self'; script-src 'self' {hashes}; style-src 'self' 'unsafe-inline'; "
                                                "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
                                                "base-uri 'none'; frame-ancestors 'none'")
            ctype = "text/html; charset=utf-8"
        elif ctype.startswith("text/") and "charset" not in ctype:
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype, extra)

    def _tools(self, eng) -> dict:
        from . import guvenlik
        last: dict = {}
        for e in eng.bus.query(types=("tool.started", "tool.completed", "tool.failed"), since_ts=time.time() - 7 * 86400, limit=3000):
            name = e.get("status") or "?"
            d = last.setdefault(name, {"ad": name, "son": None, "ajanlar": set(), "basari": 0, "hata": 0, "sure_ms": []})
            d["son"] = e["timestamp"]
            if e.get("agent_id"):
                d["ajanlar"].add(e["agent_id"])
            if e["event_type"] == "tool.completed":
                d["basari"] += 1
                if e.get("duration_ms") is not None:
                    d["sure_ms"].append(e["duration_ms"])
            elif e["event_type"] == "tool.failed":
                d["hata"] += 1
        users = {}
        for a in kayit.AGENTS_LIST:
            for tl in a.araclar:
                users.setdefault(tl, []).append(a.id)
        out = []
        for name, cat in guvenlik.CATEGORY.items():
            d = last.get(name, {})
            n = d.get("basari", 0) + d.get("hata", 0)
            out.append({"ad": name, "izin": cat, "ajanlar": users.get(name, []), "son": d.get("son"),
                        "basari": d.get("basari", 0), "hata": d.get("hata", 0),
                        "ort_ms": round(sum(d["sure_ms"]) / len(d["sure_ms"])) if d.get("sure_ms") else None,
                        "saglik": None if not n else ("iyi" if d.get("hata", 0) / n < 0.2 else "sorunlu")})
        for name, d in last.items():                      # Gemini Live (Core) araçları
            if name not in guvenlik.CATEGORY:
                n = d["basari"] + d["hata"]
                out.append({"ad": name, "izin": "gemini_live", "ajanlar": sorted(d["ajanlar"]), "son": d["son"],
                            "basari": d["basari"], "hata": d["hata"],
                            "ort_ms": round(sum(d["sure_ms"]) / len(d["sure_ms"])) if d["sure_ms"] else None,
                            "saglik": "iyi" if n and d["hata"] / n < 0.2 else "sorunlu" if n else None})
        from . import baglanti
        return {"araclar": out, "butce": eng.budget.usage(), "baglantilar": baglanti.status(eng)}

    def _sse(self) -> None:
        q = self._q()
        sim = q.get("kanal") == "sim"
        bus = self.server_ref.simulator().bus if sim else self.server_ref.engine.bus
        try:
            last = int(self.headers.get("Last-Event-ID") or q.get("since") or 0)
        except ValueError:
            last = 0
        box: "queue.Queue[dict]" = queue.Queue(maxsize=5000)

        def sub(ev: dict) -> None:
            try:
                box.put_nowait(ev)
            except queue.Full:
                pass
        bus.subscribe(sub)
        if not sim:
            self.server_ref.engine.clients += 1
            self.server_ref.ui_boxes.add(box)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"retry: 1500\n\n")
            if self.headers.get("Last-Event-ID") is not None or "since" in q:
                missed = bus.since(last, MAX_REPLAY + 1)
                if len(missed) > MAX_REPLAY:
                    self._event({"event_type": "resync"}, name="resync")
                else:
                    for ev in missed:
                        self._event(ev)
                        last = ev["seq"]
            self.wfile.flush()
            beat = time.time()
            while True:
                try:
                    ev = box.get(timeout=1.0)
                except queue.Empty:
                    if time.time() - beat > 15:
                        self.wfile.write(b": nabiz\n\n")
                        self.wfile.flush()
                        beat = time.time()
                    continue
                if "ui" in ev:
                    self._event(ev["ui"], name="ui")
                    self.wfile.flush()
                    continue
                if ev.get("seq", 0) <= last and not ev.get("sim_reset"):
                    continue
                self._event(ev)
                last = max(last, ev.get("seq", 0))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            bus.unsubscribe(sub)
            self.server_ref.ui_boxes.discard(box)
            if not sim:
                self.server_ref.engine.clients = max(0, self.server_ref.engine.clients - 1)

    def _event(self, ev: dict, name: str = "") -> None:
        data = json.dumps(ev, ensure_ascii=False, default=str)
        buf = (f"id: {ev.get('seq', 0)}\n" if ev.get("seq") else "") + (f"event: {name}\n" if name else "") + f"data: {data}\n\n"
        self.wfile.write(buf.encode("utf-8"))

    # ---------------------------------------------------------------- POST (komutlar)
    def do_POST(self):  # noqa: N802
        if not self._authorized():
            return self._send(403, b'{"hata":"yetkisiz"}')
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{self.server_ref.port}", f"http://localhost:{self.server_ref.port}"):
            return self._send(403, b'{"hata":"kaynak reddedildi"}')
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 20000)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return self._json({"hata": "geçersiz istek"}, 400)
        if urlparse(self.path).path != "/api/cmd" or not isinstance(body, dict):
            return self._send(404, b'{"hata":"yok"}')
        try:
            return self._json({"sonuc": command(self.server_ref, body)})
        except Exception as exc:  # noqa: BLE001
            log.exception("neural komut")
            return self._json({"hata": str(exc)[:200]}, 500)


def command(srv: Server, body: dict) -> str:
    eng = srv.engine
    a = str(body.get("action") or "")
    tid = body.get("task_id") or None
    if a == "pause":
        return eng.pause(tid)
    if a == "resume":
        return eng.resume(tid)
    if a == "cancel":
        return eng.cancel(tid)
    if a == "retry":
        return eng.retry_failed(tid)
    if a == "pause_all":
        return eng.pause_all()
    if a == "estop":
        return eng.emergency_stop()
    if a == "release":
        return eng.release()
    if a in ("approve", "deny"):
        return eng.decide(str(body.get("id") or ""), a == "approve", "arayuz")
    if a == "submit":
        r = eng.submit(str(body.get("goal") or "")[:500], origin="arayuz")
        return r.get("mesaj") or f"Görev oluşturuldu: {r.get('baslik')} ({r.get('mod')})"
    if a == "home":
        from . import pencere
        if HOME_HOOK:
            HOME_HOOK()
        if not pencere.is_embedded():                      # ayrı pencere (yedek yol): kapat; gömülüyse JARVIS gizler
            threading.Timer(1.2, pencere.close).start()
        return "Ana ekrana dönülüyor."
    if a == "cerceve":                                     # gömülü sayfa: tarayıcının kendi başlık çubuğu yüksekliği
        from . import pencere
        try:
            pencere.set_frame(int(body.get("ust") or 0), int(body.get("yan") or 0))
        except (TypeError, ValueError):
            return "geçersiz"
        return "tamam"
    if a.startswith("sim_"):
        return srv.simulator().command(a[4:], body)
    return "Bilinmeyen komut."


_SERVER: Optional[Server] = None
_slock = threading.Lock()


def ensure(engine) -> Server:
    global _SERVER
    with _slock:
        if _SERVER is None or _SERVER.engine is not engine:
            if _SERVER is not None:
                _SERVER.stop()
            _SERVER = Server(engine)
        return _SERVER


def stop() -> None:
    global _SERVER
    with _slock:
        if _SERVER is not None:
            _SERVER.stop()
            _SERVER = None
