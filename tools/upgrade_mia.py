#!/usr/bin/env python3
"""Rebuild mia from her own rig.json with the improved art. Run from repo root; safe to rerun."""
import json, sys
sys.path[:0] = ['.', 'tools']
import make_character as mc

rig = json.load(open('assets/characters/mia/rig.json'))
FACES = {  # pose index -> eye variant (None = normal eyes)
    'explain':  [None, 'glance', None, 'up', 'arc'],
    'happy':    ['arc', None, 'arc', None, 'arc'],
    'sad':      ['rest', None, 'rest', None, 'rest'],
    'angry':    [None, 'squeeze', 'squeeze', 'glance', None],
    'confused': ['up', 'up', 'glance', None, 'up'],
    'rq':       ['up', None, 'glance', None, 'arc'],
}
LEGS = {  # pose index -> leg stance (see character_rig.LEGS)
    'explain':  ['stand', 'shiftL', 'shiftR', 'cross', 'stand'],
    'happy':    ['kick', 'shy', 'wide', 'shiftL', 'kick'],
    'sad':      ['shy', 'stand', 'shy', 'cross', 'shy'],
    'angry':    ['wide', 'wide', 'stand', 'wide', 'shiftR'],
    'confused': ['shiftL', 'stand', 'cross', 'shiftR', 'shy'],
    'rq':       ['wide', 'cross', 'shiftL', 'shiftR', 'stand'],
}
for e, poses in rig['poses'].items():
    for pose, face, legs in zip(poses, FACES[e], LEGS[e]):
        pose['face'], pose['legs'] = face, legs
rig['style'].update(hair='wavy', arm_style='smooth', body_rig='full', mouth_scale=0.65)
mc.build_poses = lambda st, kind: rig['poses']          # keep her pose table
a = mc.parse_args(['--name', 'mia', '--force', '--mouth-source', 'assets/characters/cary/mouths'])
vars(a).update(rig['style'])
mc.generate(a)
