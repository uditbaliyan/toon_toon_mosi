# AI Character Prompt Pack

Prompts and a pipeline for creating a ToonToon character with an AI image generator so that it works
as a **drop-in replacement** for a hand-made one (like `cary`). The prompts here are written against
the exact technical contract the renderer needs; the importer (`tools/import_character.py`) does the
mechanical work the model cannot.

> **What is and isn't verified.** I tested the importer end to end: I took the 90 sprites of the
> `lingo` character, put each on a white background at 1024x1152, painted a magenta marker at the true
> mouth position, and imported them. Mouth anchors came back within 0.14 px, rotations within 0.17 degrees,
> no marker pixels remained, and a video rendered through the normal pipeline looked correct.
> **The prompts themselves have not been run on a real image model**, so expect to iterate on wording,
> and see section 9 for what to do when a model ignores a rule.

---

## 0. The workflow in one screen

```
1. Fill in the character bible (section 2)                         ~10 min
2. Generate + pick ONE design sheet image (section 4)              1-10 images
3. Generate 30 base poses, using the design sheet as reference     30 images   (section 5)
4. Make the blink variants of each: half + closed (EDIT, not new)  60 edits     (section 6)
5. Generate the mouth sheets (positive + negative)                 2 images    (section 7)
6. Name files, run the importer, check the preview sheet           (section 8)
```

You need these 92 images. If you skip step 4 the character works but never visibly blinks
(`--blink-fallback copy`).

**Why markers?** The renderer pastes each mouth at a per-pose position and rotation (30 numbers). An image
model cannot tell you those, and measuring 30 poses by hand is the tedious part. So every pose image
carries a small **magenta ellipse where the mouth goes**; the importer reads its centre (position), its
long axis (head tilt) and its length (mouth size), then paints it out.

**What the renderer needs (the contract)**

| Item | Requirement |
|---|---|
| Poses | 6 emotions x 5 poses x 3 blink states = **90** images |
| Mouths | 11 shapes x 2 sets (positive, negative) = **22** images |
| Canvas | All poses the **same size and scale**. Generate at **1024x1152** (8:9); the importer resizes to 960x1080 |
| Framing | Figure centred, **head centre at 50% x, 30.5% y**, head diameter **~31% of the canvas width**; legs run **off the bottom edge** (feet never visible) |
| Face | **No mouth** drawn. Eyes and brows only (they carry the emotion and the blink) |
| Background | Flat pure white `#FFFFFF`, or a transparent PNG if your tool offers it |
| Marker | Flat `#FF00FF` ellipse where the mouth goes (details in the master spec) |
| Names | `{emotion}_{pose}_{blink}.png`, e.g. `happy_2_half.png` |

---

## 1. Tool choice (what works for which step)

Consistency across 90 images is the whole difficulty. Prefer tools that can **edit an existing image or take
an image reference**:

* **Image-editing models** (ChatGPT image / `gpt-image`, Gemini image editing, FLUX.1 Kontext and similar):
  best for steps 3 and 4. Upload the chosen design sheet and ask for the same character in a new pose; upload a
  finished pose and ask for *only the eyes* to change for blinks.
* **Midjourney**: use character/omni reference with your design sheet; good looks, weaker at precise framing
  and exact colours, so expect more rejects.
* **Stable Diffusion / SDXL / Flux with ControlNet + IP-Adapter**: most controllable (pose skeleton plus
  character reference plus inpainting masks for blinks), most setup.
* Tool features change quickly; check the current documentation for reference-image and inpainting options.

Whatever you use: **generate at 1024x1152 (or the nearest 8:9 size)**, keep one seed/style/model for the whole set,
and discard rather than fix images that break the framing rules.

---

## 2. Character bible (fill this in once, reuse everywhere)

