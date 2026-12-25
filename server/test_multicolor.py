"""Tests multi-head slicing with the real Orca: heads, painted parts, rotation, prime tower, print check.
usage: .venv/bin/python test_multicolor.py --config config.toml      every line must say OK
Builds its own small 3MF (two colours), so it needs no other files. Contacts no printer."""
import argparse, asyncio, io, json, re, sys, tempfile, zipfile
from pathlib import Path

import multicolor as M
import printers
import slicer_server as S

bad = 0


def ck(ok, text, extra=""):
    global bad
    bad += not ok
    print("OK    " if ok else "FEHLER", text, extra if not ok else "", flush=True)


def box(x0, y0, z0, x1, y1, z1, paint=None):
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]
    return ("<mesh><vertices>" + "".join('<vertex x="%g" y="%g" z="%g"/>' % p for p in v) + "</vertices><triangles>"
            + "".join('<triangle v1="%d" v2="%d" v3="%d"%s/>' % (*t, f' paint_color="{paint}"' if paint and i in (10, 11) else "")
                      for i, t in enumerate(f)) + "</triangles></mesh>")


def make_3mf(path, items=((135, 135),), paint=None, extra="", plates=1):
    """tower of two boxes, 20 x 10 mm and 15 + 15 mm high: colour 1 below, colour 2 above; walls 2 and supports set at the object"""
    model = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
             'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021"><metadata name="Application">OrcaSlicer-2.5.3</metadata>'
             '<metadata name="BambuStudio:3mfVersion">1</metadata><resources>'
             f'<object id="1" type="model">{box(-10, -5, 0, 10, 5, 15)}</object><object id="2" type="model">{box(-10, -5, 15, 10, 5, 30, paint)}</object>'
             '<object id="3" type="model"><components><component objectid="1"/><component objectid="2"/></components></object></resources><build>'
             + "".join(f'<item objectid="3" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0" printable="1"/>' for x, y in items) + "</build></model>")
    cfg = ('<?xml version="1.0" encoding="UTF-8"?><config><object id="3"><metadata key="name" value="Test"/><metadata key="extruder" value="1"/>'
           f'<metadata key="wall_loops" value="2"/><metadata key="enable_support" value="1"/>{extra}'
           '<part id="1" subtype="normal_part"><metadata key="name" value="Unten"/><metadata key="extruder" value="1"/></part>'
           '<part id="2" subtype="normal_part"><metadata key="name" value="Oben"/><metadata key="extruder" value="2"/></part></object>'
           + "".join(f'<plate><metadata key="plater_id" value="{i + 1}"/></plate>' for i in range(plates)) + "</config>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", cfg)
        z.writestr("Metadata/project_settings.config", '{"wall_loops": "7", "printer_settings_id": "Fremder Drucker"}')


class Up:
    def __init__(self, data): self.file = io.BytesIO(data)


SETS = ["wall_loops=3", "brim_type=no_brim", "enable_support=0", "sparse_infill_density=15%"]


async def cut(data, name, info, multi, sets=SETS, copies=""):
    """-> (result, G-code text)"""
    r = await S.slice_model(model=Up(data), printer="", process=info["default_process"], filament=info["default_filament"], supports="profile",
                            brim="profile", infill="", walls="", name=name, sets=json.dumps(sets), thumbs=None, thumb_sizes="",
                            machine=info["machine"], multi=json.dumps(multi) if multi else "", copies=copies)
    return r, S.job_file(r["job"])[0].read_text(errors="replace")


def marks(g):
    """number of copies Orca labels in the G-code"""
    return len(set(re.findall(r"^; printing object (.+)$", g, re.M)))


async def refused(data, name, info, multi, copies):
    try:
        await cut(data, name, info, multi, copies=copies)
    except S.HTTPException as e:
        return e.status_code, e.detail
    return 200, ""


