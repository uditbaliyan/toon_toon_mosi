"""
rig_renderer.py - live, skeleton-driven rendering for characters made by tools/make_character.py.

A normal character is a set of baked pose sprites; moving between two poses can only be a
cross-fade, so arms "ghost" instead of swinging.  A *rig* character also ships `rig.json`
(its look + the pose table), so this renderer can instead:

  * keep a continuous value for every joint (head tilt, torso lean, both arms' upper arm and
    forearm angles, stance) and move each one toward the current pose's target with a
    damped spring - arms swing with a little overshoot, forearms lag behind upper arms,
    the head settles last (follow-through);
  * add small procedural motion on top: breathing, weight shift, arm micro-sway and a
    speech-driven head nod;
  * keep the feet planted, and place the mouth from the live head position/tilt.

Everything after the body is drawn (mouth blending, flip, idle sway, canvas placement) is the
unchanged FrameRenderer code, so `RigRenderer` is a drop-in replacement.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np
from PIL import Image

from src import character_rig as cr
from src.config import FRAME_RATE, POSE_COUNT
from src.renderer import FrameRenderer

# joint vector layout
JOINTS = ["tilt", "dx", "dy", "lean", "slouch", "uL", "fL", "uR", "fR", "stance", "slope", "rL", "rR"]

# (natural frequency rad/s, damping ratio): zeta < 1 overshoots a little (follow-through).
SPRINGS = {
    "tilt":   (9.0, 0.80),
    "dx":     (8.0, 0.85),
    "dy":     (9.0, 0.75),
    "lean":   (7.0, 0.90),
    "slouch": (6.0, 0.95),
    "uL":     (7.5, 0.65), "uR": (7.5, 0.65),     # upper arms
    "fL":     (9.5, 0.55), "fR": (9.5, 0.55),     # forearms lag and whip a little
    "stance": (6.0, 1.00),
    "slope":  (8.0, 0.85),                               # shoulder height (hunch / shrug)
    "rL":     (7.0, 0.95), "rR": (7.0, 0.95),             # arm reach (rubber-hose arm length)
}

# how open each mouth slot is (0..1); drives the speech nod
MOUTH_OPENNESS = {0: 0.10, 1: 0.20, 2: 0.50, 3: 0.50, 4: 1.0, 5: 1.0, 6: 0.40,
                  7: 0.30, 8: 0.0, 9: 0.70, 10: 0.40}

# speed limits keep big pose changes (arms up -> arms crossed) deliberate instead of whippy:
# degrees/second for angles, pixels/second for positions
MAX_SPEED = {"tilt": 420.0, "uL": 560.0, "uR": 560.0, "fL": 640.0, "fR": 640.0,
             "dx": 260.0, "dy": 260.0, "lean": 260.0, "slouch": 200.0, "stance": 200.0, "slope": 120.0, "rL": 2.5, "rR": 2.5}

SUBSTEPS = 3

# --- speech-driven body language -------------------------------------------------------------
# Anticipation: at a pose change the joint first gets a small kick AGAINST the coming move
# (velocity = -k * travel, per second), then the spring carries it through with overshoot.
ANTICIPATION = {"uL": 4.0, "uR": 4.0, "fL": 5.0, "fR": 5.0, "tilt": 2.0, "dy": 1.2, "lean": 1.2}

# Beat gestures are extra damped springs that are *added* to the pose, so they never fight it.
# channel: (natural frequency, damping ratio, impulse speed per unit beat strength)
GESTURE_CHANNELS = ["armL", "armR", "head", "shoulder", "lean", "tilt"]
GESTURE_SPRINGS = {"armL": (13.0, 0.42), "armR": (13.0, 0.42), "head": (14.0, 0.50),
                   "shoulder": (8.0, 0.80), "lean": (9.0, 0.70), "tilt": (12.0, 0.60)}
GESTURE_IMPULSE = {"arm": 320.0, "head": 150.0, "shoulder": 55.0, "lean": 60.0, "tilt": 45.0}
# bigger when angry/happy, much smaller when sad (index = emotion order in character_rig.EMOTIONS)
EMOTION_GESTURE = {"explain": 1.0, "happy": 1.2, "sad": 0.4, "angry": 1.3, "confused": 0.8, "rq": 1.0}
# final slew limit on the composed pose (per frame): however effects stack, nothing may snap
MAX_STEP = {"tilt": 7.0, "uL": 21.0, "uR": 21.0, "fL": 23.0, "fR": 23.0,
            "dx": 9.0, "dy": 9.0, "lean": 9.0, "slouch": 7.0, "stance": 7.0, "slope": 5.0,
            "rL": 0.07, "rR": 0.07}
MAJOR_BEAT = 0.80                  # beats at least this strong also lift an arm; weaker ones only nod/bump
FACE_FADE_FRAMES = 5          # ~0.17 s cross-fade of the face when the emotion changes


def is_rig_character(path) -> bool:
    return (Path(path) / "rig.json").exists()


def pose_vector(pose: dict) -> np.ndarray:
    (uL, fL), (uR, fR) = pose["arms"]
    return np.array([pose["tilt"], pose["dx"], pose["dy"], pose["lean"], pose["slouch"],
                     uL, fL, uR, fR, pose["stance"], pose.get("slope", 0.0),
                     *pose.get("reach", (1.0, 1.0))], dtype=float)


def vector_to_pose(v: np.ndarray, point=(False, False)) -> dict:
    return dict(tilt=v[0], dx=v[1], dy=v[2], lean=v[3], slouch=v[4],
                arms=((v[5], v[6]), (v[7], v[8])), stance=v[9], slope=v[10], reach=(v[11], v[12]), point=tuple(point))


class RigRenderer(FrameRenderer):
    """Drop-in FrameRenderer that animates joints live. Call render_frame() in frame order."""

    def __init__(self, character_assets_path: str, motion: float = 1.0, fps: int = FRAME_RATE,
                 gesture: float = 1.0, anticipation: float = 1.0):
        super().__init__(character_assets_path)
        rig = json.loads((self.assets_path / "rig.json").read_text())
        self.style = cr.Style.from_dict(rig["style"], base_dir=self.assets_path)
        self.rig_poses: Dict[str, List[dict]] = rig["poses"]
        self.motion = float(motion)
        self.gesture = float(gesture)               # strength of beat gestures (0 = off)
        self.anticipation = float(anticipation)     # strength of the pull-back before a pose change
        self._energy: Optional[np.ndarray] = None
        self._beats: Optional[np.ndarray] = None
        self.dt = 1.0 / fps
        self.mouth_coordinates = np.array(self.mouth_coordinates, dtype=float)   # writable
        self._load_head_layers()
        self.reset()

    # -- setup ---------------------------------------------------------------
    def _load_head_layers(self):
        d = self.assets_path / "rig" / "heads"
        if not d.is_dir():
            return          # built lazily on first use (slow: ~2 s per emotion/blink combination)
        for e in cr.EMOTIONS:
            for b in cr.BLINK_STATES:
                f = d / f"{e}_{b}.png"
                if f.exists():
                    self.style._head_cache[(e, b)] = np.asarray(Image.open(f).convert("RGBA"))

    def reset(self):
        self._pos: Optional[np.ndarray] = None
        self._vel = np.zeros(len(JOINTS))
        self._speak = 0.0
        self._frame = 0
        self._point = (False, False)
        self._live: Optional[dict] = None
        self._emotion: Optional[str] = None
        self._fade_from: Optional[str] = None
        self._fade_left = 0
        self._head_mix = None
        self._target: Optional[np.ndarray] = None
        self._prev_live: Optional[np.ndarray] = None
        self._g = np.zeros(len(GESTURE_CHANNELS))
        self._gv = np.zeros(len(GESTURE_CHANNELS))
        self._beat_n = 0
        self._loud = 0.0

    def set_speech_track(self, energy, beats, gesture: Optional[float] = None):
        """Per-frame loudness (0..1) and beat strengths (see src/speech_motion.py)."""
        self._energy = None if energy is None else np.asarray(energy, float)
        self._beats = None if beats is None else np.asarray(beats, float)
        if gesture is not None:
            self.gesture = float(gesture)

    # -- animation state -------------------------------------------------------
    def _advance(self, emotion_id: int, pose_id: int, mouth_id: int):
        name = cr.EMOTIONS[emotion_id % len(cr.EMOTIONS)]
        pose = self.rig_poses[name][pose_id % POSE_COUNT]
        if self._emotion is None:
            self._emotion = name
        elif name != self._emotion:                       # emotion changed: cross-fade the face
            self._fade_from, self._emotion, self._fade_left = self._emotion, name, FACE_FADE_FRAMES
        if self._fade_left > 0:
            self._head_mix = (self._fade_from, self._fade_left / (FACE_FADE_FRAMES + 1.0))
            self._fade_left -= 1
        else:
            self._head_mix = None
        target = pose_vector(pose)
        if self._pos is None:
            self._pos = target.copy()
        if self._target is not None and self.anticipation > 0 and not np.allclose(target, self._target):
            travel = target - self._target                      # anticipation: pull back against the coming move
            for j, k in ANTICIPATION.items():
                i = JOINTS.index(j)
                self._vel[i] -= k * travel[i] * self.anticipation
        self._target = target
        h = self.dt / SUBSTEPS
        for i, j in enumerate(JOINTS):
            w, z = SPRINGS[j]
            x, v = self._pos[i], self._vel[i]
            vmax = MAX_SPEED[j]
            for _ in range(SUBSTEPS):
                v += (w * w * (target[i] - x) - 2.0 * z * w * v) * h
                v = max(-vmax, min(vmax, v))
                x += v * h
            self._pos[i], self._vel[i] = x, v
        self._point = tuple(bool(p) for p in pose.get("point", (False, False)))

        # speech envelope (smoothed mouth openness) drives a small head nod
        openness = MOUTH_OPENNESS.get(int(mouth_id), 0.0)
        self._speak += (openness - self._speak) * min(1.0, self.dt / 0.10)

        t = self._frame * self.dt
        m = self.motion
        sp = self._speak

        # --- speech track: loudness + beat gestures ---
        f = self._frame
        en = float(self._energy[f]) if (self._energy is not None and f < len(self._energy)) else 0.0
        beat = float(self._beats[f]) if (self._beats is not None and f < len(self._beats)) else 0.0
        self._loud += (en - self._loud) * min(1.0, self.dt / 0.25)
        k = self.gesture * EMOTION_GESTURE[name]
        if beat > 0 and k > 0:
            self._beat_n += 1
            lead_left = (self._beat_n % 2 == 1)                  # alternate the leading hand
            ci = {c: i for i, c in enumerate(GESTURE_CHANNELS)}
            self._gv[ci["head"]] += GESTURE_IMPULSE["head"] * beat * k
            self._gv[ci["shoulder"]] -= GESTURE_IMPULSE["shoulder"] * beat * k      # shoulders lift
            self._gv[ci["lean"]] += GESTURE_IMPULSE["lean"] * beat * k
            self._gv[ci["tilt"]] += GESTURE_IMPULSE["tilt"] * beat * k * (1 if lead_left else -1)
            if beat >= MAJOR_BEAT:                               # strong stress: a hand gesture
                big = beat >= 0.95
                a_lead = GESTURE_IMPULSE["arm"] * beat * k
                a_off = a_lead * (0.8 if big else 0.30)
                self._gv[ci["armL"]] += a_lead if lead_left else a_off
                self._gv[ci["armR"]] += a_off if lead_left else a_lead
        h2 = self.dt / SUBSTEPS
        for ci_, c in enumerate(GESTURE_CHANNELS):
            w, z = GESTURE_SPRINGS[c]
            x, v = self._g[ci_], self._gv[ci_]
            for _ in range(SUBSTEPS):
                v += (-w * w * x - 2.0 * z * w * v) * h2
                x += v * h2
            self._g[ci_], self._gv[ci_] = x, v
        gA_L, gA_R, gHead, gShr, gLean, gTilt = self._g
        two_pi = 2.0 * math.pi
        live = self._pos.copy()
        live[JOINTS.index("dy")] += m * (3.0 * math.sin(two_pi * 0.27 * t) + 4.0 * sp)   # breathing + nod
        live[JOINTS.index("tilt")] += m * 1.0 * math.sin(two_pi * 0.13 * t + 0.6) * (0.4 + sp)
        live[JOINTS.index("dx")] += m * 2.5 * math.sin(two_pi * 0.09 * t)
        live[JOINTS.index("lean")] += m * 5.0 * math.sin(two_pi * 0.09 * t + 0.4)       # weight shift
        gesture = 1.0 + 0.5 * sp
        live[JOINTS.index("uL")] += m * gesture * 2.5 * math.sin(two_pi * 0.21 * t + 0.2)
        live[JOINTS.index("fL")] += m * gesture * 4.0 * math.sin(two_pi * 0.33 * t + 1.1)
        live[JOINTS.index("uR")] += m * gesture * 2.5 * math.sin(two_pi * 0.19 * t + 2.0)
        live[JOINTS.index("fR")] += m * gesture * 4.0 * math.sin(two_pi * 0.31 * t + 2.6)
        # speech-driven layer: beat gestures (added on top of the pose) + loudness lean-in + breathing shoulders
        live[JOINTS.index("uL")] -= gA_L
        live[JOINTS.index("fL")] -= 1.6 * gA_L
        live[JOINTS.index("uR")] += gA_R
        live[JOINTS.index("fR")] += 1.6 * gA_R
        live[JOINTS.index("dy")] += gHead
        live[JOINTS.index("tilt")] += gTilt
        live[JOINTS.index("slope")] += gShr + m * 2.5 * math.sin(two_pi * 0.27 * t + 0.3)
        live[JOINTS.index("lean")] += gLean + m * 3.5 * self._loud
        if self._prev_live is not None:                       # slew limiter
            for i, j in enumerate(JOINTS):
                lim = MAX_STEP[j]
                live[i] = self._prev_live[i] + max(-lim, min(lim, live[i] - self._prev_live[i]))
        self._prev_live = live.copy()
        self._live = vector_to_pose(live, self._point)
        self._frame += 1

    # -- FrameRenderer overrides -----------------------------------------------
    def render_frame(self, background, emotion_id, pose_id, mouth_id, blink_state,
                     is_flipped, blend_state=None, idle=None, fade=None):
        self._advance(emotion_id, pose_id, mouth_id)
        # `fade` (sprite cross-fade) is intentionally ignored: joint springs replace it.
        return super().render_frame(background, emotion_id, pose_id, mouth_id, blink_state,
                                    is_flipped, blend_state, idle, None)

    def _compose_body(self, emotion_id, pose_id, mouth_id, blink_state, blend_state):
        name = cr.EMOTIONS[emotion_id % len(cr.EMOTIONS)]
        blink = cr.BLINK_STATES[min(max(int(blink_state), 0), len(cr.BLINK_STATES) - 1)]
        if self._live is None:                      # called outside render_frame (e.g. a test)
            self._advance(emotion_id, pose_id, mouth_id)
        body, (mx, my, tilt) = cr.render_pose_array(self.style, name, self._live, blink, self._head_mix)

        is_positive = (bool(self.emotion_positivity[emotion_id])
                       if emotion_id < len(self.emotion_positivity) else True)
        if blend_state is not None:
            mouth = self._load_blended_mouth(blend_state, is_positive)
        else:
            mouth = self._load_image(self._mouth_file_path(mouth_id, is_positive), self.mouth_cache)
        if mouth is None:
            return body

        row = (emotion_id % len(cr.EMOTIONS)) * POSE_COUNT + (pose_id % POSE_COUNT)
        s = self.style.mouth_scale
        self.mouth_coordinates[row] = [mx, my, s, s, tilt]      # live anchor from the live head
        emo, pose = emotion_id % len(cr.EMOTIONS), pose_id % POSE_COUNT
        mouth = self._transform_mouth(mouth, emo, pose)
        body = self._paste_mouth_on_body(body, mouth, emo, pose)
        return self._scale_body(body)

    def _composite_body_on_canvas(self, canvas, body):
        """Same placement as FrameRenderer, but the alpha blend is integer maths restricted to the
        figure's bounding box (about 3x faster than blending the whole body rectangle in float)."""
        canvas_h, canvas_w = canvas.shape[:2]
        body_h, body_w = body.shape[:2]
        if body_h > canvas_h or body_w > canvas_w:
            scale = min(canvas_h / body_h, canvas_w / body_w)
            body = cv2.resize(body, (int(body_w * scale), int(body_h * scale)), interpolation=cv2.INTER_LINEAR)
            body_h, body_w = body.shape[:2]
        x = max(0, min(int(canvas_w * 0.75 - body_w // 2), canvas_w - body_w))
        y = max(0, min(canvas_h - body_h, canvas_h - body_h))
        if body.ndim == 3 and body.shape[2] == 4:
            a = body[:, :, 3]
            rows = np.flatnonzero(a.any(axis=1))
            cols = np.flatnonzero(a.any(axis=0))
            if rows.size == 0:
                return canvas
            r0, r1, c0, c1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
            al = a[r0:r1, c0:c1, None].astype(np.uint16)
            region = canvas[y + r0:y + r1, x + c0:x + c1]
            fg = body[r0:r1, c0:c1, :3].astype(np.uint16)
            region[:] = ((fg * al + region.astype(np.uint16) * (255 - al) + 127) // 255).astype(np.uint8)
        else:
            canvas[y:y + body_h, x:x + body_w] = body[:, :, :3]
        return canvas
