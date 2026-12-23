"""
character_rig.py - the drawing core shared by the sprite generator and the live rig renderer.

A "rig" character is described by a Style (colours, head shape, clothing...) and a
table of poses (head tilt/offset, torso lean, four arm angles...).  Everything is
drawn procedurally, so the same code can

  * bake the 90 pose sprites + 22 mouths (tools/make_character.py), and
  * draw a frame directly from *interpolated* joint values at render time
    (src/rig_renderer.py), which gives smooth joint motion instead of a
    cross-fade between two pictures.
"""

from __future__ import annotations

import math
import types
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

# ── Sprite geometry ────────────────────────────────────────────────────────
BODY_W, BODY_H = 960, 1080          # same size as the stock `cary` sprites
SS = 2                              # supersampling for body/head (anti-aliasing)
MOUTH_W, MOUTH_H = 300, 170         # mouth sprite canvas (same width as cary's)
MOUTH_SS = 4

HEAD_R = 150                        # head radius in px
HEAD_CX, HEAD_CY = 480, 330         # default head centre
TORSO_LEN = 300
UPPER_ARM, FORE_ARM = 150, 145
INK_W = 15                          # limb thickness in px

EMOTIONS = ["explain", "happy", "sad", "angry", "confused", "rq"]
# Which mouth set each emotion uses (True -> mouths/happy, False -> mouths/sad)
EMOTION_POSITIVE = {
    "explain": True, "happy": True, "sad": False,
    "angry": False, "confused": False, "rq": True,
}
POSE_OFFSET = {e: i * 15 + 1 for i, e in enumerate(EMOTIONS)}  # = config.EMOTION_POSE_OFFSET
BLINK_STATES = ("open", "half", "closed")
POSES_PER_EMOTION = 5

Point = Tuple[float, float]


# ── Colour helpers ─────────────────────────────────────────────────────────
def hex_to_rgba(value: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), alpha


def darken(rgba, f: float):
    return (int(rgba[0] * f), int(rgba[1] * f), int(rgba[2] * f), rgba[3])


# ── Pose library ───────────────────────────────────────────────────────────
# Arm angles are degrees measured from "straight down"; + swings toward the
# viewer's right, 90 = horizontal right, 180 = straight up.
#   arms = ((upperL, foreL), (upperR, foreR))
# tilt  = head tilt in degrees (clockwise +)
# dx,dy = head offset in px,  lean = hip x-shift vs. neck,  slouch = torso bow
# stance = leg spread
def P(tilt, dx, dy, lean, slouch, arms, stance=70, point=(False, False)):
    return dict(tilt=tilt, dx=dx, dy=dy, lean=lean, slouch=slouch, arms=arms, stance=stance, point=point)


POSES: Dict[str, List[dict]] = {
    "explain": [
        P(0, 0, 0, 0, 0, ((-18, -8), (22, 40))),
        P(4, 10, 0, 8, 6, ((-20, -10), (70, 95))),                 # open palm out
        P(-5, -8, 0, -8, -6, ((-65, -105), (24, 12))),
        P(0, 0, 0, 0, 0, ((-50, -20), (50, 20))),                   # shrug-open
        P(6, 14, -4, 12, 8, ((-24, -12), (95, 135)), point=(False, True)),   # pointing up/out
    ],
    "happy": [
        P(-6, 0, -10, 0, 0, ((-112, -160), (112, 160)), 80),        # cheer
        P(8, 12, -8, 10, 5, ((-30, -10), (110, 160))),              # wave
        P(-8, -10, -6, -8, -5, ((-100, -150), (100, 150)), 90),
        P(0, 0, -12, 0, 0, ((-45, 25), (45, -25)), 85),             # hands on hips
        P(10, 14, -4, 14, 8, ((-120, -165), (30, 12)), 75),
    ],
    "sad": [
        P(10, 8, 40, 14, 22, ((-8, -4), (8, 4)), 55),               # drooped
        P(14, 14, 48, 18, 28, ((-12, -6), (34, 150)), 55),          # hand to face
        P(-9, -10, 38, -12, -20, ((-10, -2), (14, 6)), 60),
        P(6, 4, 44, 10, 18, ((20, 100), (-20, -100)), 55),          # hugging self
        P(16, 16, 52, 20, 30, ((-6, -2), (10, 4)), 50),
    ],
    "angry": [
        P(-4, 0, 6, 0, 0, ((18, 108), (-18, -108)), 85),            # arms crossed
        P(0, 0, 4, 0, 0, ((-55, -168), (55, 168)), 95),             # fists up
        P(6, 8, 6, 8, 6, ((-45, 20), (45, -20)), 100),              # hands on hips
        P(-6, -8, 8, -6, -6, ((-70, -115), (90, 112)), 90, point=(False, True)),   # pointing accusingly
        P(3, 4, 10, 4, 0, ((-30, -6), (30, 6)), 105),
    ],
    "confused": [
        P(-12, -4, 0, -4, -4, ((-14, -6), (40, 165)), 65),          # scratch head
        P(10, 8, 0, 8, 6, ((-60, -25), (60, 28)), 65),              # shrug
        P(-14, -10, 2, -10, -8, ((-20, -8), (50, 175)), 60),
        P(14, 10, 0, 12, 8, ((-40, -140), (22, 8)), 65),            # chin tap
        P(-8, 0, 0, -6, -4, ((-72, -30), (72, 30)), 70),
    ],
    "rq": [
        P(8, 6, -4, 6, 4, ((-18, -8), (75, 170)), 70, point=(False, True)),   # one finger up
        P(-6, -6, -4, -6, -4, ((-60, -100), (70, 100)), 75),
        P(4, 4, 0, 4, 0, ((-22, -8), (100, 70)), 70),               # palm up question
        P(-10, -10, -6, -10, -6, ((-88, -150), (30, 12)), 70),
        P(10, 10, -2, 10, 6, ((-35, -15), (35, -165)), 70),
    ],
}


def apply_posture(poses: Dict[str, List[dict]], posture: str) -> Dict[str, List[dict]]:
    """Return a modified copy of a pose table. 'hunched': head dropped and forward, rounded back."""
    import copy
    out = copy.deepcopy(poses)
    if posture == "hunched":
        for plist in out.values():
            for p in plist:
                p["dy"] += 34
                p["lean"] += 10
                p["slouch"] += 24
                p["stance"] = max(48, p["stance"] - 14)
                p["slope"] = 16
    return out


# ── Low-level drawing helpers ──────────────────────────────────────────────
def _dir(angle_deg: float) -> Point:
    a = math.radians(angle_deg)
    return math.sin(a), math.cos(a)


def _bezier(p0: Point, c: Point, p1: Point, n: int = 28) -> List[Point]:
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t ** 2 * p1[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t ** 2 * p1[1]
        pts.append((x, y))
    return pts


def _stroke(draw: ImageDraw.ImageDraw, pts: Sequence[Point], width: float, fill, s: float = 1.0, round_all: bool = False):
    """Polyline with round caps/joins; coordinates in 1x units, `s` = supersample."""
    sp = [(x * s, y * s) for x, y in pts]
    w = max(1, int(round(width * s)))
    draw.line(sp, fill=fill, width=w, joint="curve")
    r = w / 2
    for x, y in (sp if round_all else (sp[0], sp[-1])):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _rot(p: Point, c: Point, deg_cw: float) -> Point:
    """Rotate p about c, clockwise on screen (y-down) by deg_cw."""
    a = math.radians(deg_cw)
    x, y = p[0] - c[0], p[1] - c[1]
    return c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a)


# ── Head ───────────────────────────────────────────────────────────────────
STYLE_DEFAULTS = dict(
    head_color="#8fe3c0", shade_color="#4fbf98", ink_color="#2b1a12",
    accent_color="#ff9f5a", cheek_color="#ff7f8f",
    head_shape="round", accessory="sprout",
    eye_height=-0.10, eye_gap=0.31,
    body_style="stick", hair="none", hair_color="#4a3020", glasses=False,
    outfit_color="#3f7cac", trouser_color="#3a3f58", tie_color="#e8563a",
    mouth_scale=1.0, no_marks=False, head_image=None,
    wrinkles=False, bushy_brows=False, shirt_color="#fafafa", tie_style="bow", buttons=False,
    outfit_style="cardigan", sleeves="long", lashes=False, earrings=False, arm_length=0.82, leg_color=None,
    neck_length=0, eye_scale=1.0, nose=False, eye_style="dots", mouth_style="cartoon", mouth_drop=0.40, build="normal", marks="sparkles,tear,vein,sweat",
    arm_style="classic", body_rig="classic",
)
STYLE_KEYS = tuple(STYLE_DEFAULTS)


class Style:
    """Look of a character. Build from argparse args or a plain dict (see from_dict)."""

    def __init__(self, args, base_dir: Optional[Path] = None):
        g = lambda k: getattr(args, k, STYLE_DEFAULTS[k])  # noqa: E731
        self.ink = hex_to_rgba(g("ink_color"))
        self.head = hex_to_rgba(g("head_color"))
        self.shade = hex_to_rgba(g("shade_color"))
        self.accent = hex_to_rgba(g("accent_color"))
        self.cheek = hex_to_rgba(g("cheek_color"), 150)
        self.head_shape = g("head_shape")
        self.accessory = g("accessory")
        himg = g("head_image")
        if himg:
            hp = Path(himg)
            if not hp.is_absolute() and base_dir is not None:
                hp = Path(base_dir) / hp
            self.head_image = Image.open(hp).convert("RGBA")
        else:
            self.head_image = None
        self.eye_y = g("eye_height")
        self.eye_gap = g("eye_gap")
        self.body_style = g("body_style")
        self.hair = hex_to_rgba(g("hair_color"))
        self.hair_style = g("hair")
        self.glasses = g("glasses")
        self.outfit = hex_to_rgba(g("outfit_color"))
        self.trousers = hex_to_rgba(g("trouser_color"))
        self.tie = hex_to_rgba(g("tie_color"))
        self.mouth_scale = g("mouth_scale")
        self._head_cache = {}
        marks = {m.strip() for m in str(g("marks")).split(",") if m.strip()}
        self.marks_set = marks if (self.body_style == "clothed" and not g("no_marks")) else set()
        self.marks = bool(self.marks_set)
        self.wrinkles = g("wrinkles")
        self.nose = g("nose")
        self.neck_length = g("neck_length")
        self.eye_scale = g("eye_scale")
        self.outfit_style = g("outfit_style")
        self.sleeves = g("sleeves")
        self.lashes = g("lashes")
        self.earrings = g("earrings")
        self.arm_k = g("arm_length")
        lc = g("leg_color")
        self.leg_color = hex_to_rgba(lc) if lc else None
        self.eye_style = g("eye_style")
        self.mouth_style = g("mouth_style")
        self.arm_style = g("arm_style")
        self.body_rig = g("body_rig")
        self.face = None                      # per-pose eye variant, set while drawing a head
        self.bushy = g("bushy_brows")
        self.shirt = hex_to_rgba(g("shirt_color"))
        self.tie_style = g("tie_style")
        self.buttons = g("buttons")
        self.mouth_drop = g("mouth_drop")
        self.build_scale = {"normal": 1.0, "slim": 0.9, "thin": 0.82}[g("build")]
        self.lids = bool(self.glasses) or self.body_style == "clothed"     # skin-coloured eyelids

    @classmethod
    def from_dict(cls, d: dict, base_dir: Optional[Path] = None) -> "Style":
        return cls(types.SimpleNamespace(**{**STYLE_DEFAULTS, **d}), base_dir)


