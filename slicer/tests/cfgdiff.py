"""Compare the settings blocks (CONFIG_BLOCK) of two G-code files. usage: cfgdiff.py ref.gcode new.gcode"""
import sys
def block(p):
    d, on, order = {}, False, []
    for l in open(p, encoding="utf-8", errors="replace"):
        l = l.rstrip("\n")
        if l == "; CONFIG_BLOCK_START": on = True; continue
        if l == "; CONFIG_BLOCK_END": break
        if on and " = " in l:
            k, v = l[2:].split(" = ", 1); d[k] = v; order.append(k)
    return d, order
a, oa = block(sys.argv[1]); b, ob = block(sys.argv[2])
only_a = [k for k in oa if k not in b]; only_b = [k for k in ob if k not in a]
diff = [k for k in oa if k in b and a[k] != b[k]]
print(f"keys {len(a)} / {len(b)}; only in ref: {only_a}; only in new: {only_b}; same order: {oa == ob}")
for k in diff: print(f"  {k}: ref={a[k][:100]!r} new={b[k][:100]!r}")
