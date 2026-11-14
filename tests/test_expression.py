import unittest
from pathlib import Path

import numpy as np

from src.expression import (ExpressionFade, build_fade_track, crossfade_bodies,
                            match_poses, silhouette_iou, smoothstep)
from src.renderer import FrameRenderer

CARY = Path(__file__).resolve().parent.parent / "assets" / "characters" / "cary"


class FadeTrackTests(unittest.TestCase):
    def test_no_change_no_fade(self):
        t = build_fade_track([1] * 90, [0] * 90, 30)
        self.assertTrue(all(x is None for x in t))

    def test_duration_in_seconds_is_frame_rate_independent(self):
        def secs(fps):
            em = [0] * (fps * 2) + [2] * (fps * 2)
            t = build_fade_track(em, [0] * len(em), fps, 0.15)
            return sum(x is not None for x in t) / fps
        self.assertAlmostEqual(secs(30), secs(60), delta=0.04)
        self.assertAlmostEqual(secs(30), 0.15, delta=0.04)

    def test_weights_monotonic_eased_and_start_on_change_frame(self):
        em = [0] * 30 + [3] * 60
        t = build_fade_track(em, [1] * 90, 30, 0.2)
        ws = [x.weight for x in t if x]
        self.assertTrue(all(0 < w < 1 for w in ws))
        self.assertEqual(ws, sorted(ws))
        self.assertIsNotNone(t[30]); self.assertIsNone(t[29])
        self.assertEqual((t[30].from_emotion, t[30].from_pose), (0, 1))
        self.assertLess(ws[0], 0.3)                 # eased start (smoothstep)

    def test_interrupting_change_owns_frames(self):
        em = [0] * 10 + [1] * 3 + [2] * 20
        t = build_fade_track(em, [0] * len(em), 30, 0.2)
        self.assertEqual(t[10].from_emotion, 0)
        self.assertEqual(t[13].from_emotion, 1)

    def test_zero_seconds_disables(self):
        t = build_fade_track([0, 1, 1], [0, 0, 0], 30, 0)
        self.assertTrue(all(x is None for x in t))

    def test_smoothstep(self):
        self.assertEqual((smoothstep(0), smoothstep(1), smoothstep(0.5)), (0.0, 1.0, 0.5))


class MatchTests(unittest.TestCase):
    def test_picks_most_similar_pose_for_incoming_segment_only(self):
        def sil(e, p):                          # emotion 1 pose 3 equals the outgoing shape
            m = np.zeros((10, 10), bool)
            m[:, : (3 if (e, p) == (0, 2) else 9 if (e, p) == (1, 3) else 5)] = True
            if (e, p) == (1, 3): m[:, :3] = True; m[:, 3:] = False
            return m
        em = [0] * 4 + [1] * 6 + [0] * 3
        po = [2] * 4 + [0] * 3 + [4] * 3 + [1] * 3
        out = match_poses(em, po, sil)
        self.assertEqual(out[:4].tolist(), [2] * 4)                 # untouched before
        self.assertEqual(out[4:7].tolist(), [3] * 3)                # matched until pose change
        self.assertEqual(out[7:10].tolist(), [4] * 3)               # later pose segment kept
        self.assertEqual(len(set(out[10:].tolist())), 1)            # second change matched too

    def test_allow_gate_forces_hard_cut(self):
        em = [0] * 5 + [1] * 10
        t = build_fade_track(em, [0] * 15, 30, 0.15, allow=lambda *a: False)
        self.assertTrue(all(x is None for x in t))
        t = build_fade_track(em, [0] * 15, 30, 0.15, allow=lambda *a: True)
        self.assertIsNotNone(t[5])

    def test_iou(self):
        a = np.array([[1, 1], [0, 0]], bool)
        self.assertEqual(silhouette_iou(a, a), 1.0)
        self.assertEqual(silhouette_iou(a, ~a), 0.0)


class CrossfadeTests(unittest.TestCase):
    def sprite(self, rgb, alpha):
        s = np.zeros((20, 20, 4), np.uint8)
        s[:, :, :3] = rgb; s[:, :, 3] = alpha
        return s

    def test_endpoints(self):
        a, b = self.sprite((200, 0, 0), 255), self.sprite((0, 0, 200), 255)
        self.assertLessEqual(np.abs(crossfade_bodies(a, b, 0.0).astype(int) - a).max(), 1)
        self.assertLessEqual(np.abs(crossfade_bodies(a, b, 1.0).astype(int) - b).max(), 1)

    def test_no_dark_halo_when_fading_into_transparent(self):
        a, b = self.sprite((200, 100, 50), 255), self.sprite((0, 0, 0), 0)
        m = crossfade_bodies(a, b, 0.5)
        self.assertAlmostEqual(int(m[0, 0, 3]), 128, delta=2)
        self.assertLessEqual(np.abs(m[0, 0, :3].astype(int) - [200, 100, 50]).max(), 3)

    def test_shape_mismatch_falls_back_to_cut(self):
        a, b = np.zeros((4, 4, 4), np.uint8), np.ones((5, 5, 4), np.uint8)
        self.assertIs(crossfade_bodies(a, b, 0.7), b)


class RenderFadeTests(unittest.TestCase):
    def setUp(self):
        self.r = FrameRenderer(str(CARY))

    def render(self, **kw):
        return self.r.render_frame(None, 2, 0, 4, 0, False, **kw)

    def test_fade_is_between_old_and_new(self):
        old = self.r.render_frame(None, 1, 0, 4, 0, False)
        new = self.render()
        mid = self.render(fade=ExpressionFade(1, 0, 0.5))
        d_old = np.abs(mid.astype(int) - old).mean(); d_new = np.abs(mid.astype(int) - new).mean()
        d_on = np.abs(old.astype(int) - new).mean()
        self.assertLess(d_old, d_on); self.assertLess(d_new, d_on)

    def test_weight_extremes_match_sprites(self):
        old = self.r.render_frame(None, 1, 0, 4, 0, False)
        new = self.render()
        self.assertLess(np.abs(self.render(fade=ExpressionFade(1, 0, 0.0)).astype(int) - old).mean(), 0.3)
        self.assertLess(np.abs(self.render(fade=ExpressionFade(1, 0, 1.0)).astype(int) - new).mean(), 0.3)

    def test_deterministic(self):
        f = ExpressionFade(1, 0, 0.4)
        self.assertTrue(np.array_equal(self.render(fade=f), self.render(fade=f)))

    def test_no_fade_is_pixel_identical_to_legacy_path(self):
        self.assertTrue(np.array_equal(self.render(), self.render(fade=None)))


if __name__ == "__main__":
    unittest.main()
