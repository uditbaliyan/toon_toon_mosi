#!/usr/bin/env python3
"""
Objective lip-sync sanity check for ToonToon (works for --lang en and --lang hi).

Runs the same align -> parse -> schedule steps as main.py (no rendering), then
measures how well the *scheduled* mouth shapes follow the audio:

  A. Aligner vs audio: a mouth built straight from the aligned phones
     (no scheduler) is correlated with the audio loudness envelope.  Must beat
     a null made from time-shifted audio.  (Weak by nature: rounded-vowel
     sprites are tiny dots although those vowels are loud.)
  B. Scheduler fidelity: the scheduled mouth vs that alignment-driven mouth.
     Should correlate strongly (r > 0.6) and peak ~2 frames early, because
     the scheduler deliberately anticipates by 2 frames.
  C. Bilabial closure: every p/b/m should show the closed-mouth sprite
     within a small window around the phone (lead-aware).

Usage:
    python tools/check_lipsync.py --script story.txt --audio voice.wav \
        --lang en --mfa_bin /path/to/mfa [--cache aligned.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.aligner import MFAAligner  # noqa: E402
from src.config import FRAME_RATE, PHONEME_MAP  # noqa: E402
from src.models import AlignedWord, PhonemeInterval  # noqa: E402
from src.parser import ScriptParser  # noqa: E402
from src.scheduler import AnimationScheduler  # noqa: E402

# Rough "how open is the mouth" for each sprite slot (0 = fully closed).
SLOT_OPENNESS = {0: 1.0, 1: 1.5, 2: 3.0, 3: 3.0, 4: 4.0, 5: 4.0,
                 6: 2.0, 7: 1.0, 8: 0.0, 9: 3.0, 10: 2.0}
CLOSED_SLOT = 8
OPEN_SLOTS = {2, 3, 4, 5, 9}
BILABIAL = {"p", "b", "m"}
OPEN_VOWELS = {"aa", "ae", "ah", "ao", "eh", "aw", "ow", "ay"}


def load_audio_envelope(path: str, n_frames: int) -> np.ndarray:
    """Per-video-frame RMS loudness of the audio (via ffmpeg -> 16 kHz mono)."""
    import subprocess

    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "16000",
         "-f", "s16le", "-"],
        capture_output=True, check=True,
    ).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    hop = 16000 // FRAME_RATE
    env = np.array([
        np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2) + 1e-12)
        for i in range(min(n_frames, len(x) // hop))
    ])
    if len(env) < n_frames:
        env = np.pad(env, (0, n_frames - len(env)))
    return env


def lag_sweep(openness: np.ndarray, env: np.ndarray, max_lag_s: float = 0.5):
    n = min(len(openness), len(env))
    a = (openness[:n] - openness[:n].mean()) / (openness[:n].std() + 1e-9)
    b = (env[:n] - env[:n].mean()) / (env[:n].std() + 1e-9)
    out = {}
    for lag in range(-int(max_lag_s * FRAME_RATE), int(max_lag_s * FRAME_RATE) + 1):
        if lag >= 0:
            c = np.mean(a[lag:] * b[: n - lag])
        else:
            c = np.mean(a[: n + lag] * b[-lag:])
        out[lag / FRAME_RATE] = float(c)
    return out


def save_words(words, path):
    Path(path).write_text(json.dumps([asdict(w) for w in words], ensure_ascii=False), encoding="utf-8")


def load_words(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        AlignedWord(word=d["word"], start_time=d["start_time"], end_time=d["end_time"],
                    phones=[PhonemeInterval(**p) for p in d["phones"]])
        for d in data
    ]


def sprite_areas(character="cary"):
    """Mouth size per slot = opaque pixel area of the sprite (0..1)."""
    from PIL import Image
    d = Path(__file__).resolve().parents[1] / "assets" / "characters" / character / "mouths" / "happy"
    a = np.array([(np.array(Image.open(f).convert("RGBA"))[..., 3] > 128).sum()
                  for f in sorted(d.glob("mouth00*.png"))], float)
    return a / a.max()


REP_SLOT = {"a": 4, "au": 4, "ay": 4, "ua": 9, "u": 10, "y": 0, "t": 6, "f": 7, "m": 8}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--character", default="cary")
    ap.add_argument("--mfa_bin", default=os.environ.get("MFA_BIN"))
    ap.add_argument("--cache", default=None, help="JSON cache of the alignment")
    args = ap.parse_args()

    meta = ScriptParser(lang=args.lang).parse(Path(args.script).read_text(encoding="utf-8"))
    if args.cache and Path(args.cache).exists():
        words = load_words(args.cache)
        print(f"[check] loaded cached alignment: {len(words)} words")
    else:
        words = MFAAligner(mfa_bin=args.mfa_bin, lang=args.lang).align(args.audio, meta.clean_text)
        if args.cache:
            save_words(words, args.cache)
        print(f"[check] aligned {len(words)} words")

    total = max(w.end_time for w in words)
    phonemes, _p, _e = AnimationScheduler().schedule_frames(
        words, total, meta.clean_text, parser_metadata=meta)
    n = len(phonemes)
    area = sprite_areas(args.character)
    sched = area[np.clip(phonemes, 0, 10)]

    orc_slot = np.full(n, 8)
    for w in words:
        t = w.start_time
        for ph in w.phones:
            code = ph.phone.split("_")[0].lower()
            shape = "m" if code == "sil" else PHONEME_MAP.get(code, "m")
            a, b = int(t * FRAME_RATE), int((t + ph.duration) * FRAME_RATE)
            orc_slot[a:max(b, a + 1)] = REP_SLOT[shape]
            t += ph.duration
    orc = area[orc_slot]
    env = load_audio_envelope(args.audio, n)

    def peak(a, b):
        sw = lag_sweep(a, b)
        k = max(sw, key=sw.get)
        return sw[k], k

    rng = np.random.default_rng(0)
    nulls = [max(lag_sweep(orc, np.roll(env, int(rng.integers(90, n - 90)))).values()) for _ in range(60)]
    thr = float(np.mean(nulls) + 4 * np.std(nulls))
    ra, la = peak(orc, env)
    rb, lb = peak(sched, orc)
    print(f"\n[A] aligner vs audio loudness : peak r = {ra:+.3f} @ {la:+.2f}s   (null mean {np.mean(nulls):+.3f}, 4-sigma bar {thr:.3f})")
    print(f"[B] scheduler vs alignment    : peak r = {rb:+.3f} @ {lb:+.2f}s   (expect ~ -0.07 s = 2-frame anticipation)")

    tot = closed = 0
    for w in words:
        t = w.start_time
        for ph in w.phones:
            a, b = int(t * FRAME_RATE), int((t + ph.duration) * FRAME_RATE)
            t += ph.duration
            if ph.phone.split("_")[0].lower() in {"p", "b", "m"} and b - a >= 2:
                tot += 1
                closed += bool((phonemes[max(0, a - 3):min(n, b + 2)] == CLOSED_SLOT).any())
    print(f"[C] bilabials showing closed mouth : {closed}/{tot} = {100 * closed / max(tot, 1):.0f}%")

    uniq, cnt = np.unique(phonemes, return_counts=True)
    print("    mouth-slot usage:", {int(u): int(c) for u, c in zip(uniq, cnt)})
    ok = ra > thr and rb > 0.6 and -0.2 <= lb <= 0.05 and closed >= 0.9 * max(tot, 1)
    print("\nRESULT:", "PASS" if ok else "WARN - inspect the numbers above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
