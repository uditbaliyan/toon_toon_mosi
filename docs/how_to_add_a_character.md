# How to Add a Character

This is the practical, copy-paste guide. For the full reference on manifest
fields and the coordinate system, see [guides.md](guides.md).

**TL;DR**

```bash
# 1. generate a character (~30-60 s) - all 112 sprites + mouth coordinates
python tools/make_character.py --name pip

# 2. check it (structure + "is the mouth actually visible on all 30 poses")
python tools/validate_character.py pip --sheet pip_preview.png

# 3. render with it
python main.py --script sample/story.txt --audio sample/voice.wav \
               --character pip --output output/pip.mp4
```

---

## 1. What a character is

A character is a folder under `assets/characters/<name>/`. The renderer needs:

| Asset | Count | Notes |
|---|---|---|
| `poses/<emotion>/poseNNNN.png` | **90** | 6 emotions x 5 poses x 3 blink states. Face has eyes/brows but **no mouth**. Transparent PNG. |
| `mouths/happy/mouth0001-0011.png` | 11 | Mouth shapes for *positive* emotions |
| `mouths/sad/mouth0012-0022.png` | 11 | Same 11 shapes for *negative* emotions |
| `character_manifest.json` | 1 | Emotions, blinking, and the **30 mouth anchors** |
| `mouthCoordinates.csv` | 1 | Fallback for the anchors (only used if the manifest has no matrix) |

### File numbering

```
pose file number = emotion_offset + pose_id * 3 + blink_state
emotion_offset   = explain 1 | happy 16 | sad 31 | angry 46 | confused 61 | rq 76
blink_state      = 0 open | 1 half-closed | 2 closed
```

So `explain` is `pose0001..pose0015` (5 poses x open/half/closed), `happy` is
`pose0016..pose0030`, and so on. These offsets are fixed in `src/config.py`
(`EMOTION_POSE_OFFSET`); the manifest cannot change them.

### The 11 mouth slots

`slot = file number - 1` (positive set) or `file number - 12` (negative set).

| Slot | File | Shape |
|---|---|---|
| 0 | `mouth0001` / `0012` | narrow smile / resting |
| 1 | `0002` / `0013` | narrow + slight rounding |
| 2 | `0003` / `0014` | mid-open |
| 3 | `0004` / `0015` | mid-open + rounding |
| 4 | `0005` / `0016` | wide open ("ah") |
| 5 | `0006` / `0017` | wide open, alternate |
| 6 | `0007` / `0018` | teeth ("t", "s", "k") |
| 7 | `0008` / `0019` | teeth on lower lip ("f", "v") |
| 8 | `0009` / `0020` | lips closed ("m", "b", "p", silence) |
| 9 | `0010` / `0021` | round "O" |
| 10 | `0011` / `0022` | tight round "oo" |

Slots 1-5 are intermediate shapes the animator blends through, so keep them
visually between their neighbours.

### Which emotions use which mouth set

Set by `is_positive` per emotion in the manifest. The generator uses
`explain`, `happy`, `rq` = positive (smile-based set) and `sad`, `angry`,
`confused` = negative (frown-based set).

### The mouth anchor (the part everyone gets wrong)

The renderer pastes the mouth sprite **centred** on `(x, y)` taken from
`mouth_coordinates_matrix[emotion_id * 5 + pose_id]`:

```
[ x, y, scaleX, scaleY, rotation ]
```

* `x, y`: pixels in the **pose sprite**, multiplied by `dimensions.coordinate_scale_factor`.
* `scaleX / scaleY`: `1.0` = native mouth size (negative `scaleX` flips the mouth).
* `rotation`: degrees, **clockwise positive** (match the head tilt).
* Row order: `explain[0..4], happy[0..4], sad[0..4], angry[0..4], confused[0..4], rq[0..4]` = **30 rows**.

If a character's mouth shows up in the top-left corner, its anchors are `0,0`.
If it floats off the face, the scale factor or the row order is wrong.

---

## 2. Three ways to make the art

### A. Generate it with the script (recommended, tested)

`tools/make_character.py` *draws* the character procedurally and writes
everything, including exact mouth anchors (it knows where it drew the face, so
there is nothing to measure by hand).

```bash
python tools/make_character.py --name bolt \
    --head-color "#7fd1ff" --shade-color "#3a9bd6" --accent-color "#ff5a5a" \
    --head-shape squircle --accessory antenna
```

