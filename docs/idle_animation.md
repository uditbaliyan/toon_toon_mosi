# Idle animation (implemented)

Module: `src/idle.py`. Wired in `main.py`; applied by `FrameRenderer._apply_idle`.

CLI: `--idle_intensity 0..1` (default 0.5; **0 = legacy** periodic blink, no motion, pixel-identical),
`--seed N` (default 0; seeds pose choice, blinks, idle phases → same input = same video).

## Blink
Seeded, irregular: 2.5–6 s apart, 12 % double blinks, pattern half-closed-closed-closed-half
(ids read from the manifest `blinking.states`, defaults 1/2). If a speech pause (≥6 closed-mouth frames)
is within −0.35 s/+0.5 s of a due blink, the blink moves into the pause.

## Breathing / sway
Two slow sine sums with seeded phases, defined in seconds (frame-rate independent):
vertical scale ±0.6 %·intensity about the feet, sway ±0.35°·intensity. Amplitude is damped up to 40 %
while speaking (smoothed over 0.5 s, no pops). One affine warp is applied to the finished body+mouth
composite, so the mouth cannot drift relative to the face; feet stay planted.

## Cost
≈ +30 ms/frame at 1080p sprite (bounding-box crop, uint8 premultiplied warp). Intensity 0 costs nothing.

## Not implemented yet
Expression transitions, camera, head tilt/nod, gestures, scene transitions.

# Expression transitions (implemented)

Module: `src/expression.py`; CLI `--expression_fade SECONDS` (default 0.15, **0 = legacy hard cut**).

* On an emotion change the incoming pose is replaced (until the next pose/emotion change) by the pose of the
  new emotion whose silhouette best matches the outgoing one (`match_poses`, IoU of 96x108 alpha masks).
* If the best match still has IoU < 0.6 the change stays a hard cut (a fade would just show two bodies).
* Otherwise the two composited sprites (each with its own correct mouth) are crossfaded in premultiplied space
  with a smoothstep ease over 0.15 s (frame-rate independent). Pose changes inside one emotion stay hard cuts.
* Cost: ~+15 ms on the 4 fade frames only.

Limitation: poses are whole-body drawings, so even matched poses ghost slightly in the arms during the fade.
Clean face-only transitions need layered assets (separate face/eyes/brows) -- the extension point is
`FrameRenderer._compose_body`, which is where such layers would be composed.
