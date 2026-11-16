"""Yuz tespiti: OpenCV YuNet (MIT, opencv_zoo). Model yoksa bir kez indirilir; olmazsa Haar yedegi.

detect(frame_bgr) -> [{"x","y","w","h","s"}] (piksel, verilen karenin boyutunda), buyuk yuz once.
"""
from __future__ import annotations

import logging
import os
import urllib.request
from pathlib import Path

from . import common

log = logging.getLogger("jarvis.studio.vision")

MODEL_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")
MODEL_PATH = common.APP_DIR / "models" / "face_detection_yunet_2023mar.onnx"


def ensure_model() -> Path | None:
    if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 100_000:
        return MODEL_PATH
    try:
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = MODEL_PATH.with_suffix(".tmp")
        with urllib.request.urlopen(MODEL_URL, timeout=30) as r, open(tmp, "wb") as f:
            f.write(r.read())
        os.replace(tmp, MODEL_PATH)
        return MODEL_PATH
    except Exception as exc:  # noqa: BLE001
        log.warning("yuz modeli indirilemedi: %s", exc)
        return None


class FaceDetector:
    def __init__(self, score: float = 0.7) -> None:
        import cv2

        self.cv2 = cv2
        self.score = score
        self.yunet = None
        self.haar = None
        self._size = (0, 0)
        model = ensure_model()
        if model and hasattr(cv2, "FaceDetectorYN"):
            try:
                self.yunet = cv2.FaceDetectorYN.create(str(model), "", (320, 320), score, 0.3, 5000)
            except Exception as exc:  # noqa: BLE001
                log.warning("YuNet acilamadi: %s", exc)
        if self.yunet is None:
            self.haar = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            log.info("yuz tespiti: Haar yedegi")

    def detect(self, frame) -> list[dict]:
        h, w = frame.shape[:2]
        out: list[dict] = []
        if self.yunet is not None:
            if self._size != (w, h):
                self.yunet.setInputSize((w, h))
                self._size = (w, h)
            _, faces = self.yunet.detect(frame)
            for f in faces if faces is not None else []:
                x, y, fw, fh = (float(v) for v in f[:4])
                out.append({"x": max(0.0, x), "y": max(0.0, y), "w": fw, "h": fh, "s": float(f[14])})
        else:
            gray = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2GRAY)
            for (x, y, fw, fh) in self.haar.detectMultiScale(gray, 1.15, 5, minSize=(max(24, w // 30),) * 2):
                out.append({"x": float(x), "y": float(y), "w": float(fw), "h": float(fh), "s": 0.8})
        out.sort(key=lambda f: f["w"] * f["h"], reverse=True)
        return out