async def copy_tests(u1, two, heads):
    """the field "copies" (1.8)"""
    multi = {"heads": heads, "map": {"1": 3, "2": 2}, "tower": True}
    res, one = await cut(two, "Test.3mf", u1, multi)
    res, same = await cut(two, "Test.3mf", u1, multi, copies="1")
    ck(moves(one) == moves(same) and marks(one) == 1, "Anzahl 1 wie ohne das Feld")
    res, g = await cut(two, "Test.3mf", u1, multi, copies="4")
    ck(marks(g) == 4 and "rearranged" not in res, "3MF mit Farben, Anzahl 4: vier Teile", f"{marks(g)} {res}")
    res, g = await cut(two, "Test.3mf", u1, {**multi, "rotation": [0.7071068, 0, 0, 0.7071068]}, copies="3")
    ck(marks(g) == 3, "3MF mit Farben, gedreht, Anzahl 3", marks(g))
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "a.3mf", Path(d) / "b.3mf"
        make_3mf(src, items=((100, 135), (170, 135)))
        done = M.prepare(src, dst, {1: 1, 2: 2}, set(), None, (0, 0, 270, 270), 3)
        with zipfile.ZipFile(dst) as z:
            n = z.read(M.MAIN).count(b"<item ")
        ck(n == 6 and done["copies"] == 2 and not done["keep_layout"], "zwei Teile mal 3 sind 6, neu angeordnet", f"{n} {done}")
    for bad_count in ("0", "100", "-1", "2.5", "x"):
        code, _ = await refused(two, "Test.3mf", u1, multi, bad_count)
        ck(code == 400, f"Anzahl {bad_count} abgelehnt", code)
    with tempfile.TemporaryDirectory() as d:
        make_3mf(Path(d) / "four.3mf", items=((100, 100), (130, 100), (160, 100), (190, 100)))
        four = (Path(d) / "four.3mf").read_bytes()
    code, why = await refused(four, "Test.3mf", u1, multi, "99")
    ck(code == 422 and why == S.TOO_MANY, "4 × 99 Teile passen nicht auf die Platte", f"{code} {why}")
    stl = b"\0" * 80 + b"\0\0\0\0"
    code, _ = await refused(stl, "a.stl", u1, None, "2")
    ck(code == 400, "Kopien ohne Farben: STL statt 3MF abgelehnt", code)


def tools_by_z(g):
    """layer height -> tools that extrude part lines there; plus size of the part"""
    g = g.split("; CONFIG_BLOCK_START")[0]
    out, z, tool, kind, box, x, y = {}, 0.0, None, "", [1e9, 1e9, -1e9, -1e9], 0.0, 0.0
    for l in g.splitlines():
        if l.startswith(";Z:"): z = float(l[3:])
        elif l.startswith(";TYPE:"): kind = l[6:]
        elif re.match(r"T\d+\b", l): tool = int(re.match(r"T(\d+)", l)[1]) + 1
        elif l.startswith(("G1 ", "G2 ", "G3 ")) and z:
            w = {p[0]: p[1:] for p in l.split(";")[0].split()[1:]}
            try:
                x, y = float(w.get("X", x)), float(w.get("Y", y))
                if float(w.get("E", 0)) > 0 and ("X" in w or "Y" in w) and kind not in ("Prime tower", "Custom", "Skirt", "Brim"):
                    out.setdefault(z, set()).add(tool)
                    if "wall" in kind.lower(): box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
            except ValueError: pass
    return out, box


def lines_of(g):
    """line type -> heads that print it"""
    out, tool, kind = {}, 1, ""
    for l in g.split("; CONFIG_BLOCK_START")[0].splitlines():
        if l.startswith(";TYPE:"): kind = l[6:].strip()
        elif re.match(r"T\d+\b", l): tool = int(re.match(r"T(\d+)", l)[1]) + 1
        elif l.startswith(("G1 ", "G2 ", "G3 ")) and " X" in l and re.search(r" E\d*\.?\d", l.split(";")[0]): out.setdefault(kind, set()).add(tool)
    return out