def _head_contour(size: int, shape: str, inset: float = 0.0, n: int = 160):
    """Hand-drawn-looking contour (an ellipse with a few low-frequency lumps) for round/bean heads.
    Deterministic, so it never 'boils' between frames. Returns None for shapes drawn another way."""
    c, r = size / 2, HEAD_R * SS
    if shape == "bean":
        rx, ry = r * 1.05, r * 0.925
        cy = c + r * 0.025
    elif shape == "squircle":
        return None
    else:
        rx, ry = r, r * 0.97
        cy = c
    pts = []
    for a in np.linspace(0, 2 * math.pi, n, endpoint=False):
        wob = 1.0 + 0.013 * math.sin(2 * a + 0.7) + 0.009 * math.sin(3 * a + 2.1) + 0.006 * math.sin(5 * a + 0.3)
        pts.append((c + (rx * wob - inset) * math.cos(a), cy + (ry * wob - inset) * math.sin(a)))
    return pts


def _head_mask(size: int, shape: str) -> Image.Image:
    """Filled head silhouette on an `size`x`size` 'L' canvas (supersampled px)."""
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    c = size / 2
    r = HEAD_R * SS
    contour = _head_contour(size, shape)
    if contour is not None:
        d.polygon(contour, fill=255)
    else:  # squircle
        d.rounded_rectangle((c - r, c - r * 0.92, c + r, c + r * 0.92), radius=r * 0.5, fill=255)
    return m


def _draw_accessory(layer: Image.Image, st: Style):
    d = ImageDraw.Draw(layer)
    c = layer.width / 2
    r = HEAD_R * SS
    top = c - r * 0.96
    ink, acc = st.ink, st.accent
    iw = INK_W * 0.55 * SS
    if st.accessory == "sprout":
        stem = _bezier((c, top + 8), (c + 6 * SS, top - 40 * SS), (c + 4 * SS, top - 70 * SS))
        _stroke(d, stem, iw, ink)
        for sx in (1, -1):
            base = (c + 4 * SS, top - 66 * SS)
            tip = (base[0] + sx * 64 * SS, base[1] - 30 * SS)
            mid = ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2)
            nx, ny = -(tip[1] - base[1]), (tip[0] - base[0])          # perpendicular
            ln = math.hypot(nx, ny) or 1.0
            nx, ny = nx / ln * 22 * SS, ny / ln * 22 * SS
            leaf = _bezier(base, (mid[0] + nx, mid[1] + ny), tip) + \
                _bezier(tip, (mid[0] - nx, mid[1] - ny), base)
            d.polygon(leaf, fill=acc)
            d.line(leaf + [leaf[0]], fill=ink, width=int(iw * 0.55), joint="curve")
    elif st.accessory == "antenna":
        stem = [(c, top + 6), (c - 4 * SS, top - 58 * SS)]
        _stroke(d, stem, iw, ink)
        br = 17 * SS
        bx, by = c - 4 * SS, top - 66 * SS
        d.ellipse((bx - br, by - br, bx + br, by + br), fill=acc, outline=ink, width=int(iw * 0.7))
    elif st.accessory in ("cat", "bear"):
        for sx in (-1, 1):
            if st.accessory == "cat":
                tri = [(c + sx * 0.28 * r, top + 22 * SS), (c + sx * 0.78 * r, top - 62 * SS),
                       (c + sx * 0.92 * r, top + 70 * SS)]
                d.polygon(tri, fill=st.head, outline=ink, width=int(iw * 0.8))
                inner = [(c + sx * 0.42 * r, top + 20 * SS), (c + sx * 0.76 * r, top - 28 * SS),
                         (c + sx * 0.82 * r, top + 52 * SS)]
                d.polygon(inner, fill=acc)
            else:
                er = 46 * SS
                ex, ey = c + sx * 0.72 * r, top + 18 * SS
                d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=st.head, outline=ink, width=int(iw * 0.8))
                er2 = 24 * SS
                d.ellipse((ex - er2, ey - er2, ex + er2, ey + er2), fill=acc)


def _draw_bow(layer: Image.Image, st: Style):
    """Hair bow on the upper right of the head, in the accent colour."""
    d = ImageDraw.Draw(layer)
    c, r = layer.width / 2, HEAD_R * SS
    bx, by = c + 0.66 * r, c - 0.90 * r
    ang = math.radians(-28)
    w, h = 0.34 * r, 0.22 * r

    def rot(px, py):
        return (bx + px * math.cos(ang) - py * math.sin(ang), by + px * math.sin(ang) + py * math.cos(ang))
    for sx in (-1, 1):
        wing = [rot(0, 0), rot(sx * w, -h), rot(sx * w * 1.05, 0), rot(sx * w, h)]
        d.polygon(wing, fill=st.accent)
        d.line(wing + [wing[0]], fill=st.ink, width=int(4 * SS), joint="curve")
    kr = 0.085 * r
    d.ellipse((bx - kr, by - kr, bx + kr, by + kr), fill=darken(st.accent, 0.85), outline=st.ink, width=int(4 * SS))


def _draw_earrings(layer: Image.Image, st: Style):
    d = ImageDraw.Draw(layer)
    c, r = layer.width / 2, HEAD_R * SS
    for sx in (-1, 1):
        ex, ey = c + sx * 0.995 * r, c + 0.28 * r
        er = 0.06 * r
        d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(250, 205, 80, 255), outline=st.ink, width=int(3 * SS))


def _lashes(d, x, ey, rx, ry, side, color):
    """Three tapered upper lashes flicking out from the outer corner of an open eye."""
    for ang, length in ((12, 0.17), (42, 0.19), (72, 0.15)):
        t = math.radians(ang)
        px, py = x + side * rx * math.cos(t), ey - ry * math.sin(t)
        dx, dy = side * math.cos(t), -math.sin(t)
        L = length * HEAD_R * SS
        pts = [(px, py), (px + dx * L * 0.55 + side * L * 0.10, py + dy * L * 0.55),
               (px + dx * L + side * L * 0.30, py + dy * L * 0.85)]
        _tube(d, pts, 3.8 * SS, 1.0 * SS, color, s=1.0)


def _eyelid(layer: Image.Image, st: Style, x: float, ey: float, blink: str):
    """Skin-coloured eyelid drawn inside a glasses lens (half = upper half of the eye covered)."""
    r = HEAD_R * SS
    gr = (0.235 if st.glasses else 0.17) * r
    inset = 3 * SS
    size = layer.size
    lens = Image.new("L", size, 0)
    ImageDraw.Draw(lens).ellipse((x - gr + inset, ey - gr + inset, x + gr - inset, ey + gr - inset), fill=255)
    lid = Image.new("L", size, 0)
    lid_y = ey + (0.03 * r if blink == "half" else gr)
    ImageDraw.Draw(lid).rectangle((x - gr, ey - gr, x + gr, lid_y), fill=255)
    layer.paste(Image.new("RGBA", size, st.head), (0, 0), ImageChops.multiply(lens, lid))
    d = ImageDraw.Draw(layer)
    if blink == "half":
        d.arc((x - gr * 0.80, lid_y - 0.07 * r, x + gr * 0.80, lid_y + 0.07 * r), 10, 170,
              fill=st.ink, width=int(5 * SS))
    else:
        d.arc((x - gr * 0.62, ey - 0.07 * r, x + gr * 0.62, ey + 0.10 * r), 15, 165,
              fill=st.ink, width=int(6 * SS))
        if st.lashes:                                                # little downward lash flicks along the closed lid
            side = 1 if x >= layer.width / 2 else -1
            for k in (0.30, 0.55, 0.80):
                lx = x + side * (k - 0.5) * 1.1 * gr * 1.0
                ly = ey + 0.085 * r * (1 - ((lx - x) / (gr * 0.62)) ** 2) + 0.02 * r
                _tube(d, [(lx, ly), (lx + side * 0.03 * r, ly + 0.07 * r)], 3.2 * SS, 1.0 * SS, st.ink, s=1.0)


def _drop(d, x, y, h, fill, ink):
    """Teardrop with tip at (x, y), height h (supersampled px)."""
    for grow, col in ((3 * SS, ink), (0, fill)):
        rr = 0.36 * h + grow
        cy = y + 0.64 * h
        d.polygon([(x, y - grow * 1.3), (x - rr * 0.92, cy - rr * 0.25), (x + rr * 0.92, cy - rr * 0.25)], fill=col)
        d.ellipse((x - rr, cy - rr, x + rr, cy + rr), fill=col)


def _star(d, x, y, R, fill, ink):
    pts = []
    for i in range(8):
        rad = R if i % 2 == 0 else R * 0.32
        a = math.radians(i * 45 - 90)
        pts.append((x + rad * math.cos(a), y + rad * math.sin(a)))
    d.polygon(pts, fill=fill)
    d.line(pts + [pts[0]], fill=ink, width=int(3 * SS), joint="curve")


def _emotion_marks(layer: Image.Image, st: Style, emotion: str, blink: str):
    """Cartoon marks that sit on/around the head and rotate with it."""
    d = ImageDraw.Draw(layer)
    c, r = layer.width / 2, HEAD_R * SS
    ink = st.ink
    if emotion == "angry" and "vein" in st.marks_set:        # anger vein
        x, y, a = c + 0.70 * r, c - 0.78 * r, 0.13 * r
        for sx in (-1, 1):
            for sy in (-1, 1):
                box = (x + sx * a - a, y + sy * a - a, x + sx * a + a, y + sy * a + a)
                ang = {(1, 1): (180, 270), (-1, 1): (270, 360), (1, -1): (90, 180), (-1, -1): (0, 90)}[(sx, sy)]
                d.arc(box, ang[0], ang[1], fill=(220, 40, 40, 255), width=int(8 * SS))
    elif emotion == "sad" and "tear" in st.marks_set:        # tear under the left lens
        _drop(d, c - st.eye_gap * r - 0.02 * r, c + st.eye_y * r + 0.30 * r, 0.30 * r, (120, 190, 255, 255), ink)
    elif emotion == "confused" and "sweat" in st.marks_set:  # sweat drop at the temple
        _drop(d, c + 0.80 * r, c - 0.46 * r, 0.34 * r, (170, 220, 255, 255), ink)
    elif emotion == "happy" and "sparkles" in st.marks_set:  # sparkles
        _star(d, c - 1.05 * r, c - 0.62 * r, 0.16 * r, (255, 214, 64, 255), ink)
        _star(d, c + 1.10 * r, c - 0.30 * r, 0.11 * r, (255, 214, 64, 255), ink)