```
CHARACTER NAME:            {name}
ROLE / PERSONALITY:        {one line - drives the expressions and gestures}
BODY PLAN:                 {proportions, e.g. "big round head, short torso, thin legs; head is ~1/3 of visible height"}
FACE:                      {skin tone, face shape, ears, hair, glasses/accessories - NO mouth, NO nose line over the lower face}
OUTFIT:                    {each garment with colours as hex codes}
LINE STYLE:                {e.g. "uniform 6 px dark brown outline #2b1a12, rounded joins"}
SHADING:                   {e.g. "flat colour plus ONE darker cel-shade tone on the lower-right edge of shapes"}
PALETTE (hex):             skin #f2c29b, shade #e0a67c, hair #4a3020, outfit #3f7cac, trousers #3a3f58, accent #e8563a, outline #2b1a12
FORBIDDEN:                 {things the model keeps adding: beards, hats, props in hands, text, logos}
```

**Worked example: "Mr. Lingo", English-listening teacher**

```
CHARACTER NAME:            Mr. Lingo
ROLE / PERSONALITY:        warm, patient English teacher for a listening-practice channel; expressive and encouraging
BODY PLAN:                 cartoon proportions: large round head (about one third of the visible height), short torso, long thin legs; arms are thick sleeved tubes with simple mitten hands and a separate thumb
FACE:                      light peach skin, round face, small ears, short dark-brown swept fringe, thin round dark-framed glasses with clear white lenses; large simple oval eyes with a tiny white highlight; NO mouth, NO nose
OUTFIT:                    blue cardigan #3f7cac over a white shirt with a V opening, red-orange bow tie #e8563a, dark navy trousers #3a3f58
LINE STYLE:                uniform dark-brown outline #2b1a12, about 1.5% of canvas width, rounded line caps, every shape closed so white areas never merge with the background
SHADING:                   flat colours plus one darker cel-shade tone on the lower-right edge of the head only
PALETTE (hex):             skin #f2c29b, shade #e0a67c, hair #4a3020, cardigan #3f7cac, trousers #3a3f58, bow tie #e8563a, outline #2b1a12
FORBIDDEN:                 mouth, nose, beard, props (no pointers, books, chalk), text, shoes visible, shadows on the ground, background elements
```

---

## 3. The MASTER SPEC block (paste into every image prompt)

Replace the `{...}` parts from your bible. Everything else is fixed by the renderer, so leave it exactly as is.

```
TECHNICAL SPEC - follow exactly:
- Output a single image, 1024x1152 pixels (portrait, 8:9).
- Flat 2D cartoon illustration, orthographic FRONT view (no perspective, no 3/4 view, no camera angle).
- Subject: {one-sentence character summary from the bible}.
- Style: {LINE STYLE}. {SHADING}. Palette only: {PALETTE}. No gradients, no textures, no glow, no blur, no 3D rendering, no painterly strokes.
- Background: perfectly flat pure white #FFFFFF. No floor, no ground line, no shadows, no vignette, no frame, no text, no watermark, no signature.
- Framing (IMPORTANT, identical in every image of this character):
  * The character is centred horizontally on the vertical midline of the image.
  * The centre of the head is at 50% from the left and 30.5% from the top (about x=512, y=351).
  * The head is a circle-like shape about 316 px wide (31% of the image width). Keep this head size in every image.
  * Show the figure from the top of the head down to the lower legs. The legs continue off the BOTTOM edge of the image: feet and ankles are never visible. Nothing is cropped at the left, right or top edges.
  * The whole figure including raised arms stays fully inside the left/right edges.
- FACE RULES (critical):
  * Draw eyes and eyebrows only. Do NOT draw a mouth, lips, teeth, tongue, nose line, chin line, beard, moustache or dimples.
  * The lower half of the face (below the eyes) is a smooth, plain, empty area of skin colour.
  * No hand, hair, prop or arm may overlap the lower face. Hands raised to the head stay BESIDE the head (at temple or ear height), never in front of the face.
- MOUTH MARKER (critical): paint exactly ONE small flat magenta #FF00FF ellipse on the face, with no outline, no gradient and no shading:
  * Size: about 155 px long and 52 px tall (3:1), i.e. about 50% of the head width. (The importer sizes the widest mouth to this length; big mouths make lip-sync easier to read.)
  * Position: on the vertical centre line of the face, about 70% of the way down from the top of the head (between the eyes and the chin), at the point where the middle of a mouth would be.
  * Orientation: its long axis follows the head tilt, i.e. if the head is tilted, the marker is tilted by the same angle, as if painted on the face.
  * Magenta #FF00FF is used ONLY for this marker. Nothing else in the image may be magenta, pink or purple.
- Consistency: the character must be identical in design, colours, proportions and line weight to the reference image.
```

