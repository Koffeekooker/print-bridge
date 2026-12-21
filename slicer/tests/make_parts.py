#!/usr/bin/env python3
"""Writes the stage 2 test models (binary STL) into <TESTS>/parts: overhang.stl, thinwall.stl, bridge.stl.
usage: make_parts.py [OUTDIR]   (default $TESTS/parts, TESTS default ~/Projekte/slicer-tests)"""
import math, os, struct, sys

def write_stl(path, tris):
    with open(path, 'wb') as f:
        f.write(b'minislicer test part'.ljust(80, b' '))
        f.write(struct.pack('<I', len(tris)))
        for t in tris:
            a, b, c = t
            u = [b[i] - a[i] for i in range(3)]; v = [c[i] - a[i] for i in range(3)]
            n = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
            l = math.sqrt(sum(x*x for x in n)); n = [x / l for x in n] if l else n
            f.write(struct.pack('<12fH', *n, *a, *b, *c, 0))

def box(x0, y0, z0, x1, y1, z1):
    v = [(x0,y0,z0),(x1,y0,z0),(x1,y1,z0),(x0,y1,z0),(x0,y0,z1),(x1,y0,z1),(x1,y1,z1),(x0,y1,z1)]
    q = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]   # outward normals
    return [t for a,b,c,d in q for t in (((v[a]),(v[b]),(v[c])),((v[a]),(v[c]),(v[d])))]

def prism(poly, y0, y1):
    """Polygon in the XZ plane (counter-clockwise, convex or star-shaped around its first fan point), extruded along Y."""
    n = len(poly); t = []
    for i in range(1, n - 1):                       # caps as a fan
        a, b, c = poly[0], poly[i], poly[i + 1]
        t.append(((a[0], y0, a[1]), (c[0], y0, c[1]), (b[0], y0, b[1])))
        t.append(((a[0], y1, a[1]), (b[0], y1, b[1]), (c[0], y1, c[1])))
    for i in range(n):                              # sides
        p, q = poly[i], poly[(i + 1) % n]
        t.append(((p[0], y0, p[1]), (q[0], y0, q[1]), (q[0], y1, q[1])))
        t.append(((p[0], y0, p[1]), (q[0], y1, q[1]), (p[0], y1, p[1])))
    return [(a, c, b) for a, b, c in t]                # flip: outward normals

def overhang():
    """Four columns with an arm whose underside leans 30, 45, 55, 65 degrees from vertical."""
    t = []
    for k, ang in enumerate((30, 45, 55, 65)):
        d = 10 * math.tan(math.radians(ang))
        y = k * 14
        t += prism([(0, 0), (8, 0), (8, 5), (8 + d, 15), (0, 15)], y, y + 10)
    return t

def thinwall():
    t = box(0, 0, 0, 62, 24, 0.8)                   # base plate
    x = 3
    for w in (0.4, 0.6, 0.8, 1.0, 1.5, 2.0):
        t += box(x, 3, 0, x + w, 21, 14); x += w + 6
    return t

def bridge():
    t = box(0, 0, 0, 80, 14, 0.8)
    x = 3
    for gap in (10, 20, 30):
        t += box(x, 2, 0, x + 6, 12, 10) + box(x + 6 + gap, 2, 0, x + 12 + gap, 12, 10) + box(x, 2, 10, x + 12 + gap, 12, 12)
        x += 12 + gap + 4
    return t

if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get('TESTS', os.path.expanduser('~/Projekte/slicer-tests')), 'parts')
    os.makedirs(out, exist_ok=True)
    for name, fn in (('overhang', overhang), ('thinwall', thinwall), ('bridge', bridge)):
        write_stl(os.path.join(out, name + '.stl'), fn()); print('wrote', name)