def _brow(emotion: str, side: int) -> Tuple[Point, Point, Point]:
    """Eyebrow (start, control, end) in units of HEAD_R, relative to head centre.
    side = -1 for the viewer-left eye, +1 for right.  inner end is nearest x=0."""
    ox, ix = 0.50, 0.14          # outer / inner x
    y = -0.40
    spec = {
        "explain":  dict(o=y, i=y - 0.02, bow=-0.06),
        "happy":    dict(o=y + 0.02, i=y + 0.02, bow=-0.16),
        "sad":      dict(o=y + 0.08, i=y - 0.08, bow=-0.02),
        "angry":    dict(o=y - 0.04, i=y + 0.12, bow=0.0),
        "confused": dict(o=y, i=y, bow=-0.05),
        "rq":       dict(o=y, i=y, bow=-0.05),
    }[emotion]
    o, i, bow = spec["o"], spec["i"], spec["bow"]
    # asymmetric emotions
    if emotion == "confused":
        if side < 0:            # raised, arched
            o, i, bow = y - 0.10, y - 0.12, -0.14
        else:                   # lowered, furrowed
            o, i, bow = y + 0.02, y + 0.10, 0.0
    if emotion == "rq":
        if side > 0:            # very high arch
            o, i, bow = y - 0.12, y - 0.14, -0.20
        else:
            o, i, bow = y + 0.02, y, -0.03
    p0 = (side * ox, o)
    p1 = (side * ix, i)
    ctrl = (side * (ox + ix) / 2, (o + i) / 2 + bow)
    return p0, ctrl, p1


def _draw_face(layer: Image.Image, st: Style, emotion: str, blink: str):
    """Eyes + brows (no mouth) into the head layer."""
    d = ImageDraw.Draw(layer)
    c = layer.width / 2
    r = HEAD_R * SS
    ink = st.ink
    ex = st.eye_gap * HEAD_R * SS
    ey = c + st.eye_y * HEAD_R * SS
    ry_scale = {"angry": 0.72, "sad": 0.9, "happy": 1.0, "rq": 1.2,
                "confused": 1.0, "explain": 1.0}[emotion]
    for side in (-1, 1):
        x = c + side * ex
        rx = (0.105 if st.glasses else 0.075) * r * st.eye_scale
        ry = (0.15 if st.glasses else 0.125) * r * ry_scale * st.eye_scale
        if emotion == "confused" and side > 0:
            ry *= 0.8
        if st.face in ("arc", "squeeze", "rest"):          # expressive shut eyes (blink has no effect)
            w = int(8 * SS)
            if st.face == "squeeze":                        # > <
                d.line([(x + side * rx, ey - ry * 0.7), (x - side * rx, ey), (x + side * rx, ey + ry * 0.7)],
                       fill=ink, width=w, joint="curve")
            else:                                           # ^ ^ or lowered lids
                a0, a1 = (200, 340) if st.face == "arc" else (20, 160)
                d.arc((x - rx * 1.6, ey - ry * 0.8, x + rx * 1.6, ey + ry * 0.8), a0, a1, fill=ink, width=w)
        elif st.face in ("glance", "up") and blink == "open":   # pupils looking aside / up
            sx_, sy_ = rx * 1.35, ry * 1.1
            d.ellipse((x - sx_, ey - sy_, x + sx_, ey + sy_), fill=(255, 255, 255, 255), outline=ink, width=int(4 * SS))
            px_ = x + (rx * 0.5 if st.face == "glance" else 0)
            py_ = ey - (ry * 0.4 if st.face == "up" else 0)
            d.ellipse((px_ - rx * 0.7, py_ - ry * 0.6, px_ + rx * 0.7, py_ + ry * 0.6), fill=ink)
            if st.lashes:
                _lashes(d, x, ey, sx_, sy_, side, ink)
        elif (blink == "open" or (st.lids and blink == "half")) and st.eye_style == "staring":
            sx_, sy_ = rx * 1.25, ry * 1.12                       # white sclera, tiny pupil: an unsettling stare
            d.ellipse((x - sx_, ey - sy_, x + sx_, ey + sy_), fill=(236, 232, 222, 255), outline=ink, width=int(4.5 * SS))
            pr_ = rx * 0.52
            d.ellipse((x - pr_, ey - pr_, x + pr_, ey + pr_), fill=ink)
        elif blink == "open" or (st.lids and blink == "half"):
            d.ellipse((x - rx, ey - ry, x + rx, ey + ry), fill=ink)
            hr = rx * 0.38
            d.ellipse((x - rx * 0.1 - hr, ey - ry * 0.45 - hr, x - rx * 0.1 + hr, ey - ry * 0.45 + hr),
                      fill=(255, 255, 255, 235))
            if st.lashes and blink == "open":
                _lashes(d, x, ey, rx, ry, side, ink)
        if st.face in ("arc", "squeeze", "rest"):
            pass
        elif st.lids and blink != "open":
            _eyelid(layer, st, x, ey, blink)
            if st.lashes and blink == "half":                              # lashes along the lowered lid
                _lashes(d, x, ey + 0.035 * r, rx, ry * 0.30, side, ink)
        elif blink == "half":
            hh = ry * 0.42
            d.ellipse((x - rx * 1.05, ey - hh * 0.6, x + rx * 1.05, ey + hh * 1.2), fill=ink)
            d.arc((x - rx * 1.5, ey - hh * 1.6, x + rx * 1.5, ey + hh * 0.9), 195, 345,
                  fill=ink, width=int(6 * SS))
        elif blink == "closed":  # gentle downward-curved lash line
            d.arc((x - rx * 1.5, ey - ry * 0.7, x + rx * 1.5, ey + ry * 0.7), 20, 160,
                  fill=ink, width=int(6 * SS))
        # brow
        p0, cc, p1 = _brow(emotion, side)
        if st.face in ("up", "arc"):                        # lift brows with the eyes
            p0, cc, p1 = [(a, b - 0.05) for a, b in (p0, cc, p1)]
        pts = _bezier(
            (c + p0[0] * r, c + p0[1] * r),
            (c + cc[0] * r, c + cc[1] * r),
            (c + p1[0] * r, c + p1[1] * r),
        )
        if st.bushy:
            _stroke(d, pts, 20 * SS, ink, round_all=True)
            _stroke(d, pts, 13 * SS, st.hair, round_all=True)
        else:
            _tube(d, pts, 4.2 * SS, 4.2 * SS, ink, s=1.0, bulge=1.0)      # brush stroke: thin ends, full middle
    if st.wrinkles:
        _draw_wrinkles(layer, st)
    if st.nose:
        _draw_nose(layer, st)
    if emotion == "happy":  # blush
        for side in (-1, 1):
            bx, by = c + side * 0.60 * r, c + 0.22 * r
            d.ellipse((bx - 0.17 * r, by - 0.09 * r, bx + 0.17 * r, by + 0.09 * r),
                      fill=_blend(st.head, st.cheek, 0.55))      # opaque: alpha here punched holes in the head


def _draw_nose(layer: Image.Image, st: Style):
    """A simple hooked nose between the eyes and the mouth zone (keep --mouth-drop >= 0.48 with it)."""
    d = ImageDraw.Draw(layer)
    c, r = layer.width / 2, HEAD_R * SS
    w = 3.2 * SS
    _tube(d, _bezier((c - 0.015 * r, c - 0.02 * r), (c - 0.045 * r, c + 0.09 * r), (c - 0.025 * r, c + 0.14 * r), 14), w, w, st.ink, s=1.0, bulge=1.0)
    _tube(d, _bezier((c - 0.025 * r, c + 0.14 * r), (c + 0.05 * r, c + 0.19 * r), (c + 0.115 * r, c + 0.14 * r), 14), w, w, st.ink, s=1.0, bulge=1.0)
    _tube(d, _bezier((c + 0.045 * r, c + 0.165 * r), (c + 0.07 * r, c + 0.14 * r), (c + 0.095 * r, c + 0.15 * r), 8), w * 0.7, w * 0.7, st.ink, s=1.0, bulge=0.8)


def _blend(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3)) + (255,)


def _draw_wrinkles(layer: Image.Image, st: Style):
    """Forehead lines, crow's feet, eye bags and cheek hollows in a darker skin tone (opaque colour:
    ImageDraw replaces pixels, so alpha would punch holes in the head)."""
    d = ImageDraw.Draw(layer)
    c, r = layer.width / 2, HEAD_R * SS
    col = _blend(st.head, st.ink, 0.42)
    w = 2.0 * SS
    for k, y in enumerate((-0.80, -0.69, -0.58)):            # forehead
        half = (0.34, 0.40, 0.34)[k] * r
        pts = _bezier((c - half, c + y * r), (c, c + (y - 0.05) * r), (c + half, c + y * r), 16)
        _tube(d, pts, w, w, col, s=1.0, bulge=1.3)
    ex, ey = st.eye_gap * r, c + st.eye_y * r
    for sx in (-1, 1):
        x = c + sx * ex
        _tube(d, _bezier((x - 0.13 * r, ey + 0.115 * r), (x, ey + 0.20 * r), (x + 0.13 * r, ey + 0.115 * r), 12), w, w, col, s=1.0, bulge=1.3)   # bag
        _tube(d, _bezier((x - 0.11 * r, ey + 0.17 * r), (x, ey + 0.25 * r), (x + 0.11 * r, ey + 0.17 * r), 12), w * 0.8, w * 0.8, col, s=1.0, bulge=1.3)
        ox = c + sx * (ex + 0.21 * r)
        for ang in (-22, 4, 28):                               # crow's feet
            a = math.radians(ang)
            _tube(d, [(ox, ey), (ox + sx * 0.10 * r * math.cos(a), ey + 0.10 * r * math.sin(a))], w * 0.85, w * 0.85, col, s=1.0, bulge=1.3)
        cx = c + sx * 0.63 * r                                 # cheek hollow
        _stroke(d, _bezier((cx + sx * 0.05 * r, c + 0.10 * r), (cx - sx * 0.07 * r, c + 0.30 * r),
                           (cx + sx * 0.0 * r, c + 0.50 * r), 14), w, _blend(st.head, st.shade, 0.9))


def _paste_mask(layer, mask, color, ink=None, edge=5):
    layer.paste(Image.new("RGBA", layer.size, color), (0, 0), mask)
    if ink is not None:
        ol = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(2 * int(edge * SS) + 1)))
        layer.paste(Image.new("RGBA", layer.size, ink), (0, 0), ol)


def _hair_back_and_ears(layer: Image.Image, st: Style):
    size = layer.width
    c, r = size / 2, HEAD_R * SS
    if st.hair_style == "sides":                         # bald on top, wispy tufts behind the ears
        d = ImageDraw.Draw(layer)
        for sx in (-1, 1):
            pts = [(0.96, -0.36), (1.16, -0.44), (1.08, -0.29), (1.23, -0.19), (1.09, -0.05),
                   (1.19, 0.07), (1.04, 0.10), (0.98, 0.21)]
            poly = [(c + sx * px * r, c + py * r) for px, py in pts]
            d.polygon(poly, fill=st.hair)
            d.line(poly + [poly[0]], fill=st.ink, width=int(4.5 * SS), joint="curve")
    if st.hair_style in ("none", "sides"):
        back = None
    else:
        back = Image.new("L", (size, size), 0)
        if st.hair_style == "wavy":
            pts = [(-.55, -1.12), (0, -1.22), (.6, -1.1), (1.02, -.72), (1.15, -.15), (1.12, .35), (1.3, .68),
                   (.92, .76), (.6, .55), (-.6, .55), (-.92, .76), (-1.3, .68), (-1.12, .35), (-1.15, -.15), (-1.02, -.72)]
            n = len(pts)
            curve = []
            for i in range(n):                                     # closed Catmull-Rom: soft outline, no corners
                p0, p1, p2, p3 = (pts[(i + k - 1) % n] for k in range(4))
                for t in np.linspace(0, 1, 10, endpoint=False):
                    curve.append(tuple(c + r * 0.5 * (2 * p1[j] + (p2[j] - p0[j]) * t
                                       + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                                       + (3 * p1[j] - p0[j] - 3 * p2[j] + p3[j]) * t ** 3) for j in (0, 1)))
            ImageDraw.Draw(back).polygon(curve, fill=255)
        elif st.hair_style == "bob":                                   # chin-length bob behind the head
            ImageDraw.Draw(back).rounded_rectangle((c - r * 1.16, c - r * 1.13, c + r * 1.16, c + r * 0.72), radius=r * 0.55, fill=255)
        else:
            ImageDraw.Draw(back).ellipse((c - r * 1.07, c - r * 1.13, c + r * 1.07, c + r * 0.05), fill=255)
        _paste_mask(layer, back, st.hair, st.ink)
    for sx in (-1, 1):                                   # ears
        m = Image.new("L", (size, size), 0)
        ex = c + sx * r * 0.98
        ImageDraw.Draw(m).ellipse((ex - r * 0.13, c - r * 0.02 - r * 0.2, ex + r * 0.13, c - r * 0.02 + r * 0.2), fill=255)
        _paste_mask(layer, m, st.head, st.ink, 4)