def moves(g):
    return [l.split(";")[0].rstrip() for l in g.split("; CONFIG_BLOCK_START")[0].splitlines() if l and not l.startswith(";")]


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--config", default=str(S.HERE / "config.toml")); a = ap.parse_args()
    S.CFG = S.load_config(Path(a.config)); S.PROFILES = S.build_profile_index()
    tmp = Path(tempfile.mkdtemp(prefix="pb-multi-")); S.CFG["server"]["jobs_dir"] = str(tmp / "jobs")
    S.PRINTER_INFO, S.MULTI_INFO = S.build_printer_info(), S.build_multi_info()
    info = {i["machine"]: i for i in S.MULTI_INFO}
    u1, i4, i8 = (next(i for m, i in info.items() if k in m) for k in ("Snapmaker U1", "INDX 4T", "INDX 8T"))
    ck([i["heads"] for i in (u1, i4, i8)] == [4, 4, 8] and u1["tower"] and not i4["tower"], "Drucker mit mehreren Köpfen: 4 / 4 / 8, Turm nur beim U1 an")

    # paint code
    r = M.recode_paint
    same = lambda n: n
    ok = all(r(s, same) == s for s in ("4", "8", "0C", "2C", "EC", "0FC", "4803", "0C481"))
    ck(ok and r("4", lambda n: 3) == "0C" and r("0FC", lambda n: 1) == "4", "Bemalung umschreiben")

    pla, petg = (next(f for f in u1["filaments"] if f.startswith(f"Generic {k} @")) for k in ("PLA", "PETG"))
    H = lambda f, c: {"filament": f, "color": c}
    f = tmp / "t.3mf"
    make_3mf(f); two = f.read_bytes()
    heads = [H(pla, "#000000"), H(pla, "#D81B60"), H(pla, "#FFFFFF"), None]
    res, g = await cut(two, "Test.3mf", u1, {"heads": heads, "map": {"1": 3, "2": 2}, "tower": True})
    t, b = tools_by_z(g)
    low, high = set().union(*(v for z, v in t.items() if z < 14)), set().union(*(v for z, v in t.items() if z > 16))
    ck(low == {3} and high == {2}, "U1: Farben auf den gewählten Köpfen (1 → 3, 2 → 2)", f"{low} {high}")
    ck([h["head"] for h in res["heads"]] == [2, 3] and [h["head"] for h in S.gcode_heads(S.job_file(res["job"])[0])] == [2, 3], "benutzte Köpfe im Ergebnis und aus dem G-Code", res)
    ck("; wall_loops = 3" in g and "; enable_support = 0" in g and "; printer_settings_id = Snapmaker U1 (0.4 nozzle)" in g and ";TYPE:Support" not in g,
       "Menü schlägt die Einstellungen der Datei (Wände, Stützen, Drucker)")
    heads4 = heads[:3] + [H(petg, "#00AA00")]
    await copy_tests(u1, two, heads)

    def recolour(p, colour):       # paint the upper box with colour 1
        make_3mf(p, paint=colour); return p.read_bytes()
    res, g = await cut(recolour(f, "4"), "Bemalt.3mf", u1, {"heads": heads, "map": {"1": 3, "2": 2}, "tower": True})
    t, _ = tools_by_z(g)
    high = set().union(*(v for z, v in t.items() if z > 16))
    ck(high == {2, 3} and res["tower_g"] > 0 and ";TYPE:Prime tower" in g, "bemalte 3MF: Bemalung folgt dem gewählten Kopf, mit Turm", f"{high} {res['tower_g']}")
    res, g = await cut(recolour(f, "4"), "Bemalt.3mf", u1, {"heads": heads, "map": {"1": 3, "2": 2}, "tower": False})
    ck(res["tower_g"] == 0 and ";TYPE:Prime tower" not in g, "Reinigungsturm aus", res["tower_g"])
    white = [H(pla, "#FFFFFF")] * 4
    res, g = await cut(recolour(f, "4"), "Bemalt.3mf", u1, {"heads": white, "map": {"1": 3, "2": 2}, "tower": True})
    ck(res["tower_g"] > 0, "Turm auch bei gleichem Filament und gleicher Farbe")

    # rotation: 90° about X lays the 30 mm tower down
    q = [2 ** -0.5, 0, 0, 2 ** -0.5]
    res, g = await cut(two, "Test.3mf", u1, {"heads": heads, "map": {"1": 1, "2": 2}, "tower": True, "rotation": q})
    t, b = tools_by_z(g)
    y2 = [float(m[1]) for m in re.finditer(r"^G1 X\S+ Y(\S+) E", "".join(re.findall(r"^T1$.*?(?=^T\d+$)", g, re.M | re.S)), re.M)]
    ck(y2 and sum(y2) / len(y2) < (b[1] + b[3]) / 2, "Drehung aus der App: richtige Richtung (oben liegt danach vorn)", f"{len(y2)} {b}")
    ck(abs(max(t) - 10) < 0.3 and abs(b[3] - b[1] - 30) < 1 and min(t) <= 0.3, "Drehung aus der App: liegt auf dem Bett, 30 mm lang, 10 mm hoch", f"{max(t)} {b}")

    # several copies: layout of the file stays
    make_3mf(f, items=((60, 60), (200, 60))); pair = f.read_bytes()
    res, g = await cut(pair, "Paar.3mf", u1, {"heads": heads, "map": {"1": 1, "2": 2}, "tower": True})
    _, b = tools_by_z(g)
    ck(abs(b[0] - 50) < 1 and abs(b[2] - 210) < 1 and res["rearranged"] is False, "zwei Exemplare: Anordnung der Datei bleibt", b)
    make_3mf(f, items=((60, 60), (400, 60)))
    res, g = await cut(f.read_bytes(), "Paar.3mf", i4, {"heads": [H(i4["default_filament"], c) for c in ("#000000", "#C62828", "#FFFFFF", "#00FF00")], "map": {"1": 1, "2": 2}, "tower": False})
    _, b = tools_by_z(g)
    ck(b[0] >= 0 and b[2] <= 248 and b[3] <= 205, "passt nicht aufs Bett: neu angeordnet", b)

    make_3mf(f, items=((60, 60), (30, 225)), paint="4")      # the second one stands where the U1's tower goes
    res, g = await cut(f.read_bytes(), "Paar.3mf", u1, {"heads": heads, "map": {"1": 1, "2": 2}, "tower": True})
    ck(res["rearranged"] and res["tower_g"] > 0, "Turm und Modell am selben Platz: neu angeordnet", res)

    # the INDX bed ends before Orca's default place for the tower
    make_3mf(f, items=((60, 60), (100, 100)))
    pair = {"heads": [H(i4["default_filament"], c) for c in ("#000000", "#C62828", "#FFFFFF", "#00FF00")], "map": {"1": 1, "2": 2}, "tower": True}
    res, g = await cut(f.read_bytes(), "Paar.3mf", i4, pair)
    ck(res["rearranged"] and res["tower_g"] > 0, "INDX, zwei Teile mit Turm: neu angeordnet", res)
    make_3mf(f, items=[(20 + 10 * i, 20) for i in range(400)])
    try:
        await cut(f.read_bytes(), "Viele.3mf", i4, {**pair, "tower": False}); many = "nicht abgelehnt"
    except S.HTTPException as e:
        many = "" if "passen nicht" in str(e.detail) else str(e.detail)
    ck(not many, "mehr Teile als auf die Platte passen: abgelehnt", many)

    # supports on a head of their own, a rotated tower gives overhangs
    q = [0.5, 0, 0, 0.75 ** 0.5]
    res, g = await cut(two, "Test.3mf", u1, {"heads": heads4, "map": {"1": 1, "2": 2}, "tower": True, "rotation": q, "support_head": 4},
                       ["wall_loops=3", "enable_support=1", "support_type=tree(auto)", "support_style=organic", "support_threshold_angle=45", "support_on_build_plate_only=1"])
    ck([h["head"] for h in res["heads"]] == [1, 2, 4] and ";TYPE:Support" in g, "Stützen mit eigenem Kopf (PETG auf Kopf 4)", res["heads"])

    # 1.6: the support head prints only the interface, 0 mm distance, purge volume; settings of the file must not win
    sup = ["wall_loops=3", "enable_support=1", "support_type=tree(auto)", "support_style=organic", "support_threshold_angle=45", "support_on_build_plate_only=0"]
    job = {"heads": heads4, "map": {"1": 1, "2": 2}, "tower": True, "rotation": q, "support_head": 4}
    cfg = lambda g, *keys: [re.search(rf"^; {k} = (.*)$", g, re.M)[1] for k in keys]
    KEYS = ("support_filament", "support_interface_filament", "support_top_z_distance", "support_interface_spacing", "support_interface_pattern", "prime_volume")
    res, g = await cut(two, "Test.3mf", u1, job, sup)
    old = lines_of(g)
    ck(old["Support"] == {4} and cfg(g, *KEYS) == ["4", "4", "0.2", "0.5", "auto", "45"], "ohne die neuen Felder wie Server 1.5: ganze Stütze, Profilwerte", f"{old} {cfg(g, *KEYS)}")
    res, g = await cut(two, "Test.3mf", u1, {**job, "support_part": "interface"}, sup)
    now = lines_of(g)
    ck(4 not in now["Support"] and now.get("Support interface", {4}) == {4} and cfg(g, *KEYS) == ["0", "4", "0.2", "0.5", "auto", "45"], "Nur Interface: die Stütze selbst druckt ein Modellkopf", f"{now} {cfg(g, *KEYS)}")
    touch = {**job, "support_part": "interface", "support_gap0": True, "prime_volume": 15}
    res, g = await cut(two, "Test.3mf", u1, touch, sup)
    now = lines_of(g)            # with a distance Orca leaves the interface out on thin tips, at 0 mm it is always there
    ck(cfg(g, *KEYS) == ["0", "4", "0", "0", "rectilinear_interlaced", "15"] and 4 not in now["Support"] and now["Support interface"] == {4},
       "Abstand 0 mm mit Orcas Empfehlungen, Interface auf Kopf 4, Spülvolumen 15", f"{now} {cfg(g, *KEYS)}")
    res, g3 = await cut(two, "Test.3mf", u1, {**touch, "support_part": "all"}, sup)
    ck(cfg(g3, *KEYS) == ["4", "4", "0", "0", "rectilinear_interlaced", "15"] and lines_of(g3)["Support"] == lines_of(g3)["Support interface"] == {4}, "1.7: ganze Stütze im anderen Material mit 0 mm", cfg(g3, *KEYS))
    changes = lambda g: len(re.findall(r"^T\d+\s*$", g.split("; CONFIG_BLOCK_START")[0], re.M))
    n = {}
    for h in (0, 1, 2):
        res, g3 = await cut(two, "Test.3mf", u1, {**job, "support_head": h, "support_part": "all"}, sup)
        n[h] = changes(g3)
        if not h: ck(lines_of(g3)["Support"] <= {1, 2} and cfg(g3, *KEYS)[:3] == ["0", "0", "0.2"], "1.7: Auto, die Stütze druckt ein Kopf des Modells", f"{lines_of(g3)} {cfg(g3, *KEYS)}")
    ck(n[0] <= min(n[1], n[2]), "Auto braucht nicht mehr Kopfwechsel als ein fester Kopf", n)
    make_3mf(f, extra="".join(f'<metadata key="{k}" value="{v}"/>' for k, v in zip(KEYS, (1, 2, 0.3, 0.9, "grid"))))
    res, g2 = await cut(f.read_bytes(), "Test.3mf", u1, touch, sup)
    ck(moves(g) == moves(g2), "Stützwerte am Objekt der 3MF überstimmen die Wahl nicht")
    grams = {}
    for v in (15, 80, 9999):
        res, g = await cut(two, "Test.3mf", u1, {"heads": heads, "map": {"1": 1, "2": 2}, "tower": True, "prime_volume": v})
        grams[v] = (res["tower_g"], cfg(g, "prime_volume")[0])
    ck(grams[15][0] < grams[80][0] and grams[9999][1] == "200", "Spülvolumen: mehr Volumen, mehr Turm; begrenzt auf 200", grams)

    # one colour (STL) on a chosen head
    res, g = await cut(S.cube_stl(), "Wuerfel.stl", u1, {"heads": heads, "head": 3, "tower": True})
    ck([h["head"] for h in res["heads"]] == [3] and res["tower_g"] == 0, "STL auf Kopf 3", res["heads"])

    for i, n in ((i4, 4), (i8, 8)):
        hs = [H(i["default_filament"], "#%02X0000" % (k * 20)) for k in range(n)]
        for tower in (False, True):
            res, g = await cut(recolour(f, "4"), "Test.3mf", i, {"heads": hs, "map": {"1": n, "2": 2}, "tower": tower})
            ck([h["head"] for h in res["heads"]] == [2, n] and (res["tower_g"] > 0) == tower and f"; printer_settings_id = {i['machine']}" in g,
               f"{i['name']}: Köpfe 2 und {n}, Turm {'an' if tower else 'aus'}", f"{res['heads']} {res['tower_g']}")

    # refusals
    async def refused(data, multi, word):
        try:
            await cut(data, "Test.3mf", u1, multi)
        except S.HTTPException as e:
            return word in str(e.detail) or str(e.detail)
        return "nicht abgelehnt"
    a = await refused(two, {"heads": heads, "map": {"1": 1, "2": 4}}, "Kopf 4 ist leer")
    c = await refused(two, {"heads": heads, "map": {"1": 1}}, "Farbe 2")
    make_3mf(f, plates=2)
    d = await refused(f.read_bytes(), {"heads": heads, "map": {"1": 1, "2": 2}}, "mehrere Platten")
    e = await refused(b"kein zip", {"heads": heads, "map": {"1": 1}}, "nicht gelesen")
    x = [await refused(two, {**job, **k}, w) for k, w in (({"support_part": "interface", "support_gap0": True, "support_head": 3}, "0 mm"), ({"support_part": "all", "support_gap0": True, "support_head": 0}, "0 mm"), ({"support_gap0": True}, "0 mm"),
         ({"prime_volume": "viel"}, "ungültig"), ({"prime_volume": float("nan")}, "ungültig"), ({"support_part": "halb"}, "ungültig"))]
    ck(all(v is True for v in x), "abgelehnt: 0 mm bei gleichem Material, bei Auto oder ohne Angabe des Umfangs, unsinnige Werte", x)
    mat = lambda a, *b: S.other_material(S.PROFILES.find(a, "Snapmaker"), [S.PROFILES.find(n, "Snapmaker") for n in b])
    cf, brk = "Generic PLA-CF @U1 0.4 nozzle", "Snapmaker Breakaway Support For PLA @U1"
    ck(mat(petg, pla) and mat(pla, petg) and not mat(pla, cf) and not mat(pla, pla) and not mat(petg, pla, petg) and mat(brk, pla),
       "anderes Material: PLA und PETG ja, PLA und PLA-CF nein, Stützfilament ja")
    ck(a is c is d is e is True, "abgelehnt: leerer Kopf, Farbe ohne Kopf, mehrere Platten, kaputte Datei", f"{a} | {c} | {d} | {e}")

    # what the U1 reports, and the check before printing
    cfg = {"filament_vendor": ["Generic", "Snapmaker", "Generic", "NONE"], "filament_type": ["PLA", "PLA", "PETG", "NONE"], "filament_sub_type": ["", "Matte", "", "NONE"],
           "filament_color_rgba": ["000000FF", "D81B60FF", "FFFFFFFF", "FFFFFFFF"], "filament_exist": [True, True, True, False], "extruder_map_table": [0, 1, 2, 3, 0, 0]}
    hs = printers.klipper_heads(cfg)
    names = [S.filament_for(u1, h) for h in hs[:3]]
    ck(names == [pla, "Snapmaker PLA Matte @U1", petg] and hs[1]["color"] == "#D81B60" and not hs[3]["loaded"], "Meldung des U1 → Filamentprofile", names)

    def why(used, c=cfg):
        try: printers.check_heads(printers.klipper_heads(c), used)
        except printers.PrinterError as e: return str(e)
        return ""
    P = lambda n, k="PLA": [{"head": n, "type": k}]
    ck(why(P(1) + P(2)) == "" and "leer" in why(P(4)) and "geladen ist PETG" in why(P(3)) and "umgelegt" in why(P(1), {**cfg, "extruder_map_table": [1, 0, 2, 3]})
       and printers.klipper_heads(None) is None, "Prüfung vor dem Druck: leer, falsches Material, umgelegter Kopf")
    print("Fehler:", bad)
    sys.exit(bad)


if __name__ == "__main__":
    asyncio.run(main())
