#!/usr/bin/env python3
"""Give gary / raja_babu real mouth anchors (copied from cary, whose bodies they share). cary is only read."""
import csv, json
from pathlib import Path
from PIL import Image

C = Path('assets/characters')
def largest(name):
    """(width, height) of the biggest drawn mouth."""
    boxes = [Image.open(f).convert('RGBA').getchannel('A').point(lambda a: 255 if a > 16 else 0).getbbox()
             for f in (C / name / 'mouths').glob('*/*.png')]
    return max(b[2] - b[0] for b in boxes), max(b[3] - b[1] for b in boxes)

cary = json.loads((C / 'cary/character_manifest.json').read_text())['mouth_coordinates_matrix']
for name in ('gary', 'raja_babu'):
    k = min(c / o for c, o in zip(largest('cary'), largest(name)))   # fit inside cary's mouth box
    u = 3.0 if name == 'gary' else 1.0                       # gary stays at scale 1.0 (a test relies on it)
    rows = [[x * u, y * u, round(k * sx, 3), round(k * sy, 3), rot] for x, y, sx, sy, rot in cary]
    mf = C / name / 'character_manifest.json'
    m = json.loads(mf.read_text())
    m['mouth_coordinates_matrix'] = rows
    d = m.setdefault('dimensions', {})
    d.pop('coordinate_scale_factor', None)
    d['upscale_factor' if name == 'gary' else 'coordinate_scale_factor'] = 1.0 if name == 'gary' else 3.0
    mf.write_text(json.dumps(m, indent=2) + '\n')
    with open(C / name / 'mouthCoordinates.csv', 'w', newline='') as f:
        csv.writer(f).writerows(rows)
    print(name, 'mouth scale', round(k, 2))
