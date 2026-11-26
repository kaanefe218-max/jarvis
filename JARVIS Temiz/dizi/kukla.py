"""Kodla çizilen 2D "cut-out" karakter (kukla). Görünüş YALNIZ Bible'daki `look` parametrelerinden gelir → bölümler arası birebir aynı.

Her kare için `Pose` (ifade, ağız açıklığı/genişliği, göz kırpma, bakış, baş dönüşü/eğimi, kollar, bacak adımı, nefes, ışık yönü,
kenar ışığı rengi) verilir; çizim 2x süper örneklemeyle (yumuşak kenar) yapılır. Gölge: şekil önce gölge renginde, sonra ışık yönüne
kaydırılmış aydınlık hâliyle çizilir (cel-shading); karşı tarafa ince kenar ışığı (rim light) eklenir.
Birim `u` = baş yüksekliği; yetişkin ≈5,2 baş boyunda.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from . import bible as B

SS = 2


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a, b, t: float):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _shade(c, k: float = 0.72):
    return tuple(int(v * k) for v in c)


def _lift(c, k: float = 0.25):
    return _mix(c, (255, 255, 255), k)


OUTLINE = (22, 20, 30)
EXPR = {  # brow_l, brow_r (açı derece: + = iç uç aşağı/kızgın), brow_y (+ yukarı), eye_open, pupil, mouth_curve (+ gülümseme), mouth_skew
    "neutral": (0, 0, 0.0, 1.0, 1.0, 0.0, 0.0), "happy": (-6, -6, 0.05, 0.82, 1.0, 0.9, 0.0),
    "sad": (-18, -18, 0.02, 0.78, 1.0, -0.7, 0.0), "angry": (22, 22, -0.05, 0.86, 0.9, -0.5, 0.0),
    "scared": (-22, -22, 0.12, 1.25, 0.65, -0.3, 0.0), "surprised": (-8, -8, 0.16, 1.32, 0.7, 0.0, 0.0),
    "suspicious": (16, -4, -0.02, 0.62, 1.0, -0.15, 0.35), "determined": (12, 12, -0.03, 0.92, 1.0, -0.2, 0.0),
    "worried": (-16, -16, 0.06, 1.05, 0.9, -0.45, 0.0), "smirk": (-2, 12, 0.03, 0.88, 1.0, 0.5, 0.6),
}


@dataclass
class Pose:
    expression: str = "neutral"
    mouth_open: float = 0.0          # 0..1 (sesten)
    mouth_wide: float = 0.5          # 0 = O, 1 = E
    blink: float = 0.0               # 0 açık … 1 kapalı
    look: tuple = (0.0, 0.0)         # göz bebeği (-1..1, -1..1)
    turn: float = 0.0                # baş/vücut yönü (-1 sola … 1 sağa)
    head_tilt: float = 0.0           # derece
    head_dy: float = 0.0             # u
    arm_l: tuple = (8.0, 6.0)        # (omuz açısı, ön kol açısı) dikeyden; + dışa, - içe
    arm_r: tuple = (8.0, 6.0)
    step: float = 0.0                # yürüme evresi (radyan); 0 = duruş
    stride: float = 0.0              # adım genliği (0..1)
    breath: float = 0.0              # -1..1
    lean: float = 0.0                # derece (gövde eğimi)
    light: float = -1.0              # ışık yönü: -1 soldan, 1 sağdan
    rim: tuple = (120, 200, 255)     # kenar ışığı rengi
    light_level: float = 1.0         # sahne ışığı çarpanı (karartma/şimşek)
    prop: str = ""                   # elde tutulan nesne türü
    prop_color: str = "#c9a227"


@dataclass
class Body:
    look: dict
    u: float                          # piksel / baş (SS dahil)
    hw: float = 0.92
    hh: float = 1.04
    torso: float = 1.8
    leg: float = 2.05
    shoulder: float = 1.3
    hip: float = 1.0
    skin: tuple = (230, 190, 160)
    colors: dict = field(default_factory=dict)


def body_of(look: dict, u: float) -> Body:
    L = B.clean_look(look)
    hw, hh = {"round": (1.0, 1.0), "oval": (0.9, 1.06), "square": (0.96, 1.0), "long": (0.82, 1.12)}[L["head"]]
    sh, hip = {"slim": (1.12, 0.92), "average": (1.3, 1.0), "broad": (1.62, 1.12), "child": (1.0, 0.86)}[L["build"]]
    torso, leg = 1.62, 1.95
    if L["age"] == "child" or L["build"] == "child":
        torso, leg, sh, hip = 1.35, 1.35, 1.0, 0.86
    elif L["age"] == "teen":
        torso, leg = 1.7, 1.9
    elif L["age"] == "elder":
        torso, leg = 1.75, 1.9
    h = L["height"]
    torso, leg = torso * (0.9 + 0.1 * h), leg * h
    b = Body(L, u, hw, hh, torso, leg, sh, hip, _rgb(B.SKIN[L["skin"]]))
    b.colors = {"hair": _rgb(B.HAIR_COLOR[L["hair_color"]]), "eye": _rgb(B.EYES[L["eyes"]]), "top": _rgb(L["top_color"]),
                "accent": _rgb(L["accent_color"]), "pants": _rgb(L["pants_color"])}
    if L["top"] == "lab_coat":
        b.colors["top"] = (236, 238, 240)
    return b


def size_u(look: dict) -> tuple[float, float]:
    b = body_of(look, 1.0)
    return 3.8, 0.12 + b.hh + 0.18 + b.torso + b.leg + 0.25


def draw(look: dict, pose: Pose, px_per_u: float, part: str = "full") -> tuple[Image.Image, tuple[float, float]]:
    """Karakteri çizer. Dönüş: (RGBA görüntü, (ayak_x, ayak_y) piksel; part='upper'/'head' ise kesik görüntüde ayak sanal noktadır)."""
    u = px_per_u * SS
    b = body_of(look, u)
    wu, hu = size_u(look)
    top_cut = 0.0
    bottom_u = {"full": hu, "upper": 0.12 + b.hh + 0.18 + b.torso * 0.95, "head": 0.12 + b.hh + 0.55}[part]
    W, H = int(wu * u), int(bottom_u * u)
    img = Image.new("RGBA", (max(8, W), max(8, H)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = W / 2 + pose.lean * 0.02 * u
    lvl = max(0.25, min(1.6, pose.light_level))

    def col(c):
        return tuple(min(255, int(v * lvl)) for v in c)

    def P(x, y):
        return (cx + x * u, (y - top_cut) * u)

    breath = pose.breath * 0.012
    head_top = 0.12 + pose.head_dy
    neck_y = 0.12 + b.hh - 0.04
    sh_y = neck_y + 0.13 + breath
    hip_y = sh_y + b.torso * (1 - breath * 0.5)
    foot_y = hip_y + b.leg
    L = b.look
    ow = max(1, int(0.022 * u))
    lit = pose.light
    rim = pose.rim

    # ---- bacaklar
    def leg(side):
        ph = pose.step + (0 if side < 0 else math.pi)
        a = math.sin(ph) * 28 * pose.stride
        hx = side * b.hip * 0.24
        top = P(hx, hip_y - 0.05)
        ang = math.radians(a)
        kx, ky = hx + math.sin(ang) * b.leg * 0.5, hip_y + math.cos(ang) * b.leg * 0.5
        bend = math.radians(a + max(0.0, -math.sin(ph)) * 35 * pose.stride)
        fx, fy = kx + math.sin(bend) * b.leg * 0.5, ky + math.cos(bend) * b.leg * 0.5
        lift = max(0.0, math.sin(ph)) * 0.08 * pose.stride
        wpx = int(0.36 * u * (1.1 if L["build"] == "broad" else 1.0))
        pants = col(b.colors["pants"])
        if L["top"] == "dress":
            pants = col(b.skin)
            wpx = int(wpx * 0.7)
        pts = [top, P(kx, ky), P(fx, fy - lift)]
        d.line(pts, fill=OUTLINE, width=wpx + 2 * ow, joint="curve")
        d.line(pts, fill=_shade(pants, 0.85 if side * lit < 0 else 1.0), width=wpx, joint="curve")
        sx, sy = P(fx, fy - lift)
        d.ellipse([sx - 0.26 * u + side * 0.06 * u, sy - 0.11 * u, sx + 0.26 * u + side * 0.06 * u, sy + 0.12 * u],
                  fill=col((32, 30, 38)), outline=OUTLINE, width=ow)

    if part == "full":
        leg(-1)
        leg(1)

    # ---- gövde / üst giysi
    swid, hwid = b.shoulder / 2, b.hip / 2
    long_top = L["top"] in ("raincoat", "lab_coat", "coat")
    bottom = hip_y + (b.leg * 0.45 if long_top else 0.12)
    if L["top"] == "dress":
        bottom = hip_y + b.leg * 0.42
    flare = 0.18 if L["top"] in ("dress", "coat", "raincoat") else 0.02
    torso_pts = [P(-swid, sh_y + 0.04), P(-swid * 0.35, sh_y - 0.06), P(swid * 0.35, sh_y - 0.06), P(swid, sh_y + 0.04),
                 P(hwid + flare, bottom), P(-hwid - flare, bottom)]
    top = col(b.colors["top"])
    d.polygon(torso_pts, fill=_shade(top), outline=OUTLINE, width=ow)
    d.polygon([(x + lit * 0.05 * u, y + 0.02 * u) for x, y in torso_pts[:4]] +
              [(torso_pts[4][0] + lit * 0.02 * u, torso_pts[4][1] - 0.03 * u),
               (torso_pts[5][0] + lit * 0.12 * u, torso_pts[5][1] - 0.03 * u)], fill=top)
    _rim_line(d, [torso_pts[0], torso_pts[5]] if lit > 0 else [torso_pts[3], torso_pts[4]], rim, ow)
    acc = col(b.colors["accent"])
    t = L["top"]
    if t in ("jacket", "suit", "lab_coat", "coat", "raincoat"):
        d.polygon([P(-0.14, sh_y - 0.05), P(0.14, sh_y - 0.05), P(0.05, sh_y + 0.75), P(-0.05, sh_y + 0.75)], fill=acc)
        d.line([P(-0.15, sh_y - 0.04), P(0.0, sh_y + 0.7)], fill=_shade(top, 0.55), width=ow * 2)
        d.line([P(0.15, sh_y - 0.04), P(0.0, sh_y + 0.7)], fill=_shade(top, 0.55), width=ow * 2)
        if t == "suit":
            d.polygon([P(-0.05, sh_y + 0.02), P(0.05, sh_y + 0.02), P(0.03, sh_y + 0.6), P(0, sh_y + 0.68), P(-0.03, sh_y + 0.6)],
                      fill=_shade(acc, 0.6))
        if t == "raincoat":
            for k in range(3):
                bx, by = P(0.09, sh_y + 0.9 + k * 0.35)
                d.ellipse([bx - 0.04 * u, by - 0.04 * u, bx + 0.04 * u, by + 0.04 * u], fill=_shade(top, 0.5))
            d.line([P(-swid * 0.6, sh_y + 0.2), P(-hwid * 0.7, bottom - 0.2)], fill=_lift(top, 0.35), width=ow * 2)
        if t == "coat":
            d.rectangle([P(-hwid - 0.02, hip_y - 0.12), P(hwid + 0.02, hip_y - 0.02)], fill=_shade(top, 0.55))
    elif t == "hoodie":
        d.ellipse([*P(-0.42, sh_y - 0.22), *P(0.42, sh_y + 0.18)], fill=_shade(top, 0.8), outline=OUTLINE, width=ow)
        d.rectangle([P(-0.36, hip_y - 0.55), P(0.36, hip_y - 0.2)], fill=_shade(top, 0.88), outline=_shade(top, 0.6), width=ow)
        for s in (-1, 1):
            d.line([P(s * 0.07, sh_y + 0.02), P(s * 0.09, sh_y + 0.42)], fill=acc, width=ow * 2)
    elif t == "uniform":
        d.rectangle([P(0.12, sh_y + 0.3), P(0.42, sh_y + 0.55)], outline=_shade(top, 0.55), width=ow)
        for s in (-1, 1):
            d.rectangle([P(s * swid * 0.95 - 0.12, sh_y - 0.02), P(s * swid * 0.95 + 0.12, sh_y + 0.07)], fill=acc)
    elif t in ("sweater", "tshirt", "dress"):
        d.arc([*P(-0.22, sh_y - 0.16), *P(0.22, sh_y + 0.16)], 0, 180, fill=_shade(top, 0.6), width=ow * 3)
        if t == "sweater":
            for k in range(4):
                y = hip_y - 0.05 - k * 0.04
                d.line([P(-hwid, y), P(hwid, y)], fill=_shade(top, 0.8), width=ow)
    if L["accessory"] == "badge":
        bx, by = P(-0.32, sh_y + 0.42)
        r = 0.09 * u
        d.polygon([(bx, by - r), (bx + r * 0.9, by - r * 0.3), (bx + r * 0.6, by + r), (bx - r * 0.6, by + r), (bx - r * 0.9, by - r * 0.3)],
                  fill=(220, 180, 60), outline=OUTLINE, width=max(1, ow // 2))
    if L["accessory"] == "scarf":
        d.rounded_rectangle([P(-0.38, sh_y - 0.12), P(0.38, sh_y + 0.1)], radius=0.08 * u, fill=acc, outline=OUTLINE, width=ow)
        d.polygon([P(0.12, sh_y), P(0.3, sh_y), P(0.26, sh_y + 0.75), P(0.1, sh_y + 0.72)], fill=_shade(acc, 0.85), outline=OUTLINE,
                  width=ow)

    # ---- boyun
    nw = 0.16 if L["build"] != "broad" else 0.2
    d.rectangle([P(-nw, neck_y - 0.05), P(nw, sh_y + 0.02)], fill=_shade(col(b.skin), 0.8))

    # ---- baş (eğimli: ayrı katmanda çizilip döndürülür)
    head = _head(b, pose, col, u, ow)
    if abs(pose.head_tilt) > 0.3:
        head = head.rotate(pose.head_tilt, resample=Image.BICUBIC, center=(head.width / 2, head.height * 0.8))
    hx, hy = P(-head.width / (2 * u), head_top - 0.55)
    img.alpha_composite(head, (int(hx), int(hy)))

    # ---- kollar (en son: göğsün önüne geçebilir)
    sleeve = top if t not in ("tshirt", "dress") else top
    for side, (a1, a2) in ((-1, pose.arm_l), (1, pose.arm_r)):
        _arm(d, P, side, swid, sh_y, a1, a2, col(b.skin), sleeve, t, ow, u, lit)
    if pose.prop:
        a1, a2 = pose.arm_r
        hxp, hyp = _hand_pos(1, swid, sh_y, a1, a2)
        _prop(d, P(hxp, hyp), pose.prop, _rgb(pose.prop_color), u, ow)

    out = img.reduce(SS) if SS > 1 else img
    return out, (out.width / 2, foot_y * px_per_u)


def _rim_line(d, pts, rim, ow):
    d.line(pts, fill=rim, width=max(1, ow))


def _hand_pos(side, swid, sh_y, a1, a2):
    r1, r2 = math.radians(a1), math.radians(a2)
    ex, ey = side * (swid - 0.08) + side * math.sin(r1) * 0.86, sh_y + 0.08 + math.cos(r1) * 0.86
    return ex + side * math.sin(r2) * 0.8, ey + math.cos(r2) * 0.8


def _arm(d, P, side, swid, sh_y, a1, a2, skin, sleeve, top, ow, u, lit):
    sx, sy = side * (swid - 0.08), sh_y + 0.08
    r1, r2 = math.radians(a1), math.radians(a2)
    ex, ey = sx + side * math.sin(r1) * 0.86, sy + math.cos(r1) * 0.86
    hx, hy = ex + side * math.sin(r2) * 0.8, ey + math.cos(r2) * 0.8
    w = int(0.27 * u)
    up = sleeve
    fore = skin if top in ("tshirt", "dress") else sleeve
    shade = 0.82 if side * lit < 0 else 1.0
    d.line([P(sx, sy), P(ex, ey)], fill=OUTLINE, width=w + 2 * ow, joint="curve")
    d.line([P(ex, ey), P(hx, hy)], fill=OUTLINE, width=int(w * 0.9) + 2 * ow, joint="curve")
    d.line([P(sx, sy), P(ex, ey)], fill=_shade(up, shade), width=w, joint="curve")
    sx_, sy_ = P(sx, sy)
    d.ellipse([sx_ - w * 0.62, sy_ - w * 0.55, sx_ + w * 0.62, sy_ + w * 0.6], fill=_shade(up, shade))
    d.line([P(ex, ey), P(hx, hy)], fill=_shade(fore, shade), width=int(w * 0.9), joint="curve")
    ex_, ey_ = P(ex, ey)
    d.ellipse([ex_ - w / 2, ey_ - w / 2, ex_ + w / 2, ey_ + w / 2], fill=_shade(up, shade))
    px, py = P(hx, hy)
    r = 0.13 * u
    d.ellipse([px - r, py - r, px + r, py + r], fill=skin, outline=OUTLINE, width=ow)


def _prop(d, pt, kind, color, u, ow):
    x, y = pt
    s = 0.32 * u
    if kind in ("phone", "usb"):
        d.rounded_rectangle([x - s * 0.45, y - s * 0.85, x + s * 0.45, y + s * 0.5], radius=s * 0.12, fill=(30, 32, 40), outline=OUTLINE,
                            width=ow)
        d.rectangle([x - s * 0.36, y - s * 0.72, x + s * 0.36, y + s * 0.36], fill=_lift(color, 0.45))
    elif kind == "key":
        d.ellipse([x - s * 0.35, y - s * 0.9, x + s * 0.35, y - s * 0.2], outline=color, width=int(s * 0.14))
        d.line([(x, y - s * 0.2), (x, y + s * 0.8)], fill=color, width=int(s * 0.16))
        d.line([(x, y + s * 0.55), (x + s * 0.3, y + s * 0.55)], fill=color, width=int(s * 0.14))
    elif kind in ("letter", "photo", "map"):
        d.rectangle([x - s * 0.7, y - s * 0.5, x + s * 0.7, y + s * 0.5], fill=(235, 228, 210) if kind != "photo" else color,
                    outline=OUTLINE, width=ow)
        if kind == "letter":
            for k in range(3):
                d.line([(x - s * 0.5, y - s * 0.2 + k * s * 0.2), (x + s * 0.5, y - s * 0.2 + k * s * 0.2)], fill=(90, 90, 100), width=ow)
    elif kind in ("coin", "watch"):
        d.ellipse([x - s * 0.4, y - s * 0.4, x + s * 0.4, y + s * 0.4], fill=color, outline=OUTLINE, width=ow)
    elif kind == "vial":
        d.rounded_rectangle([x - s * 0.18, y - s * 0.8, x + s * 0.18, y + s * 0.5], radius=s * 0.15, fill=color, outline=OUTLINE, width=ow)
    elif kind == "mask":
        d.ellipse([x - s * 0.6, y - s * 0.7, x + s * 0.6, y + s * 0.6], fill=(235, 235, 235), outline=OUTLINE, width=ow)
        for k in (-1, 1):
            d.ellipse([x + k * s * 0.25 - s * 0.12, y - s * 0.25, x + k * s * 0.25 + s * 0.12, y - s * 0.05], fill=(10, 10, 10))
    else:  # box
        d.rectangle([x - s * 0.6, y - s * 0.5, x + s * 0.6, y + s * 0.5], fill=color, outline=OUTLINE, width=ow)
        d.line([(x - s * 0.6, y - s * 0.15), (x + s * 0.6, y - s * 0.15)], fill=_shade(color, 0.6), width=ow)


def _head(b: Body, pose: Pose, col, u: float, ow: int) -> Image.Image:
    L = b.look
    W, H = int(1.9 * u), int(1.75 * u)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = W / 2, 0.55 * u + b.hh * u / 2

    def P(x, y):
        return (cx + x * u, cy + y * u)
    hw, hh = b.hw / 2, b.hh / 2
    skin = col(b.skin)
    hair = col(b.colors["hair"])
    tr = max(-1.0, min(1.0, pose.turn))
    fx = tr * 0.16
    lit = pose.light
    style = L["hair_style"]
    # arka saç
    if style in ("long", "bob", "ponytail"):
        if style == "long":
            d.rounded_rectangle([*P(-hw - 0.08, -hh * 0.4), *P(hw + 0.08, hh + 0.55)], radius=0.3 * u, fill=_shade(hair, 0.85),
                                outline=OUTLINE, width=ow)
        elif style == "bob":
            d.rounded_rectangle([*P(-hw - 0.07, -hh * 0.5), *P(hw + 0.07, hh * 0.85)], radius=0.25 * u, fill=_shade(hair, 0.85),
                                outline=OUTLINE, width=ow)
        else:
            s = -1 if tr > 0 else 1
            d.ellipse([*P(s * (hw + 0.05) - 0.18, -0.1), *P(s * (hw + 0.05) + 0.18, hh + 0.45)], fill=_shade(hair, 0.85),
                      outline=OUTLINE, width=ow)
    if style == "bun":
        d.ellipse([*P(-0.26, -hh - 0.32), *P(0.26, -hh + 0.12)], fill=hair, outline=OUTLINE, width=ow)
    # kulaklar
    for s in (-1, 1):
        if tr * s < -0.45:
            continue
        ex = s * (hw - 0.02) + fx * 0.3
        d.ellipse([*P(ex - 0.1, -0.12), *P(ex + 0.1, 0.16)], fill=_shade(skin, 0.86), outline=OUTLINE, width=ow)
        if L["accessory"] == "earring":
            d.ellipse([*P(ex - 0.035, 0.15), *P(ex + 0.035, 0.22)], fill=col(b.colors["accent"]))
    # yüz şekli: gölge + aydınlık
    box = [*P(-hw, -hh), *P(hw, hh)]
    if L["head"] == "square":
        d.rounded_rectangle(box, radius=0.28 * u, fill=_shade(skin), outline=OUTLINE, width=ow)
        d.rounded_rectangle([box[0] + lit * 0.06 * u + 0.05 * u, box[1] + 0.03 * u, box[2] + lit * 0.06 * u - 0.05 * u, box[3] - 0.05 * u],
                            radius=0.25 * u, fill=skin)
    else:
        d.ellipse(box, fill=_shade(skin), outline=OUTLINE, width=ow)
        d.ellipse([box[0] + lit * 0.07 * u + 0.05 * u, box[1] + 0.03 * u, box[2] + lit * 0.07 * u - 0.05 * u, box[3] - 0.05 * u], fill=skin)
    d.arc(box, 100 if lit > 0 else -80, 260 if lit > 0 else 80, fill=pose.rim, width=max(1, ow))
    # izler (yanak/çene)
    mark = L["mark"]
    if mark in ("beard", "stubble"):
        c = _shade(hair, 0.9) if mark == "beard" else _mix(skin, hair, 0.35)
        d.chord([*P(-hw + 0.04, -hh * 0.1), *P(hw - 0.04, hh + 0.02)], 0, 180, fill=c)
        d.ellipse([*P(fx - 0.2, hh * 0.42), *P(fx + 0.2, hh * 0.78)], fill=skin)   # ağız çevresi açık
    if mark == "freckles":
        for s in (-1, 1):
            for k, (dx, dy) in enumerate(((0.0, 0.0), (0.06, 0.04), (-0.05, 0.05), (0.03, -0.04))):
                x, y = P(fx + s * 0.26 + dx, 0.12 + dy)
                r = 0.012 * u
                d.ellipse([x - r, y - r, x + r, y + r], fill=_shade(skin, 0.62))
    if mark == "mole":
        x, y = P(fx + 0.24, 0.24)
        d.ellipse([x - 0.02 * u, y - 0.02 * u, x + 0.02 * u, y + 0.02 * u], fill=_shade(skin, 0.45))
    if mark == "scar":
        d.line([P(fx + 0.12, -0.12), P(fx + 0.3, 0.18)], fill=_shade(skin, 0.55), width=ow * 2)
    # gözler
    e = EXPR.get(pose.expression, EXPR["neutral"])
    bl, br, by, eo, pup, curve, skew = e
    openk = max(0.0, eo * (1 - pose.blink))
    ey = -0.02 - by * 0.3
    for s, brow in ((-1, bl), (1, br)):
        ex = fx + s * 0.2
        if L["mark"] == "eyepatch" and s == 1:
            d.ellipse([*P(ex - 0.12, ey - 0.1), *P(ex + 0.12, ey + 0.1)], fill=(18, 18, 22))
            d.line([P(-hw, -hh * 0.4), P(hw, -hh * 0.1)], fill=(18, 18, 22), width=ow * 2)
            continue
        ew, eh = 0.115, 0.085 * openk
        if eh < 0.012:
            d.line([P(ex - ew, ey), P(ex + ew, ey)], fill=OUTLINE, width=ow * 2)
        else:
            d.ellipse([*P(ex - ew, ey - eh), *P(ex + ew, ey + eh)], fill=(248, 248, 250), outline=OUTLINE, width=ow)
            lx, ly = pose.look
            ir = min(0.07, eh * 0.95 + 0.01)
            ix, iy = ex + lx * 0.045 + tr * 0.02, ey + ly * 0.03
            d.ellipse([*P(ix - ir * 0.95, iy - ir), *P(ix + ir * 0.95, iy + ir)], fill=col(b.colors["eye"]))
            pr = ir * 0.5 * pup
            d.ellipse([*P(ix - pr, iy - pr), *P(ix + pr, iy + pr)], fill=(10, 10, 14))
            hx, hy = P(ix - ir * 0.35, iy - ir * 0.4)
            d.ellipse([hx - 0.016 * u, hy - 0.016 * u, hx + 0.016 * u, hy + 0.016 * u], fill=(255, 255, 255))
            if openk < 0.85:   # üst göz kapağı
                d.chord([*P(ex - ew - 0.01, ey - 0.09), *P(ex + ew + 0.01, ey - eh * 0.2)], 180, 360, fill=_shade(skin, 0.92))
        # kaş (+ açı: iç uç aşağı)
        a = math.radians(brow) * s * -1
        bx0, by0 = ex - 0.12, ey - 0.15 - by
        bx1, by1 = ex + 0.12, ey - 0.15 - by
        inner = 1 if s == -1 else 0
        dy = math.sin(a) * 0.12
        pts = [P(bx0, by0 + (dy if inner == 0 else -dy) * 0), P(bx1, by1)]
        if s == -1:
            pts = [P(bx0, by0 + math.sin(math.radians(brow)) * -0.06), P(bx1, by1 + math.sin(math.radians(brow)) * 0.06)]
        else:
            pts = [P(bx0, by0 + math.sin(math.radians(brow)) * 0.06), P(bx1, by1 + math.sin(math.radians(brow)) * -0.06)]
        d.line(pts, fill=_shade(hair, 0.8), width=int(0.045 * u))
        if L["age"] == "elder":
            d.arc([*P(ex - 0.2, ey - 0.02), *P(ex - 0.08, ey + 0.1)], 90, 200, fill=_shade(skin, 0.7), width=ow)
    if L["accessory"] == "glasses":
        for s in (-1, 1):
            ex = fx + s * 0.2
            d.rounded_rectangle([*P(ex - 0.15, ey - 0.11), *P(ex + 0.15, ey + 0.11)], radius=0.05 * u, outline=(40, 40, 48),
                                width=int(0.025 * u))
        d.line([P(fx - 0.05, ey - 0.02), P(fx + 0.05, ey - 0.02)], fill=(40, 40, 48), width=int(0.025 * u))
    # burun
    nx = fx * 1.3
    d.line([P(nx + 0.02 * (1 if lit < 0 else -1), 0.06), P(nx + 0.05 * (1 if tr >= 0 else -1), 0.2), P(nx - 0.02, 0.22)],
           fill=_shade(skin, 0.68), width=ow, joint="curve")
    # ağız
    mo = max(0.0, min(1.0, pose.mouth_open))
    mw = 0.13 + 0.07 * pose.mouth_wide - 0.04 * (1 - pose.mouth_wide) * mo
    my = 0.36
    mx = fx * 1.15 + skew * 0.04
    if mark == "mustache":
        d.chord([*P(mx - 0.2, my - 0.12), *P(mx + 0.2, my + 0.05)], 180, 360, fill=_shade(hair, 0.9))
    if mo < 0.08:
        c = curve * 0.05
        d.line([P(mx - mw, my - c - skew * 0.02), P(mx, my + c * 0.6), P(mx + mw, my - c + skew * 0.03)], fill=(110, 40, 45),
               width=int(0.03 * u), joint="curve")
    else:
        h = 0.05 + 0.15 * mo
        d.ellipse([*P(mx - mw, my - h * 0.35 - curve * 0.02), *P(mx + mw, my + h * 0.75)], fill=(70, 20, 28), outline=OUTLINE, width=ow)
        if mo > 0.3:
            d.chord([*P(mx - mw * 0.85, my - h * 0.35), *P(mx + mw * 0.85, my + h * 0.1)], 180, 360, fill=(240, 240, 240))
            d.chord([*P(mx - mw * 0.6, my + h * 0.2), *P(mx + mw * 0.6, my + h * 0.75)], 180, 360, fill=(190, 80, 90))
    # ön saç
    _front_hair(d, P, style, hw, hh, hair, ow, u, tr)
    acc = L["accessory"]
    if acc == "cap":
        accent = col(b.colors["accent"])
        d.chord([*P(-hw - 0.02, -hh - 0.12), *P(hw + 0.02, -hh * 0.1)], 180, 360, fill=accent, outline=OUTLINE, width=ow)
        d.ellipse([*P(-0.05 + tr * 0.2, -hh * 0.5), *P(hw + 0.35 + tr * 0.25, -hh * 0.25)], fill=_shade(accent, 0.8), outline=OUTLINE,
                  width=ow)
    elif acc == "beanie":
        accent = col(b.colors["accent"])
        d.chord([*P(-hw - 0.03, -hh - 0.2), *P(hw + 0.03, -hh * 0.05)], 180, 360, fill=accent, outline=OUTLINE, width=ow)
        d.rectangle([P(-hw - 0.03, -hh * 0.55), P(hw + 0.03, -hh * 0.38)], fill=_shade(accent, 0.8))
    elif acc == "headphones":
        d.arc([*P(-hw - 0.06, -hh - 0.12), *P(hw + 0.06, hh * 0.5)], 180, 360, fill=(40, 40, 48), width=int(0.06 * u))
        for s in (-1, 1):
            d.rounded_rectangle([*P(s * (hw + 0.02) - 0.08, -0.15), *P(s * (hw + 0.02) + 0.08, 0.15)], radius=0.05 * u,
                                fill=col(b.colors["accent"]), outline=OUTLINE, width=ow)
    return img


def _front_hair(d, P, style, hw, hh, hair, ow, u, tr):
    sh = _shade(hair, 0.8)
    if style == "bald":
        x, y = P(-hw * 0.35, -hh * 0.7)
        d.ellipse([x - 0.08 * u, y - 0.04 * u, x + 0.08 * u, y + 0.04 * u], fill=(255, 255, 255, 120))
        return
    if style == "buzz":
        d.chord([*P(-hw, -hh), *P(hw, hh * 0.1)], 180, 360, fill=_mix(sh, (0, 0, 0), 0.1))
        return
    if style == "spiky":
        pts = [P(-hw - 0.03, -hh * 0.2)]
        n = 7
        for i in range(n + 1):
            x = -hw + 2 * hw * i / n
            pts.append(P(x, -hh - (0.22 if i % 2 else 0.02)))
        pts.append(P(hw + 0.03, -hh * 0.2))
        pts.append(P(hw * 0.4, -hh * 0.55))
        pts.append(P(-hw * 0.4, -hh * 0.5))
        d.polygon(pts, fill=hair, outline=OUTLINE, width=ow)
        return
    if style == "curly":
        for i in range(9):
            a = math.pi + math.pi * i / 8
            x, y = math.cos(a) * hw * 0.95, math.sin(a) * hh * 0.95 - 0.02
            d.ellipse([*P(x - 0.17, y - 0.17), *P(x + 0.17, y + 0.17)], fill=hair, outline=OUTLINE, width=ow)
        return
    # short / long / bun / ponytail / bob: başın üstünü örten kep + perçem
    d.chord([*P(-hw - 0.03, -hh - 0.05), *P(hw + 0.03, hh * 0.25)], 180, 360, fill=hair, outline=OUTLINE, width=ow)
    side = 1 if tr >= 0 else -1
    if style in ("short", "bun", "ponytail"):
        d.polygon([P(-hw * 0.9, -hh * 0.35), P(side * hw * 0.2, -hh * 0.9), P(hw * 0.95, -hh * 0.4), P(hw * 0.3, -hh * 0.62),
                   P(-hw * 0.2, -hh * 0.5)], fill=hair)
    elif style == "bob":
        d.rectangle([P(-hw * 0.85, -hh * 0.75), P(hw * 0.85, -hh * 0.38)], fill=hair)
    else:  # long
        d.polygon([P(-hw - 0.04, -hh * 0.4), P(-hw * 0.2, -hh * 0.85), P(hw * 0.7, -hh * 0.45), P(hw + 0.05, 0.1),
                   P(hw * 0.75, -hh * 0.3), P(-hw * 0.6, -hh * 0.45), P(-hw - 0.05, 0.15)], fill=hair)
    d.arc([*P(-hw * 0.6, -hh * 0.95), *P(hw * 0.2, -hh * 0.4)], 200, 300, fill=_lift(hair, 0.3), width=ow)


def portrait(look: dict, expression: str = "neutral", size: int = 256) -> Image.Image:
    """Karakter kütüphanesi kartı için kare portre (göğüsten yukarı)."""
    img, _ = draw(look, Pose(expression=expression, look=(0.3, 0.0), turn=0.15), size / 2.6, part="upper")
    bg = Image.new("RGBA", (size, size), (14, 22, 34, 255))
    s = size / max(img.width, img.height) * 1.25
    im = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)
    bg.alpha_composite(im, ((size - im.width) // 2, max(0, size - im.height + int(size * 0.08))))
    return bg