---

## 4. Step 1: the design sheet (one reference image)

Goal: one image that defines the character. Everything else uses it as the reference.

```
{MASTER SPEC for style/background rules only, but with this framing instead:}
Create a CHARACTER DESIGN REFERENCE for the character below, on a flat pure white #FFFFFF background.
Show the same character three times side by side, full body from head to feet, front view, neutral relaxed pose, arms slightly away from the body, no mouth (eyes and eyebrows only):
  1. neutral expression,
  2. happy expression,
  3. angry expression.
Character: {paste the whole bible}.
Rules: identical proportions and colours in all three, consistent line weight, no mouth, no nose, no props, no text, no labels, no shadows, no background. Leave clear white space between the figures.
```

**Choose the design sheet like this:** the head is clearly round/simple (it must survive rotation by up to 16 degrees),
outline is closed everywhere, **no mouth anywhere**, colours match the palette, the hands are simple.
Crop the neutral figure to a 1024x1152 reference: head centre at (512, 351), legs running off the bottom. Use that
cropped image as the reference for every following step.

---

## 5. Step 2: the 30 base poses (eyes OPEN)

Generate these with the **design sheet attached as the reference** and the master spec pasted.

**Template (one image per row of the table below):**

```
Use the attached image as the exact reference for the character's design, colours, proportions and line style.
Draw the same character in a new pose and expression.

{MASTER SPEC}

EXPRESSION: {EMOTION BLOCK below}
POSE: {BODY LANGUAGE from the table}
HEAD: tilted {HEAD TILT from the table} (positive = the top of the head leans toward the viewer's right, i.e. clockwise). Head centre moves {HEAD POSITION} from its neutral position (50%, 30.5%).
MARKER: tilt the magenta marker by the same angle as the head and keep it centred on the face.
Eyes fully open. Output only the image.
```

### Emotion blocks (face and marks; paste the matching one)

Emotions are carried by the **eyes, eyebrows and small cartoon marks**, never the mouth.