def _hair_front(layer: Image.Image, st: Style, head_mask: Image.Image):
    if st.hair_style in ("none", "sides"):
        return
    size = layer.width
    c, r = size / 2, HEAD_R * SS
    cap = Image.new("L", (size, size), 0)
    if st.hair_style == "wavy":                                      # side-parted, uneven fringe
        pts = [(-1.4, -1.4), (1.4, -1.4), (1.4, .1), (.92, .12), (.84, -.42), (.55, -.66), (.36, -.92),
               (.22, -.62), (-.12, -.55), (-.42, -.66), (-.5, -.52), (-.74, -.46), (-.86, -.1), (-.9, .2), (-1.4, .2)]
        ImageDraw.Draw(cap).polygon([(c + x * r, c + y * r) for x, y in pts], fill=255)
        _paste_mask(layer, ImageChops.multiply(cap, head_mask), st.hair, st.ink, 4)
        return
    ImageDraw.Draw(cap).ellipse((c - r * 1.25, c - r * 1.75, c + r * 0.85, c - r * 0.56), fill=255)   # swept fringe
    ImageDraw.Draw(cap).rectangle((0, 0, size, c - r * 0.80), fill=255)
    cap = ImageChops.multiply(cap, head_mask)
    _paste_mask(layer, cap, st.hair, st.ink, 4)
    if st.hair_style == "bob":                                       # hair framing the face on both sides
        locks = Image.new("L", (size, size), 0)
        ld = ImageDraw.Draw(locks)
        for sx in (-1, 1):
            ld.polygon([(c + sx * 0.80 * r, c - 0.75 * r), (c + sx * 1.3 * r, c - 0.75 * r), (c + sx * 1.3 * r, c + 0.55 * r),
                        (c + sx * 1.0 * r, c + 0.66 * r), (c + sx * 0.88 * r, c + 0.30 * r)], fill=255)
        _paste_mask(layer, ImageChops.multiply(locks, head_mask), st.hair, st.ink, 4)


def _glasses(layer: Image.Image, st: Style, frames: bool):
    """frames=False draws opaque lenses (behind the eyes); frames=True draws rims on top.
    Lenses are opaque on purpose: transparent ones would show the chroma-key green."""
    if not st.glasses:
        return
    size = layer.width
    c, r = size / 2, HEAD_R * SS
    d = ImageDraw.Draw(layer)
    ex, ey, gr, w = st.eye_gap * r, c + st.eye_y * r, 0.235 * r, int(6 * SS)
    for sx in (-1, 1):
        x = c + sx * ex
        if not frames:
            d.ellipse((x - gr, ey - gr, x + gr, ey + gr), fill=(246, 251, 255, 255))
        else:
            d.ellipse((x - gr, ey - gr, x + gr, ey + gr), outline=st.ink, width=w)
            d.arc((x - gr * 0.74, ey - gr * 0.74, x + gr * 0.74, ey + gr * 0.74), 205, 255,
                  fill=(255, 255, 255, 255), width=int(4 * SS))
    if frames:
        d.line((c - ex + gr, ey - gr * 0.1, c + ex - gr, ey - gr * 0.1), fill=st.ink, width=w)
        for sx in (-1, 1):
            d.line((c + sx * (ex + gr), ey, c + sx * r * 0.99, ey - gr * 0.2), fill=st.ink, width=w)


def build_head_layer(st: Style, emotion: str, blink: str) -> Image.Image:
    """Return an RGBA head layer (supersampled), unrotated, head centre at its middle."""
    size = int(HEAD_R * 3.4 * SS)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    _draw_accessory(layer, st)  # behind the head
    c = size / 2
    r = HEAD_R * SS
    if st.body_style == "clothed":
        _hair_back_and_ears(layer, st)
    if st.head_image is not None:
        img = st.head_image
        target = int(2 * r)
        img = img.resize((target, int(target * img.height / img.width)), Image.LANCZOS)
        layer.alpha_composite(img, (int(c - img.width / 2), int(c - img.height / 2)))
    else:
        mask = _head_mask(size, st.head_shape)
        base = Image.new("RGBA", (size, size), st.head)
        layer.paste(base, (0, 0), mask)
        # lower-right crescent shade
        shifted = ImageChops.offset(mask, -int(0.16 * r), -int(0.13 * r))
        crescent = ImageChops.subtract(mask, shifted)
        layer.paste(Image.new("RGBA", (size, size), st.shade), (0, 0), crescent)
        contour = _head_contour(size, st.head_shape, inset=3.0 * SS)
        if contour is not None:
            # soft highlight just inside the lit (upper-left) rim
            rim = ImageChops.subtract(mask, ImageChops.offset(mask, int(0.075 * r), int(0.065 * r)))
            rim = ImageChops.multiply(rim, mask.filter(ImageFilter.MinFilter(2 * int(7 * SS) + 1)))
            layer.paste(Image.new("RGBA", (size, size), _blend(st.head, (255, 255, 255), 0.32)), (0, 0), rim)
            _ink(ImageDraw.Draw(layer), contour, 6.4 * SS, st.ink, closed=True)      # brush outline: heavier on the shadow side
        else:
            ol = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(2 * int(5 * SS) + 1)))
            layer.paste(Image.new("RGBA", (size, size), st.ink), (0, 0), ol)
    if st.body_style == "clothed":
        _hair_front(layer, st, _head_mask(size, st.head_shape))
        if st.accessory == "bow":
            _draw_bow(layer, st)
        if st.earrings:
            _draw_earrings(layer, st)
        _glasses(layer, st, frames=False)
        _draw_face(layer, st, emotion, blink)
        _glasses(layer, st, frames=True)
        if st.marks:
            _emotion_marks(layer, st, emotion, blink)
        return layer
    _draw_face(layer, st, emotion, blink)
    return layer


# ── Body ───────────────────────────────────────────────────────────────────
def get_head(st: Style, emotion: str, blink: str, face: Optional[str] = None) -> np.ndarray:
    """RGBA head layer (cached): head art depends only on emotion + blink, not on pose."""
    key = (emotion, blink) if face is None else (emotion, blink, face)
    if key not in st._head_cache:
        st.face = face
        st._head_cache[key] = np.asarray(build_head_layer(st, emotion, blink))
        st.face = None
    return st._head_cache[key]


