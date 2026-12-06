"""Yerel yazili sohbet API'si: JARVIS'e programla yazili mesaj gonder, cevabini + secilen araclari + sonuclarini al.

Amac: testler (ve Claude) sesli sohbetle AYNI isleme yolunu otomatik denetleyebilsin. Mesaj, kullanicinin yazi kutusundan
yazdigi gibi ayni Gemini Live oturumuna gider (Core.send_user_text) -> sesli ve yazili sozler ayni konusma baglamini paylasir.

Guvenlik (neural/sunucu.py kalibi):
* Yalniz 127.0.0.1'e baglanir; her istek rastgele jeton ister (X-Jarvis-Token, sabit zamanli karsilastirma).
* Host basligi 127.0.0.1/localhost olmali (DNS rebinding); Origin basligi olan istek (tarayici) reddedilir.
* Govde <= 8 KB JSON. Ayni anda tek mesaj.
* VARSAYILAN KAPALI: yalniz JARVIS_SOHBET_API=1 ortam degiskeni ya da ayarlar.json "sohbet_api": true ile acilir.
* API'den gelen yazi ONAY SAYILMAZ: onay.user_spoke'a (duyulan soz) girmez; YouTube yayini/silme gibi onayli islemler
  bu yoldan onaylanamaz (Core.send_user_text source="api").
Baglanti bilgisi: %APPDATA%\\JARVIS Temiz\\sohbet_api.json {port, token, pid} (yalniz bu Windows kullanicisinin klasoru).
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("jarvis.sohbet_api")

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "JARVIS Temiz"
INFO_FILE = Path(os.environ.get("JARVIS_SOHBET_API_FILE") or (APP_DIR / "sohbet_api.json"))
MAX_BODY = 8192


def enabled(settings: dict | None) -> bool:
    return os.environ.get("JARVIS_SOHBET_API") == "1" or bool((settings or {}).get("sohbet_api"))


class Turn:
    """Bir mesajin cevabini toplar: JARVIS metni, araclar, sonuclar; cevap bitince (turn_end) tamamlanir."""

    def __init__(self):
        self.text: list[str] = []
        self.tools: list[dict] = []
        self.done = threading.Event()
        self.started = time.monotonic()
        self.first_reply: float | None = None
        self.statuses: list[str] = []

    def on_event(self, kind: str, value) -> None:
        if kind == "text" and value and value[0] == "jarvis":
            self.text.append(str(value[1]))
            self.text_after_tool = True
            self.last_text = time.monotonic()
            if self.first_reply is None:
                self.first_reply = time.monotonic()
        elif kind == "tool" and value:
            name, args, result = value
            self.tools.append({"ad": name, "args": args, "sonuc": str(result)[:1500]})
            self.text_after_tool = False          # aractan sonra modelin konusmasi bekleniyor (ara 'tur sonu' bitis degil)
        elif kind == "status":
            self.statuses.append(str(value))
        elif kind == "turn_end" and self.text and self.text_after_tool:
            self.done.set()

    text_after_tool = True
    last_text = 0.0

    def settle(self, quiet: float = 1.0, limit: float = 4.0) -> None:
        """Tur bittikten sonra gec gelen yazi dokumu parcalarini da topla (sesli cevabin dokumu tur sonundan sonra gelebilir)."""
        end = time.monotonic() + limit
        while time.monotonic() < end and time.monotonic() - self.last_text < quiet:
            time.sleep(0.1)

    def result(self, ok: bool) -> dict:
        return {"tamam": ok, "cevap": "".join(self.text).strip(), "araclar": self.tools,
                "ilk_cevap_sn": None if self.first_reply is None else round(self.first_reply - self.started, 2),
                "sure_sn": round(time.monotonic() - self.started, 2)}


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


class SohbetAPI:
    def __init__(self, core):
        self.core = core
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.httpd: _Server | None = None
        self.port = 0

    # ---- yasam dongusu
    def start(self, port: int = 0) -> int:
        api = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_a):          # erisim gunlugu yazma (mesaj icerigi kayda girmesin)
                pass

            def _send(self, code: int, obj: dict) -> None:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _deny(self, code: int, obj: dict) -> bool:
                # Reddedilen POST'un govdesi okunmadan baglanti kapaninca Windows TCP RST gonderiyor, istemci yaniti degil
                # 'baglanti sifirlandi' aliyordu (tam pakette test_jeton_host_origin_govde_denetimi kararsizdi, 2026-11-28).
                if self.command == "POST":
                    try:
                        n = int(self.headers.get("Content-Length") or 0)
                    except ValueError:
                        n = 0
                    if 0 < n <= 1 << 20:
                        self.rfile.read(n)
                self.close_connection = True
                self._send(code, obj)
                return False

            def _guard(self) -> bool:
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                if host not in ("127.0.0.1", "localhost"):
                    return self._deny(403, {"hata": "host"})
                if self.headers.get("Origin"):
                    return self._deny(403, {"hata": "origin"})       # tarayicidan gelen istek (CSRF) kabul edilmez
                tok = self.headers.get("X-Jarvis-Token") or ""
                if not hmac.compare_digest(tok.encode(), api.token.encode()):
                    return self._deny(401, {"hata": "jeton"})
                return True

            def do_GET(self):  # noqa: N802
                if not self._guard():
                    return
                if self.path == "/api/durum":
                    self._send(200, api.status())
                else:
                    self._send(404, {"hata": "yok"})

            def do_POST(self):  # noqa: N802
                if not self._guard():
                    return
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = -1
                if n <= 0 or n > MAX_BODY:
                    if 0 < n <= 1 << 20:
                        self.rfile.read(n)                # okumadan kapatinca Windows istemcisi 'baglanti sifirlandi' aliyordu
                    self.close_connection = True
                    self._send(413, {"hata": "govde"})
                    return
                try:
                    data = json.loads(self.rfile.read(n).decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    self._send(400, {"hata": "json"})
                    return
                if self.path == "/api/mesaj":
                    code, obj = api.message(str(data.get("metin") or ""), float(data.get("zaman_asimi") or 45))
                    self._send(code, obj)
                elif self.path == "/api/yeni_sohbet":
                    self._send(200, api.new_chat())
                else:
                    self._send(404, {"hata": "yok"})

        self.httpd = _Server(("127.0.0.1", port), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="sohbet-api").start()
        try:
            INFO_FILE.parent.mkdir(parents=True, exist_ok=True)
            INFO_FILE.write_text(json.dumps({"port": self.port, "token": self.token, "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            log.exception("sohbet api bilgi dosyasi yazilamadi")
        log.info("yazili sohbet api acik: 127.0.0.1:%d", self.port)
        return self.port

    def stop(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        try:
            if INFO_FILE.is_file() and json.loads(INFO_FILE.read_text(encoding="utf-8")).get("pid") == os.getpid():
                INFO_FILE.unlink()
        except (OSError, ValueError):
            pass

    # ---- islemler
    def status(self) -> dict:
        c = self.core
        return {"bagli": getattr(c, "session", None) is not None, "model": getattr(c, "model", ""),
                "mikrofon_kapali": bool(getattr(c, "muted", False))}

    def new_chat(self) -> dict:
        try:
            self.core.new_chat()
            return {"tamam": True}
        except Exception as exc:  # noqa: BLE001
            return {"tamam": False, "hata": str(exc)}

    def message(self, text: str, timeout: float = 45.0) -> tuple[int, dict]:
        text = text.strip()
        if not text or len(text) > 2000:
            return 400, {"hata": "metin bos ya da cok uzun"}
        if not self.lock.acquire(timeout=1.0):
            return 409, {"hata": "baska bir mesaj isleniyor"}
        turn = Turn()
        try:
            self.core.listeners.append(turn.on_event)
            err = self.core.send_user_text(text, source="api")
            if err:
                return 503, {"tamam": False, "hata": err}
            ok = turn.done.wait(max(5.0, min(timeout, 180.0)))
            turn.settle()                             # ayni turda gelen son metin parcalari da toplansin
            return 200, turn.result(ok)
        finally:
            try:
                self.core.listeners.remove(turn.on_event)
            except ValueError:
                pass
            self.lock.release()


def client(info_file: Path | None = None):
    """Test istemcisi: (gonder(metin) -> dict, durum() -> dict). Yalniz standart kutuphane."""
    import urllib.request
    info = json.loads(Path(info_file or INFO_FILE).read_text(encoding="utf-8"))
    base = f"http://127.0.0.1:{info['port']}"
    hdr = {"X-Jarvis-Token": info["token"], "Content-Type": "application/json"}

    def _req(path: str, body: dict | None = None, timeout: float = 200):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(base + path, data=data, headers=hdr, method="POST" if body is not None else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    return (lambda metin, zaman_asimi=60: _req("/api/mesaj", {"metin": metin, "zaman_asimi": zaman_asimi})), \
        (lambda: _req("/api/durum")), (lambda: _req("/api/yeni_sohbet", {}))
