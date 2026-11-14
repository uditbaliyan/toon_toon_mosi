import unittest
from pathlib import Path

import numpy as np

from src.idle import (BLINK_MAX_INTERVAL, BLINK_MIN_INTERVAL, BlinkStates,
                      build_blink_track, build_motion_track, is_neutral)
from src.renderer import FrameRenderer

CARY = Path(__file__).resolve().parent.parent / "assets" / "characters" / "cary"


def blink_starts(track):
    closed = track == 2
    return [i for i in range(1, len(closed)) if closed[i] and not closed[i - 1]]


class BlinkTests(unittest.TestCase):
    def test_deterministic(self):
        a = build_blink_track(900, 30, seed=3)
        b = build_blink_track(900, 30, seed=3)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(np.array_equal(a, build_blink_track(900, 30, seed=4)))

    def test_irregular_and_within_bounds(self):
        starts = blink_starts(build_blink_track(30 * 300, 30, seed=1))
        gaps = np.diff(starts) / 30.0
        gaps = gaps[gaps > 0.5]          # ignore double-blink pairs
        self.assertGreater(len(gaps), 20)
        self.assertGreater(gaps.std(), 0.4)                  # not metronomic
        self.assertGreaterEqual(gaps.min(), BLINK_MIN_INTERVAL - 0.5)
        self.assertLessEqual(gaps.max(), BLINK_MAX_INTERVAL + 1.5)

    def test_pattern_uses_half_closed_half(self):
        t = build_blink_track(600, 30, seed=0)
        self.assertEqual(set(np.unique(t)), {0, 1, 2})
        s = blink_starts(t)[0]
        self.assertEqual(t[s - 1:s + 3].tolist(), [1, 2, 2, 1])

    def test_prefers_pauses(self):
        n = 30 * 60
        ph = np.full(n, 4)
        ph[::90] = 8
        for i in range(0, n, 90):
            ph[i:i + 12] = 8                                  # pause every 3 s
        def rate(phon):
            t = build_blink_track(n, 30, seed=2, phonemes=phon)
            st = blink_starts(t)
            return sum(1 for x in st if ph[x] == 8) / len(st)
        # pauses only attract blinks that are already due nearby, so compare to baseline
        self.assertGreater(rate(ph), 2 * rate(None) + 0.05)

    def test_manifest_ids(self):
        st = BlinkStates.from_manifest({"blinking": {"states": {"half": {"id": 5}, "closed": {"id": 7}}}})
        self.assertEqual((st.half_id, st.closed_id), (5, 7))


class MotionTests(unittest.TestCase):
    def test_zero_intensity_is_neutral(self):
        m = build_motion_track(300, 30, intensity=0.0)
        self.assertTrue(all(is_neutral(tuple(r)) for r in m))

    def test_amplitude_and_smoothness(self):
        m = build_motion_track(30 * 60, 30, seed=1, intensity=1.0)
        self.assertLess(np.abs(m[:, 0] - 1).max(), 0.0065)
        self.assertLess(np.abs(m[:, 2]).max(), 0.5)
        self.assertLess(np.abs(np.diff(m[:, 0])).max(), 0.0008)   # no pops
        self.assertLess(np.abs(np.diff(m[:, 2])).max(), 0.02)

    def test_frame_rate_independent(self):
        a = build_motion_track(300, 30, seed=5, intensity=1.0)     # 10 s
        b = build_motion_track(600, 60, seed=5, intensity=1.0)
        self.assertTrue(np.allclose(a, b[::2], atol=1e-9))

    def test_speaking_damps_motion(self):
        n = 600
        quiet = build_motion_track(n, 30, seed=1, intensity=1.0, phonemes=np.full(n, 8))
        talk = build_motion_track(n, 30, seed=1, intensity=1.0, phonemes=np.full(n, 4))
        self.assertLess(np.abs(talk[:, 2]).max(), np.abs(quiet[:, 2]).max())


class RenderIdleTests(unittest.TestCase):
    def setUp(self):
        self.r = FrameRenderer(str(CARY))

    def test_neutral_idle_is_pixel_identical(self):
        a = self.r.render_frame(None, 1, 0, 4, 0, False)
        b = self.r.render_frame(None, 1, 0, 4, 0, False, idle=(1.0, 1.0, 0.0))
        self.assertTrue(np.array_equal(a, b))

    def test_idle_moves_pixels_but_keeps_feet_planted(self):
        a = self.r.render_frame(None, 1, 0, 4, 0, False)
        b = self.r.render_frame(None, 1, 0, 4, 0, False, idle=(1.006, 0.998, 0.35))
        diff = (a != b).any(axis=2)
        self.assertTrue(diff.any())
        self.assertLess(diff.mean(), 0.05)
        self.assertEqual(int(diff[-1].sum()) < 0.25 * a.shape[1], True)   # bottom row barely changes

    def test_idle_deterministic(self):
        i = (1.005, 0.998, -0.3)
        a = self.r.render_frame(None, 2, 1, 6, 0, False, idle=i)
        b = self.r.render_frame(None, 2, 1, 6, 0, False, idle=i)
        self.assertTrue(np.array_equal(a, b))

    def test_mouth_moves_with_body(self):
        """Mouth open/closed difference stays localized after idle warp."""
        i = (1.006, 0.998, 0.35)
        c = self.r.render_frame(None, 1, 0, 8, 0, False, idle=i)
        o = self.r.render_frame(None, 1, 0, 4, 0, False, idle=i)
        ys, xs = np.nonzero((c != o).any(axis=2))
        self.assertGreater(len(ys), 500)
        self.assertLess(ys.max() - ys.min(), 150)     # compact mouth-sized region
        self.assertLess(xs.max() - xs.min(), 200)


class SchedulerSeedTests(unittest.TestCase):
    def test_seeded_scheduler_deterministic(self):
        from src.scheduler import AnimationScheduler
        a, b = AnimationScheduler(seed=9), AnimationScheduler(seed=9)
        self.assertEqual([a._pick_new_pose() for _ in range(20)],
                         [b._pick_new_pose() for _ in range(20)])


if __name__ == "__main__":
    unittest.main()
