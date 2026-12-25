#!/usr/bin/env python3
"""Writes multi.json: the printers with several heads, as the Print Bridge server describes them in /api/info
("multi": profiles, heads, filament types, shells, bed), so that the app knows them without a server, too.
Run it with the Python of the server after an Orca update or a change of MULTI_HEAD in slicer_server.py:
  ../../server/.venv/bin/python gen-multi.py ~/Projekte/orca-2.5.3/resources/profiles"""
import json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'server'))
import slicer_server as S

S.CFG = {'server': {'orca_app': '', 'orca_data': '', 'profile_dirs': [sys.argv[1]], 'user_profile_dirs': ['/nonexistent']}, 'printer': []}
S.PROFILES = S.build_profile_index()
info = S.build_multi_info()
for e in info:
    p = S.PROFILES.find(e['machine'])
    e['area'] = S.bed_range(S.PROFILES.merged(p))          # x0, y0, x1, y1 (the bed of the U1 does not start at 0)
    for k in ('id', 'upload', 'error'):
        e.pop(k)
(HERE / 'multi.json').write_text(json.dumps(info, indent=1, ensure_ascii=False) + '\n')
print([(e['name'], len(e['processes']), len(e['filaments'])) for e in info])
