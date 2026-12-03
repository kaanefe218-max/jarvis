"""Ana ekran köprüsü: 127.0.0.1 HTTP + Server-Sent Events (yalnız standart kütüphane).

Güvenlik neural/sunucu.py ile aynı: yalnız 127.0.0.1, rastgele oturum jetonu (sabit zamanlı karşılaştırma), Host denetimi
(DNS rebinding), POST'ta yabancı Origin reddi, ≤8 KB gövde, sıkı CSP (sayfada satır içi betik yok).
SSE: 'durum' (en çok ~30/sn, yalnız değişince), 'olay' (tek seferlik: başarı, hata, konuşma yazısı, panel...).
Komutlar (`/api/cmd`) `on_cmd` geri çağrısıyla App'in olay kuyruğuna gider; sunucu iş parçacığı tkinter'a dokunmaz.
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
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("jarvis.genesis.sunucu")
WEB = Path(__file__).resolve().parent / "web"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")


class _HTTP(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError, OSError)):
            return
        log.debug("genesis istek hatası", exc_info=True)


class Server:
    def __init__(self, on_cmd: Callable[[dict], str], port: int = 0) -> None:
        self.on_cmd = on_cmd
        self.token = secrets.token_urlsafe(24)
        self._cond = threading.Condition()
        self._state: dict = {}
        self._ver = 0
        self._boxes: set = set()
        self.clients = 0
        self._media: dict = {}          # anahtar → dosya yolu (yalnız kayıtlı dosyalar verilir)
        srv = self

        class H(Handler):
            server_ref = srv
        self.httpd = _HTTP(("127.0.0.1", port), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True,
                         name="genesis-sunucu").start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def set_state(self, d: dict) -> None:
        with self._cond:
            if d != self._state:
                self._state = d
                self._ver += 1
                self._cond.notify_all()

    def event(self, kind: str, data: Optional[dict] = None) -> None:
        msg = dict(data or {})
        msg["tur"] = kind
        for box in list(self._boxes):
            try:
                box.put_nowait(msg)
            except queue.Full:
                pass
        with self._cond:
            self._cond.notify_all()

    def media(self, path) -> str:
        """Dosyayı oynatılabilir yap: '/media/<anahtar>?t=<jeton>'. Yalnız bu yolla kaydedilen dosyalar verilir."""
        p = str(Path(path).resolve())
        for k, v in self._media.items():
            if v == p:
                return f"/media/{k}?t={self.token}"
        if len(self._media) > 200:
            self._media.clear()
        k = secrets.token_urlsafe(12)
        self._media[k] = p
        return f"/media/{k}?t={self.token}"

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:  # noqa: BLE001
            pass


class Handler(BaseHTTPRequestHandler):
    server_ref: Server = None
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _q(self) -> dict:
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _authorized(self) -> bool:
        if not self._host_ok():
            return False
        tok = self._q().get("t") or self.headers.get("X-Genesis-Token") or ""
        return hmac.compare_digest(tok.encode(), self.server_ref.token.encode())

    def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra: Optional[dict] = None):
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

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if not self._host_ok():
            return self._send(403, b'{"hata":"yetkisiz"}')
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        if not self._authorized():
            return self._send(403, b'{"hata":"yetkisiz"}')
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path == "/api/events":
            return self._sse()
        if path.startswith("/media/"):
            return self._file(self.server_ref._media.get(path[len("/media/"):]))
        return self._send(404, b'{"hata":"yok"}')

    def _static(self, rel: str) -> None:
        base = WEB.resolve()
        f = (base / rel).resolve()
        if (base not in f.parents and f != base) or not f.is_file():
            return self._send(404, b"yok", "text/plain")
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        extra = {}
        if f.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif f.suffix == ".html":
            ctype = "text/html; charset=utf-8"
            extra["Content-Security-Policy"] = CSP
        elif f.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        self._send(200, f.read_bytes(), ctype, extra)

    def _file(self, p) -> None:
        f = Path(p) if p else None
        if f is None or not f.is_file() or f.suffix.lower() not in (".mp4", ".png", ".jpg", ".webm", ".mp3"):
            return self._send(404, b"yok", "text/plain")
        size = f.stat().st_size
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range") or ""
        code = 200
        if rng.startswith("bytes="):
            try:
                a, b = rng[6:].split(",")[0].split("-")
                start = int(a) if a else max(0, size - int(b))
                end = min(size - 1, int(b)) if (a and b) else size - 1
                code = 206
            except ValueError:
                return self._send(416, b"", "text/plain")
        if start > end or start >= size:
            return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
        n = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(n))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with f.open("rb") as fh:
                fh.seek(start)
                while n > 0:
                    chunk = fh.read(min(n, 256 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    n -= len(chunk)
        except OSError:
            pass

    def _sse(self) -> None:
        srv = self.server_ref
        box: "queue.Queue[dict]" = queue.Queue(maxsize=500)
        srv._boxes.add(box)
        srv.clients += 1
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            self.wfile.write(b"retry: 800\n\n")
            sent_ver, beat, last_send = -1, time.time(), 0.0
            while True:
                with srv._cond:
                    if srv._ver == sent_ver and box.empty():
                        srv._cond.wait(timeout=1.0)
                    ver, state = srv._ver, srv._state
                wrote = False
                while True:
                    try:
                        ev = box.get_nowait()
                    except queue.Empty:
                        break
                    self._write("olay", ev)
                    wrote = True
                now = time.time()
                if ver != sent_ver and not state:                      # henüz durum yok
                    sent_ver = ver
                elif ver != sent_ver and now - last_send >= 0.03:      # ≤ ~33 durum/sn
                    self._write("durum", state)
                    sent_ver, last_send, wrote = ver, now, True
                elif ver != sent_ver:
                    time.sleep(0.03 - (now - last_send))
                    continue
                if not wrote and now - beat > 15:
                    self.wfile.write(b": nabiz\n\n")
                    beat, wrote = now, True
                if wrote:
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            srv._boxes.discard(box)
            srv.clients = max(0, srv.clients - 1)

    def _write(self, name: str, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False, default=str)
        self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode("utf-8"))

    def do_POST(self):  # noqa: N802
        n = min(int(self.headers.get("Content-Length") or 0), 8192)
        raw = self.rfile.read(n) if n else b""                 # gövdeyi oku: Windows RST yerine düzgün yanıt
        if not self._authorized():
            return self._send(403, b'{"hata":"yetkisiz"}')
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{self.server_ref.port}", f"http://localhost:{self.server_ref.port}"):
            return self._send(403, b'{"hata":"kaynak reddedildi"}')
        if urlparse(self.path).path != "/api/cmd":
            return self._send(404, b'{"hata":"yok"}')
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return self._send(400, b'{"hata":"gecersiz"}')
        if not isinstance(body, dict):
            return self._send(400, b'{"hata":"gecersiz"}')
        try:
            res = self.server_ref.on_cmd(body)
        except Exception as exc:  # noqa: BLE001
            log.exception("genesis komut")
            res = f"hata: {str(exc)[:120]}"
        self._send(200, json.dumps({"sonuc": res}, ensure_ascii=False).encode("utf-8"))
