import unittest
from pathlib import Path

import numpy as np

from src.renderer import FrameRenderer

CARY = Path(__file__).resolve().parent.parent / "assets" / "characters" / "cary"
GARY = CARY.parent / "gary"


class RendererMouthTests(unittest.TestCase):
    def test_open_and_closed_mouth_frames_differ(self):
        r = FrameRenderer(str(CARY))
        closed = r.render_frame(None, 1, 0, 8, 0, False)
        opened = r.render_frame(None, 1, 0, 4, 0, False)
        self.assertGreater(int((closed != opened).any(axis=2).sum()), 500)

    def test_every_cary_pose_has_valid_mouth_placement(self):
        r = FrameRenderer(str(CARY))
        for emo in range(6):
            for pose in range(5):
                a = r.render_frame(None, emo, pose, 8, 0, False)
                b = r.render_frame(None, emo, pose, 4, 0, False)
                self.assertTrue((a != b).any(), f"mouth missing emo={emo} pose={pose}")

    def test_manifest_upscale_factor_key_is_honoured(self):
        self.assertEqual(FrameRenderer(str(GARY)).coordinate_scale_factor, 1.0)

    def test_deterministic(self):
        r = FrameRenderer(str(CARY))
        a = r.render_frame(None, 2, 1, 6, 0, False)
        b = r.render_frame(None, 2, 1, 6, 0, False)
        self.assertTrue(np.array_equal(a, b))


if __name__ == "__main__":
    unittest.main()
