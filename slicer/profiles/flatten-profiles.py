"""Resolve OrcaSlicer system presets ("inherits" chains) into self-contained JSON files for the Mini-Slicer.
Only the presets listed in presets.txt are written; output goes to profiles/flat/<type>/<name>.json.
usage: flatten-profiles.py <orca profiles dir>   (e.g. ~/Projekte/orca-2.5.3/resources/profiles)"""
import json, pathlib, sys
root = pathlib.Path(sys.argv[1]); here = pathlib.Path(__file__).parent
index = {}
for vendor in ("Prusa", "OrcaFilamentLibrary"):
    for f in sorted((root / vendor).rglob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and "name" in d:
            index.setdefault(d["name"], d)
def merged(n):
    d = index[n]
    base = merged(d["inherits"]) if d.get("inherits") else {}
    base.update({k: v for k, v in d.items() if k != "inherits"})
    return base
out = here / "flat"
for line in (here / "presets.txt").read_text(encoding="utf-8").splitlines():
    line = line.split("#")[0].strip()
    if not line:
        continue
    kind, name = [x.strip() for x in line.split("|", 1)]
    cfg = merged(name)
    cfg["name"] = name; cfg["from"] = "system"
    cfg.pop("inherits", None)
    p = out / kind / (name + ".json"); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(kind, name, len(cfg))
