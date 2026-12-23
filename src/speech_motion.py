"""
speech_motion.py - turn the voice-over into body-language cues.

Presenters punctuate stressed syllables with the hands, shoulders and head ("beat gestures").
This module reads the audio loudness and finds those stressed moments so the rig renderer
(src/rig_renderer.py) can react to them instead of only drifting randomly.

    env   = load_envelope("voice.wav", fps=30, n_frames=3108)   # 0..1 loudness per video frame
    beats = detect_beats(env, fps=30)                           # 0 everywhere except stressed frames (0.3..1)
"""

from __future__ import annotations

import subprocess
from typing import Optional

import numpy as np

SAMPLE_RATE = 16000


def load_envelope(audio_path: str, fps: int, n_frames: int, ffmpeg: str = "ffmpeg") -> np.ndarray:
    """Per-video-frame loudness in 0..1 (log scale, normalised to the clip's own range)."""
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(audio_path), "-f", "f32le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"ffmpeg could not decode {audio_path}: {proc.stderr.decode(errors='ignore')[:200]}")
    x = np.frombuffer(proc.stdout, dtype=np.float32)
    hop = SAMPLE_RATE / fps
    n = max(n_frames, int(len(x) / hop))
    rms = np.zeros(n, dtype=np.float64)
    for i in range(n):
        seg = x[int(i * hop):int((i + 1) * hop)]
        if seg.size:
            rms[i] = float(np.sqrt(np.mean(seg.astype(np.float64) ** 2)))
    db = np.log10(rms + 1e-5)
    lo, hi = np.percentile(db, 10), np.percentile(db, 97)
    env = np.clip((db - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    env = np.convolve(env, np.ones(3) / 3.0, mode="same")
    return env[:n_frames] if n >= n_frames else np.pad(env, (0, n_frames - n))


def detect_beats(env: np.ndarray, fps: int, min_gap: float = 0.34, speech_floor: float = 0.30) -> np.ndarray:
    """Stressed-syllable onsets: sharp rises of loudness above the local average.

    Returns an array like `env` that is 0 except on beat frames, where it holds the beat strength
    (0.3 .. 1.0). Beats are at least `min_gap` seconds apart so the gestures never machine-gun."""
    n = len(env)
    sm = np.convolve(env, np.ones(5) / 5.0, mode="same")
    rise = np.maximum(0.0, sm - np.roll(sm, 4))                # loudness gained over ~0.13 s
    rise[:4] = 0.0
    win = int(1.5 * fps)
    beats = np.zeros(n)
    last = -10 ** 9
    min_frames = int(min_gap * fps)
    # strongest candidates first would be ideal; a left-to-right scan with local-max test is enough
    for i in range(2, n - 2):
        lo, hi = max(0, i - win), min(n, i + win)
        local = rise[lo:hi]
        thr = local.mean() + 0.9 * local.std() + 0.02
        if (rise[i] > thr and rise[i] >= rise[i - 2:i + 3].max() and sm[i] > speech_floor
                and i - last >= min_frames):
            beats[i] = rise[i]
            last = i
    idx = np.nonzero(beats)[0]
    if idx.size:                                                # strength = how sharp the onset is, relative to the clip
        ref = np.percentile(beats[idx], 90) + 1e-9
        beats[idx] = np.clip(0.30 + 0.70 * beats[idx] / ref, 0.30, 1.0)
    return beats
