"""
Multi-head printing: prepares the user's 3MF for Orca's command line.

The 3MF of the user stays the model; only a copy is changed:
  * colours ("extruder" numbers of the file) are put on the heads chosen in the app - in
    model_settings.config, in painted triangles (paint_color) and in tool changes by height
  * the rotation from the app goes into the placement of the objects
  * settings of the file that the app shows itself (walls, brim, supports ...) are removed: settings
    at an object win over the process profile, the app's menu would have no effect
  * the project settings of the file (another printer, other filaments) are removed

Orca numbers extruders from 1; head n is tool T(n-1) in the G-code.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SETTINGS = "Metadata/model_settings.config"
LAYERS = "Metadata/custom_gcode_per_layer.xml"
MAIN = "3D/3dmodel.model"
# not needed for slicing, or describing the file's own printer
DROP = re.compile(r"^Metadata/(project_settings\.config|slice_info\.config|filament_settings_\d+\.config|"
                  r"process_settings_\d+\.config|machine_settings_\d+\.config|.*\.(png|gcode|md5|json))$", re.I)
# settings that name a filament ("0" = that of the object)
FILAMENT_KEYS = {"extruder", "support_filament", "support_interface_filament", "wall_filament", "wall_filament_id",
                 "outer_wall_filament", "inner_wall_filament", "sparse_infill_filament", "solid_infill_filament",
                 "top_solid_infill_filament", "bottom_solid_infill_filament", "wipe_tower_filament"}
PAINT = re.compile(rb'(paint_color=")([0-9A-Fa-f]+)(")')
MAX_UNPACKED = 2 * 1024 ** 3


class ModelError(Exception):
    """Text for the user."""


# ----------------------------------------------------------------------
#  Painted triangles (TriangleSelector::serialize): hex digits, read from the end. Low 2 bits =
#  number of split sides; if 0 it is a leaf and the high 2 bits are its colour, 3 = colour - 3 in
#  the next digit, and if that one is 15, colour - 18 in one more.
# ----------------------------------------------------------------------
def recode_paint(text: str, change) -> str:
    """change(colour) -> new colour, called for every painted leaf (colour >= 1)"""
    digits = [int(c, 16) for c in reversed(text)]
    out, i = [], 0
    while i < len(digits):
        d = digits[i]
        i += 1
        if d & 3:                      # split: its children follow as digits of their own
            out.append(d)
            continue
        n = d >> 2
        if n == 3:
            if i >= len(digits):
                raise ModelError("Die Bemalung in der 3MF ist beschädigt")
            n, i = digits[i] + 3, i + 1
            if n == 18:
                if i >= len(digits):
                    raise ModelError("Die Bemalung in der 3MF ist beschädigt")
                n, i = digits[i] + 18, i + 1
        if n:
            n = change(n)
        if n < 3:
            out.append(n << 2)
        elif n <= 17:
            out += [12, n - 3]
        else:
            out += [12, 15, n - 18]
    return "".join("%X" % d for d in reversed(out))


# ----------------------------------------------------------------------
#  Placement: 3MF writes points as rows, p' = p * M, 12 numbers (3 x 3, then the shift)
# ----------------------------------------------------------------------
IDENTITY = [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0, 0, 0, 0]


def parse_transform(text: str | None) -> list[float]:
    v = [float(x) for x in text.split()] if text else IDENTITY
    if len(v) != 12:
        raise ModelError("Ungültige Lage eines Objekts in der 3MF")
    return list(v)


def rotation_rows(q: list[float]) -> list[list[float]]:
    """Quaternion x, y, z, w (three.js) -> matrix R for p' = R * p"""
    x, y, z, w = q
    n = (x * x + y * y + z * z + w * w) ** 0.5
    if not 0.5 < n < 2:
        raise ModelError("Ungültige Drehung")
    x, y, z, w = x / n, y / n, z / n, w / n
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def rotate_transform(m: list[float], r: list[list[float]]) -> list[float]:
    """Turns the object about its own origin: rows of the 3 x 3 part times R^T, shift unchanged"""
    out = []
    for i in range(3):
        row = m[3 * i:3 * i + 3]
        out += [sum(r[k][j] * row[j] for j in range(3)) for k in range(3)]
    return out + m[9:]


