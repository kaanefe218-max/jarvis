"""Mavi arayüzün yerel köprüsü: 127.0.0.1 HTTP + Server-Sent Events (yalnız standart kütüphane).

Güvenlik `neural/sunucu.py` ile aynı: yalnız 127.0.0.1, rastgele oturum jetonu (sabit zamanlı), Host denetimi (DNS rebinding),
POST'ta yabancı Origin reddi, sıkı CSP (importmap sha256). `/static/` açık kaynak arayüz dosyalarıdır (veri içermez);
sayfa ve tüm `/api/*` jeton ister. Anahtar değerleri hiçbir yanıtta yer almaz (maskeli).

SSE `/api/events`: ilk olay tam durum (`snap`), sonra `durum/seviye/halka/satir/panel/ui/...` ve (Neural motoru varsa)
ajan/görev olayları (`neural`). Bağlantı kopunca EventSource kendiliğinden yeniden bağlanır ve yeni tam durum alır.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import mimetypes
import queue
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from . import ayarlar_api, durum, komutlar, yol

log = logging.getLogger("jarvis.mavi.sunucu")
NEURAL_FWD = ("agent.", "message.", "task.", "approval.", "system.", "tool.", "incident.", "budget.")


class _HTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError, OSError)):
            return
        log.debug("mavi sunucu isteği hatası", exc_info=True)


class Server:
    def __init__(self, state: durum.State, hub: komutlar.Hub, port: int = 0) -> None:
        self.state, self.hub = state, hub
        self.token = secrets.token_urlsafe(24)
        srv = self

        class H(Handler):
            server_ref = srv
        self.httpd = _HTTPServer(("127.0.0.1", port), H)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True,
                                       name="mavi-sunucu")
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:  # noqa: BLE001
            pass


class Handler(BaseHTTPRequestHandler):
    server_ref: Server = None
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # noqa: D401
        return

    def _q(self) -> dict:
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _authorized(self) -> bool:
        if not self._host_ok():
            return False
        tok = self._q().get("t") or self.headers.get("X-Mavi-Token") or ""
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
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        if not self._authorized():
            return self._send(403, b'{"hata":"yetkisiz"}')
        srv = self.server_ref
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path == "/api/state":
                return self._json(srv.state.snapshot())
            if path == "/api/events":
                return self._sse()
            if path == "/api/neural":
                eng = srv.hub._engine()
                return self._json(eng.snapshot() if eng is not None else {"hata": "motor yok"})
            if path.startswith("/api/task/"):
                eng = srv.hub._engine()
                tid = path.rsplit("/", 1)[-1]
                t = eng.tasks.get(tid) if eng is not None else None
                return self._json({"task": t.brief() if t else None})
            if path == "/api/settings":
                return self._json({"ayarlar": ayarlar_api.describe()})
            if path == "/api/keys":
                return self._json({"anahtarlar": ayarlar_api.keys()})
            if path == "/api/modules":
                return self._json({"moduller": ayarlar_api.modules()})
            if path.startswith("/api/media/"):
                return self._media(path.rsplit("/", 1)[-1])
            if path == "/api/studio":
                return self._json(self._studio())
            return self._send(404, b'{"hata":"yok"}')
        except (BrokenPipeError, ConnectionResetError):
            return None
        except Exception as exc:  # noqa: BLE001
            log.exception("mavi GET %s", path)
            return self._json({"hata": type(exc).__name__}, 500)

    def _studio(self) -> dict:
        """Video stüdyosu verisi: yalnız GERÇEK iş durumu (üretim yoksa boş). Temsili önizleme tamamlanmış video diye gösterilmez."""
        fn = self.server_ref.hub.host.get("studio_info")
        try:
            return fn() if fn else {"is": None}
        except Exception:  # noqa: BLE001
            log.debug("studio_info", exc_info=True)
            return {"is": None, "hata": "okunamadı"}

    def _media(self, mid: str) -> None:
        """Gerçek üretim dosyası (yalnız host'un kaydettiği kimlikler); Range desteği (video arama çubuğu için)."""
        path = self.server_ref.hub.media.get(mid)
        f = Path(path) if path else None
        if f is None or not f.is_file():
            return self._send(404, b'{"hata":"yok"}')
        size = f.stat().st_size
        ctype = {".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}.get(f.suffix.lower(), "application/octet-stream")
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range")
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            code = 206
        n = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(n))
        self.send_header("Cache-Control", "no-store")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(f, "rb") as fh:
            fh.seek(start)
            left = n
            while left > 0:
                chunk = fh.read(min(262144, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def _static(self, rel: str) -> None:
        if rel.startswith("vendor/three/"):                   # mevcut three.js kopyası yeniden kullanılır (ikinci kopya yok)
            base, rel = yol.THREE_DIR.resolve(), rel[len("vendor/three/"):]
        elif rel == "core.png":
            return self._send(404, b"yok", "text/plain")
        else:
            base = yol.WEB_DIR.resolve()
        f = (base / rel).resolve()
        if (base not in f.parents and f != base) or not f.is_file():
            return self._send(404, b"yok", "text/plain")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix in (".js", ".mjs"):
            ctype = "text/javascript"
        extra = {}
        if f.suffix == ".html":
            html = f.read_text(encoding="utf-8")
            hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(m.encode("utf-8")).digest()).decode() + "'"
                              for m in re.findall(r'<script type="importmap">(.*?)</script>', html, flags=re.S))
            extra["Content-Security-Policy"] = (f"default-src 'self'; script-src 'self' {hashes}; style-src 'self' 'unsafe-inline'; "
                                                "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
                                                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            ctype = "text/html; charset=utf-8"
        elif ctype.startswith("text/") and "charset" not in ctype:
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype, extra)

    def _sse(self) -> None:
        srv = self.server_ref
        st = srv.state
        q = st.subscribe()
        eng = srv.hub._engine()
        box: "queue.Queue[dict]" = queue.Queue(maxsize=3000)

        def nsub(ev: dict) -> None:
            if str(ev.get("event_type", "")).startswith(NEURAL_FWD):
                try:
                    box.put_nowait({"t": "neural", "e": ev})
                except queue.Full:
                    pass
        if eng is not None:
            eng.bus.subscribe(nsub)
            eng.clients += 1
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b"retry: 1500\n\n")
            self._event({"t": "snap", "d": st.snapshot()})
            self.wfile.flush()
            beat = time.time()
            while True:
                ev = None
                try:
                    ev = q.get(timeout=0.25)
                except queue.Empty:
                    try:
                        ev = box.get_nowait()
                    except queue.Empty:
                        if time.time() - beat > 15:
                            self.wfile.write(b": nabiz\n\n")
                            self.wfile.flush()
                            beat = time.time()
                        continue
                self._event(ev)
                # birikmiş neural olaylarını da boşalt
                for _ in range(40):
                    try:
                        self._event(box.get_nowait())
                    except queue.Empty:
                        break
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            st.unsubscribe(q)
            if eng is not None:
                try:
                    eng.bus.unsubscribe(nsub)
                    eng.clients = max(0, eng.clients - 1)
                except Exception:  # noqa: BLE001
                    pass

    def _event(self, ev: dict) -> None:
        data = json.dumps(ev, ensure_ascii=False, default=str)
        self.wfile.write(f"data: {data}\n\n".encode("utf-8"))

    # ---------------------------------------------------------------- POST
    def do_POST(self):  # noqa: N802
        if not self._authorized():
            return self._send(403, b'{"hata":"yetkisiz"}')
        origin = self.headers.get("Origin")
        port = self.server_ref.port
        if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return self._send(403, b'{"hata":"kaynak reddedildi"}')
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 20000)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return self._json({"hata": "geçersiz istek"}, 400)
        if urlparse(self.path).path != "/api/cmd" or not isinstance(body, dict):
            return self._send(404, b'{"hata":"yok"}')
        return self._json(self.server_ref.hub.dispatch(body))


_SERVER: Optional[Server] = None
_slock = threading.Lock()


def ensure(state: Optional[durum.State] = None, hub: Optional[komutlar.Hub] = None) -> Server:
    global _SERVER
    with _slock:
        if _SERVER is None:
            _SERVER = Server(state or durum.get(), hub or komutlar.get())
        return _SERVER


def stop() -> None:
    global _SERVER
    with _slock:
        if _SERVER is not None:
            _SERVER.stop()
            _SERVER = None
