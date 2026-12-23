#!/usr/bin/env python3
"""Rebuild generator characters with jointed elbows and legs. Run from repo root; safe to rerun."""
import json, sys
sys.path[:0] = ['.', 'tools']
import make_character as mc

LEGS = ['stand', 'shiftL', 'shiftR', 'wide', 'stand']
for name in sys.argv[1:] or ['hollow', 'lingo', 'pip']:
    rig = json.load(open(f'assets/characters/{name}/rig.json'))
    meta = json.load(open(f'assets/characters/{name}/character_manifest.json'))['meta']
    for poses in rig['poses'].values():
        for i, pose in enumerate(poses):
            pose['legs'] = LEGS[i]
    rig['style']['body_rig'] = 'full'
    mc.build_poses = lambda st, kind: rig['poses']
    a = mc.parse_args(['--name', name, '--force', '--author', meta.get('author', ''),
                       '--description', meta.get('description', '')])
    vars(a).update(rig['style'])
    mc.generate(a)
