"""Sinematik 2D render: zaman çizelgesi → çekim (beat) → kare → FFmpeg.

Her çekim: kamera (çekim türü + hareket: itme/çekme/kaydırma/el kamerası/dutch/hızlı zoom), parallax katmanlar (cv2.warpAffine),
alan derinliği (yakın planda arka plan bulanık), karakterler (kukla: ifade, dudak senkronu, göz kırpma, bakış, kol/bacak hareketi,
yürüme), dinamik ışık (titreme, şimşek, polis ışığı, mum, ekran ışığı, spot), hava (yağmur, kar, sis), fener ışığı, renk düzenleme
(LUT + vinyet + film greni) ve kelime kelime açılan altyazı. Her çekim ayrı bölüt olarak kodlanır ve önbelleğe alınır: yalnız
değişen çekim yeniden üretilir.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import random
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import bible as B
from . import kukla, mekan, sesler

log = logging.getLogger("jarvis.dizi.render")

FPS = 24
VERSION = 5                       # çizim kodu değişince önbelleği geçersiz kılar
CHAR_H = 0.5                      # tam boy karakterin kare yüksekliğine oranı (zoom 1)
PX_CAP = 230                      # kukla en çok bu px/baş ile çizilir; daha büyük çekimde yumuşak büyütülür
SHOT = {"wide": (1.0, "body"), "medium": (1.75, "chest"), "close": (2.7, "face"), "extreme_close": (4.2, "eyes"),
        "two_shot": (1.3, "pair"), "over_shoulder": (1.9, "face"), "insert": (1.0, "prop"), "low_angle": (1.5, "chest"),
        "high_angle": (1.35, "body")}


@dataclass
class Line:
    speaker: str
    text: str
    emotion: str
    action: str
    via: str
    start: float
    end: float
    audio: np.ndarray
    mouth: np.ndarray
    wide: np.ndarray


@dataclass
class Beat:
    scene: int
    shot: int
    start: float
    end: float
    lines: list = field(default_factory=list)
    first_in_scene: bool = False


# ---------------------------------------------------------------- zaman çizelgesi + ses
SLOW_EMOTIONS = ("sad", "worried", "suspicious")
GROUP_SHOTS = ("wide", "two_shot", "medium", "high_angle", "low_angle")   # konuşan kişi de kadrajda


def turn_gap(prev: dict, ln: dict, tension: int = 5) -> float:
    """İki replik arası doğal boşluk (sn). Eskiden her replikten sonra sabit 0,32 sn vardı: konuşma metronom gibi akıyordu.
    Gerçek sohbette cevap hızlı gelir (≈0,2 sn), aynı kişi devam ederken yalnız nefes payı kalır, sözü kesilen cümleye cevap
    hemen gelir, hüzünlü/şüpheli cümleden sonra biraz susulur, gerilim yükseldikçe tempo sıklaşır."""
    pt = str(prev.get("text", "")).rstrip()
    if pt.endswith(("—", "--", "-")):
        g = 0.04                                   # sözü kesildi
    elif prev.get("speaker") == ln.get("speaker"):
        g = 0.16                                   # aynı kişi devam ediyor: nefes
    elif pt.endswith("?"):
        g = 0.17                                   # soruya cevap
    else:
        g = 0.22
    if pt.endswith("...") or prev.get("emotion") in SLOW_EMOTIONS:
        g += 0.22
    g -= max(0, tension - 6) * 0.015               # gerilim yüksekse tempo sıklaşır
    j = (int(hashlib.sha1(str(ln.get("text", "")).encode()).hexdigest()[:4], 16) / 65535 - 0.5) * 0.08
    return round(max(0.03, g + j), 3)


def build_timeline(b: dict, script: dict, cache: Path, progress: Optional[Callable] = None) -> tuple[list[Beat], float, list]:
    beats: list[Beat] = []
    t = 0.25
    segs = []
    nlines = sum(len(sc["lines"]) for sc in script["scenes"]) or 1
    done = 0
    for si, sc in enumerate(script["scenes"]):
        s0 = t
        used: set = set()
        cur: Optional[Beat] = None

        def open_beat(shot_i):
            nonlocal cur, t
            if cur is not None:
                cur.end = t
                beats.append(cur)
            cur = Beat(si, shot_i, t, t, first_in_scene=(cur is None and not any(x.scene == si for x in beats)))
            used.add(shot_i)

        prev = None
        for ln in sc["lines"]:
            sh = int(ln.get("shot", 0))
            cut = False
            host = None        # konuşma sürerken atlanan çekim: replik onun ÜZERİNDE söylenir (ses durmaz, görüntü değişir)
            for skipped in range(len(sc["shots"])):
                if si == 0 and not beats and cur is None:
                    break           # kanca: ilk söz hemen başlar, sessiz açılış çekimi sözü geciktirmez
                if skipped < sh and skipped not in used:
                    kind = sc["shots"][skipped]["type"]
                    if prev is None:   # sahne başı kuruluş çekimi
                        open_beat(skipped)
                        t += 1.1 if kind in ("insert", "wide") else 0.85
                        cut = True
                    elif host is None and (kind in GROUP_SHOTS or kind == "insert" or (kind == "extreme_close" and (
                            sc["shots"][skipped].get("prop") or sc["shots"][skipped].get("text")))):
                        host = skipped   # grup çekimi ya da hikâye nesnesi: replik onun üstünde (dış ses) söylenir
                    # diğerleri (başka kişinin yakın planı vb.) konuşmayı durdurmaz: sahne sonunda gösterilir
            if prev is not None:
                t += 0.05 if cut else turn_gap(prev, ln, int(sc.get("tension", 5)))
            if host is not None:
                open_beat(host)
            elif cur is None or cur.shot != sh:
                open_beat(sh)
            c = B.char(b, ln["speaker"]) if ln["speaker"] != "narrator" else None
            voice = c["voice"]["id"] if c else "bm_fable"
            speed = c["voice"]["speed"] if c else 0.95
            if sesler.tts_ready():
                a = sesler.speak(ln["text"], voice, speed, ln.get("emotion", "neutral"), cache)
            else:   # testlerde/Kokoro yoksa: süresi gerçekçi sessiz yer tutucu (ayrıca raporlanır)
                a = np.zeros(int(len(ln["text"].split()) / 2.55 * sesler.SR), np.float32)
            if ln.get("via"):
                a = sesler.radio(a, seed=len(ln["text"]))
            m, w = sesler.envelope(a, FPS)
            dur = len(a) / sesler.SR
            cur.lines.append(Line(ln["speaker"], ln["text"], ln.get("emotion", "neutral"), ln.get("action", "talk"), ln.get("via", ""),
                                  t, t + dur, a, m, w))
            t += dur
            prev = ln
            done += 1
            if progress:
                progress(f"seslendirme {done}/{nlines}", 100 * done / nlines)
        if prev is not None:
            t += 0.3           # son replikten sonra kısa nefes (sahne sonu)
        for k in range(len(sc["shots"])):
            if k not in used:
                open_beat(k)
                t += 1.2 if sc["purpose"] == "cliffhanger" else 0.6
        if cur is None:
            open_beat(0)
            t += 1.2
        if sc["purpose"] == "cliffhanger" or si == len(script["scenes"]) - 1:
            t += 0.9   # zirvede nefes
        cur.end = t
        beats.append(cur)
        segs.append((s0, t, sc.get("music", "uneasy"), int(sc.get("tension", 5))))
        t += 0.15
    return beats, t, segs


def mix_audio(script: dict, beats: list[Beat], total: float, segs: list, end_card: float) -> np.ndarray:
    n = int((total + end_card) * sesler.SR) + sesler.SR
    dialog = np.zeros(n, np.float32)
    fx = np.zeros(n, np.float32)
    for bt in beats:
        for ln in bt.lines:
            sesler.place(dialog, ln.audio, ln.start, 1.0)
    for si, sc in enumerate(script["scenes"]):
        s, e = segs[si][0], segs[si][1]
        for k in sc.get("sfx", []):
            if k in ("rain", "wind", "static", "crowd", "clock", "drip", "heartbeat", "siren"):
                g = {"rain": 0.55, "wind": 0.5, "static": 0.35, "crowd": 0.4, "clock": 0.6, "drip": 0.5, "heartbeat": 0.8,
                     "siren": 0.4}[k]
                sesler.place(fx, sesler.sfx(k, e - s + 0.4, seed=si), max(0, s - 0.2), g)
            else:
                sesler.place(fx, sesler.sfx(k, 2.5, seed=si), s + (0.15 if k != "knock" else 0.6), 0.8)
        if si > 0 and sc["location"] != script["scenes"][si - 1]["location"]:
            sesler.place(fx, sesler.sfx("whoosh", 0.5, seed=si), max(0, s - 0.25), 0.35)
        if sc["purpose"] in ("reveal", "twist", "cliffhanger"):
            last = [ln for bt in beats if bt.scene == si for ln in bt.lines]
            at = last[-1].end + 0.05 if last else s + 0.5
            sesler.place(fx, sesler.sting(), at, 0.55)
    mus = sesler.music(segs + [(total, total + end_card, "reveal", 8)], total + end_card)
    mus = np.pad(mus, (0, max(0, n - len(mus))))[:n]
    mus = sesler.duck(mus, dialog)
    mix = dialog * 1.0 + mus * 0.85 + fx * 0.7
    peak = float(np.max(np.abs(mix))) or 1.0
    return (mix / max(1.0, peak / 0.97)).astype(np.float32)


# ---------------------------------------------------------------- renk düzenleme
def grade_luts(grade: str) -> tuple[np.ndarray, float]:
    x = np.arange(256, dtype=np.float32) / 255
    s = x * x * (3 - 2 * x)          # hafif S eğrisi (kontrast)
    base = x * 0.55 + s * 0.45
    r, g, bb = base.copy(), base.copy(), base.copy()
    sat = 1.0
    if grade == "teal_orange":
        sh, hi = (1 - x) ** 2, x ** 2
        r = base - sh * 0.05 + hi * 0.06
        g = base + sh * 0.02 + hi * 0.015
        bb = base + sh * 0.07 - hi * 0.06
        sat = 1.08
    elif grade == "noir":
        sat, r, g, bb = 0.25, base * 0.98, base * 0.99, base * 1.03
    elif grade == "warm":
        r, g, bb, sat = base * 1.05, base * 1.0, base * 0.9, 1.05
    elif grade == "cold":
        r, g, bb, sat = base * 0.92, base * 0.99, base * 1.08, 0.85
    elif grade == "neon":
        r, g, bb, sat = base * 1.04, base * 0.95, base * 1.08, 1.3
    elif grade == "sepia":
        r, g, bb, sat = base * 1.08, base * 0.98, base * 0.82, 0.55
    lut = np.stack([np.clip(c * 255, 0, 255) for c in (r, g, bb)], axis=-1).astype(np.uint8)
    return lut, sat


class Grader:
    """LUT (+ sahne ışığı tonu/düzeyi aynı LUT'ta) → doygunluk → vinyet → film greni. Hepsi uint8 cv2 işlemleri."""

    def __init__(self, grade: str, w: int, h: int) -> None:
        self.lut, self.sat = grade_luts(grade)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
        v = np.clip(1.08 - 0.42 * d ** 2.2, 0.45, 1.0)
        self.vig = cv2.merge([(v * 255).astype(np.uint8)] * 3)
        rng = np.random.default_rng(9)
        self.grain = []
        for _ in range(4):
            g = rng.normal(0, 3.5, (h, w)).astype(np.float32)
            self.grain.append((cv2.merge([np.clip(g, 0, 40).astype(np.uint8)] * 3),
                               cv2.merge([np.clip(-g, 0, 40).astype(np.uint8)] * 3)))
        self._lc: dict = {}

    def lut_for(self, tint=(1.0, 1.0, 1.0), lvl: float = 1.0) -> np.ndarray:
        key = (round(tint[0], 2), round(tint[1], 2), round(tint[2], 2), round(lvl, 2))
        if key not in self._lc:
            if len(self._lc) > 64:
                self._lc.clear()
            x = np.arange(256, dtype=np.float32)
            cols = []
            for c in range(3):
                pre = np.clip(x * tint[c] * lvl, 0, 255).astype(np.uint8)       # önce sahne ışığı
                cols.append(self.lut[pre, c])
            self._lc[key] = np.stack(cols, axis=-1).reshape(256, 1, 3).astype(np.uint8)
        return self._lc[key]

    def __call__(self, rgb: np.ndarray, k: int, tint=(1.0, 1.0, 1.0), lvl: float = 1.0) -> np.ndarray:
        out = cv2.LUT(rgb, self.lut_for(tint, lvl))
        if abs(self.sat - 1.0) > 0.12:
            gray = cv2.cvtColor(cv2.cvtColor(out, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
            out = cv2.addWeighted(out, self.sat, gray, 1 - self.sat, 0)
        out = cv2.multiply(out, self.vig, scale=1 / 255)
        gp, gn = self.grain[k % 4]
        return cv2.subtract(cv2.add(out, gp), gn)


# ---------------------------------------------------------------- yardımcılar
def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for f in ("C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def blend(dst: np.ndarray, rgba: np.ndarray) -> np.ndarray:
    """Aynı boyutta RGBA'yı RGB üzerine koy (cv2.blendLinear: C++ hızında)."""
    w = rgba[..., 3].astype(np.float32) * (1 / 255)
    return cv2.blendLinear(np.ascontiguousarray(rgba[..., :3]), dst, w, 1 - w)


def over(dst: np.ndarray, src: np.ndarray, x: int, y: int) -> None:
    """RGBA src'yi RGB dst üzerine (x,y) konumunda alfa ile kompozit (kenarlar kırpılır)."""
    h, w = src.shape[:2]
    H, W = dst.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x0 >= x1 or y0 >= y1:
        return
    s = np.ascontiguousarray(src[y0 - y:y1 - y, x0 - x:x1 - x])
    d = np.ascontiguousarray(dst[y0:y1, x0:x1])
    dst[y0:y1, x0:x1] = blend(d, s)


def warp_layer(layer: np.ndarray, fw: int, fh: int, cam: tuple, depth: float) -> np.ndarray:
    """Katmanı kameraya göre kareye yerleştirir (parallax: kayma ve yakınlaşma derinlikle ölçeklenir)."""
    cx, cy, z = cam
    H, W = layer.shape[:2]
    zl = 1 + (z - 1) * min(1.0, depth)
    ox, oy = (cx - fw / 2) * depth, (cy - fh / 2) * depth
    # kare piksel p → katman q = merkez + (p - kare_merkezi)/zl + ofset
    M = np.array([[zl, 0, fw / 2 - zl * (W / 2 + ox)], [0, zl, fh / 2 - zl * (H / 2 + oy)]], np.float32)
    return cv2.warpAffine(layer, M, (fw, fh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


# ---------------------------------------------------------------- bölüm render
class EpisodeRenderer:
    def __init__(self, b: dict, script: dict, out_dir: Path, cache: Path, progress: Optional[Callable] = None,
                 cancel: Optional[Callable] = None) -> None:
        self.b, self.script, self.out, self.cache = b, script, out_dir, cache
        self.fw, self.fh = B.FORMATS.get(b.get("format", "shorts"), (1080, 1920))
        self.progress = progress or (lambda s, p: None)
        self.cancel = cancel or (lambda: False)
        self.grader = Grader(b["style"]["grade"], self.fw, self.fh)
        self.layers: dict[str, dict[str, np.ndarray]] = {}
        self.blurred: dict = {}
        self.cap_font = _font(int(self.fw * 0.058))
        self.small_font = _font(int(self.fw * 0.032))
        self.title_font = _font(int(self.fw * 0.075))
        self.rng = random.Random(7)
        self.state: dict = {}        # karakter durumları (konum vb.), sahne başında sıfırlanır
        self.blinks: dict = {}

    # --- mekân katmanları (sky+far tek "back" katmanı)
    def scene_layers(self, loc_id: str) -> dict:
        if loc_id in self.layers:
            return self.layers[loc_id]
        L = B.location(self.b, loc_id) or self.b["locations"][0]
        ims = mekan.build(L, (self.fw, self.fh), self.cache / "mekan")
        back = ims["sky"].copy()
        back.alpha_composite(ims["far"])
        out = {"back": np.array(back.convert("RGB")), "mid": np.array(ims["mid"]), "floor": np.array(ims["floor"]),
               "fore": np.array(ims["fore"]), "loc": L}
        self.layers[loc_id] = out
        return out

    def blur_of(self, loc_id: str, name: str, sigma: float) -> np.ndarray:
        key = (loc_id, name, round(sigma))
        if key not in self.blurred:
            im = self.scene_layers(loc_id)[name]
            k = int(sigma * 3) | 1
            self.blurred[key] = cv2.GaussianBlur(im, (k, k), sigma)
        return self.blurred[key]

    # --- karakter yerleşimi
    def slots(self, cast: list[str]) -> dict[str, float]:
        n = len(cast)
        xs = {0: [], 1: [0.5], 2: [0.34, 0.66], 3: [0.24, 0.5, 0.76], 4: [0.18, 0.39, 0.61, 0.82]}[min(n, 4)]
        return {c: xs[i] * self.fw for i, c in enumerate(cast[:4])}

    def camera(self, bt: Beat, sc: dict, shot: dict, t: float) -> tuple[float, float, float, float]:
        """(cx, cy, zoom, açı) — dünya (zoom 1 kare) koordinatında kamera merkezi."""
        zoom, aim = SHOT.get(shot["type"], SHOT["medium"])
        fw, fh = self.fw, self.fh
        floor = fh * mekan.floor_y(fw, fh)
        ch = fh * CHAR_H
        slots = self.slots(sc["cast"])
        focus = shot.get("focus") or (bt.lines[0].speaker if bt.lines else (sc["cast"][0] if sc["cast"] else ""))
        fx = self.state.get(focus, {}).get("x", slots.get(focus, fw / 2))
        if aim == "pair" and len(sc["cast"]) >= 2:
            xs = [self.state.get(c, {}).get("x", slots[c]) for c in sc["cast"][:2]]
            fx = sum(xs) / 2
        fc = B.char(self.b, focus)
        if fc is not None:     # odak karakterin GERÇEK baş yüksekliği (kısa/uzun karakter yüzü kadrajın dışına düşmesin)
            bd = kukla.body_of(fc["look"], 1.0)
            pxu = fh * CHAR_H / 5.4 * (0.98 if fc["look"]["age"] != "child" else 0.9)
            total = 0.12 + bd.hh + 0.13 + bd.torso + bd.leg + 0.15
            face_y = floor - (total - 0.12 - bd.hh * 0.55) * pxu
            chest_y = floor - (total - 0.12 - bd.hh - 0.5) * pxu
        else:
            face_y, chest_y = floor - ch * 0.86, floor - ch * 0.68
        tgt_y = {"body": floor - ch * 0.5, "chest": chest_y, "face": face_y + ch * 0.04, "eyes": face_y - ch * 0.015,
                 "pair": floor - ch * 0.62, "prop": fh / 2}[aim]
        if aim in ("body",) and shot["type"] == "wide":
            fx = fw / 2 + (fx - fw / 2) * 0.35
        u = (t - bt.start) / max(0.3, bt.end - bt.start)
        e = ease(u)
        cx, cy, ang = fx, tgt_y, 0.0
        mv = shot.get("camera", "static")
        if mv == "push_in":
            zoom *= 1 + 0.14 * e
        elif mv == "pull_out":
            zoom *= 1.16 - 0.14 * e
        elif mv in ("pan_left", "pan_right"):
            cx += (1 if mv == "pan_right" else -1) * (e - 0.5) * fw * 0.16
        elif mv in ("tilt_up", "tilt_down"):
            cy += (-1 if mv == "tilt_up" else 1) * (e - 0.5) * fh * 0.08
        elif mv == "crash_zoom":
            zoom *= 1 + 0.32 * ease(min(1.0, (t - bt.start) / 0.28))
        elif mv == "dutch":
            ang = 6.0
            zoom *= 1 + 0.06 * e
        if mv == "handheld" or sc.get("tension", 0) >= 9:
            amp = 1.0 if mv == "handheld" else 0.4
            cx += (math.sin(t * 1.9) * 9 + math.sin(t * 4.3) * 4) * amp
            cy += (math.cos(t * 2.3) * 7 + math.sin(t * 5.1) * 3) * amp
            ang += math.sin(t * 1.3) * 0.6 * amp
        if shot["type"] == "low_angle":
            cy -= fh * 0.04
        elif shot["type"] == "high_angle":
            cy += fh * 0.03
        # kadraj dışına taşma payı (katmanlar PAD kadar geniş)
        lim_x = fw * (mekan.PAD - 1) / 2 * 0.9 + fw / 2 * (1 - 1 / zoom)
        cx = min(fw / 2 + lim_x, max(fw / 2 - lim_x, cx))
        return cx, cy, zoom, ang

    def light(self, sc: dict, t: float, s0: float) -> tuple[float, tuple, tuple]:
        """(ışık düzeyi, ton çarpanı RGB, kenar ışığı rengi)."""
        L = sc.get("lighting", "normal")
        lvl, tint = 1.0, (1.0, 1.0, 1.0)
        rim = tuple(int(c) for c in B_rgb(self.scene_layers(sc["location"])["loc"].get("accent", "#78c8ff")))
        if L == "flicker":
            ph = int(t * 13)
            lvl = 0.55 if (ph * 2654435761) % 7 == 0 or (ph * 97) % 11 == 0 else 1.0
        elif L == "lightning":
            k = (t - s0) % 3.7
            lvl = 2.2 if k < 0.07 or 0.16 < k < 0.21 else 0.85
            rim = (210, 225, 255)
        elif L == "police":
            red = int(t * 2.2) % 2 == 0
            tint = (1.18, 0.86, 0.86) if red else (0.86, 0.92, 1.2)
            rim = (255, 70, 70) if red else (70, 120, 255)
        elif L == "candle":
            lvl = 0.8 + 0.08 * math.sin(t * 9.1) + 0.05 * math.sin(t * 23.0)
            tint = (1.12, 0.98, 0.8)
            rim = (255, 170, 90)
        elif L == "screen_glow":
            tint, rim = (0.88, 1.0, 1.12), (110, 220, 255)
        elif L == "dim":
            lvl = 0.7
        elif L == "sunset":
            tint, rim = (1.15, 0.96, 0.82), (255, 150, 80)
        elif L == "spotlight":
            lvl = 1.1
        return lvl, tint, rim

    # --- karakter pozu
    def pose_for(self, cid: str, bt: Beat, sc: dict, t: float, slots: dict) -> kukla.Pose:
        st = self.state.setdefault(cid, {"x": slots.get(cid, self.fw / 2), "expr": "neutral", "prop": ""})
        p = kukla.Pose()
        speaking = next((ln for ln in bt.lines if ln.speaker == cid and ln.start <= t <= ln.end and not ln.via), None)
        own = next((ln for ln in reversed(bt.lines) if ln.speaker == cid and ln.start <= t + 0.05), None)
        other = next((ln for ln in bt.lines if ln.start <= t <= ln.end and ln.speaker != cid), None)
        if own:
            st["expr"] = own.emotion
        if other and other.emotion in ("angry", "scared") and not own:
            st["expr"] = "worried" if other.emotion == "angry" else "scared"
        p.expression = st["expr"]
        p.breath = math.sin(t * 2.1 + hash(cid) % 7)
        if speaking:
            k = int((t - speaking.start) * FPS)
            if 0 <= k < len(speaking.mouth):
                p.mouth_open = float(speaking.mouth[k])
                p.mouth_wide = float(speaking.wide[k])
            p.head_dy = -0.02 * p.mouth_open
            p.head_tilt = math.sin(t * 2.7) * 2.2
        # bakış: konuşana ya da kameraya
        target = other.speaker if other else None
        if target and target in slots:
            dx = (self.state.get(target, {}).get("x", slots[target]) - st["x"]) / self.fw
            p.look = (max(-1, min(1, dx * 3)), 0.0)
            p.turn = max(-0.45, min(0.45, dx * 1.6))
        elif speaking and len(slots) > 1:
            others = [c for c in slots if c != cid]
            dx = (self.state.get(others[0], {}).get("x", slots[others[0]]) - st["x"]) / self.fw
            p.look = (max(-1, min(1, dx * 2)), 0.0)
            p.turn = max(-0.35, min(0.35, dx * 1.2))
        # göz kırpma
        nb = self.blinks.setdefault(cid, t + self.rng.uniform(1.0, 3.5))
        if t >= nb:
            ph = (t - nb) / 0.14
            p.blink = 1 - abs(ph * 2 - 1) if ph < 1 else 0.0
            if ph >= 1:
                self.blinks[cid] = t + self.rng.uniform(2.2, 5.5)
        # eylem
        act_ln = own if own and own.start <= t else None
        act = act_ln.action if act_ln else "idle"
        u = (t - act_ln.start) if act_ln else 0.0
        e = ease(u / 0.6)
        talk_g = p.mouth_open * 18
        p.arm_l, p.arm_r = (8 + math.sin(t * 1.1) * 1.5, 6), (8 + math.cos(t * 1.3) * 1.5, 6)
        if speaking and act in ("talk", "idle"):
            p.arm_r = (12, 6 - talk_g * 3)
        if act == "point":
            p.arm_r = (8 + 70 * e, 6 + 80 * e)
        elif act == "shrug":
            p.arm_l = p.arm_r = (8 + 18 * e, 6 + 110 * e)
            p.head_tilt = 6 * e
        elif act == "cross_arms":
            p.arm_l = p.arm_r = (10, 6 - 96 * e)
        elif act == "hold_prop":
            p.arm_r = (10, 6 - 112 * e)
            prop = next((x for x in self.b.get("props", [])), None)
            if prop:
                p.prop, p.prop_color = prop["kind"], prop["color"]
        elif act == "gasp":
            p.arm_l = p.arm_r = (14, 6 - 150 * e)
            p.expression = "scared"
        elif act == "nod":
            p.head_dy = abs(math.sin(u * 7)) * 0.05 * (u < 1.2)
        elif act == "shake_head":
            p.turn += math.sin(u * 9) * 0.35 * (u < 1.3)
        elif act == "look_around":
            p.turn = math.sin(u * 2.4) * 0.6
            p.look = (math.sin(u * 2.4), -0.2)
        elif act == "turn":
            p.turn = (1 - e) * 0.9 + e * p.turn
        if act in ("walk_in", "walk_out", "run", "step_back") and act_ln:
            sp = 2.2 if act == "run" else 1.0
            dur = 0.45 if act == "step_back" else 1.3 / sp
            k = min(1.0, u / dur)
            home = slots.get(cid, self.fw / 2)
            side = -1 if home < self.fw / 2 else 1
            if act == "walk_in":
                st["x"] = home + side * self.fw * 0.45 * (1 - ease(k))
            elif act == "walk_out":
                st["x"] = home + side * self.fw * 0.5 * ease(k)
            elif act == "step_back":
                st["x"] = home + side * self.fw * 0.05 * ease(k)
                p.lean = -4 * side
            elif act == "run":
                st["x"] = home + side * self.fw * 0.4 * (1 - ease(k))
                p.lean = 8 * -side
            if k < 1 and act != "step_back":
                p.step, p.stride = u * (11 if act == "run" else 7), 1.0
                p.head_dy = -abs(math.sin(u * 7)) * 0.03
        else:
            st["x"] += (slots.get(cid, st["x"]) - st["x"]) * 0.0   # yerinde kalır
        return p

    # --- tek kare
    def frame(self, bt: Beat, t: float, k: int) -> np.ndarray:
        sc = self.script["scenes"][bt.scene]
        shot = sc["shots"][min(bt.shot, len(sc["shots"]) - 1)]
        lay = self.scene_layers(sc["location"])
        cx, cy, z, ang = self.camera(bt, sc, shot, t)
        fw, fh = self.fw, self.fh
        close = shot["type"] in ("close", "extreme_close", "over_shoulder", "insert")
        sig = 0.0 if not close else (9 if shot["type"] == "extreme_close" else 6)
        back = self.blur_of(sc["location"], "back", sig + 3) if sig else lay["back"]
        frame = warp_layer(back, fw, fh, (cx, cy, z), 0.15)
        for name, dpt in (("mid", 0.55), ("floor", 1.0)):
            src = self.blur_of(sc["location"], name, sig) if sig else lay[name]
            frame = blend(frame, warp_layer(src, fw, fh, (cx, cy, z), dpt))
        lvl, tint, rim = self.light(sc, t, self.scene_start(bt.scene))
        slots = self.slots(sc["cast"])
        floor = fh * mekan.floor_y(fw, fh)
        if shot["type"] == "insert":
            self._insert(frame, shot, sc, t, bt)
        else:
            if not shot.get("focus") or shot.get("focus") not in sc["cast"]:
                cur_ln = next((ln for ln in bt.lines if ln.start <= t <= ln.end and not ln.via), None) or \
                    next((ln for ln in bt.lines if not ln.via and ln.speaker in sc["cast"]), None)
                shot = {**shot, "focus": cur_ln.speaker if cur_ln and cur_ln.speaker in sc["cast"] else (sc["cast"][0] if sc["cast"] else "")}
            order = sorted(sc["cast"], key=lambda c: 0 if c == shot.get("focus") else -1)
            for cid in order:
                c = B.char(self.b, cid)
                if c is None:
                    continue
                pose = self.pose_for(cid, bt, sc, t, slots)
                pose.light = -1 if (self.state[cid]["x"] > fw / 2) else 1
                pose.rim, pose.light_level = rim, lvl
                _wu, hu = kukla.size_u(c["look"])
                px_u = fh * CHAR_H / 5.4 * z * (0.98 if c["look"]["age"] != "child" else 0.9)
                if shot["type"] == "over_shoulder" and cid != (shot.get("focus") or cid) and len(sc["cast"]) > 1:
                    px_u *= 1.25
                part = "head" if shot["type"] == "extreme_close" else ("upper" if z > 2.2 else "full")
                draw_u = min(px_u, PX_CAP)
                img, (fx, fy) = kukla.draw(c["look"], pose, draw_u, part)
                arr = np.asarray(img)
                if px_u > draw_u:
                    s = px_u / draw_u
                    arr = cv2.resize(arr, (int(img.width * s), int(img.height * s)), interpolation=cv2.INTER_LINEAR)
                    fx, fy = fx * s, fy * s
                if shot["type"] == "over_shoulder" and cid != shot.get("focus") and len(sc["cast"]) > 1:
                    arr = np.array(arr)
                    arr[..., :3] = (arr[..., :3] * 0.35).astype(np.uint8)
                    arr = cv2.GaussianBlur(arr, (0, 0), 7)
                    sx = fw * (0.08 if self.state[cid]["x"] < fw / 2 else 0.92)
                else:
                    sx = fw / 2 + (self.state[cid]["x"] - cx) * z
                sy = fh / 2 + (floor - cy) * z
                if part == "full":
                    rw, rh = int(px_u * 1.3), int(px_u * 0.45)
                    sh = np.zeros((rh * 2, rw * 2, 4), np.uint8)
                    cv2.ellipse(sh, (rw, rh), (int(px_u * 0.95), int(px_u * 0.18)), 0, 0, 360, (0, 0, 0, 115), -1)
                    sh = cv2.GaussianBlur(sh, (0, 0), 9)
                    over(frame, sh, int(sx - rw), int(sy - rh))
                over(frame, arr, int(sx - fx), int(sy - fy))
        if "has_fore" not in lay:
            lay["has_fore"] = bool(lay["fore"][..., 3].any())
        if lay["has_fore"] and shot["type"] in ("wide", "two_shot", "high_angle", "low_angle", "medium"):
            frame = blend(frame, warp_layer(lay["fore"], fw, fh, (cx, cy, z), 1.35))
        self._weather(frame, lay["loc"], t, z)
        if sc.get("lighting") == "spotlight":
            frame = cv2.multiply(frame, self._spot(), scale=1 / 255)
        if abs(ang) > 0.05:
            M = cv2.getRotationMatrix2D((fw / 2, fh / 2), ang, 1.0 + abs(ang) * 0.012)
            frame = cv2.warpAffine(frame, M, (fw, fh), borderMode=cv2.BORDER_REFLECT)
        frame = self.grader(frame, k, tint, lvl)
        self._captions(frame, bt, t)
        if bt.scene == 0 and t < 2.6:
            self._label(frame, f"{self.b['title'].upper()}  ·  EP {self.script['ep']}", 1 - max(0.0, (t - 2.0) / 0.6))
        return frame

    def scene_start(self, si: int) -> float:
        return next((bt.start for bt in self._beats if bt.scene == si), 0.0)

    def _spot(self):
        if not hasattr(self, "_spotm"):
            yy, xx = np.mgrid[0:self.fh, 0:self.fw].astype(np.float32)
            d = np.sqrt(((xx - self.fw / 2) / (self.fw * 0.55)) ** 2 + ((yy - self.fh * 0.55) / (self.fh * 0.5)) ** 2)
            self._spotm = cv2.merge([(np.clip(1.0 - d * 0.75, 0.3, 1.0) * 255).astype(np.uint8)] * 3)
        return self._spotm

    def _insert(self, frame, shot, sc, t, bt):
        prop = next((p for p in self.b.get("props", []) if p["id"] == shot.get("prop")), None)
        if prop is None:
            return
        frame[:] = (frame * 0.55).astype(np.uint8)
        size = int(self.fw * 0.95)
        im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        u = size / 0.62
        kukla._prop(d, (size / 2, size / 2), prop["kind"], kukla._rgb(prop["color"]), u, max(2, int(u * 0.02)))
        txt = str(shot.get("text") or "").strip()
        if txt:   # nesnenin üstündeki yazı (saat, ekran, not): senaryodan
            f = _font(int(size * (0.11 if len(txt) <= 8 else 0.06)))
            tw = f.getlength(txt)
            col = (120, 255, 200) if prop["kind"] in ("phone", "usb", "watch") else (40, 30, 30)
            d.text((size / 2 - tw / 2, size * 0.42), txt, font=f, fill=(*col, 255))
        s = 1 + 0.06 * ease((t - bt.start) / max(0.3, bt.end - bt.start))
        im = im.resize((int(size * s), int(size * s)), Image.BICUBIC)
        over(frame, np.array(im), int(self.fw / 2 - im.width / 2), int(self.fh * 0.46 - im.height / 2))

    def _weather(self, frame, loc, t, z):
        w = loc.get("weather")
        fw, fh = self.fw, self.fh
        indoor = loc.get("type") in mekan.INTERIOR
        if w == "rain" and not indoor:
            ov = np.zeros_like(frame)
            rnd = np.random.default_rng(int(t * FPS) % 6)
            n = 260
            xs = rnd.integers(0, fw, n)
            ys = ((rnd.integers(0, fh, n) + int(t * 2600)) % fh)
            L = int(46 * min(2.0, z))
            for x, y in zip(xs.tolist(), ys.tolist()):
                cv2.line(ov, (x, y), (x - 6, y + L), (170, 185, 205), 2, cv2.LINE_AA)
            cv2.addWeighted(frame, 1.0, ov, 0.35, 0, dst=frame)
        elif w == "snow" and not indoor:
            rnd = np.random.default_rng(3)
            n = 180
            xs, ys, r = rnd.integers(0, fw, n), rnd.integers(0, fh, n), rnd.integers(2, 6, n)
            for x, y, rr in zip(xs.tolist(), ys.tolist(), r.tolist()):
                yy = int((y + t * 120 * rr / 3) % fh)
                xx = int(x + math.sin(t + y) * 20)
                cv2.circle(frame, (xx, yy), rr, (235, 238, 245), -1, cv2.LINE_AA)
        elif w == "fog" and not indoor:
            if not hasattr(self, "_fog"):
                g = np.random.default_rng(4).random((24, 14)).astype(np.float32)
                self._fog = cv2.resize(g, (fw * 2, fh), interpolation=cv2.INTER_CUBIC)
            off = int(t * 40) % fw
            m = np.ascontiguousarray(self._fog[:, off:off + fw]) * 0.35
            if not hasattr(self, "_fogc"):
                self._fogc = np.full((fh, fw, 3), (170, 180, 190), np.uint8)
            frame[:] = cv2.blendLinear(self._fogc, frame, m, 1 - m)
        if loc.get("type") == "cliff_lighthouse":
            ov = np.zeros_like(frame)
            ang = t * 1.3
            ox, oy = int(fw * 0.62), int(fh * 0.18)
            L = fw * 1.6
            p1 = (int(ox + math.cos(ang - 0.08) * L), int(oy + math.sin(ang - 0.08) * L * 0.25))
            p2 = (int(ox + math.cos(ang + 0.08) * L), int(oy + math.sin(ang + 0.08) * L * 0.25))
            cv2.fillPoly(ov, [np.array([(ox, oy), p1, p2], np.int32)], (255, 240, 190))
            ov = cv2.GaussianBlur(ov, (0, 0), 25)
            cv2.addWeighted(frame, 1.0, ov, 0.25, 0, dst=frame)

    def _captions(self, frame, bt, t):
        ln = next((x for x in bt.lines if x.start <= t <= x.end + 0.25), None)
        if ln is None:
            return
        words = ln.text.split()
        frac = (t - ln.start) / max(0.2, ln.end - ln.start)
        n = max(1, min(len(words), int(frac * len(words) * 1.08) + 1))
        key = (id(ln), n)
        cache = getattr(self, "_capc", {})
        self._capc = cache
        if key not in cache:
            cache.clear() if len(cache) > 64 else None
            cache[key] = self._cap_img(words, n, ln)
        img = cache[key]
        y = int(self.fh * (0.74 if self.fh > self.fw else 0.82))
        over(frame, img, int(self.fw / 2 - img.shape[1] / 2), y)

    def _cap_img(self, words, n, ln):
        font = self.cap_font
        maxw = int(self.fw * 0.86)
        lines, cur = [], []
        for w in words:
            test = " ".join(cur + [w])
            if cur and font.getlength(test) > maxw:
                lines.append(cur)
                cur = [w]
            else:
                cur.append(w)
        lines.append(cur)
        lh = int(font.size * 1.22)
        W, H = maxw + 40, lh * len(lines) + 30
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        c = B.char(self.b, ln.speaker) if ln.speaker != "narrator" else None
        acc = c["look"]["accent_color"] if c else "#e8a33d"
        k = 0
        for i, row in enumerate(lines):
            text = " ".join(row)
            x = (W - font.getlength(text)) / 2
            for w in row:
                col = (255, 255, 255, 255) if k < n else (255, 255, 255, 0)
                if k == n - 1:
                    col = (*kukla._rgb(acc), 255) if not ln.via else (150, 220, 255, 255)
                if col[3]:
                    d.text((x, 10 + i * lh), w, font=font, fill=col, stroke_width=max(3, font.size // 12), stroke_fill=(0, 0, 0, 235))
                x += font.getlength(w + " ")
                k += 1
        return np.array(im)

    def _label(self, frame, text, alpha):
        if alpha <= 0:
            return
        f = self.small_font
        W = int(f.getlength(text)) + 50
        im = Image.new("RGBA", (W, f.size + 30), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, W - 1, f.size + 29], radius=14, fill=(0, 0, 0, int(120 * alpha)))
        d.text((25, 12), text, font=f, fill=(255, 255, 255, int(230 * alpha)))
        over(frame, np.array(im), int(self.fw / 2 - W / 2), int(self.fh * 0.06))

    def end_card(self, k: int, t: float, dur: float) -> np.ndarray:
        fr = np.zeros((self.fh, self.fw, 3), np.uint8)
        fr[:] = (8, 12, 18)
        im = Image.fromarray(fr)
        d = ImageDraw.Draw(im)
        a = min(1.0, t / 0.4)
        nxt = self.script["ep"] + 1
        tease = self.script.get("teaser") or "Something is still out there."
        tf = self.title_font
        lines = [(f"EPISODE {nxt}", tf, (232, 163, 61)), (tease, self.cap_font, (240, 240, 240)),
                 ("Follow so you don't miss it.", self.small_font, (170, 180, 195))]
        y = int(self.fh * 0.36)
        for text, f, col in lines:
            words, cur, rows = text.split(), [], []
            for w in words:
                if cur and f.getlength(" ".join(cur + [w])) > self.fw * 0.84:
                    rows.append(" ".join(cur))
                    cur = [w]
                else:
                    cur.append(w)
            rows.append(" ".join(cur))
            for r in rows:
                d.text(((self.fw - f.getlength(r)) / 2, y), r, font=f, fill=tuple(int(c * a) for c in col))
                y += int(f.size * 1.3)
            y += int(self.fh * 0.03)
        return self.grader(np.array(im), k)

    # --- bölüt kodlama
    def beat_hash(self, bt: Beat) -> str:
        sc = self.script["scenes"][bt.scene]
        chars = {c: self.b["locks"].get(c) for c in sc["cast"]}
        L = B.location(self.b, sc["location"])
        data = {"v": VERSION, "sc": {k: sc[k] for k in ("location", "cast", "lighting", "tension")}, "shot": sc["shots"][min(bt.shot, len(sc["shots"]) - 1)],
                "lines": [(ln.speaker, ln.text, ln.emotion, ln.action, ln.via, round(ln.start - bt.start, 3)) for ln in bt.lines],
                "dur": round(bt.end - bt.start, 3), "chars": chars, "loc": L, "grade": self.b["style"]["grade"], "fmt": [self.fw, self.fh],
                "first": bt.scene == 0 and bt.start < 2.6, "title": self.b["title"], "ep": self.script["ep"]}
        return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def encode_frames(self, out: Path, nframes: int, make: Callable[[int], np.ndarray]) -> None:
        from studio import common, edit
        ff = common.find_ffmpeg()
        enc = (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0", "-pix_fmt", "yuv420p"]
               if edit.nvenc_ok(ff) else ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p"])
        tmp = out.with_suffix(".part.mp4")
        cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.fw}x{self.fh}", "-r", str(FPS),
               "-i", "-", *enc, "-r", str(FPS), str(tmp)]
        flags = 0x00004000 | 0x08000000 if os.name == "nt" else 0   # BELOW_NORMAL + CREATE_NO_WINDOW
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=flags)
        try:
            for i in range(nframes):
                if self.cancel():
                    raise RuntimeError("iptal")
                p.stdin.write(np.ascontiguousarray(make(i)).tobytes())
            p.stdin.close()
            if p.wait() != 0:
                raise RuntimeError("ffmpeg bölüt kodlayamadı")
        except BaseException:
            p.kill()
            tmp.unlink(missing_ok=True)
            raise
        os.replace(tmp, out)

    def render(self, only_scenes: Optional[set] = None) -> dict:
        self.progress("ses ve zaman çizelgesi", 2)
        beats, total, segs = build_timeline(self.b, self.script, self.cache / "ses",
                                            lambda s, p: self.progress(s, 2 + p * 0.18))
        self._beats = beats
        END = 2.6
        seg_dir = self.cache / "bolut"
        seg_dir.mkdir(parents=True, exist_ok=True)
        parts, rendered = [], 0
        tot_frames = sum(max(1, round((bt.end - bt.start) * FPS)) for bt in beats)
        done_frames = 0
        for bi, bt in enumerate(beats):
            if bt.first_in_scene:
                self.state, self.blinks = {}, {}
            n = max(1, round((bt.end - bt.start) * FPS))
            h = self.beat_hash(bt)
            f = seg_dir / f"b{bi:03d}_{h}.mp4"
            if not f.exists() or (only_scenes is not None and bt.scene in only_scenes):
                self.progress(f"çekim {bi + 1}/{len(beats)} çiziliyor", 20 + 70 * done_frames / tot_frames)
                self.encode_frames(f, n, lambda i, bt=bt: self.frame(bt, bt.start + i / FPS, i))
                rendered += 1
            else:   # önbellekten; karakter konum durumu yine ilerlesin
                for i in range(0, n, 6):
                    sc = self.script["scenes"][bt.scene]
                    for cid in sc["cast"]:
                        self.pose_for(cid, bt, sc, bt.start + i / FPS, self.slots(sc["cast"]))
            parts.append(f)
            done_frames += n
        endf = seg_dir / f"end_{hashlib.sha1((self.script.get('teaser', '') + str(self.script['ep']) + str(VERSION) + str(self.fw)).encode()).hexdigest()[:10]}.mp4"
        if not endf.exists():
            self.encode_frames(endf, int(END * FPS), lambda i: self.end_card(i, i / FPS, END))
        parts.append(endf)
        self.progress("ses miksajı", 92)
        # bölütlerin gerçek toplam süresi (yuvarlama) sesle hizalansın
        video_len = sum(max(1, round((bt.end - bt.start) * FPS)) for bt in beats) / FPS
        mix = mix_audio(self.script, beats, video_len, segs, END)
        wav = sesler.write_wav(self.cache / "miks.wav", mix)
        lst = self.cache / "bolutler.txt"
        lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        self.out.mkdir(parents=True, exist_ok=True)
        final = self.out / "bolum.mp4"
        from studio import common
        ff = common.find_ffmpeg()
        tmp = self.out / "bolum.part.mp4"
        cmd = [ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav), "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
               "-movflags", "+faststart", str(tmp)]
        r = subprocess.run(cmd, capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode != 0:
            raise RuntimeError("son birleştirme başarısız: " + r.stderr.decode(errors="ignore")[-300:])
        os.replace(tmp, final)
        timeline = [{"scene": bt.scene, "shot": bt.shot, "start": round(bt.start, 2), "end": round(bt.end, 2),
                     "lines": [{"speaker": ln.speaker, "text": ln.text, "start": round(ln.start, 2), "end": round(ln.end, 2),
                                "via": ln.via} for ln in bt.lines]} for bt in beats]
        return {"file": str(final), "duration": round(video_len + END, 2), "story_end": round(video_len, 2), "beats": len(beats),
                "rendered": rendered, "cached": len(beats) - rendered, "timeline": timeline, "tts": sesler.tts_ready(),
                "fps": FPS, "size": [self.fw, self.fh]}

    def storyboard(self, path: Path, per_row: int = 4, thumb_w: int = 270) -> Path:
        """Her çekimin ortasından bir kare: storyboard sayfası (PNG)."""
        beats = getattr(self, "_beats", None)
        if beats is None:
            beats, _t, _s = build_timeline(self.b, self.script, self.cache / "ses")
            self._beats = beats
        th = int(thumb_w * self.fh / self.fw)
        rows = math.ceil(len(beats) / per_row)
        sheet = Image.new("RGB", (per_row * (thumb_w + 12) + 12, rows * (th + 46) + 12), (10, 14, 20))
        d = ImageDraw.Draw(sheet)
        f = _font(16)
        self.state, self.blinks = {}, {}
        for i, bt in enumerate(beats):
            if bt.first_in_scene:
                self.state, self.blinks = {}, {}
            t = (bt.start + bt.end) / 2
            fr = Image.fromarray(self.frame(bt, t, i)).resize((thumb_w, th), Image.BILINEAR)
            x, y = 12 + (i % per_row) * (thumb_w + 12), 12 + (i // per_row) * (th + 46)
            sheet.paste(fr, (x, y))
            sc = self.script["scenes"][bt.scene]
            shot = sc["shots"][min(bt.shot, len(sc["shots"]) - 1)]
            d.text((x, y + th + 4), f"S{bt.scene + 1}.{bt.shot + 1} {shot['type']} / {shot['camera']}", font=f, fill=(200, 210, 220))
            d.text((x, y + th + 23), f"{bt.start:.1f}-{bt.end:.1f} sn  {sc['purpose']}", font=f, fill=(140, 150, 160))
        path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(path)
        return path


def B_rgb(h: str) -> tuple:
    return kukla._rgb(h if isinstance(h, str) and h.startswith("#") else "#78c8ff")
