"""Resolve an Orca system preset's "inherits" chain from the 2.5.3 source tree
and write one self-contained JSON (optionally with overrides applied).
usage: flatten.py <profiles_dir> <preset name> <out.json> [--only-existing] [key=value ...]
--only-existing: apply only overrides whose key the preset already has (filament presets)"""
import json, pathlib, sys
root = pathlib.Path(sys.argv[1]); name = sys.argv[2]; out = pathlib.Path(sys.argv[3])
index = {}
# the preset's own vendor first: base presets such as fdm_process_common exist once per vendor
vendors = ["Voron", "Prusa", "OrcaFilamentLibrary"] if name.endswith("@Voron") else ["Prusa", "Voron", "OrcaFilamentLibrary"]
for vendor in vendors:
    for f in (root / vendor).rglob("*.json"):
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
cfg = merged(name)
args = sys.argv[4:]
only = "--only-existing" in args
for kv in [a for a in args if a != "--only-existing"]:
    k, v = kv.split("=", 1)
    if only and k not in cfg:
        continue
    cfg[k] = v
cfg.update({"name": out.stem, "from": "user", "instantiation": "true"})
cfg.pop("inherits", None); cfg.pop("setting_id", None)
out.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
