#!/usr/bin/env python3
"""Visual test: every emotion x every pose, real MFA timings, on-screen labels.

Makes a flite voice from tools/visual_test.txt, then runs main.py's pipeline. Run from repo root:
    python tools/visual_check.py cary --mfa_bin /path/to/envs/mfa/bin/mfa
Test-only overrides: poses go 0..4 in order inside each emotion; main.py itself is unchanged.
"""
import re, subprocess, sys
from pathlib import Path

sys.path.insert(0, '.')
import cv2
import numpy as np
import main
from src.renderer import FrameRenderer

name, rest = sys.argv[1], sys.argv[2:]
Path('output').mkdir(exist_ok=True)
wav, script = 'output/visual_test.wav', 'tools/visual_test.txt'
if not Path(wav).exists():
    Path('output/visual_test_plain.txt').write_text(re.sub(r'<\w+>', '', Path(script).read_text()))
    subprocess.run(['flite', '-voice', 'slt', '-f', 'output/visual_test_plain.txt', '-o', wav], check=True)

original_schedule = main.AnimationScheduler.schedule_frames
def schedule(self, *a, **k):
    mouths, poses, emotions = original_schedule(self, *a, **k)
    for e in np.unique(emotions):
        for pose, frames in enumerate(np.array_split(np.flatnonzero(emotions == e), 5)):
            poses[frames] = pose
    for e in range(6):
        print(f'[test] emotion {e}: poses {sorted(set(poses[emotions == e].tolist()))}')
    print(f'[test] mouth slots used: {sorted(set(mouths.tolist()))}')
    return mouths, poses, emotions
main.AnimationScheduler.schedule_frames = schedule
main.match_poses = lambda emotions, poses, silhouette: poses      # keep the forced order

original_render = FrameRenderer.render_frame
count = [0]
NAMES = ['explain', 'happy', 'sad', 'angry', 'confused', 'rq']
def render(self, background, emotion_id, pose_id, mouth_id, blink, *a, **k):
    frame = original_render(self, background, emotion_id, pose_id, mouth_id, blink, *a, **k).copy()
    text = f'{name}  {NAMES[emotion_id]}  pose {pose_id}  mouth {mouth_id}  t={count[0] / 30:.2f}s'
    count[0] += 1
    cv2.putText(frame, text, (30, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2, cv2.LINE_AA)
    return frame
FrameRenderer.render_frame = render

sys.argv = ['main.py', '--script', script, '--audio', wav, '--character', name,
            '--output', f'output/visual_test_{name}.mp4', *rest]
main.main()
