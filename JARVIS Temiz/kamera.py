"""JARVIS kamerasi: acilinca goruntuyu ~1 kare/sn Gemini'ye gonderir; pencerede onizleme gosterir.

Kamera yalnizca kullanici isteyince acilir (sesle 'kamerayi ac' ya da pencere dugmesi) ve
acik oldugu surece pencerede kirmizi 'KAMERA AÇIK' isareti gorunur.
"""
from __future__ import annotations

import logging
import sys
import threading
import time

log = logging.getLogger("jarvis.kamera")
IS_WIN = sys.platform == "win32"

DECLARATIONS = [
    {"name": "camera_on",
     "description": ("Bilgisayarin kamerasini acar; ardindan kamera goruntusunu canli gorursun. "
                     "Kullanici kamerayi acmani, 'bak', 'elimdeki ne', 'bunu gor' gibi bir sey isterse "
                     "ve kamera kapaliysa kullan."),
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "camera_off",
     "description": "Kamerayi kapatir. Kullanici kamerayi kapatmani istediginde kullan.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]


class Camera:
    SEND_EVERY = 1.0        # Gemini'ye kac saniyede bir kare gidecek
    SEND_WIDTH = 768        # gonderilen karenin genisligi (piksel)
    JPEG_QUALITY = 75

    def __init__(self):
        self._lock = threading.Lock()
        self._on = False
        self._thread: threading.Thread | None = None
        self.jpeg: bytes | None = None      # son kare (gonderim icin)
        self.preview = None                  # son kare (PIL Image, onizleme icin)
        self.frame_id = 0
        self.error = ""

    @property
    def on(self) -> bool:
        return self._on

    def start(self) -> str:
        with self._lock:
            if self._on:
                return "Kamera zaten açık."
            prev = self._thread
        if prev and prev.is_alive():
            prev.join(timeout=3)
        with self._lock:
            self._on, self.jpeg, self.preview, self.error = True, None, None, ""
            self._thread = threading.Thread(target=self._run, daemon=True, name="kamera")
            self._thread.start()
        for _ in range(60):  # ilk kare gelene kadar en fazla ~6 sn bekle
            if self.jpeg or not self._on:
                break
            time.sleep(0.1)
        if self.jpeg:
            return "Kamera açıldı; görüntüyü şu an canlı görüyorsun."
        self.stop()
        return "Kamera açılamadı: " + (self.error or "görüntü gelmedi. Başka bir program kamerayı kullanıyor olabilir.")

    def stop(self) -> str:
        with self._lock:
            was = self._on
            self._on = False
        return "Kamera kapatıldı." if was else "Kamera zaten kapalı."

    def _open(self, cv2):
        makers = ([lambda: cv2.VideoCapture(0, cv2.CAP_DSHOW)] if IS_WIN else []) + [lambda: cv2.VideoCapture(0)]
        for _ in range(3):
            for make in makers:
                try:
                    cap = make()
                except Exception:  # noqa: BLE001
                    continue
                if cap is not None and cap.isOpened():
                    return cap
                try:
                    cap.release()
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(0.6)
        return None

    def _run(self) -> None:
        try:
            import cv2
            from PIL import Image
        except ImportError as exc:
            self.error = f"gerekli paket yok ({exc.name})"
            self._on = False
            return
        cap = self._open(cv2)
        if cap is None:
            self.error = "kamera bulunamadı ya da başka bir program kullanıyor"
            self._on = False
            return
        try:
            for _ in range(5):  # pozlama otursun
                cap.read()
            fails = 0
            while self._on:
                ok, frame = cap.read()
                if not ok or frame is None:
                    fails += 1
                    if fails > 30:
                        self.error = "kameradan görüntü okunamıyor"
                        self._on = False
                        break
                    time.sleep(0.05)
                    continue
                fails = 0
                h, w = frame.shape[:2]
                small = cv2.resize(frame, (self.SEND_WIDTH, int(h * self.SEND_WIDTH / w))) if w > self.SEND_WIDTH else frame
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, self.JPEG_QUALITY])
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                with self._lock:
                    if ok:
                        self.jpeg = buf.tobytes()
                    self.preview = Image.fromarray(rgb)
                    self.frame_id += 1
                time.sleep(1 / 20)
        finally:
            cap.release()
            with self._lock:
                self.jpeg, self.preview = None, None
            log.info("kamera serbest birakildi")
