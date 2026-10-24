#!/usr/bin/env python3
"""Align a synthetic Hindi track (tools/synth_hindi_test.py) and report word-boundary error."""
import json, os, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.aligner import MFAAligner
from src.parser import ScriptParser

script, wav, truth_json = sys.argv[1:4]
meta = ScriptParser(lang="hi").parse(Path(script).read_text(encoding="utf-8"))
words = MFAAligner(mfa_bin=os.environ["MFA_BIN"], lang="hi").align(wav, meta.clean_text)
truth = json.loads(Path(truth_json).read_text(encoding="utf-8"))
print(f"aligned {len(words)} words / truth {len(truth)}")
n = min(len(words), len(truth))
mismatch = sum(a.word != b["word"] for a, b in zip(words, truth))
print("word-order mismatches:", mismatch)
es = np.array([abs(a.start_time - b["start"]) for a, b in zip(words, truth)])
ee = np.array([abs(a.end_time - b["end"]) for a, b in zip(words, truth)])
for name, e in (("start", es), ("end", ee)):
    print(f"{name}: median {np.median(e)*1000:.0f} ms | p90 {np.percentile(e,90)*1000:.0f} ms | "
          f"<=33ms(1 frame) {np.mean(e<=0.034):.0%} | <=67ms {np.mean(e<=0.067):.0%} | <=100ms {np.mean(e<=0.1):.0%}")
bad = sorted(range(n), key=lambda i: -(es[i] + ee[i]))[:5]
for i in bad:
    print(f"  worst: {truth[i]['word']}  true {truth[i]['start']:.2f}-{truth[i]['end']:.2f}  got {words[i].start_time:.2f}-{words[i].end_time:.2f}")
ph = [p.phone for w in words for p in w.phones]
print("phones seen:", sorted(set(ph)))
