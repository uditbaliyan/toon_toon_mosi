"""
Idle animation: irregular blinking + subtle breathing/sway.

Design rules (keep animation from drawing attention):
  * Everything is a pure function of (time, seed) -> deterministic, and
    defined in seconds, so changing FRAME_RATE keeps the same timing.
  * Blink intervals are irregular, and prefer to land in speech pauses.
  * Breathing/sway amplitudes are tiny and are damped while speaking.
  * Motion is returned as per-frame (scale_y, scale_x, rotation_deg) tracks;
    the renderer applies ONE transform to the finished body+mouth composite
    about the feet, so the mouth can never drift relative to the face.

intensity == 0 -> tracks are exactly neutral (callers use legacy blink).
"""

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

# Blink timing (seconds)
BLINK_MIN_INTERVAL = 2.5
BLINK_MAX_INTERVAL = 6.0
DOUBLE_BLINK_CHANCE = 0.12
DOUBLE_BLINK_GAP_FRAMES = 4
BLINK_PAUSE_SEARCH_BEFORE_S = 0.35
BLINK_PAUSE_SEARCH_AFTER_S = 0.5
MIN_PAUSE_FRAMES = 6          # run of closed-mouth frames counted as a pause
SILENCE_SLOT = 8              # mouth slot used for silence / closed lips

# Motion amplitudes at intensity 1.0
BREATH_SCALE_Y = 0.006        # 0.6 % vertical stretch about the feet
BREATH_SCALE_X = -0.002       # slight volume-preserving narrowing
SWAY_DEGREES = 0.35
SPEAKING_DAMPING = 0.4        # amplitude reduced by this fraction while speaking
ACTIVITY_WINDOW_S = 0.5


@dataclass(frozen=True)
class BlinkStates:
    open_id: int = 0
    half_id: int = 1
    closed_id: int = 2

    @classmethod
    def from_manifest(cls, manifest: Optional[dict]) -> "BlinkStates":
        try:
            st = manifest["blinking"]["states"]
            return cls(
                open_id=st.get("open", {}).get("id", 0),
                half_id=st.get("half", {}).get("id", 1),
                closed_id=st.get("closed", {}).get("id", 2),
            )
        except (TypeError, KeyError):
            return cls()


def _quiet_mask(phonemes: Optional[np.ndarray], n: int) -> np.ndarray:
    """True on frames inside a pause (>= MIN_PAUSE_FRAMES of closed mouth)."""
    quiet = np.zeros(n, dtype=bool)
    if phonemes is None:
        return quiet
    closed = np.asarray(phonemes[:n]) == SILENCE_SLOT
    start = None
    for i, c in enumerate(closed):
        if c and start is None:
            start = i
        if (not c or i == len(closed) - 1) and start is not None:
            end = i + 1 if c else i
            if end - start >= MIN_PAUSE_FRAMES:
                quiet[start:end] = True
            start = None
    return quiet


def build_blink_track(
    total_frames: int,
    fps: float,
    seed: int = 0,
    phonemes: Optional[np.ndarray] = None,
    states: BlinkStates = BlinkStates(),
) -> np.ndarray:
    """Per-frame blink state ids with irregular spacing (half, closed, closed, half)."""
    track = np.full(total_frames, states.open_id, dtype=np.int32)
    rng = np.random.default_rng(seed)
    quiet = _quiet_mask(phonemes, total_frames)
    before = int(BLINK_PAUSE_SEARCH_BEFORE_S * fps)
    after = int(BLINK_PAUSE_SEARCH_AFTER_S * fps)
    pattern = (states.half_id, states.closed_id, states.closed_id, states.half_id)

    def put(start: int) -> int:
        for k, s in enumerate(pattern):
            if 0 <= start + k < total_frames:
                track[start + k] = s
        return start + len(pattern)

    # first blink soon after start, but not at frame 0
    f = int(rng.uniform(1.0, 3.0) * fps)
    while f < total_frames:
        start = f
        if quiet.any():
            lo, hi = max(0, f - before), min(total_frames, f + after)
            idx = np.flatnonzero(quiet[lo:hi])
            if idx.size:
                start = lo + int(idx[0])
        end = put(start)
        if rng.random() < DOUBLE_BLINK_CHANCE:
            end = put(end + DOUBLE_BLINK_GAP_FRAMES)
        f = max(end, f) + int(rng.uniform(BLINK_MIN_INTERVAL, BLINK_MAX_INTERVAL) * fps)
    return track


def build_motion_track(
    total_frames: int,
    fps: float,
    seed: int = 0,
    intensity: float = 0.5,
    phonemes: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Per-frame (scale_y, scale_x, rotation_deg), shape (N, 3).
    Neutral (1, 1, 0) everywhere when intensity <= 0.
    """
    track = np.tile(np.array([1.0, 1.0, 0.0]), (total_frames, 1))
    if intensity <= 0 or total_frames == 0:
        return track

    rng = np.random.default_rng(seed + 7919)
    ph = rng.uniform(0, 2 * np.pi, size=4)
    t = np.arange(total_frames) / fps

    breath = np.sin(2 * np.pi * 0.25 * t + ph[0]) + 0.35 * np.sin(2 * np.pi * 0.11 * t + ph[1])
    breath /= 1.35
    sway = np.sin(2 * np.pi * 0.07 * t + ph[2]) + 0.4 * np.sin(2 * np.pi * 0.13 * t + ph[3])
    sway /= 1.4

    amp = np.ones(total_frames)
    if phonemes is not None:
        speaking = (np.asarray(phonemes[:total_frames]) != SILENCE_SLOT).astype(float)
        speaking = np.pad(speaking, (0, total_frames - len(speaking)))
        w = max(1, int(ACTIVITY_WINDOW_S * fps))
        activity = np.convolve(speaking, np.ones(w) / w, mode="same")
        amp = 1.0 - SPEAKING_DAMPING * activity

    k = float(np.clip(intensity, 0.0, 1.0))
    track[:, 0] = 1.0 + BREATH_SCALE_Y * k * amp * breath
    track[:, 1] = 1.0 + BREATH_SCALE_X * k * amp * breath
    track[:, 2] = SWAY_DEGREES * k * amp * sway
    return track


def is_neutral(m: Tuple[float, float, float], eps: float = 1e-4) -> bool:
    return abs(m[0] - 1.0) < eps and abs(m[1] - 1.0) < eps and abs(m[2]) < eps