def _compose(a: list[float], b: list[float]) -> list[float]:
    """first a, then b"""
    rows = [a[0:3] + [0], a[3:6] + [0], a[6:9] + [0], a[9:12] + [1]]
    cols = [b[0:3], b[3:6], b[6:9], b[9:12]]
    return [sum(r[k] * cols[k][j] for k in range(4)) for r in rows for j in range(3)]


# ----------------------------------------------------------------------
#  Reading the file
# ----------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(e, name: str):
    """attribute with or without namespace (p:path)"""
    return next((v for k, v in e.attrib.items() if _local(k) == name), None)


_OBJECT = re.compile(rb'<object\b[^>]*?\bid="(\d+)"[^>]*>(.*?)</object>', re.S)
_VERTEX = re.compile(rb'<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"')


def _boxes(data: bytes) -> dict[str, tuple]:
    """object id -> (min, max) of its vertices"""
    out = {}
    for m in _OBJECT.finditer(data):
        lo, hi = [float("inf")] * 3, [float("-inf")] * 3
        for v in _VERTEX.finditer(m[2]):
            for i in range(3):
                f = float(v[i + 1])
                if f < lo[i]:
                    lo[i] = f
                if f > hi[i]:
                    hi[i] = f
        if hi[0] >= lo[0]:
            out[m[1].decode()] = (lo, hi)
    return out


def _footprint(z: zipfile.ZipFile, root) -> tuple | None:
    """x/y range of the whole plate as it lies in the file, None if it cannot be told"""
    files: dict[str, dict] = {}

    def boxes(path):
        path = path.lstrip("/")
        if path not in files:
            files[path] = _boxes(z.read(path))
        return files[path]
    objects = {o.get("id"): o for o in root.iter() if _local(o.tag) == "object"}
    lo, hi = [float("inf")] * 2, [float("-inf")] * 2

    def add(path, oid, m, depth=0):
        box = boxes(path).get(oid)
        if box:
            for c in range(8):
                p = [box[c >> i & 1][i] for i in range(3)] + [1]
                for j in range(2):
                    v = p[0] * m[j] + p[1] * m[3 + j] + p[2] * m[6 + j] + m[9 + j]
                    lo[j], hi[j] = min(lo[j], v), max(hi[j], v)
        elif path == MAIN and oid in objects and depth < 8:
            for c in objects[oid].iter():
                if _local(c.tag) == "component":
                    add((_attr(c, "path") or MAIN).lstrip("/"), c.get("objectid"),
                        _compose(parse_transform(c.get("transform")), m), depth + 1)
    try:
        for it in root.iter():
            if _local(it.tag) == "item" and it.get("printable") != "0":
                add((_attr(it, "path") or MAIN).lstrip("/"), it.get("objectid"), parse_transform(it.get("transform")))
    except (KeyError, ValueError):
        return None
    return (*lo, *hi) if hi[0] >= lo[0] else None


