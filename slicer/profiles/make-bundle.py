#!/usr/bin/env python3
"""Copy the presets listed in presets.txt out of Orca's profile tree, with everything they
inherit or include, into a small profile tree of the same layout (vendor manifest + files).
Orca's own resolver (PresetBundle) then loads only these instead of the whole vendor.
usage: make-bundle.py ORCA_PROFILES_DIR OUT_DIR [presets.txt] [--pack PACK.json]
--pack also writes the tree as one JSON file for the browser: {"index": {preset name: path}, "files": {path: text},
"multi": [printers with several heads, see gen-multi.py]}"""
import json, os, shutil, sys

argv = sys.argv[1:]
pack = None
if '--pack' in argv:
    i = argv.index('--pack'); pack = argv[i + 1]; del argv[i:i + 2]
src, out = argv[0], argv[1]
listfile = argv[2] if len(argv) > 2 else os.path.join(os.path.dirname(__file__), 'presets.txt')
VENDORS = ['Prusa', 'Voron', 'Snapmaker', 'OrcaFilamentLibrary']
LISTS = ['machine_model_list', 'process_list', 'filament_list', 'machine_list']

manifest, index = {}, {}
manifest_index = index
for v in VENDORS:
    manifest[v] = json.load(open(os.path.join(src, v + '.json')))
    for lst in LISTS:
        for e in manifest[v].get(lst, []):
            index.setdefault((v, e['name']), (lst, e))

# Presets of our own (printers Orca does not have), same layout: extra/<vendor>/machine/<name>.json
extra = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'extra')
own = {}
for v in VENDORS:
    folder = os.path.join(extra, v, 'machine')
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        e = {'name': json.load(open(os.path.join(folder, f)))['name'], 'sub_path': 'machine/' + f}
        manifest[v]['machine_list'].append(e)
        index[(v, e['name'])] = ('machine_list', e)
        own[(v, e['name'])] = os.path.join(folder, f)
def source(v, e):
    return own.get((v, e['name'])) or os.path.join(src, v, e['sub_path'])

def lookup(name, prefer):
    for v in [prefer] + [x for x in VENDORS if x != prefer]:
        if (v, name) in index:
            return v
    raise SystemExit('preset not found: ' + name)

wanted = [l.split('|', 1)[1].strip() for l in open(listfile) if '|' in l and not l.startswith('#')]
# Printers with several heads (multi.json, written by gen-multi.py): all their profiles
multi = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'multi.json')))
wanted += [n for m in multi for n in [m['machine'], *m['processes'], *m['filaments']]]
keep, todo = set(), [(lookup(n, 'Prusa'), n) for n in wanted]
while todo:
    v, n = todo.pop()
    if (v, n) in keep:
        continue
    keep.add((v, n))
    j = json.load(open(source(v, index[(v, n)][1])))
    refs = ([j['inherits']] if j.get('inherits') else []) + list(j.get('include') or [])
    if j.get('printer_model'):
        refs.append(j['printer_model'])
    todo += [(lookup(r, v), r) for r in refs]

shutil.rmtree(out, ignore_errors=True)
for v in VENDORS:
    m = {k: val for k, val in manifest[v].items() if k not in LISTS}
    for lst in LISTS:
        if lst in manifest[v]:
            m[lst] = [e for e in manifest[v][lst] if (v, e['name']) in keep]
            for e in m[lst]:
                dst = os.path.join(out, v, e['sub_path'])
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(source(v, e), dst)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, v + '.json'), 'w') as f:
        json.dump(m, f, indent=4)
print(f'{len(keep)} presets:', ', '.join(sorted(f'{v}:{n}' for v, n in keep if v == 'OrcaFilamentLibrary')) or '(none from the library)')

if pack:
    files, index = {}, {}
    for v in VENDORS:
        files[v + '.json'] = open(os.path.join(out, v + '.json')).read()
    for (v, n) in sorted(keep):
        rel = v + '/' + manifest_index[(v, n)][1]['sub_path']
        files[rel] = open(os.path.join(out, rel)).read()
        if v == 'Prusa' or n not in index:
            index[n] = rel
    with open(pack, 'w') as f:
        json.dump({'index': index, 'files': files, 'multi': multi}, f, separators=(',', ':'))
    print('pack:', pack, os.path.getsize(pack), 'bytes')
