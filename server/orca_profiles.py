"""
Reads OrcaSlicer's preset files (system + user) and answers two questions:

  1. Which process and filament presets fit a given printer preset?
     (Orca decides this with 'compatible_printers' lists or with small
     condition expressions such as
       printer_notes=~/.*PRINTER_MODEL_COREONE.*/ and nozzle_diameter[0]==0.4)
  2. Where is the JSON file of a preset, so we can hand it to the Orca CLI?

Orca presets inherit from each other ("inherits": "<parent name>"), so to read
a value we merge the whole chain: parent first, child values win.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


class Preset:
    """One preset file (machine, process or filament)."""

    def __init__(self, path: Path, data: dict, vendor: str, source: str):
        self.path = path          # JSON file on disk
        self.data = data          # raw content (only this file, not merged)
        self.vendor = vendor      # e.g. "Prusa", "Snapmaker", or "" for user presets
        self.source = source      # "system" or "user"

    @property
    def name(self) -> str:
        return self.data.get("name", "")

    @property
    def type(self) -> str:
        return self.data.get("type", "")

    @property
    def visible(self) -> bool:
        """Only 'instantiation: true' presets show up in Orca's drop-downs;
        the others are base templates like 'fdm_machine_common'."""
        return self.source == "user" or str(self.data.get("instantiation", "false")).lower() == "true"


class ProfileIndex:
    """All presets found in the given folders.

    system_dirs: folders that contain one sub-folder per vendor
                 (e.g. OrcaSlicer.app/Contents/Resources/profiles).
                 Earlier folders win if a preset exists twice
                 (Orca's downloaded profile updates should come first).
    user_dirs:   folders with machine/ process/ filament/ sub-folders
                 (e.g. ~/Library/Application Support/OrcaSlicer/user/default).
    """

    def __init__(self, system_dirs: list[Path], user_dirs: list[Path]):
        self.by_vendor: dict[str, dict[str, Preset]] = {}
        self.user: dict[str, Preset] = {}
        for base in system_dirs:
            if not base.is_dir():
                continue
            for vendor_dir in sorted(p for p in base.iterdir() if p.is_dir()):
                presets = self.by_vendor.setdefault(vendor_dir.name, {})
                for f in vendor_dir.rglob("*.json"):
                    p = self._load(f, vendor_dir.name, "system")
                    if p and p.name not in presets:      # earlier folder wins
                        presets[p.name] = p
        for base in user_dirs:
            if not base.is_dir():
                continue
            for f in base.rglob("*.json"):
                p = self._load(f, "", "user")
                if p and p.name not in self.user:
                    self.user[p.name] = p
        self._merged_cache: dict[tuple[str, str], dict] = {}

    @staticmethod
    def _load(f: Path, vendor: str, source: str) -> Preset | None:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or "name" not in data or "type" not in data:
            return None   # vendor index files like Prusa.json have no "type"
        return Preset(f, data, vendor, source)

    # ------------------------------------------------------------------
    #  Lookup and inheritance
    # ------------------------------------------------------------------
    def find(self, name: str, vendor_hint: str = "") -> Preset | None:
        """User presets first, then the hinted vendor, then the shared
        filament library, then any vendor."""
        if name in self.user:
            return self.user[name]
        order = [vendor_hint, "OrcaFilamentLibrary"] + list(self.by_vendor)
        for v in order:
            if v and name in self.by_vendor.get(v, {}):
                return self.by_vendor[v][name]
        return None

    def merged(self, preset: Preset) -> dict:
        """All settings of a preset resolved like Orca's PresetBundle: the parent
        ("inherits"), then each "include" template in order, then the preset's own keys."""
        key = (preset.vendor, preset.name)
        if key not in self._merged_cache:
            result = self._resolve(preset, set())
            result["name"] = preset.name
            self._merged_cache[key] = result
        return self._merged_cache[key]

    def _resolve(self, p: Preset | None, seen: set) -> dict:
        if p is None or (p.vendor, p.name) in seen:
            return {}
        seen.add((p.vendor, p.name))
        vendor = p.vendor or self._vendor_of(p)
        parent = p.data.get("inherits", "")
        out = self._resolve(self.find(parent, vendor), seen) if parent else {}
        inc = p.data.get("include") or []
        for name in [inc] if isinstance(inc, str) else inc:
            out.update(self._resolve(self.find(name, vendor), seen))
        out.update(p.data)
        return out

    def _vendor_of(self, p: Preset) -> str:
        """Vendor of a user preset = vendor of its system parent."""
        parent = p.data.get("inherits", "")
        for v, presets in self.by_vendor.items():
            if parent in presets:
                return v
        return ""

    def vendor_of(self, p: Preset) -> str:
        return p.vendor or self._vendor_of(p)

    # ------------------------------------------------------------------
    #  Compatibility
    # ------------------------------------------------------------------
    def compatible(self, machine: Preset, kind: str) -> list[str]:
        """Names of visible process ('process') or filament ('filament')
        presets that Orca would offer for this printer."""
        m = self.merged(machine)
        names = {machine.name}
        # a user printer preset is also compatible with whatever its system parent is
        parent = machine.data.get("inherits")
        if parent:
            names.add(parent)
        vendor = self.vendor_of(machine)
        candidates = list(self.by_vendor.get(vendor, {}).values()) + list(self.user.values())
        out = []
        for p in candidates:
            if p.type != kind or not p.visible:
                continue
            d = self.merged(p)
            listed = d.get("compatible_printers") or []
            cond = (d.get("compatible_printers_condition") or "").strip()
            if listed:
                ok = bool(names & set(listed))
            elif cond:
                ok = evaluate_condition(cond, m)
            else:
                # no restriction at all: only accept from the printer's own vendor
                ok = p.vendor == vendor and kind == "process"
            if ok:
                out.append(p.name)
        if kind == "filament" and not out:
            # printers without own filament presets (e.g. Voron) use Orca's
            # generic "@System" library filaments, which fit every printer
            for p in self.by_vendor.get("OrcaFilamentLibrary", {}).values():
                if p.type == "filament" and p.visible and p.name.endswith("@System"):
                    out.append(p.name)
        return sorted(set(out), key=_natural_key)


def _natural_key(s: str):
    """Sort '0.08mm' before '0.20mm' and 'Generic' first."""
    generic = 0 if s.lower().startswith("generic") else 1
    return (generic, [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)])