def prepare(src: Path, dst: Path, mapping: dict[int, int], own_keys: set[str],
            rotation: list[float] | None = None, bed: tuple | None = None, copies: int = 1) -> dict:
    """Writes the changed copy. mapping: colour of the file -> head; own_keys: settings the app sends
    itself; bed: (x0, y0, x1, y1); copies: how often every object is printed. -> {"heads": used heads, "keep_layout": bool, "copies": objects on the plate}
    keep_layout: several objects that fit on the bed as they lie, so do not arrange them again."""
    used: set[int] = set()

    def head(n: int) -> int:
        if n not in mapping:
            raise ModelError(f"Für Farbe {n} ist kein Kopf gewählt")
        used.add(mapping[n])
        return mapping[n]
    try:
        z = zipfile.ZipFile(src)
        names = z.namelist()
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise ModelError("Die 3MF ist zu groß")
        if MAIN not in names or SETTINGS not in names:
            raise ModelError("Die 3MF enthält keine Farben von Orca oder Bambu Studio")
        cfg = ET.fromstring(z.read(SETTINGS))
        main = z.read(MAIN)
        root = ET.fromstring(main)
    except (zipfile.BadZipFile, ET.ParseError, OSError):
        raise ModelError("Die 3MF kann nicht gelesen werden")

    if len(cfg.findall("plate")) > 1:
        raise ModelError("Die 3MF hat mehrere Platten. Bitte jede Platte als eigene Datei speichern.")
    for e in cfg.findall("plate") + cfg.findall("assemble"):
        cfg.remove(e)
    for obj in cfg.findall("object"):
        metas = {m.get("key"): m for m in obj.findall("metadata")}
        base = int((metas["extruder"].get("value") if "extruder" in metas else 0) or 0) or 1
        if "extruder" not in metas:
            metas["extruder"] = ET.SubElement(obj, "metadata", key="extruder")
        metas["extruder"].set("value", str(base))
        solids = [p for p in obj.findall("part") if p.get("subtype", "normal_part") == "normal_part"]
        for node in [obj] + obj.findall("part"):
            for m in list(node.findall("metadata")):
                key, val = m.get("key"), m.get("value") or ""
                if key in own_keys and (node is obj or node in solids):
                    node.remove(m)          # modifiers keep theirs: they are meant for one area
                elif key in FILAMENT_KEYS and val.isdigit() and int(val):
                    if node is obj and key == "extruder" and solids and all(
                            int(next((x.get("value") for x in p.findall("metadata") if x.get("key") == "extruder"), "0") or 0)
                            for p in solids):
                        m.set("value", str(mapping.get(int(val), next(iter(mapping.values())))))   # no part uses it
                    else:
                        m.set("value", str(head(int(val))))

    items = [e for e in root.iter() if _local(e.tag) == "item" and e.get("printable") != "0"]
    keep = False
    if rotation:
        r = rotation_rows(rotation)

        def turn(m):
            t = re.search(rb'\btransform="([^"]*)"', m[0])
            new = " ".join(f"{v:.9g}" for v in rotate_transform(parse_transform(t[1].decode() if t else None), r)).encode()
            return m[0][:t.start(1)] + new + m[0][t.end(1):] if t else m[0][:5] + b' transform="' + new + b'"' + m[0][5:]
        main = re.sub(rb"<item\b[^>]*>", turn, main)      # as text: ElementTree would rename the namespaces
    elif copies == 1 and len(items) > 1 and bed:
        f = _footprint(z, root)
        keep = bool(f) and f[0] >= bed[0] and f[1] >= bed[1] and f[2] <= bed[2] and f[3] <= bed[3]

    if copies > 1:          # every printable object n times; Orca arranges them
        main = re.sub(rb"<item\b[^>]*?(?:/>|>.*?</item>)",
                      lambda m: m[0] if b'printable="0"' in m[0] else m[0] * copies, main, flags=re.S)

    cache: dict[bytes, bytes] = {}

    def paint(m):
        if m[2] not in cache:
            cache[m[2]] = recode_paint(m[2].decode(), head).encode()
        return m[1] + cache[m[2]] + m[3]
    with z, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
        for i in z.infolist():
            if i.is_dir() or DROP.match(i.filename):
                continue
            if i.filename == SETTINGS:
                data = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(cfg, encoding="utf-8")
            else:
                data = main if i.filename == MAIN else z.read(i)
                if i.filename.endswith(".model") and b"paint_color=" in data:
                    data = PAINT.sub(paint, data)
                elif i.filename == LAYERS:              # type 2 = tool change at a height
                    data = re.sub(rb"<layer\b[^>]*>", lambda m: re.sub(
                        rb'(\bextruder=")(\d+)"', lambda e: e[1] + str(head(int(e[2]))).encode() + b'"', m[0])
                        if b'type="2"' in m[0] else m[0], data)
            out.writestr(i.filename, data)
    return {"heads": sorted(used), "keep_layout": keep, "copies": len(items)}


def distinct_colours(colours: list[str]) -> list[str]:
    """Orca drops the prime tower when all heads have the same filament profile and colours do not
    differ either: equal colours are moved by an invisible step."""
    out: list[str] = []
    for c in colours:
        c = c.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", c or "") else "#FFFFFF"
        while c in out:
            blue = int(c[5:], 16)
            c = c[:5] + "%02X" % (blue - 1 if blue > 127 else blue + 1)
        out.append(c)
    return out
