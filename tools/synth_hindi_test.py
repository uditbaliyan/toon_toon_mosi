#!/usr/bin/env python3
"""
Build a synthetic Hindi test track with KNOWN word boundaries (espeak-ng).

Each word is synthesised on its own, silence-trimmed, and concatenated with a
short gap, so ground-truth start/end times are exact.  Synthetic speech is
far easier to align than real speech: use this to catch bugs / gross timing
errors, not to claim accuracy on a human voice.

    python tools/synth_hindi_test.py script.txt out.wav out_truth.json
"""
import json, re, subprocess, sys, tempfile, wave
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import hindi  # noqa: E402

SR, GAP = 22050, 0.12


def synth(word, speed=135):
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["espeak-ng", "-v", "hi", "-s", str(speed), "-w", f.name, word], check=True)
        with wave.open(f.name) as w:
            assert w.getframerate() == SR
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    thr = 0.02 * np.abs(x).max()
    idx = np.where(np.abs(x) > thr)[0]
    return x[idx[0]: idx[-1] + 1]


def main(script, out_wav, out_json):
    text = re.sub(r"<\w+>\s*", "", Path(script).read_text(encoding="utf-8"))
    chunks, truth, t = [], [], 0.0
    gap = np.zeros(int(GAP * SR), dtype=np.int16)
    for tok in hindi.tokens(text):
        x = synth(tok)
        truth.append({"word": tok, "start": round(t, 3), "end": round(t + len(x) / SR, 3)})
        chunks += [x, gap]
        t += len(x) / SR + GAP
    audio = np.concatenate(chunks)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(audio.tobytes())
    Path(out_json).write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(truth)} words, {len(audio)/SR:.1f}s -> {out_wav}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
