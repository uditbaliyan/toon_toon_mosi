#!/usr/bin/env python3
"""
validate_character.py — check a character folder and render a preview sheet.

    python tools/validate_character.py pip
    python tools/validate_character.py assets/characters/pip --sheet pip_preview.png

Checks (exit code 1 if any FAIL):
  * 90 poses + 22 mouths present with the exact file names the renderer expects
  * manifest loads, 6 emotions with ids 0-5, 30 mouth-coordinate rows
  * every mouth anchor is set (not 0,0), inside the body sprite, mouth fits
  * every pose sprite is non-empty
  * for all 30 emotion/pose pairs, an open mouth and a closed mouth render
    differently (i.e. the mouth is actually visible when the pipeline draws it)

The preview sheet is rendered by the real FrameRenderer: one row per emotion,
one column per pose, mouth = open "a" shape (slot 4).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import EMOTION_POSE_OFFSET, POSITIVE_MOUTH_BASE, NEGATIVE_MOUTH_BASE  # noqa: E402
from src.renderer import FrameRenderer  # noqa: E402

EMOTIONS = ["explain", "happy", "sad", "angry", "confused", "rq"]


class Report:
    def __init__(self):
        self.fails, self.warns = [], []

    def fail(self, msg):
        self.fails.append(msg)
        print(f"  [FAIL] {msg}")

    def warn(self, msg):
        self.warns.append(msg)
        print(f"  [warn] {msg}")

    def ok(self, msg):
        print(f"  [ ok ] {msg}")


def resolve(arg: str) -> Path:
    p = Path(arg)
    if p.is_dir():
        return p
    return ROOT / "assets" / "characters" / arg


def check_files(root: Path, rep: Report):
    missing = []
    for ei, e in enumerate(EMOTIONS):
        for i in range(15):
            f = root / "poses" / e / f"pose{EMOTION_POSE_OFFSET[ei] + i:04d}.png"
            if not f.exists():
                missing.append(str(f.relative_to(root)))
    for slot in range(11):
        for base, sub in ((POSITIVE_MOUTH_BASE, "happy"), (NEGATIVE_MOUTH_BASE, "sad")):
            f = root / "mouths" / sub / f"mouth{base + slot:04d}.png"
            if not f.exists():
                missing.append(str(f.relative_to(root)))
    if missing:
        rep.fail(f"{len(missing)} missing sprite(s), e.g. {missing[:3]}")
    else:
        rep.ok("90 poses + 22 mouths present")
    return not missing


def check_manifest(root: Path, rep: Report):
    mf = root / "character_manifest.json"
    if not mf.exists():
        rep.warn("no character_manifest.json (renderer falls back to defaults + mouthCoordinates.csv)")
        return None
    try:
        m = json.loads(mf.read_text())
    except Exception as exc:  # noqa: BLE001
        rep.fail(f"manifest is not valid JSON: {exc}")
        return None
    emo = m.get("emotions", {})
    ids = sorted(v.get("id") for v in emo.values())
    if ids != list(range(6)):
        rep.fail(f"manifest emotions must have ids 0-5, got {ids}")
    rows = m.get("mouth_coordinates_matrix", [])
    if len(rows) != 30:
        rep.fail(f"mouth_coordinates_matrix has {len(rows)} rows, need 30 (6 emotions x 5 poses)")
    else:
        rep.ok("manifest: 6 emotions, 30 coordinate rows")
    dims = m.get("dimensions", {})
    if "coordinate_scale_factor" not in dims and "upscale_factor" not in dims:
        rep.warn("dimensions has no coordinate_scale_factor (defaults to 3.0 from config)")
    return m


def check_geometry(r: FrameRenderer, root: Path, rep: Report):
    coords = r.mouth_coordinates
    scale = r.coordinate_scale_factor
    pose0 = cv2.imread(str(next((root / "poses" / "explain").glob("pose*.png"))), cv2.IMREAD_UNCHANGED)
    mouth0 = cv2.imread(str(next((root / "mouths" / "happy").glob("mouth*.png"))), cv2.IMREAD_UNCHANGED)
    bh, bw = pose0.shape[:2]
    mh, mw = mouth0.shape[:2]
    rep.ok(f"body sprite {bw}x{bh}, mouth sprite {mw}x{mh}, coordinate_scale_factor={scale}")
    bad_zero, bad_oob = [], []
    for row in range(min(30, len(coords))):
        x, y = coords[row][0] * scale, coords[row][1] * scale
        label = f"{EMOTIONS[row // 5]}[{row % 5}]"
        if int(x) == 0 and int(y) == 0:
            bad_zero.append(label)
        elif x - mw / 2 < 0 or y - mh / 2 < 0 or x + mw / 2 > bw or y + mh / 2 > bh:
            bad_oob.append(label)
    if len(coords) < 30:
        rep.fail(f"only {len(coords)} coordinate rows loaded (need 30)")
    if bad_zero:
        rep.fail(f"mouth anchor is (0,0) -> mouth drawn in top-left corner for {len(bad_zero)} pose(s): {bad_zero[:4]}...")
    if bad_oob:
        rep.fail(f"mouth falls outside the body sprite for {len(bad_oob)} pose(s): {bad_oob[:4]}...")
    if not bad_zero and not bad_oob and len(coords) >= 30:
        rep.ok("all 30 mouth anchors are set and inside the sprite")


def check_visibility(r: FrameRenderer, rep: Report):
    bad = []
    for emo in range(6):
        for pose in range(5):
            a = r.render_frame(None, emo, pose, 8, 0, False)  # closed mouth
            b = r.render_frame(None, emo, pose, 4, 0, False)  # open mouth
            if int((a != b).any(axis=2).sum()) < 200:
                bad.append(f"{EMOTIONS[emo]}[{pose}]")
    if bad:
        rep.fail(f"open vs closed mouth look identical for {len(bad)} pose(s): {bad[:6]}")
    else:
        rep.ok("mouth is visible and changes shape on all 30 poses")
    empty = []
    for emo in range(6):
        for pose in range(5):
            sil = r.silhouette(emo, pose)
            if sil.sum() < 20:
                empty.append(f"{EMOTIONS[emo]}[{pose}]")
    if empty:
        rep.fail(f"empty/transparent pose sprite(s): {empty[:6]}")
    else:
        rep.ok("no empty pose sprites")


def check_rig(root: Path, rep: Report):
    """If the character ships rig.json, make sure the live (joint-driven) renderer works."""
    if not (root / "rig.json").exists():
        return
    import time
    from src.rig_renderer import RigRenderer
    noise = io.StringIO()
    try:
        with contextlib.redirect_stdout(noise):
            rig = RigRenderer(str(root))
            t = time.time()
            frames = []
            for f in range(45):
                frames.append(rig.render_frame(None, f // 8 % 6, f // 3 % 5, 4 if f % 2 else 8, 0, False))
            ms = (time.time() - t) / 45 * 1000
        moved = any(int((frames[i] != frames[i + 1]).any(axis=2).sum()) > 0 for i in range(44))
        if not moved:
            rep.fail("rig renderer produced identical frames (no motion)")
        else:
            rep.ok(f"rig mode renders ({ms:.0f} ms/frame): joints animate live")
    except Exception as exc:  # noqa: BLE001
        rep.fail(f"rig renderer failed: {exc}")


def render_sheet(r: FrameRenderer, out: Path, tile_w=220, tile_h=240):
    cw = 1280
    cx = int(cw * 0.75)
    sheet = np.full((tile_h * 6, tile_w * 5, 3), (200, 235, 205), np.uint8)
    for emo in range(6):
        for pose in range(5):
            frame = r.render_frame(None, emo, pose, 4, 0, False)
            crop = frame[:, cx - 330:cx + 330]
            # replace the green-screen with a soft background for readability
            green = (crop[:, :, 0] == 0) & (crop[:, :, 1] == 255) & (crop[:, :, 2] == 0)
            crop = crop.copy()
            crop[green] = (205, 238, 212)
            tile = cv2.resize(crop, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
            sheet[emo * tile_h:(emo + 1) * tile_h, pose * tile_w:(pose + 1) * tile_w] = tile
            cv2.putText(sheet, f"{EMOTIONS[emo]} {pose}", (emo * 0 + pose * tile_w + 6, emo * tile_h + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (60, 60, 60), 1, cv2.LINE_AA)
    cv2.imwrite(str(out), sheet)
    print(f"  preview sheet -> {out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("character", help="name under assets/characters/ or a path")
    ap.add_argument("--sheet", default=None, help="write a preview PNG here")
    args = ap.parse_args(argv)

    root = resolve(args.character)
    print(f"Validating {root}")
    if not root.is_dir():
        print(f"  [FAIL] {root} does not exist")
        return 1
    rep = Report()
    if not check_files(root, rep):
        return 1
    check_manifest(root, rep)
    r = FrameRenderer(str(root))
    check_geometry(r, root, rep)
    noise = io.StringIO()            # the renderer prints its own warnings; we report them ourselves
    with contextlib.redirect_stdout(noise):
        check_visibility(r, rep_quiet := Report())
        if args.sheet:
            render_sheet(r, Path(args.sheet))
    for line in noise.getvalue().splitlines():
        if line.startswith("  preview sheet"):
            print(line)
    rep.fails += rep_quiet.fails
    rep.warns += rep_quiet.warns
    check_rig(root, rep)
    for f in rep_quiet.fails:
        print(f"  [FAIL] {f}")
    if not rep_quiet.fails:
        print("  [ ok ] mouth is visible and changes shape on all 30 poses; no empty pose sprites")
    print(f"\nResult: {len(rep.fails)} failure(s), {len(rep.warns)} warning(s)")
    return 1 if rep.fails else 0


if __name__ == "__main__":
    sys.exit(main())
