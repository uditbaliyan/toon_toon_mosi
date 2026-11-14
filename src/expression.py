"""
Expression transitions: short eased crossfade when the emotion changes.

Emotion changes used to be a hard sprite swap. The fade track is precomputed
per frame (pure function of the emotion/pose arrays and fps), so output is
deterministic and the duration is defined in seconds (frame-rate independent).

Only emotion changes fade; pose changes within the same emotion stay hard cuts
(they happen at sentence boundaries, where a cut is invisible).
"""

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

import cv2
import numpy as np

EXPRESSION_FADE_SECONDS = 0.15
MIN_SILHOUETTE_IOU = 0.6       # below this a crossfade ghosts badly -> hard cut
POSE_COUNT_PER_EMOTION = 5


@dataclass(frozen=True)
class ExpressionFade:
    from_emotion: int
    from_pose: int
    weight: float          # 0 = outgoing sprite only, 1 = incoming sprite only


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def silhouette_iou(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum()) / max(1, int((a | b).sum()))


def match_poses(
    emotions: Sequence[int],
    poses: Sequence[int],
    silhouette: Callable[[int, int], np.ndarray],
    pose_count: int = POSE_COUNT_PER_EMOTION,
) -> np.ndarray:
    """
    At every emotion change, replace the incoming pose (until the next pose or
    emotion change) with the pose of the new emotion whose silhouette best
    matches the outgoing one. Fewer visible differences -> a fade that doesn't ghost.
    """
    out = np.array(poses, dtype=np.int32).copy()
    n = len(out)
    for i in range(1, n):
        if emotions[i] == emotions[i - 1]:
            continue
        src = silhouette(int(emotions[i - 1]), int(out[i - 1]))
        best = max(range(pose_count),
                   key=lambda p: (silhouette_iou(src, silhouette(int(emotions[i]), p)), -p))
        j = i
        orig = poses[i]
        while j < n and emotions[j] == emotions[i] and poses[j] == orig:
            out[j] = best
            j += 1
    return out


def build_fade_track(
    emotions: Sequence[int],
    poses: Sequence[int],
    fps: float,
    seconds: float = EXPRESSION_FADE_SECONDS,
    allow: Optional[Callable[[int, int, int, int], bool]] = None,
) -> List[Optional[ExpressionFade]]:
    """Per frame: None (no fade) or the outgoing (emotion, pose) with eased weight."""
    n = len(emotions)
    track: List[Optional[ExpressionFade]] = [None] * n
    if seconds <= 0 or n == 0:
        return track
    k = max(2, int(round(seconds * fps)))
    for i in range(1, n):
        if emotions[i] == emotions[i - 1]:
            continue
        prev_e, prev_p = int(emotions[i - 1]), int(poses[i - 1])
        if allow is not None and not allow(prev_e, prev_p, int(emotions[i]), int(poses[i])):
            continue                      # too different: hard cut
        for j in range(k):
            f = i + j
            if f >= n or (j > 0 and emotions[f] != emotions[i]):
                break                     # another change took over: it owns the frame
            track[f] = ExpressionFade(prev_e, prev_p, smoothstep((j + 1) / (k + 1)))
    return track


def crossfade_bodies(a: np.ndarray, b: np.ndarray, w: float) -> np.ndarray:
    """Alpha-correct (premultiplied) blend of two BGRA sprites; w=1 -> b."""
    if a.shape != b.shape or a.ndim != 3 or a.shape[2] != 4:
        return b if w >= 0.5 else a
    def pre(x):
        a3 = cv2.merge([x[:, :, 3]] * 3)
        return cv2.multiply(x[:, :, :3], a3, scale=1.0 / 255.0)
    pa, pb = pre(a), pre(b)
    pm = cv2.addWeighted(pa, 1.0 - w, pb, w, 0)
    al = cv2.addWeighted(a[:, :, 3], 1.0 - w, b[:, :, 3], w, 0)
    rgb = cv2.divide(pm, cv2.merge([al] * 3), scale=255.0)
    return cv2.merge([rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2], al])