| Emotion | `EXPRESSION:` text |
|---|---|
| `explain` | Calm, friendly, attentive. Eyes open and relaxed. Eyebrows gently arched and slightly raised. No marks. |
| `happy` | Delighted. Eyes bright and slightly large. Eyebrows raised and arched high. Soft pink blush ovals on both cheeks (#ff7f8f, low opacity). Two small yellow four-point sparkle stars beside the head, one upper-left and one right of the head, outside the head outline. |
| `sad` | Sorrowful. Eyes slightly drooped. Eyebrows slanted so the INNER ends (near the nose) are higher than the outer ends. One light-blue teardrop on the cheek just under the viewer-left eye. |
| `angry` | Furious. Eyes narrowed. Eyebrows slanted so the INNER ends are LOWER than the outer ends (a V shape). A red four-arc anger-vein mark (#dc2828) on the upper right of the head. |
| `confused` | Puzzled. Viewer-left eyebrow raised high and arched; viewer-right eyebrow lowered and furrowed. Eyes slightly uneven. One light-blue sweat drop at the viewer-right temple, outside the face outline. |
| `rq` | Rhetorical question / "what do you think?". Eyes wide. Viewer-right eyebrow raised very high and arched; viewer-left eyebrow slightly lowered. No marks. |

### The 30 poses

Head tilt and head position are taken from the actual pose table used by the renderer, so mouth anchors and
the pose-matching logic stay consistent. "Viewer-left/right" means as seen by the person looking at the image.
Keep the legs planted in the same place in every pose (the feet do not slide, since they are off-canvas).

| File prefix | Head tilt | Head position vs neutral | Body language |
|---|---|---|---|
| `explain_0` | level | neutral | Relaxed, upright, friendly. Viewer-left arm hangs a little away from the body; viewer-right arm hangs bent, hand drifting slightly forward at hip height. |
| `explain_1` | 4 deg clockwise | 1.0% right | Presenting. Viewer-right arm extended out to the side at chest height, open palm up. Viewer-left arm relaxed. Weight shifted slightly right. |
| `explain_2` | 5 deg counter-clockwise | 0.8% left | Presenting (mirror). Viewer-left arm extended out to the side at chest height, open palm up. Viewer-right arm relaxed. |
| `explain_3` | level | neutral | Welcoming. Both arms held out low and slightly away from the body, elbows softly bent, palms open. |
| `explain_4` | 6 deg clockwise | 1.5% right | Making a point. Viewer-right arm raised out and up, **index finger pointing up-and-out**. Viewer-left arm relaxed. |
| `happy_0` | 6 deg counter-clockwise | 0.9% up | Cheer. Both arms up and outward, hands above shoulder height **beside** the head (clear of the face). |
| `happy_1` | 8 deg clockwise | 1.2% right, 0.7% up | Wave. Viewer-right hand raised beside the head, waving. Viewer-left arm relaxed. |
| `happy_2` | 8 deg counter-clockwise | 1.0% left, 0.6% up | Wide welcome. Both arms out and up in a broad "V", hands beside the head. |
| `happy_3` | level | 1.1% up | Proud. Fists on hips, elbows out, chest slightly lifted. |
| `happy_4` | 10 deg clockwise | 1.5% right | Hail. Viewer-left arm raised high and out. Viewer-right arm relaxed. |
| `sad_0` | 10 deg clockwise | 0.8% right, 3.7% down | Slumped. Shoulders dropped, both arms hanging limp. Head lowered. |
| `sad_1` | 14 deg clockwise | 1.5% right, 4.4% down | Slumped. Viewer-right hand raised to the cheek/eye level **beside** the face (wiping a tear, mouth area stays clear). Viewer-left arm limp. |
| `sad_2` | 9 deg counter-clockwise | 1.0% left, 3.5% down | Slumped, leaning the other way. Arms limp, close to the body. |
| `sad_3` | 6 deg clockwise | 0.4% right, 4.1% down | Self-hug. Both arms wrapped across the torso, each hand gripping the opposite arm. |
| `sad_4` | 16 deg clockwise | 1.7% right, 4.8% down | Deepest slump. Arms limp, head sunk lowest. |
| `angry_0` | 4 deg counter-clockwise | 0.6% down | Arms tightly crossed over the chest. Stern. |
| `angry_1` | level | neutral | Both fists raised in front of the chest, elbows bent, forearms vertical. |
| `angry_2` | 6 deg clockwise | 0.8% right, 0.6% down | Fists on hips, elbows wide, leaning slightly forward. |
| `angry_3` | 6 deg counter-clockwise | 0.8% left, 0.7% down | Accusing. Viewer-right arm stretched out, **index finger pointing**. Viewer-left arm bent across the body. |
| `angry_4` | 3 deg clockwise | 0.4% right, 0.9% down | Rigid. Arms straight, held slightly away from the body, fists clenched. Chin down. |
| `confused_0` | 12 deg counter-clockwise | 0.4% left | Scratching head. Viewer-right hand raised to the temple/hair. Viewer-left arm hangs. |
| `confused_1` | 10 deg clockwise | 0.8% right | Shrug. Both arms out to the sides at about 60 degrees, palms up. |
| `confused_2` | 14 deg counter-clockwise | 1.0% left | Scratching the back of the head with the viewer-right hand. Viewer-left arm hangs. |
| `confused_3` | 14 deg clockwise | 1.0% right | Thinking. Viewer-left hand raised beside the head at cheek/temple height. Viewer-right arm hangs. |
| `confused_4` | 8 deg counter-clockwise | neutral | Wide shrug. Both arms out at about 70 degrees, hands low, palms up. |
| `rq_0` | 8 deg clockwise | 0.6% right | One-moment / question. Viewer-right forearm raised, **index finger pointing straight up**. Viewer-left arm relaxed. |
| `rq_1` | 6 deg counter-clockwise | 0.6% left | Open question. Both arms stretched wide to the sides, palms up. |
| `rq_2` | 4 deg clockwise | 0.4% right | Offering the question. Viewer-right arm extended out and slightly forward, palm up. Viewer-left arm relaxed. |
| `rq_3` | 10 deg counter-clockwise | 1.0% left, 0.6% up | Viewer-left arm raised and bent, hand beside the head at ear height. Viewer-right arm lowered. |
| `rq_4` | 10 deg clockwise | 1.0% right | Pondering. Viewer-right hand raised beside the head, fingers loosely curled. Viewer-left arm relaxed. |

**Rules that apply to all 30**

* **Head size and head centre stay put** (within the offsets shown). Do not zoom, crop differently, or move the body in the frame.
* **The mouth zone must stay empty.** If a hand would overlap the face, move it to the side of the head.
* The pointing poses (`explain_4`, `angry_3`, `rq_0`) must show a clear extended index finger; all other hands are simple mittens.
* Keep the same outfit and proportions as the reference in every pose.

---

## 6. Step 3: blink variants (EDIT the open image)

For every one of the 30 base images, make two edits. **Use an image-edit or inpainting tool and edit the finished
base image**, so everything except the eyes stays pixel-identical. Generating fresh images makes the body drift
and the blink flickers.

**Half-closed (`{emotion}_{pose}_half.png`)**

```
Edit the attached image. Change ONLY the eyes. Lower both upper eyelids so each eyelid, in skin colour with a thin outline in the same line colour, covers the upper half of the eye; the lower half of each eye is still visible. If the character wears glasses, the lids are drawn INSIDE the lenses and the glasses are unchanged. Do not change anything else: same pose, same head tilt, same eyebrows, same marks, same magenta marker, same background, same size. Output only the image.
```

**Closed (`{emotion}_{pose}_closed.png`)**

```
Edit the attached image. Change ONLY the eyes. Both eyes are fully closed: the eye shapes are replaced by a skin-coloured eyelid with one short, gently downward-curved lash line in the outline colour. If the character wears glasses, the lids are drawn INSIDE the lenses and the glasses are unchanged. Do not change anything else: same pose, same head tilt, same eyebrows, same marks, same magenta marker, same background, same size. Output only the image.
```

Check that the three images of a pose overlay exactly (flip between them): only the eyes may differ.

> No time for 60 edits? Skip this step and import with `--blink-fallback copy`. The character then never blinks.

---

## 7. Step 4: the mouth sheets

The 22 mouths are separate transparent-style sprites that the renderer pastes onto the face, centred on the
marker position. Generate **two** images (positive set and negative set), or 22 single images.

**Slot meanings (left to right in each sheet; slot index = number):**

| Slot | Shape | Used for sounds |
|---|---|---|
| 0 | narrow, nearly closed, relaxed | rest / quiet |
| 1 | narrow, slightly rounded | "ih", "eh" |
| 2 | medium open | "uh", "eh" |
| 3 | medium open, a little rounder | "er", "uh" |
| 4 | wide open | "ah" |
| 5 | wide open, tall (alternate) | "aa", "ae" |
| 6 | upper and lower teeth showing, small gap | "t", "s", "k", "d", "z" |
| 7 | upper teeth resting on the lower lip | "f", "v" |
| 8 | lips closed (a single line) | "m", "b", "p", silence |
| 9 | round "O" | "oh", "aw" |
| 10 | small tight round | "oo", "w" |

**Positive sheet** (used by `explain`, `happy`, `rq`): corners of the mouth turn **up**; friendly.
**Negative sheet** (used by `sad`, `angry`, `confused`): corners of the mouth turn **down**; the same 11 shapes, sourly.

```
Draw a horizontal sheet of exactly 11 cartoon MOUTHS in 11 equal-width columns on a flat pure white #FFFFFF background (1:1 width for each cell, one row, no gaps, no grid lines, no labels, no numbers).
Each mouth is only the mouth shape: no face, no skin, no nose, no cheeks, no chin. Each mouth is centred in its own cell.
Style: bold, confident hand-inked look. A thick dark outline (#2b1a12) that is heavier along the bottom edge and thinner at the corners; flat saturated red interior (#be1c0c) with ONE small salmon highlight blob (#ffa088) in the lower right and a slightly darker band under the upper lip; teeth off-white (#fffdf4) with one bold line across the middle; no tongue, no gradients. Shapes are slightly asymmetric and organic, with rounded corners, like a hand-drawn cartoon.
All mouths are drawn at the SAME scale. The widest mouth fills about 85% of its cell width. Mouths are chunky and bold (about as tall as half their width when wide open). Nothing touches the cell edges.
Left to right the 11 mouths are:
 0 narrow, nearly closed, relaxed
 1 narrow, slightly rounded
 2 medium open
 3 medium open, a little rounder
 4 wide open with a visible tongue
 5 wide open and tall
 6 teeth showing: upper and lower teeth with a thin gap, small opening
 7 upper teeth resting on the lower lip
 8 closed lips: a single curved line
 9 round O
 10 small tight round
Expression type: {POSITIVE: the corners of every mouth curve UP (a gentle smile) | NEGATIVE: the corners of every mouth curve DOWN (a frown)}.
```

If the model does not give 11 equal cells, generate each mouth as its own image on white, name them
`positive_00.png` ... `positive_10.png` and `negative_00.png` ... `negative_10.png`, and skip the sheet.
The importer finds the mouth size itself (the widest mouth is scaled to the marker length), centres each one on
a common canvas, and keeps their relative sizes.

---

## 8. Step 5: import and check

Folder layout:

```
ai_out/
  poses/    explain_0_open.png  explain_0_half.png  explain_0_closed.png  explain_1_open.png ... rq_4_closed.png   (90 files)
  mouths/   positive_sheet.png  negative_sheet.png          (or positive_00..10.png + negative_00..10.png)
```

```bash
python tools/import_character.py --name mr_lingo \
    --poses-dir ai_out/poses --mouths-dir ai_out/mouths \
    --mouth-grid 11x1 --sheet mr_lingo_preview.png
```

It removes the white background, resizes to the 960x1080 canvas, reads the markers (writing the 30 mouth
anchors), paints the markers out, builds the mouth sprites, writes the manifest, and runs
`tools/validate_character.py`. Then render:

```bash
python main.py --script sample/story.txt --audio sample/voice.wav --character mr_lingo --output out.mp4
```

| Flag | Use |
|---|---|
| `--blink-fallback copy` | no half/closed images: reuse the open eyes |
| `--anchors-csv anchors.csv` | no markers: 30 rows of `x,y,rotation` in 960x1080 pixels (explain 0-4, happy 0-4, sad 0-4, angry 0-4, confused 0-4, rq 0-4) |
| `--bg "#ffffff"` / `--bg none` | force or skip background removal (default `auto`) |
| `--bg-tol 40` | how close to the background colour counts as background |
| `--marker "#FF00FF"` `--marker-tol 110` | a different marker colour or tolerance |
| `--mouth-width 130` | force the widest-mouth width in pixels instead of using the marker length |
| `--mouth-grid 11x1` | layout of the mouth sheets (columns x rows) |

The importer warns when a pose has no marker, when a marker moves between the three blink variants,
and when mouth positions vary a lot inside one emotion (a sign the head size or position drifted).

---

## 9. When the model breaks a rule

| Problem | Fix |
|---|---|
| It draws a mouth anyway | Add "the lower face is completely blank skin, like a doll with no mouth" and name what to avoid (lips, smile, teeth). If one image has a mouth, paint over it in an editor: the area under the marker is inpainted from the surrounding skin, so keep it plain. |
| No magenta marker, or a different colour | Draw it yourself in any editor on the 30 base images (an ellipse is enough; rotate it with the head). Or use `--anchors-csv`. |
| Marker is a circle | Works, but the head tilt cannot be read from a circle (rotation = 0). Ask for a 3:1 ellipse or use `--anchors-csv` for the rotation column. |
| Different head size or position per image | Reject and regenerate; you can also scale/shift in an editor. The renderer assumes one scale for all poses, and big drift shows up as the character "breathing" in size when poses change. |
| Feet visible, figure not cropped at the bottom | Say "the image is cropped at the knees: legs continue beyond the bottom edge" and regenerate, or crop and re-pad so the head stays at (512, 351). |
| Colours drift between poses | Regenerate with the design sheet attached; give hex codes in every prompt; keep one model and seed. |
| The white background keeps white clothes/teeth/lenses transparent | Make sure every white shape has a closed outline. Otherwise use a flat mid-gray `#C8C8C8` background and `--bg "#C8C8C8"`. |
| Blink variants move the body | Use a true edit/inpaint with an eye mask. Fresh generations will not line up. |
| Sparkles/tear/sweat marks cut off or too faint | Make sure they stay inside the canvas; they are part of the sprite, so they also rotate with the pose. |
| Half-body or 3/4 view | Repeat "orthographic FRONT view, full figure from head to lower legs". |

**Negative prompt** (for tools that take one):
`mouth, lips, teeth, tongue, smile, nose, beard, moustache, shadow, ground, floor, background, gradient, texture, photo, 3d render, text, watermark, signature, extra fingers, extra arms, cropped head, 3/4 view, perspective, feet, shoes, props`

---

## 10. Optional: have an LLM write the 30 prompts for you

Paste this with your bible and the master spec:

```
You are preparing prompts for an image generator. Below are (1) a character bible, (2) a TECHNICAL SPEC block, (3) six EMOTION blocks, and (4) a table of 30 poses.
Output 30 ready-to-paste prompts, one per table row, in the order of the table. Each prompt must contain, in this order: the reference sentence, the full TECHNICAL SPEC with the bible values substituted, the EXPRESSION block of that emotion, the POSE text, the HEAD tilt and position from the table, the MARKER sentence, and "Eyes fully open. Output only the image."
Label each with its file name (e.g. "happy_2_open.png"). Do not shorten the spec. Do not change any number.
```

---

## 11. Quality checklist before importing

- [ ] 90 pose images + mouths, named exactly `{emotion}_{pose}_{blink}.png`
- [ ] Same canvas size and the same head size in every image
- [ ] No mouth drawn; face below the eyes is plain skin; no hand over the face
- [ ] One magenta ellipse on every pose, tilted with the head
- [ ] The three blink images of a pose match except the eyes
- [ ] Emotions read at a glance from eyebrows/eyes/marks alone
- [ ] Mouth sheets: 11 mouths, equal scale, smile set vs frown set
- [ ] `import_character.py` prints no warnings; `validate_character.py` reports 0 failures
- [ ] Look at the preview sheet, then at a 10-second test render