| Option | Values |
|---|---|
| `--head-shape` | `round` (default), `squircle`, `bean` |
| `--accessory` | `sprout` (default), `antenna`, `cat`, `bear`, `none` |
| `--head-color` `--shade-color` `--ink-color` `--accent-color` `--cheek-color` | any `#rrggbb` |
| `--eye-height`, `--eye-gap` | move the eyes (units of head radius) |
| `--body-style` | `stick` (default, line-art) or `clothed` (cardigan, trousers, hands) |
| `--hair`, `--hair-color` | `none` / `swept` (clothed style) |
| `--glasses` | round glasses (opaque lenses, so they key correctly on green screen) |
| `--outfit-color` `--trouser-color` `--tie-color` | clothing colours (clothed style) |
| `--hair sides` | bald on top with wispy side tufts (plus `--hair-color`) |
| `--wrinkles` | forehead lines, crow's feet, eye bags, cheek hollows |
| `--bushy-brows` | thick outlined eyebrows in the hair colour |
| `--nose` + `--mouth-drop 0.5` | a hooked nose; lower the mouth so the mouth sprites don't cover it |
| `--eye-style staring` | white sclera with a tiny pupil (default `dots`) |
| `--mouth-style horror` | dark maroon interior, yellowed teeth, dull tongue (default `cartoon`) |
| `--neck-length 16` | px of visible neck under the chin (0 = head sits on the collar) |
| `--build thin`, `--posture hunched` | narrower body; head dropped and forward, rounded back |
| `--shirt-color`, `--tie-style none`, `--buttons` | shirt colour, drop the bow tie, cardigan buttons |
| `--marks vein,sweat` | which emotion marks to draw (`sparkles,tear,vein,sweat`) |
| `--outfit-style dress`, `--sleeves short`, `--leg-color` | bodice, belt and A-line skirt with a round collar; puffed short sleeves; bare legs or tights |
| `--hair bob`, `--accessory bow` | chin-length bob with face-framing locks; hair bow in `--accent-color` |
| `--lashes`, `--earrings`, `--eye-scale 1.3` | eyelashes (they follow the blink), earrings, bigger eyes |
| `--arm-length 0.95` | arm length factor (default 0.82) |
| `--mouth-source DIR`, `--mouth-width 150` | **reuse another character's mouth images** (e.g. `assets/characters/cary/mouths`), scaled together so the widest is 150 px and centred |
| `--poses cary` | **pose table modelled on cary**: its measured head offsets and tilts plus its arm gestures, with hands placed by inverse kinematics (arms shorten when a hand is near the body, so no hairpin elbows) |
| `--no-marks` | turn off cartoon emotion marks (anger vein, tear, sweat drop, happy sparkles; on by default for `clothed`) |
| `--mouth-scale` | scale every mouth (default `1.0`; mouths are already big and bold, like `cary`'s, so use 0.8-0.9 for small faces) |
| `--force` | overwrite an existing folder |

This is the "use AI" path that works reliably: describe the look you want to
Claude (or any coding assistant), have it add a head shape/accessory/pose to
`make_character.py`, and regenerate. The 90-pose consistency problem
disappears because every pose is drawn from the same skeleton.

The shipped teacher character (`lingo`, for English-learning / listening
channels) was made with:

```bash
python tools/make_character.py --name lingo --body-style clothed --hair swept \
    --glasses --accessory none --head-color "#f2c29b" --shade-color "#e0a67c" \
    --mouth-scale 1.0
```

A second shipped character, `hollow` (a gaunt, hunched old campfire storyteller for horror
channels), shows how far the options go:

```bash
python tools/make_character.py --name hollow --body-style clothed --hair sides --hair-color "#ebe8e0" \
  --head-color "#d9c9b5" --shade-color "#b5a490" --ink-color "#1b1410" --cheek-color "#b98f8f" \
  --outfit-color "#4d5d3e" --shirt-color "#b9b19c" --trouser-color "#2b2a33" --tie-style none --buttons \
  --wrinkles --bushy-brows --nose --neck-length 16 --mouth-drop 0.5 --build thin --posture hunched --accessory none \
  --marks vein,sweat --eye-style staring --mouth-style horror --mouth-scale 0.85
```

A female host, `mia`, shows the dress/bob options together with `cary`'s mouths and poses:

```bash
python tools/make_character.py --name mia --body-style clothed --outfit-style dress --sleeves short \
  --hair bob --hair-color "#2a1d2e" --accessory bow --accent-color "#ff6f61" --tie-color "#ff6f61" --tie-style none \
  --lashes --earrings --head-color "#e9b88f" --shade-color "#cf9468" --cheek-color "#e58a8a" \
  --outfit-color "#2a9d8f" --shirt-color "#ffffff" --leg-color "#e9b88f" --build slim --arm-length 0.95 \
  --neck-length 10 --eye-scale 1.3 --mouth-drop 0.45 --poses cary \
  --mouth-source assets/characters/cary/mouths --mouth-width 150
```

To add new body poses, edit the `POSES` table at the top of the script: each
pose is a head tilt/offset, torso lean/slouch, and four arm angles.

### B. Use AI-generated *head art* with the script's body (`--head-image`)

Image models are good at one attractive head and bad at 90 consistent poses.
So let the model do the head and the script do the rest:

```bash
python tools/make_character.py --name fox --head-image fox_head.png \
    --accessory none --eye-height -0.02
```

Requirements for `fox_head.png`:

* **Transparent background**, front view, roughly square, any resolution
  (it is scaled to the head size).
* **Faceless**: no eyes, brows, or mouth. The script draws eyes/brows
  (so they can blink and change with emotion) and the pipeline adds mouths.
  A face already in the image would be doubled up.
* Flat/cartoon style with a clear outline matches the stick-figure body best.

A prompt that works well as a starting point (any image model):

> flat 2D cartoon character head, front view, no eyes, no nose, no mouth,
> blank smooth face, thick dark outline, solid colors, simple shading,
> centered, plain white background

Then remove the background (e.g. `pip install "rembg[cli]"; rembg i in.png out.png`),
and if the model drew a face anyway, paint it out. Use `--eye-height` and
`--eye-gap` to position the eyes on your art, and re-run until the preview
sheet looks right.

> Note: this path was only tested with a stand-in head PNG, not with output
> from a specific image model, so expect to tune `--eye-height`/`--eye-gap`
> per character.

### B2. Fully AI-generated art (every pose and mouth)

If you want an image model to draw all 90 poses and 22 mouths, use
[ai_character_prompt_pack.md](ai_character_prompt_pack.md) (ready-to-paste prompts: character bible, master
spec, 30 pose descriptions, blink edits, mouth sheets) together with
`tools/import_character.py`, which removes backgrounds, reads a magenta mouth marker
to get the 30 mouth anchors and rotations automatically, and writes the character folder.

### C. Fully custom art (hand-drawn, vector, or AI)

Produce the 90 poses and 22 mouths yourself, then supply the anchors:

1. Make all 90 pose PNGs with the numbering above. **Keep every pose the same
   canvas size** (the stock characters use 960x1080) with the feet at the
   bottom edge, because the renderer bottom-aligns the sprite on a 1280x720
   canvas and scales it down if it is taller than 720.
2. Make 22 mouth PNGs on a common canvas size with the mouth centred and some
   transparent padding (rotation is applied inside the same canvas size).
3. Create the manifest (copy `assets/characters/cary/character_manifest.json`
   or the generated `pip` one) and set:
   * `dimensions.coordinate_scale_factor`: use `1.0` and write anchors in raw
     sprite pixels (simplest). The stock `cary` uses `3.0` with 640x360-space
     numbers; both work.
   * the 30 `mouth_coordinates_matrix` rows.
4. Find each anchor by opening each pose in an image editor and reading the
   pixel coordinate of the point where the mouth's **centre** should go.
   Poses that share a head position (e.g. only the arms differ) can share an
   anchor.
5. Run `tools/validate_character.py`, look at the preview sheet, nudge any
   rows that are off, and re-run.

**Cloning an existing character is not enough.** Copying `cary` and swapping
the PNGs leaves `cary`'s anchors in place; swapping in differently-sized art
without re-measuring puts mouths in the wrong place. The validator exists to
catch exactly this.

---

### Blinking and movement

* **Blinking** is automatic. Every character has three sprites per pose
  (open / half / closed, file numbers `+0 / +1 / +2`). The pipeline blinks at
  irregular intervals, sometimes twice in a row, preferring speech pauses.
  For `clothed` characters with `--glasses`, the generator draws real eyelids
  inside the lenses.
* **Idle movement** (breathing + slow sway of the whole figure) is applied by
  the renderer. By default it is very subtle (about 1-2 px at the head). For a
  presenter-style channel turn it up:

```bash
python main.py ... --character lingo --idle_intensity 1.0 --idle_gain 4
```

  `--idle_gain 4` gives roughly +/-9 px of gentle breathing/sway while speaking.
  Use `--idle_gain 1` (default) for the original subtle motion.
* **Rig mode (smooth joints).** Characters made by `tools/make_character.py` also
  contain `rig.json` (their look + pose table) and prebuilt head layers in
  `rig/heads/`. When present, `main.py` draws the figure **live** from joint
  values instead of swapping baked sprites. Each joint (head tilt, torso lean,
  upper arms, forearms, stance) moves toward the current pose with a damped
  spring, so arms swing with a little follow-through rather than cross-fading
  into a ghost of the next pose. On top of that the rig adds breathing, a slow
  weight shift, arm micro-sway, a speech-driven head nod, and keeps the feet
  planted. Controls:

  ```bash
  --rig auto|on|off     # auto (default) = use it when rig.json exists
  --rig_motion 1.0      # strength of breathing/sway/nod (0 = joint springs only)
  ```

  **Speech-driven body language.** `main.py` also reads the voice-over's loudness
  (`src/speech_motion.py`), finds the stressed syllables (about 1.5 per second of speech, always on a
  spoken word), and the rig reacts to each one: every stressed syllable gives a small head nod and a soft
  shoulder bump; the strongest ones (about 40%) also lift an arm, alternating the leading hand. Gestures
  scale with the emotion (about 1.3x when angry, 0.4x when sad), louder speech leans the body in
  slightly, and before every pose change the arms wind back a few degrees before swinging (anticipation).
  A final per-frame slew limit keeps stacked effects from ever snapping.

  ```bash
  --rig_gesture 1.0     # 0 = off, 1.5 = very animated
  ```

  Tuning lives in `src/rig_renderer.py`: `SPRINGS` (speed and bounciness per
  joint) and `MAX_SPEED` (caps how fast a joint may move). Rig mode costs more
  per frame than baked sprites (about 85 ms/frame on one CPU core, i.e. ~2.5 min
  for 60 s of video; the encoder runs in parallel on multi-core machines).
  Hand-made characters without `rig.json` are unaffected. The face (eyes, brows, marks)
  cross-fades over about 5 frames when the emotion changes.
* **Pose changes** (every 2-6 s, or at sentence ends) pick the next of your 5
  poses per emotion; in rig mode the joints glide there, and more varied poses
  still make the character feel more alive.

## 3. Test it

```bash
python tools/validate_character.py <name> --sheet preview.png
```

Exit code 0 means: 90 + 22 sprites present with correct names, manifest valid,
30 anchors set and inside the sprite, and an open mouth renders differently
from a closed one on all 30 poses. Open `preview.png` too: it is rendered by
the real `FrameRenderer`, one row per emotion, one column per pose.

Then do a real (short) render. A ~14 second clip takes roughly 1-2 minutes on a
single CPU core (most of it audio alignment), versus ~10 minutes for the full
sample:

```bash
head -7 sample/story.txt | tr -d '\r' > /tmp/clip.txt
ffmpeg -t 14 -i sample/voice.wav /tmp/clip.wav
python main.py --script /tmp/clip.txt --audio /tmp/clip.wav \
               --character <name> --output /tmp/<name>.mp4 --subtitles false
```

(`--mfa_bin` / `$MFA_BIN` must point at your MFA install, see the top of
`src/aligner.py`, unless you run Gentle with `--aligner gentle`.)

Extract a few frames to eyeball mouth placement:

```bash
ffmpeg -ss 2.6 -i /tmp/<name>.mp4 -frames:v 1 frame.png
```

---

## 4. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Mouth in the **top-left corner** | anchor is `0,0`, or the matrix has fewer than 30 rows | fill all 30 rows; the validator names the poses |
| Mouth **floats off** the face | `coordinate_scale_factor` doesn't match your units, or rows are in the wrong order | rows are `emotion*5 + pose`; use `1.0` with raw pixels |
| Mouth is invisible | mouth PNG missing/blank, or it falls outside the body | validator "open vs closed" check |
| Mouth tilted the wrong way | rotation sign | positive = clockwise; match the head tilt |
| One emotion shows the wrong (`explain`) body | that emotion's pose files are missing, so the renderer silently falls back to `explain` | check numbering; the validator lists missing files |
| Mouth looks wrong on frowns | `is_positive` flags don't match which folder you drew | `happy/` = positive, `sad/` = negative |
| Edits to `phonemes`, `EMOTION_POSE_OFFSET`, `pose_mouth_anchors` in the manifest do nothing | the renderer ignores them | only `dimensions`, `emotions`, `mouth_coordinates_matrix`, `blinking.states.*.id` are read |
| CSV fallback fails to load | CSV must have **no header row** and 30 rows | the generator writes it correctly |

### Known issues in the repo as of this guide

* `assets/characters/gary` and `assets/characters/raja_babu` are clones of
  `cary` with placeholder coordinates (22 of 30 rows, almost all anchored at
  `0,0`; `gary`'s pose sprites are also mixed sizes). They fail
  `validate_character.py`; only `cary` was fully working. Fix them by
  re-measuring the anchors (section 2C) or regenerate similar characters with
  the script.