def mix_heads(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """Cross-fade two RGBA head layers (w = weight of b), in premultiplied alpha so nothing fringes."""
    af, bf = a.astype(np.float32), b.astype(np.float32)
    aa, ba = af[..., 3:4] / 255.0, bf[..., 3:4] / 255.0
    alpha = aa * (1 - w) + ba * w
    rgb = (af[..., :3] * aa * (1 - w) + bf[..., :3] * ba * w) / np.maximum(alpha, 1e-6)
    return np.concatenate([np.clip(rgb, 0, 255), alpha * 255.0], axis=2).astype(np.uint8)


def render_pose_array(st: Style, emotion: str, pose: dict, blink: str, head_mix: Optional[Tuple[str, float]] = None
                      ) -> Tuple[np.ndarray, Tuple[float, float, float]]:
    """Draw one body. Returns (BGRA uint8 array BODY_H x BODY_W x 4, (mouth_x, mouth_y, tilt_deg)).

    `pose` holds *continuous* joint values (tilt, dx, dy, lean, slouch, arms, stance, point),
    so this works both for the fixed pose table and for interpolated live poses."""
    W, H = BODY_W * SS, BODY_H * SS
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    hc = (HEAD_CX + pose["dx"], HEAD_CY + pose["dy"])
    tilt = pose["tilt"]
    neck = _rot((hc[0], hc[1] + HEAD_R * 0.93), hc, tilt)
    hip = (neck[0] + pose["lean"], neck[1] + (245 if st.body_rig == "full" else TORSO_LEN))

    if st.body_style == "clothed":
        _draw_clothed_body(d, st, pose, neck, hip, hc)
    else:
        _draw_stick_body(d, st, pose, neck, hip)

    # head art depends only on emotion+blink, so it is built once and rotated per frame
    head = get_head(st, emotion, blink, pose.get("face"))
    if head_mix is not None and head_mix[1] > 0:                  # short face cross-fade after an emotion change
        head = mix_heads(head, get_head(st, head_mix[0], blink), head_mix[1])
    hh, hw = head.shape[:2]
    M = cv2.getRotationMatrix2D((hw / 2, hh / 2), -tilt, 1.0)
    head = cv2.warpAffine(head, M, (hw, hh), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
    img.alpha_composite(Image.fromarray(head), (int(hc[0] * SS - hw / 2), int(hc[1] * SS - hh / 2)))

    out = cv2.resize(np.asarray(img), (BODY_W, BODY_H), interpolation=cv2.INTER_AREA)   # RGBA
    out = cv2.cvtColor(out, cv2.COLOR_RGBA2BGRA)                                          # -> BGRA

    # mouth anchor = point just below face centre, rotated with the head
    local = (hc[0], hc[1] + st.mouth_drop * HEAD_R)
    mx, my = _rot(local, hc, tilt)
    return out, (mx, my, tilt)


def render_pose(st: Style, emotion: str, pose: dict, blink: str) -> Tuple[Image.Image, Tuple[float, float, float]]:
    """Like render_pose_array but returns an RGBA PIL image (used to write sprite PNGs)."""
    bgra, info = render_pose_array(st, emotion, pose, blink)
    return Image.fromarray(bgra[:, :, [2, 1, 0, 3]], "RGBA"), info


def _elbow_arm(sh, hand, ak, side, pointing):
    """Jointed arm to the same wrist target: elbow out/down, straight bones. Returns (points, hand, angle)."""
    la, lb = UPPER_ARM * ak, FORE_ARM * ak
    vx, vy = hand[0] - sh[0], hand[1] - sh[1]
    dist = max(math.hypot(vx, vy), 1e-6)
    d_ = min(max(dist, abs(la - lb) + 1), la + lb - 0.5)
    if pointing:
        d_ = (la + lb) * 0.98          # pointing arm stays almost straight
    ux, uy = vx / dist, vy / dist
    x_ = (la * la - lb * lb + d_ * d_) / (2 * d_)
    h_ = math.sqrt(max(la * la - x_ * x_, 0.0)) * min(1.0, 0.45 + 0.55 * d_ / (la + lb))
    elbow = max(((sh[0] + ux * x_ - uy * h_ * k, sh[1] + uy * x_ + ux * h_ * k) for k in (-1, 1)),
                key=lambda e: side * (e[0] - sh[0]) + 0.6 * (e[1] - sh[1]))
    hand = (sh[0] + ux * d_, sh[1] + uy * d_)
    f = math.degrees(math.atan2(hand[0] - elbow[0], hand[1] - elbow[1]))      # _dir: 0 = down
    near = lambda p, q: (q[0] + (p[0] - q[0]) * 0.22, q[1] + (p[1] - q[1]) * 0.22)
    a0, a1 = near(sh, elbow), near(hand, elbow)
    line = lambda p, q, n: [(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for t in np.linspace(0, 1, n)]
    pts = line(sh, a0, 14) + _bezier(a0, elbow, a1, 12)[1:-1] + line(a1, hand, 16)
    return pts, hand, f


def _draw_stick_body(d, st, pose, neck, hip):
    ink = st.ink
    # legs (run off the bottom edge like the stock character)
    stance = pose["stance"]
    for side in (-1, 1):
        if st.body_rig == "full":
            ax, lift, bulge = LEGS[pose.get("legs", "stand")][0 if side < 0 else 1]
            ankle = (HEAD_CX + ax, BODY_H - 40 - lift)
            knee = ((hip[0] + ankle[0]) / 2 + side * bulge, (hip[1] + ankle[1]) / 2)
            for seg in ([hip, knee], [knee, ankle], [ankle, (ankle[0] + side * 30, ankle[1] + 6)]):
                _tube(d, seg, INK_W, INK_W, ink, s=SS, joints=True)
            continue
        foot = (HEAD_CX + side * stance, BODY_H + 60)          # feet stay planted while the body leans
        ctrl = (hip[0] + (foot[0] - hip[0]) * 0.15, hip[1] + (BODY_H - hip[1]) * 0.45)
        _tube(d, _bezier(hip, ctrl, foot, 36), INK_W, INK_W, ink, s=SS, bulge=0.30)
    # torso
    tctrl = ((neck[0] + hip[0]) / 2 + pose["slouch"], (neck[1] + hip[1]) / 2)
    _tube(d, _bezier(neck, tctrl, hip, 30), INK_W, INK_W, ink, s=SS, bulge=0.30)
    # arms
    shoulder_t = 0.12
    sh = (neck[0] + (hip[0] - neck[0]) * shoulder_t + pose["slouch"] * 0.15,
          neck[1] + (hip[1] - neck[1]) * shoulder_t + 16)
    for k, (u, f) in enumerate(pose["arms"]):
        dx1, dy1 = _dir(u)
        elbow = (sh[0] + dx1 * UPPER_ARM, sh[1] + dy1 * UPPER_ARM)
        dx2, dy2 = _dir(f)
        hand = (elbow[0] + dx2 * FORE_ARM, elbow[1] + dy2 * FORE_ARM)
        ctrl = (2 * elbow[0] - (sh[0] + hand[0]) / 2, 2 * elbow[1] - (sh[1] + hand[1]) / 2)
        path = _bezier(sh, ctrl, hand, 36)
        if st.body_rig == "full":
            path, hand, _ = _elbow_arm(sh, hand, st.arm_k, -1 if k == 0 else 1, pose.get("point", (False, False))[k])
        _tube(d, path, INK_W * 0.9, INK_W * 0.9, ink, s=SS, joints=True, bulge=0.30)
        hr = 17 * SS
        d.ellipse((hand[0] * SS - hr, hand[1] * SS - hr, hand[0] * SS + hr, hand[1] * SS + hr), fill=ink)


def _tube(draw, pts, w0, w1, fill, ink=None, edge=0.0, s=1.0, joints=False, bulge=0.0, shade=None):
    """A limb/stroke as ONE filled polygon whose width runs from w0 to w1 (1x px; `s` = supersample).
    * no hairline gaps along curved edges (unlike PIL thick polylines);
    * the ink edge is heavier on the lower/right (shadow) side and lighter on the upper-left;
    * `bulge` swells the middle (brush stroke); `shade` adds a darker strip along the shadow side."""
    n = len(pts)
    normals = []
    for i in range(n):
        a, b = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        normals.append((-ty / ln, tx / ln))

    def wid(i):
        t = i / max(n - 1, 1)
        return (w0 + (w1 - w0) * t) * (1.0 + bulge * math.sin(math.pi * t))

    def outline(extra):
        left, right = [], []
        for i, (x, y) in enumerate(pts):
            nx, ny = normals[i]
            w = wid(i) / 2
            fl = max(0.55, 1.0 + 0.45 * (nx * 0.35 + ny * 0.93)) if extra else 1.0
            fr = max(0.55, 1.0 - 0.45 * (nx * 0.35 + ny * 0.93)) if extra else 1.0
            left.append(((x + nx * (w + extra * fl)) * s, (y + ny * (w + extra * fl)) * s))
            right.append(((x - nx * (w + extra * fr)) * s, (y - ny * (w + extra * fr)) * s))
        return left + right[::-1]

    for extra, col in ((edge, ink), (0.0, fill)):
        if col is None:
            continue
        draw.polygon(outline(extra), fill=col)
        for i, (x, y) in enumerate(pts):                              # round caps (+ round joints on bendy limbs)
            if not (joints or i in (0, n - 1)):
                continue
            r = (wid(i) / 2 + extra) * s
            draw.ellipse((x * s - r, y * s - r, x * s + r, y * s + r), fill=col)
    if shade is not None and n > 2:
        mean_n = (sum(v[0] for v in normals) / n, sum(v[1] for v in normals) / n)
        sign = 1.0 if (mean_n[0] * 0.35 + mean_n[1] * 0.93) >= 0 else -1.0
        inner, outer = [], []
        for i, (x, y) in enumerate(pts):
            nx, ny = normals[i][0] * sign, normals[i][1] * sign
            w = wid(i) / 2
            inner.append(((x + nx * w * 0.20) * s, (y + ny * w * 0.20) * s))
            outer.append(((x + nx * (w - 1.2)) * s, (y + ny * (w - 1.2)) * s))
        draw.polygon(inner + outer[::-1], fill=shade)


def _outlined(d, pts, width, fill, ink, edge=5, taper=1.0, joints=False, shade=True):
    """Limb with a brush-weight ink outline and a shade strip; the far end is `taper` x as wide as the near end."""
    _tube(d, pts, width, width * taper, fill, ink, edge, SS, joints,
          shade=darken(fill, 0.80) if shade else None)


def _draw_hand(d, st, wrist, f_deg, side, point):
    """Mitten hand oriented along the forearm direction, with thumb; optional pointing finger."""
    ink, skin = st.ink, st.head
    dx, dy = _dir(f_deg)
    px, py = -dy, dx
    if (px > 0) == (side > 0):            # thumb toward the body centre
        px, py = -px, -py

    def ell(cx, cy, a, b, col, grow=0):
        pts = []
        for i in range(36):
            t = 2 * math.pi * i / 36
            ex, ey = (a + grow) * math.cos(t), (b + grow) * math.sin(t)
            pts.append(((cx + ex * dx + ey * px) * SS, (cy + ex * dy + ey * py) * SS))
        d.polygon(pts, fill=col)

    if st.arm_style == "smooth" and not point and (dy < -0.3 or abs(dx) > 0.9):    # open palm
        base = (wrist[0] + dx * 16, wrist[1] + dy * 16)
        fingers = [(base, (dx * math.cos(a) + px * math.sin(a), dy * math.cos(a) + py * math.sin(a)), ln)
                   for a, ln in ((-0.34, 31), (0.0, 36), (0.34, 33), (1.15, 26))]
        for col, grow in ((ink, 4), (skin, 0)):
            ell(base[0], base[1], 19, 18, col, grow)
            for (bx, by), (fx, fy), ln in fingers:
                _tube(d, [(bx, by), (bx + fx * ln, by + fy * ln)], 12 + 2 * grow, 10 + 2 * grow, col, s=SS)
        return
    cx, cy = wrist[0] + dx * 20, wrist[1] + dy * 20
    parts = [(cx, cy, 25, 21)]                                   # palm
    parts.append((cx + dx * 6 + px * 20, cy + dy * 6 + py * 20, 11, 8))   # thumb
    if point:
        parts.append((cx + dx * 40, cy + dy * 40, 26, 8))          # index finger
    for col, grow in ((ink, 4), (skin, 0)):
        for (hx, hy, a, b) in parts:
            ell(hx, hy, a, b, col, grow)


def _draw_dress_torso(d, st, pose, neck, hip, nt, slope, bs):
    """Fitted bodice, belt and an A-line skirt with a scalloped hem, plus a round collar."""
    ink = st.ink
    sw, ww = 68 * bs, 44 * bs
    y_w = hip[1] - 28                                              # waist
    sl = (neck[0] - sw, nt + 34 + slope)
    sr = (neck[0] + sw, nt + 34 + slope)
    wl = (hip[0] - ww, y_w)
    wr = (hip[0] + ww, y_w)
    # skirt first (behind the bodice)
    hem_y, hem_hw = hip[1] + 120, 124 * bs
    hem = [(hip[0] + t * hem_hw, hem_y + 9 * math.cos(t * math.pi * 3) ** 2) for t in np.linspace(-1, 1, 25)]
    skirt = [wl, (hip[0] - hem_hw, hem_y)] + hem + [(hip[0] + hem_hw, hem_y), wr]
    sk = [(x * SS, y * SS) for x, y in skirt]
    d.polygon(sk, fill=st.outfit)
    d.polygon([(x * SS, y * SS) for x, y in [(wr[0], y_w), (hip[0] + hem_hw, hem_y), (hip[0] + hem_hw - 40, hem_y), (wr[0] - 20, y_w)]],
              fill=darken(st.outfit, 0.80))
    d.line(sk + [sk[0]], fill=ink, width=int(5 * SS), joint="curve")
    # bodice
    mid_l = ((sl[0] + wl[0]) / 2 + pose["slouch"] * 0.4 - 3, (sl[1] + wl[1]) / 2)
    mid_r = ((sr[0] + wr[0]) / 2 + pose["slouch"] * 0.4 + 3, (sr[1] + wr[1]) / 2)
    bod = [(neck[0], nt + 8), sl, mid_l, wl, wr, mid_r, sr]
    bp = [(x * SS, y * SS) for x, y in bod]
    d.polygon(bp, fill=st.outfit)
    d.polygon([(x * SS, y * SS) for x, y in [sr, mid_r, wr, (wr[0] - 22, wr[1]), (mid_r[0] - 20, mid_r[1]), (sr[0] - 20, sr[1] + 4)]],
              fill=darken(st.outfit, 0.80))
    d.line(bp + [bp[0]], fill=ink, width=int(5 * SS), joint="curve")
    # belt / sash in the accent colour
    belt = [(wl[0] - 3, y_w - 10), (wr[0] + 3, y_w - 10), (wr[0] + 3, y_w + 9), (wl[0] - 3, y_w + 9)]
    bl = [(x * SS, y * SS) for x, y in belt]
    d.polygon(bl, fill=st.tie)
    d.line(bl + [bl[0]], fill=ink, width=int(4 * SS), joint="curve")
    # round collar: skin showing at the neckline, two white lobes
    nr = 28 * SS
    d.ellipse((neck[0] * SS - nr, (nt + 18) * SS - nr * 0.85, neck[0] * SS + nr, (nt + 18) * SS + nr * 0.85), fill=st.head)
    for sx in (-1, 1):
        cx_, cy_ = neck[0] + sx * 27, nt + 26
        d.ellipse((cx_ * SS - 25 * SS, cy_ * SS - 15 * SS, cx_ * SS + 25 * SS, cy_ * SS + 15 * SS),
                  fill=st.shirt, outline=ink, width=int(4 * SS))


# per leg: (ankle x from centre, ankle lift, knee bulge outward); left leg first
LEGS = {
    "stand":  ((-52, 0, 0), (52, 0, 0)),
    "wide":   ((-92, 0, 4), (92, 0, 4)),
    "shiftL": ((-46, 0, -2), (86, 8, -26)),      # weight on the left, right knee relaxed
    "shiftR": ((-86, 8, -26), (46, 0, -2)),
    "cross":  ((22, 0, 6), (-18, 10, -12)),
    "kick":   ((-48, 0, 0), (112, 96, 40)),
    "shy":    ((-30, 0, -24), (30, 0, -24)),     # knees together, toes in
}


def _draw_legs(d, st, pose, hip):
    """Two-segment legs with a knee, a sock and a shoe; feet stay on one floor line."""
    ink, bs = st.ink, st.build_scale
    name = pose.get("legs", "stand")
    for side, (ax, lift, bulge) in zip((-1, 1), LEGS[name]):
        top = (hip[0] + side * 25, hip[1] + 40)
        ankle = (HEAD_CX + ax, BODY_H - 52 - lift)
        knee = ((top[0] + ankle[0]) / 2 + side * bulge, (top[1] + ankle[1]) / 2)
        col = st.leg_color or st.trousers
        if st.outfit_style != "dress":                                          # trousers and plain shoes
            _outlined(d, [top, knee, ankle], 54 * bs, col, ink, 4, taper=0.7, joints=True, shade=False)
            out = side
            _tube(d, [(ankle[0] - out * 6, ankle[1] + 16), (ankle[0] + out * 38, ankle[1] + 20)], 34, 32, ink, s=SS)
            continue
        _tube(d, [top, knee], 36 * bs, 27 * bs, col, ink, 4, SS)
        _tube(d, [knee, ankle], 28 * bs, 18 * bs, col, ink, 4, SS)
        _tube(d, [knee, ankle], 24 * bs, 18 * bs, col, None, 0, SS)          # hide the knee seam
        sock = (ankle[0] + (knee[0] - ankle[0]) * 0.22, ankle[1] + (knee[1] - ankle[1]) * 0.22)
        _tube(d, [sock, ankle], 22 * bs, 20 * bs, st.shirt, ink, 4, SS)
        out = side if name != "shy" else -side                               # toe direction
        _tube(d, [(ankle[0] - out * 4, ankle[1] + 16), (ankle[0] + out * 34, ankle[1] + 20)],
              32, 30, st.tie, ink, 5, SS)
        strap = [(ankle[0] - 13, ankle[1] + 7), (ankle[0] + 13, ankle[1] + 7)]
        d.line([(x * SS, y * SS) for x, y in strap], fill=ink, width=int(5 * SS))


def _rig_hand(d, st, wrist, f_deg, side, point):
    """Hand with real fingers: open (raised/outstretched), relaxed (hanging), point, or fist."""
    ink, skin = st.ink, st.head
    dx, dy = _dir(f_deg)
    px, py = -dy, dx
    if (px > 0) == (side > 0):
        px, py = -px, -py
    at = lambda u, v: (wrist[0] + dx * u + px * v, wrist[1] + dy * u + py * v)   # along, toward thumb
    kind = "point" if point else "open" if (dy < -0.3 or dx * side > 0.85) else "relaxed" if dy > 0.7 else "fist"
    bones = [(at(4, 0), at(24, 0), 36)]                                          # palm: (from, to, width)
    if kind == "open":
        bones += [(at(26, v), at(26 + ln, v * 1.7), 11) for v, ln in ((12, 25), (3, 30), (-6, 27), (-14, 20))]
        bones += [(at(14, 14), at(27, 34), 13)]
    elif kind == "relaxed":
        bones += [(at(26, v), at(46 - abs(v), v * 0.7 + 3), 12) for v in (9, -1, -11)]
        bones += [(at(10, 13), at(32, 23), 13)]
    elif kind == "point":
        bones += [(at(26, 9), at(68, 9), 13), (at(28, -3), at(36, -3), 15), (at(26, -13), at(32, -13), 13)]
        bones += [(at(14, 14), at(34, 17), 12)]
    else:
        bones += [(at(30, v), at(36, v), 14) for v in (10, -1, -11)]
        bones += [(at(12, 15), at(30, 18), 13)]
    for col, grow in ((ink, 4), (skin, 0)):
        for a, b, w in bones:
            _tube(d, [a, b], w + 2 * grow, w + 2 * grow - 1, col, s=SS)
    if kind in ("fist", "relaxed"):                                              # finger creases
        for v in (4, -6):
            d.line([(x * SS, y * SS) for x, y in (at(27, v), at(39, v))], fill=ink, width=int(2.5 * SS))


def _draw_clothed_body(d, st, pose, neck, hip, hc):
    ink, skin = st.ink, st.head
    bs = st.build_scale                                  # 1.0 normal, 0.82 thin
    nl = st.neck_length                                  # lowers the shoulders so a neck shows under the chin
    slope = pose.get("slope", 0.0)                       # sloped (hunched) shoulders
    nt = neck[1] + nl                                    # y of the top of the torso
    dress = st.outfit_style == "dress"
    # neck
    nb = (hc[0] + (neck[0] - hc[0]) * 0.5, hc[1] + HEAD_R * 0.8)
    _outlined(d, [nb, (neck[0], nt + 26)], 40 * bs * (0.8 if dress else 1.0), skin, ink, 5, shade=False)
    # legs: trousers taper toward the ankle (feet run off the bottom edge and stay planted)
    stance = pose["stance"] * 0.8
    for side in (-1, 1) if st.body_rig != "full" else ():
        foot = (HEAD_CX + side * stance, BODY_H + 40)
        ctrl = (hip[0] + (foot[0] - hip[0]) * 0.15, hip[1] + (BODY_H - hip[1]) * 0.45)
        _outlined(d, _bezier((hip[0] + side * 22 * bs, hip[1] - 20), ctrl, foot, 40), 54 * bs * (0.66 if dress else 1.0),
                  st.leg_color or st.trousers, ink, 5, taper=0.82)
    if st.body_rig == "full":
        _draw_legs(d, st, pose, hip)
    if dress:
        _draw_dress_torso(d, st, pose, neck, hip, nt, slope, bs)
    else:
        # torso (cardigan): sloped shoulders -> waist, curved hem, slouch bow
        sw, ww = 86 * bs, 70 * bs
        sl = (neck[0] - sw, nt + 34 + slope)
        sr = (neck[0] + sw, nt + 34 + slope)
        wl = (hip[0] - ww, hip[1] + 20)
        wr = (hip[0] + ww, hip[1] + 20)
        mid_l = ((sl[0] + wl[0]) / 2 + pose["slouch"] * 0.4 - 4, (sl[1] + wl[1]) / 2)
        mid_r = ((sr[0] + wr[0]) / 2 + pose["slouch"] * 0.4 + 4, (sr[1] + wr[1]) / 2)
        top = (neck[0], nt + 8)
        hem = (hip[0], hip[1] + 36)
        poly = [top, sl, mid_l, wl, hem, wr, mid_r, sr]
        sp = [(x * SS, y * SS) for x, y in poly]
        d.polygon(sp, fill=st.outfit)
        shade = [sr, mid_r, wr, (wr[0] - 30, wr[1]), (mid_r[0] - 26, mid_r[1]), (sr[0] - 24, sr[1] + 4)]   # cel-shade strip
        d.polygon([(x * SS, y * SS) for x, y in shade], fill=darken(st.outfit, 0.80))
        d.line(sp + [sp[0]], fill=ink, width=int(5 * SS), joint="curve")
        # shirt V (+ optional bow tie, buttons)
        v = [(neck[0] - 34, nt + 12), (neck[0] + 34, nt + 12), (neck[0] + pose["lean"] * 0.2, nt + 150)]
        d.polygon([(x * SS, y * SS) for x, y in v], fill=st.shirt)
        d.line([(x * SS, y * SS) for x, y in v + [v[0]]], fill=ink, width=int(4 * SS), joint="curve")
        if st.buttons:
            for by_ in (nt + 178, nt + 218, nt + 258):
                bx_ = neck[0] + (hip[0] - neck[0]) * ((by_ - neck[1]) / TORSO_LEN)
                br = 8 * SS
                d.ellipse((bx_ * SS - br, by_ * SS - br, bx_ * SS + br, by_ * SS + br),
                          fill=darken(st.outfit, 0.7), outline=ink, width=int(3 * SS))
        if st.tie_style == "bow":
            bx, by = neck[0], nt + 30
            for sx in (-1, 1):
                tri = [(bx, by), (bx + sx * 40, by - 20), (bx + sx * 40, by + 20)]
                d.polygon([(x * SS, y * SS) for x, y in tri], fill=st.tie)
                d.line([(x * SS, y * SS) for x, y in tri + [tri[0]]], fill=ink, width=int(4 * SS), joint="curve")
            kr = 11 * SS
            d.ellipse((bx * SS - kr, by * SS - kr, bx * SS + kr, by * SS + kr), fill=st.tie, outline=ink, width=int(4 * SS))
    # arms: sleeves taper toward the wrist (or stop at the elbow for short sleeves), then hands
    for side, (u, f) in zip((-1, 1), pose["arms"]):
        sh = (neck[0] + side * (62 if dress else 76) * bs, nt + 50 + slope)
        ak = st.arm_k * pose.get("reach", (1.0, 1.0))[0 if side < 0 else 1]     # rubber-hose reach: shorter when the hand is close
        dx1, dy1 = _dir(u)
        elbow = (sh[0] + dx1 * UPPER_ARM * ak, sh[1] + dy1 * UPPER_ARM * ak)
        dx2, dy2 = _dir(f)
        hand = (elbow[0] + dx2 * FORE_ARM * ak, elbow[1] + dy2 * FORE_ARM * ak)
        ctrl = (2 * elbow[0] - (sh[0] + hand[0]) / 2, 2 * elbow[1] - (sh[1] + hand[1]) / 2)
        pts = _bezier(sh, ctrl, hand, 40)
        if st.body_rig == "full":
            pts, hand, f = _elbow_arm(sh, hand, ak, side, pose.get("point", (False, False))[0 if side < 0 else 1])
        if st.arm_style == "smooth":                  # one flat tapered arm, small cap sleeve, no shade stripes
            _outlined(d, pts, 29 * bs, skin, ink, 4, taper=0.68, joints=True, shade=False)
            _outlined(d, pts[:8], 42 * bs, st.outfit, ink, 4, taper=0.86, joints=True, shade=False)
        elif st.sleeves == "short":
            _outlined(d, pts, 33 * bs, skin, ink, 5, taper=0.80, joints=True)                 # bare arm
            k = int(0.36 * len(pts))
            _outlined(d, pts[:k + 1], 44 * bs, st.outfit, ink, 5, taper=0.95, joints=True)    # puffed sleeve
        else:
            _outlined(d, pts, 40 * bs, st.outfit, ink, 5, taper=0.78, joints=True)
        (_rig_hand if st.body_rig == "full" else _draw_hand)(d, st, hand, f, side, pose.get("point", (False, False))[0 if side < 0 else 1])


# ── Mouths ─────────────────────────────────────────────────────────────────
# Style notes (modelled on the hand-drawn `cary` mouths): bold ink outline that swells toward the
# bottom and thins at the corners, a flat saturated fill with a darker band under the upper lip,
# one bright highlight, teeth with row lines, and slightly asymmetric organic shapes.
MOUTH_PALETTES = {
    "cartoon": dict(ink=(43, 26, 18, 255), **{"in": (190, 28, 12, 255)}, in_neg=(150, 22, 12, 255),
                    shadow=(128, 16, 8, 255), tongue=(240, 112, 104, 255), tongue_dark=(196, 70, 76, 255),
                    hi=(255, 160, 136, 255), teeth=(255, 253, 244, 255), teeth_shade=(226, 220, 200, 255),
                    teeth_line=(190, 182, 164, 255), lip=(214, 72, 66, 255)),
    "horror": dict(ink=(27, 20, 16, 255), **{"in": (78, 16, 18, 255)}, in_neg=(54, 12, 14, 255),
                   shadow=(34, 8, 10, 255), tongue=(138, 70, 76, 255), tongue_dark=(98, 44, 52, 255),
                   hi=(150, 84, 84, 255), teeth=(230, 217, 178, 255), teeth_shade=(190, 174, 132, 255),
                   teeth_line=(150, 134, 100, 255), lip=(120, 62, 62, 255)),
}
MOUTH_INK = (43, 26, 18, 255)
MOUTH_WIDTH_K, MOUTH_HEIGHT_K = 1.36, 1.2        # mouths read better when big (cary's are ~55% of the head width)

# slot -> (kind, width, open, curve, extra)
#   kind "lens"  : organic opening along a curved centre-line
#   kind "line"  : closed lips
#   kind "round" : elliptical O
MOUTH_SPECS = {
    0:  ("lens", 108, 10, 17, {}),                                   # y   narrow smile / rest
    1:  ("lens", 94,  20, 13, {}),                                   # y + u tinge
    2:  ("lens", 104, 42, 12, {"tongue": True}),                     # mid-open
    3:  ("lens", 86,  46, 8,  {"tongue": True}),                     # mid-open + u tinge
    4:  ("lens", 110, 70, 10, {"tongue": True, "teeth": 15}),        # peak open
    5:  ("lens", 94,  86, 6,  {"tongue": True, "teeth": 15}),        # peak open (wide/tall)
    6:  ("lens", 108, 32, 10, {"teeth_full": True, "gap": True}),    # t   teeth
    7:  ("lens", 104, 28, 8,  {"teeth_full": True, "lip": True}),    # f   teeth on lip
    8:  ("line", 104, 0,  17, {}),                                   # m   closed
    9:  ("round", 64, 70, 0,  {"tongue": True}),                     # o   rounded
    10: ("round", 36, 40, 0,  {}),                                   # u   tight
}


def _resample(pts, step):
    P = np.asarray(pts, float)
    seg = np.hypot(*np.diff(P, axis=0).T)
    L = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(2, int(L[-1] / step))
    t = np.linspace(0, L[-1], n)
    return np.c_[np.interp(t, L, P[:, 0]), np.interp(t, L, P[:, 1])]


def _ink(d, pts, base_w, color, closed=True, taper=False, step=1.3):
    """Brush-like outline: stamped discs whose radius varies along the path.
    Closed paths are thickest on the lower right (shadow side) and thinner at the corners;
    open strokes swell in the middle and taper to points."""
    pts = list(pts) + ([pts[0]] if closed else [])
    R = _resample(pts, step)
    cx, cy = R.mean(axis=0)
    xs = R[:, 0]
    half = (xs.max() - xs.min()) / 2 or 1.0
    for i, (x, y) in enumerate(R):
        if taper:
            t = i / max(len(R) - 1, 1)
            w = base_w * (0.22 + 0.78 * math.sin(math.pi * t) ** 0.7)
        else:
            dx, dy = x - cx, y - cy
            ln = math.hypot(dx, dy) or 1.0
            lit = max(0.0, (dx * 0.28 + dy * 0.96) / ln)             # facing down / slightly right
            corner = abs(x - cx) / half                                # 0 centre ... 1 at the corners
            w = base_w * (0.82 + 0.46 * lit) * (1.0 - 0.14 * corner ** 3)
        r = w / 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def _lens_outline(cx, cy, width, opening, curve, s, sgn, n=56, top_frac=0.24):
    """Upper and lower lip curves of an organic, slightly asymmetric mouth opening."""
    up, lo = [], []
    for i in range(n + 1):
        u = 2.0 * i / n - 1.0
        bow = max(0.0, 1.0 - u * u) ** 0.55                           # rounded (not pointed) corners
        skew = 1.0 + 0.13 * u                                         # a little bigger on one side
        mid = cy - sgn * curve * s * (u * u) * (1.0 + 0.30 * u)       # corners at different heights
        x = cx + u * width * s / 2
        up.append((x, mid - opening * s * top_frac * bow ** 1.7 * skew))
        lo.append((x, mid + opening * s * (1 - top_frac) * bow * skew))
    return up, lo


def _paste_color(img, mask, color):
    img.paste(Image.new("RGBA", img.size, color), (0, 0), mask)


def render_mouth(slot: int, positive: bool, style: str = "cartoon") -> Image.Image:
    pal = MOUTH_PALETTES[style]
    kind, width, opening, curve, extra = MOUTH_SPECS[slot]
    width, opening, curve = width * MOUTH_WIDTH_K, opening * MOUTH_HEIGHT_K, curve * MOUTH_HEIGHT_K
    S = MOUTH_SS
    W, H = MOUTH_W * S, MOUTH_H * S
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = W / 2, H / 2
    sgn = 1 if positive else -1
    if not positive:
        curve *= 1.15
        width *= 0.94
    fill = pal["in"] if positive else pal["in_neg"]
    ink_w = 9.5 * S

    if kind == "line":                                                 # closed lips: one brush stroke + corner ticks
        pts = [(cx + (2 * i / 48 - 1) * width * S / 2,
                cy - sgn * curve * S * ((2 * i / 48 - 1) ** 2) * (1 + 0.30 * (2 * i / 48 - 1)) + sgn * curve * S * 0.45)
               for i in range(49)]
        _ink(d, pts, ink_w * 1.5, pal["ink"], closed=False, taper=True)
        for sx in (-1, 1):                                              # little lip-corner curls
            ex, ey = pts[0] if sx < 0 else pts[-1]
            _ink(d, [(ex, ey), (ex + sx * 5 * S, ey - sgn * 5 * S), (ex + sx * 9 * S, ey - sgn * 4 * S)],
                 ink_w * 0.55, pal["ink"], closed=False, taper=True)
        return img.resize((MOUTH_W, MOUTH_H), Image.LANCZOS)

    if kind == "round":
        w2, h2 = width * S / 2, opening * S / 2
        if not positive:
            h2 *= 0.92
        poly = [(cx + w2 * (1 + 0.035 * math.sin(3 * a + 1.0)) * math.cos(a),
                 cy + h2 * (1 + 0.035 * math.sin(2 * a + 0.4)) * math.sin(a))
                for a in np.linspace(0, 2 * math.pi, 90, endpoint=False)]
        top_y, bot_y = cy - h2, cy + h2
    else:
        up, lo = _lens_outline(cx, cy, width, opening, curve, S, sgn)
        poly = up + lo[::-1]
        top_y = min(y for _, y in up)
        bot_y = max(y for _, y in lo)

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    ow = bot_y - top_y
    open_px = max(ow, 1.0)

    # 1. base colour + shadow band under the upper lip
    _paste_color(img, mask, fill)
    if opening >= 14:
        band = ImageChops.subtract(mask, ImageChops.offset(mask, 0, int(0.30 * open_px)))
        _paste_color(img, band, tuple(int(c * 0.86) for c in fill[:3]) + (255,))

    # 2. teeth
    teeth_mask = None
    if extra.get("teeth") or extra.get("teeth_full"):
        t = Image.new("L", (W, H), 0)
        if extra.get("teeth_full"):
            ImageDraw.Draw(t).rectangle((0, 0, W, H), fill=255)
        else:
            ImageDraw.Draw(t).rectangle((0, 0, W, top_y + extra["teeth"] * S + (cy - top_y) * 0.10), fill=255)
        teeth_mask = ImageChops.multiply(mask, t)
        _paste_color(img, teeth_mask, pal["teeth"])
        shade = ImageChops.subtract(teeth_mask, ImageChops.offset(teeth_mask, 0, -int(4.5 * S)))
        _paste_color(img, shade, pal["teeth_shade"])                    # darker lower edge of the teeth
        if extra.get("gap"):
            gl = Image.new("L", (W, H), 0)
            ImageDraw.Draw(gl).line([(0, cy), (W, cy)], fill=255, width=int(4.0 * S))
            img.paste(Image.new("RGBA", (W, H), pal["ink"]), (0, 0), ImageChops.multiply(mask, gl))

    # 3. one bold highlight blob in the lower right (cary's signature detail) in place of a tongue
    if extra.get("tongue"):
        bw, bh = width * S * 0.135, open_px * (0.20 if kind == "lens" else 0.17)
        bx, by = cx + width * S * 0.17, bot_y - open_px * 0.27
        pts_b = [(bx + bw * math.cos(a) * math.cos(-0.35) - bh * math.sin(a) * math.sin(-0.35),
                  by + bw * math.cos(a) * math.sin(-0.35) + bh * math.sin(a) * math.cos(-0.35))
                 for a in np.linspace(0, 2 * math.pi, 48, endpoint=False)]
        blob = Image.new("L", (W, H), 0)
        ImageDraw.Draw(blob).polygon(pts_b, fill=255)
        blob = ImageChops.multiply(blob, mask)
        if teeth_mask is not None:
            blob = ImageChops.subtract(blob, teeth_mask)
        _paste_color(img, blob, pal["hi"])

    # 5. lip detail for "f" (upper teeth resting on the lower lip)
    if extra.get("lip"):
        _ink(d, [(x, y - 5 * S) for x, y in lo], ink_w * 0.95, pal["lip"], closed=False, taper=True)

    # 6. bold variable-width ink outline
    _ink(d, poly, ink_w, pal["ink"], closed=True)
    return img.resize((MOUTH_W, MOUTH_H), Image.LANCZOS)


# ── Reusing another character's mouths ─────────────────────────────────────
def mouths_from_dir(src_dir, target_width: float):
    """Load another character's 22 mouth sprites (mouths/happy 1-11, mouths/sad 12-22), scale them ALL by one
    common factor so the widest mouth is `target_width` px, and centre each on our mouth canvas.
    Returns ({"positive": [11 images], "negative": [11 images]}, scale_used)."""
    src = Path(src_dir)
    crops = {}
    for kind, sub, base in (("positive", "happy", 1), ("negative", "sad", 12)):
        row = []
        for i in range(11):
            im = Image.open(src / sub / f"mouth{base + i:04d}.png").convert("RGBA")
            box = im.getchannel("A").point(lambda a: 255 if a > 16 else 0).getbbox()
            row.append(im.crop(box))
        crops[kind] = row
    maxw = max(im.width for v in crops.values() for im in v)
    maxh = max(im.height for v in crops.values() for im in v)
    scale = min(target_width / maxw, (MOUTH_W - 10) / maxw, (MOUTH_H - 10) / maxh)
    out = {}
    for kind, row in crops.items():
        sprites = []
        for im in row:
            nw, nh = max(1, round(im.width * scale)), max(1, round(im.height * scale))
            canvas = Image.new("RGBA", (MOUTH_W, MOUTH_H), (0, 0, 0, 0))
            canvas.alpha_composite(im.resize((nw, nh), Image.LANCZOS), ((MOUTH_W - nw) // 2, (MOUTH_H - nh) // 2))
            sprites.append(canvas)
        out[kind] = sprites
    return out, scale


# ── Poses modelled on `cary` ───────────────────────────────────────────────
# Head offset (px) and tilt (deg) per pose, MEASURED from assets/characters/cary's mouth anchors
# (anchor minus the mouth's offset below the head centre, relative to explain[0]).
CARY_HEAD = {
    "explain": [(0, 0, 0.0), (108, -12, 0.0), (-20, 12, 0.0), (27, -58, 7.0), (71, -12, 0.0)],
    "happy": [(-45, -50, 0.0), (-22, 13, 0.0), (113, 0, 11.6), (-1, -3, 0.0), (132, -13, 1.6)],
    "sad": [(-66, 167, -19.0), (114, -59, 20.2), (68, 40, 0.0), (24, -14, 8.0), (142, 20, 0.0)],
    "angry": [(43, -18, -5.6), (105, -76, 10.0), (-7, -61, -18.0), (91, -31, 6.8), (222, 9, 0.0)],
    "confused": [(5, -4, 0.0), (99, 9, 10.7), (132, -42, -12.2), (130, -21, 6.4), (39, 12, 0.7)],
    "rq": [(26, 52, -14.3), (-31, 50, 0.7), (61, 52, 5.9), (164, -29, 2.7), (-6, 37, 9.5)],
}
CARY_SLOUCH = {"sad": [24, 16, 12, 14, 20], "angry": [4, 2, 0, 2, 0], "rq": [8, 4, 4, 2, 6]}

# Arm gestures read off cary's sprites. viewer-left arm first.
#   ("ang", upper, fore)            explicit angles (0 = down, 90 = out to viewer-right, 180 = up)
#   ("face", lx, ly, elbow)         hand to a spot on the head, in head radii from the head centre (tilts with it)
#   ("body", bx, by, elbow)         hand to a spot relative to the neck, in px
CARY_ARMS = {
    ("explain", 0): (("face", -0.78, 0.80, "down"), ("body", 120, 235, "down")),      # hand to chin, other arm curls out
    ("explain", 1): (("ang", -62, -70), ("ang", 12, 6)),                              # long arm out and down
    ("explain", 2): (("ang", -28, -88), ("ang", 10, 5)),                              # pointing out to the side
    ("explain", 3): (("face", -0.78, 0.80, "down"), ("body", -30, 200, "down")),      # thinking, other arm across
    ("explain", 4): (("ang", -42, -20), ("ang", 14, 8)),
    ("happy", 0): (("ang", -128, -168), ("ang", 128, 168)),                           # V cheer
    ("happy", 1): (("face", -0.74, 0.92, "down"), ("face", 0.74, 0.92, "down")),        # hands clasped at the chin
    ("happy", 2): (("ang", -92, -100), ("ang", 92, 100)),                             # arms wide
    ("happy", 3): (("ang", -84, -92), ("face", 1.12, 0.05, "out")),
    ("happy", 4): (("face", -1.12, -0.10, "out"), ("face", 1.12, -0.10, "out")),      # hands behind the head
    ("sad", 0): (("ang", -8, -4), ("ang", 9, 5)),
    ("sad", 1): (("face", -0.95, -0.20, "out"), ("ang", 9, 5)),                        # hand on top of the head
    ("sad", 2): (("body", 85, 170, "down"), ("body", -85, 170, "down")),              # hugging self
    ("sad", 3): (("face", -0.78, 0.80, "down"), ("ang", 9, 5)),
    ("sad", 4): (("body", 30, 215, "out"), ("body", -30, 215, "out")),                # wringing hands
    ("angry", 0): (("body", 95, 160, "down"), ("body", -95, 175, "down")),            # folded arms
    ("angry", 1): (("face", -0.84, 0.86, "down"), ("face", 0.84, 0.86, "down")),      # fists up
    ("angry", 2): (("ang", -165, -172), ("ang", 165, 172)),                           # arms overhead
    ("angry", 3): (("ang", -96, -100), ("ang", 14, 8)),                               # pointing
    ("angry", 4): (("body", 70, 215, "down"), ("body", -70, 215, "down")),            # arms crossed low
    ("confused", 0): (("face", -0.78, 0.80, "down"), ("ang", 10, 5)),
    ("confused", 1): (("ang", -62, -150), ("ang", 62, 150)),                          # palms-up shrug
    ("confused", 2): (("ang", -10, -5), ("face", 0.95, -0.20, "out")),                # scratching head
    ("confused", 3): (("face", -0.95, -0.20, "out"), ("ang", 10, 5)),
    ("confused", 4): (("face", -0.78, 0.80, "down"), ("face", 0.78, 0.80, "down")),
    ("rq", 0): (("ang", -88, -118), ("ang", 88, 118)),                                # wide shrug
    ("rq", 1): (("body", -55, 160, "out"), ("body", 55, 160, "out")),
    ("rq", 2): (("body", -125, 215, "out"), ("body", 125, 215, "out")),
    ("rq", 3): (("ang", -102, -106), ("ang", 12, 6)),
    ("rq", 4): (("body", -55, 165, "down"), ("face", 0.78, 0.80, "down")),
}
CARY_POINT = {("explain", 1): (True, False), ("explain", 2): (True, False), ("happy", 3): (True, False),
              ("angry", 3): (True, False), ("rq", 3): (True, False)}


def _solve_arm(st: Style, head: dict, side: int, target, elbow: str):
    """Inverse kinematics: (upper, fore) angles that put the wrist at `target` (canvas px)."""
    hc = (HEAD_CX + head["dx"], HEAD_CY + head["dy"])
    neck = _rot((hc[0], hc[1] + HEAD_R * 0.93), hc, head["tilt"])
    shoulder = (neck[0] + side * (62 if st.outfit_style == "dress" else 76) * st.build_scale,
                neck[1] + st.neck_length + 50 + head.get("slope", 0.0))
    vx, vy = target[0] - shoulder[0], target[1] - shoulder[1]
    dist = math.hypot(vx, vy) or 1e-6
    # Hands close to the shoulder would need a hairpin elbow with full-length arms, so shorten the arms
    # (rubber-hose style) until the elbow bends no more than ~110 degrees.
    scale = max(0.55, min(1.0, dist / (2 * UPPER_ARM * st.arm_k * 0.62)))
    L1, L2 = UPPER_ARM * st.arm_k * scale, FORE_ARM * st.arm_k * scale
    ux, uy = vx / dist, vy / dist
    reach = min(max(dist, abs(L1 - L2) + 2.0), (L1 + L2) * 0.985)
    a = (L1 * L1 - L2 * L2 + reach * reach) / (2 * reach)
    h = math.sqrt(max(L1 * L1 - a * a, 0.0))
    px, py = shoulder[0] + ux * a, shoulder[1] + uy * a
    cands = [(px - uy * h, py + ux * h), (px + uy * h, py - ux * h)]
    pick = {"down": lambda e: e[1], "up": lambda e: -e[1],
            "out": lambda e: side * (e[0] - neck[0]), "in": lambda e: -side * (e[0] - neck[0])}[elbow]
    el = max(cands, key=pick)
    tx, ty = shoulder[0] + ux * reach, shoulder[1] + uy * reach
    u = math.degrees(math.atan2(el[0] - shoulder[0], el[1] - shoulder[1]))
    f = math.degrees(math.atan2(tx - el[0], ty - el[1]))
    return u, f, scale


def _spec_wrist(st: Style, head: dict, side: int, spec) -> Tuple[float, float]:
    """Canvas position the WRIST must reach for a ("face", ...) or ("body", ...) arm spec."""
    hc = (HEAD_CX + head["dx"], HEAD_CY + head["dy"])
    neck = _rot((hc[0], hc[1] + HEAD_R * 0.93), hc, head["tilt"])
    if spec[0] == "face":
        lx, ly = _rot((spec[1] * HEAD_R, spec[2] * HEAD_R), (0, 0), head["tilt"])
        target = (hc[0] + lx, hc[1] + ly)
    else:
        target = (neck[0] + spec[1], neck[1] + st.neck_length + spec[2])
    sh_x = neck[0] + side * (62 if st.outfit_style == "dress" else 76) * st.build_scale
    dx, dy = target[0] - sh_x, target[1] - (neck[1] + st.neck_length + 50)
    n = math.hypot(dx, dy) or 1.0
    return target[0] - 20 * dx / n, target[1] - 20 * dy / n          # the hand blob extends ~20 px past the wrist


def cary_poses(st: Style, offset_scale: float = 0.55) -> Dict[str, List[dict]]:
    """A pose table modelled on cary: its measured head positions/tilts and its arm gestures,
    with hands placed by inverse kinematics so they reach the same body parts on THIS character."""
    out: Dict[str, List[dict]] = {}
    for e in EMOTIONS:
        row = []
        for i in range(5):
            dx0, dy0, tilt = CARY_HEAD[e][i]
            head = dict(tilt=max(-20.0, min(20.0, tilt)),
                        dx=max(-110.0, min(130.0, dx0 * offset_scale)),
                        dy=max(-45.0, min(100.0, dy0 * offset_scale)))
            hc = (HEAD_CX + head["dx"], HEAD_CY + head["dy"])
            neck = _rot((hc[0], hc[1] + HEAD_R * 0.93), hc, head["tilt"])
            lean = -0.7 * (neck[0] - HEAD_CX)                 # hips stay near the planted feet: the body leans, not slides
            arms, reach, pt = [], [], CARY_POINT.get((e, i), (False, False))
            for side, spec in zip((-1, 1), CARY_ARMS[(e, i)]):
                if spec[0] == "ang":
                    arms.append((float(spec[1]), float(spec[2])))
                    reach.append(1.0)
                    continue
                wrist = _spec_wrist(st, head, side, spec)
                u_, f_, k_ = _solve_arm(st, head, side, wrist, spec[3])
                arms.append((u_, f_))
                reach.append(k_)
            slouch = CARY_SLOUCH.get(e, [0] * 5)[i]
            row.append(dict(tilt=head["tilt"], dx=head["dx"], dy=head["dy"], lean=lean, slouch=float(slouch),
                            arms=tuple(arms), reach=tuple(reach), stance=70, point=pt))
        out[e] = row
    return out


def build_poses(st: Style, kind: str = "default") -> Dict[str, List[dict]]:
    """The pose table for a character: 'default' (the generator's own) or 'cary' (modelled on cary)."""
    import copy
    return cary_poses(st) if kind == "cary" else copy.deepcopy(POSES)