# ----------------------------------------------------------------------
#  A tiny evaluator for Orca's / PrusaSlicer's condition language.
#  Supported: and, or, not, ( ), == != < > <= >=, =~ /regex/, !~ /regex/,
#  "strings", numbers, variables and variable[index].
#  Anything it does not understand counts as "not compatible".
# ----------------------------------------------------------------------
_TOKEN = re.compile(r"""
    \s*(?:
      (?P<regex>/(?:\\.|[^/\\])*/)            |
      (?P<string>"(?:\\.|[^"\\])*")           |
      (?P<number>\d+(?:\.\d+)?)               |
      (?P<op>=~|!~|==|!=|<=|>=|<|>|\(|\)|\[|\]) |
      (?P<word>[A-Za-z_][A-Za-z0-9_]*)
    )""", re.X)


def _value(v):
    """Config values are strings or lists of strings; make numbers numeric."""
    if isinstance(v, list):
        return [_value(x) for x in v]
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return v
    return v


def evaluate_condition(expr: str, config: dict) -> bool:
    py, pos, prev = [], 0, None
    expr = expr.strip()
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        if not m or m.end() == pos:
            return False
        pos = m.end()
        kind = m.lastgroup
        tok = m.group(kind)
        if kind == "regex":
            if prev not in ("=~", "!~"):
                return False
            py.append(repr(tok[1:-1]) + ")")
        elif kind == "string":
            py.append(repr(json.loads(tok)))
        elif kind == "number":
            py.append(tok)
        elif kind == "op":
            if tok == "=~":
                # turn  a =~ /re/  into  _m(a, 're')
                py.insert(_operand_start(py), "_m(")
                py.append(",")
            elif tok == "!~":
                py.insert(_operand_start(py), "not _m(")
                py.append(",")
            else:
                py.append(tok)
        elif kind == "word":
            if tok in ("and", "or", "not"):
                py.append(f" {tok} ")
            elif tok in ("true", "false"):
                py.append("True" if tok == "true" else "False")
            else:
                py.append(f"_v({tok!r})")
        prev = tok
    code = "".join(py)
    env = {
        "_v": lambda k: _value(config.get(k)),
        # some profiles (MK4S, CORE One L) store printer_notes as a list with one text
        "_m": lambda a, r: any(isinstance(x, str) and re.search(r, x, re.S) for x in (a if isinstance(a, list) else [a])),
        "__builtins__": {},
    }
    try:
        return bool(eval(code, env))   # code only contains our own generated tokens
    except Exception:
        return False


def _operand_start(py: list[str]) -> int:
    """Index where the operand left of =~ begins (handles  name[0] )."""
    i = len(py) - 1
    if py and py[i] == "]":
        while i >= 0 and py[i] != "[":
            i -= 1
        i -= 1
    return max(i, 0)
