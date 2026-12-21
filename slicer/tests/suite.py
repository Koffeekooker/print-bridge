#!/usr/bin/env python3
"""Test suite of the Mini-Slicer kernel against OrcaSlicer (the reference).

For every case in cases.txt: slice with the installed OrcaSlicer (reference, cached), slice with the kernel
(native `minislicer`, optionally also the WebAssembly build in Node), compare the G-code with the agreed tolerance
(tolerance.py) and compare key figures (layers, filament, time, temperatures, extent). The report states the
versions of Orca and of the kernel, so differences caused by a different Orca version are recognisable.

  python3 suite.py [--cases FILE] [--wasm] [--refresh] [--report FILE] [case ...]

Result per case: OK (inside tolerance), DEVIATES (outside; a failure), KNOWN (listed in expect.txt as unsupported;
not a failure; reported as FIXED? when it matches after all), FAILED (a program did not run).
Exit code = number of DEVIATES + FAILED.  Data folder: $TESTS (default ~/Projekte/slicer-tests): parts/, reference/.
"""
import argparse, json, os, plistlib, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = Path(os.environ.get('TESTS', os.path.expanduser('~/Projekte/slicer-tests')))
REPO = HERE.parents[1]                                     # print-bridge
ORCA_APP = Path('/Applications/OrcaSlicer.app')
CASEFILE = Path(os.environ.get('CASEFILE', HERE / 'cases.txt'))   # --cases FILE (e.g. cases-stage2.txt)


def orca_version():
    try:
        return plistlib.loads((ORCA_APP / 'Contents/Info.plist').read_bytes())['CFBundleShortVersionString']
    except Exception:
        return '?'


def kernel_version():
    """Orca version the kernel stems from: `minislicer --version`, else orca/version.inc."""
    try:
        r = subprocess.run([str(REPO / 'slicer/build/native/minislicer'), '--version'], capture_output=True, text=True)
        m = re.match(r'minislicer ([\d.]+)', r.stdout)
        if r.returncode == 0 and m:
            return m.group(1)
    except Exception:
        pass
    try:
        m = re.search(r'SoftFever_VERSION\s+"?([\d.]+)', (REPO / 'slicer/orca/version.inc').read_text())
        return m.group(1) if m else '?'
    except Exception:
        return '?'


def cases(only):
    out = []
    for line in CASEFILE.read_text(encoding='utf-8').splitlines():
        if line.startswith('#') or '|' not in line:
            continue
        name = line.split('|')[0].strip()
        if not only or name in only:
            out.append(name)
    return out


def expectations():
    out = {}
    p = HERE / 'expect.txt'
    for line in p.read_text(encoding='utf-8').splitlines() if p.exists() else []:
        if line.startswith('#') or '|' not in line:
            continue
        f = [x.strip() for x in line.split('|')]
        # "unsupported": gap in every build; "unsupported-wasm": only the WebAssembly build deviates
        if len(f) >= 2 and f[1] in ('unsupported', 'unsupported-wasm'):
            out[f[0]] = (f[1], f[2] if len(f) > 2 else '')
    return out


def figures(path):
    """Key figures of a G-code file."""
    t = Path(path).read_text(encoding='utf-8', errors='replace')
    g = lambda pat: (re.search(pat, t, re.M) or [None, None])[1]
    def secs(s):
        if not s: return None
        d = sum(int(n) * {'d': 86400, 'h': 3600, 'm': 60, 's': 1}[u] for n, u in re.findall(r'(\d+)([dhms])', s))
        return d
    xs, ys, zs = [], [], []
    for m in re.finditer(r'^G[123] .*$', t, re.M):
        l = m.group(0).split(';')[0]
        for ax, lst in (('X', xs), ('Y', ys), ('Z', zs)):
            v = re.search(r' ' + ax + r'(-?[\d.]+)', l)
            if v: lst.append(float(v.group(1)))
    temps = sorted(set(re.findall(r'^M10[49] S(\d+)', t, re.M)) | set('B' + x for x in re.findall(r'^M1[49]0 S(\d+)', t, re.M)))
    return {
        'layers': len(re.findall(r'^;LAYER_CHANGE', t, re.M)),
        'filament_g': float(g(r'^; filament used \[g\] = ([\d.]+)') or 0),
        'time_s': secs(g(r'^; estimated printing time \(normal mode\) = (.+)$')),
        'extent': [round(max(v) - min(v), 2) if v else 0 for v in (xs, ys, zs)],
        'temps': temps,
    }


def figures_ok(a, b):
    why = []
    if a['layers'] != b['layers']: why.append(f"layers {a['layers']}/{b['layers']}")
    if abs(a['filament_g'] - b['filament_g']) > max(0.05, 0.005 * a['filament_g']): why.append(f"filament {a['filament_g']}/{b['filament_g']} g")
    if a['time_s'] and b['time_s'] and abs(a['time_s'] - b['time_s']) > max(5, 0.01 * a['time_s']): why.append(f"time {a['time_s']}/{b['time_s']} s")
    if any(abs(x - y) > 0.01 for x, y in zip(a['extent'], b['extent'])): why.append(f"extent {a['extent']}/{b['extent']}")
    if a['temps'] != b['temps']: why.append(f"temperatures {a['temps']}/{b['temps']}")
    return why


def run(cmd, env=None, cwd=None, timeout=None):
    """Runs a command; after `timeout` seconds the whole process group is killed (returncode 124)."""
    import signal
    e = dict(os.environ, **(env or {}))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e, cwd=cwd, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, err = p.communicate()
        return subprocess.CompletedProcess(cmd, 124, out + '\nTIMEOUT', err)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cases', nargs='*')
    ap.add_argument('--wasm', action='store_true', help='also run the WebAssembly build in Node (needs emsdk node on PATH)')
    ap.add_argument('--refresh', action='store_true', help='regenerate the Orca references')
    ap.add_argument('--report', help='write a Markdown report')
    ap.add_argument('--cases', dest='casefile', help='case table (default cases.txt; stage 2: cases-stage2.txt)')
    a = ap.parse_args()
    global CASEFILE
    if a.casefile:
        CASEFILE = Path(a.casefile).resolve()
        os.environ['CASEFILE'] = str(CASEFILE)
    ov, kv = orca_version(), kernel_version()
    print(f'Orca (reference) {ov}, kernel sources from Orca {kv}')
    if ov != kv:
        print(f'WARNING: installed Orca {ov} differs from the kernel base {kv}; deviations may come from the version, not from the kernel')
    known = expectations()
    rows, bad = [], 0
    ids = cases(a.cases)
    variants = [('native', {}, 'mini')]
    if a.wasm:
        variants.append(('wasm', {'B': f'node {REPO}/slicer/web/run-node.mjs --mount {REPO}/slicer/build/profiles', 'PROF': str(REPO / 'slicer/build/profiles')}, 'wasm'))
    for c in ids:
        ref = TESTS / 'reference' / c / f'{c}.gcode'
        if a.refresh or not ref.exists():
            r = run(['bash', str(HERE / 'reference.sh'), c])
            print('  reference', r.stdout.strip() or r.stderr.strip()[-200:])
        for vname, env, outdir in variants:
            t0 = time.time()
            cmd = ['bash', str(HERE / 'mini.sh'), '--app', c]
            r = run(cmd, env=dict(env, OUT=outdir), timeout=240)
            if vname == 'wasm' and ('FAILED' in r.stdout or 'TIMEOUT' in r.stdout):
                # Node sometimes does not exit after the slice (worker threads); one retry
                print(f'  {c} wasm: no clean exit, retrying once')
                r = run(cmd, env=dict(env, OUT=outdir), timeout=240)
            out = TESTS / outdir / c / f'{c}.gcode'
            secs = time.time() - t0
            if not ref.exists() or not out.exists() or 'FAILED' in r.stdout:
                rows.append((c, vname, 'FAILED', (r.stdout + r.stderr)[-200:].replace('\n', ' '), secs)); bad += 1
                print(f'{c:16s} {vname:7s} FAILED'); continue
            kn = known.get(c) if c in known and (known[c][0] == 'unsupported' or vname == 'wasm') else None
            skip = bool(kn) and kn[0] == 'unsupported'   # slow line-by-line comparison skipped: key figures only
            if skip:
                inside, detail = True, ''
            else:
                tol = run([sys.executable, str(HERE / 'tolerance.py'), str(ref), str(out)])
                inside = tol.returncode == 0
                detail = tol.stdout.strip().splitlines()[-1] if tol.stdout.strip() else ''
            why = figures_ok(figures(ref), figures(out))
            if why: detail += ' | figures: ' + '; '.join(why)
            ok = inside and not why
            if kn:
                status = 'FIXED?' if ok and not skip else 'KNOWN'
                detail = (kn[1] + ' | ' + detail).strip(' |')
            else:
                status = 'OK' if ok else 'DEVIATES'
                bad += 0 if ok else 1
            rows.append((c, vname, status, detail, secs))
            print(f'{c:16s} {vname:7s} {status:8s} {secs:5.1f}s  {detail[:110]}')
    print(f'\n{len(rows)} runs, {bad} failures')
    if a.report:
        L = [f'# Kernel test report', '', f'Orca (reference): {ov} · kernel sources: Orca {kv} · {time.strftime("%Y-%m-%d %H:%M")}', '',
             '| Case | Build | Result | Detail | Time (s) |', '|---|---|---|---|---|']
        L += [f'| {c} | {v} | {s} | {d.replace("|", "/")} | {t:.1f} |' for c, v, s, d, t in rows]
        Path(a.report).write_text('\n'.join(L) + '\n', encoding='utf-8')
    sys.exit(bad)


main()
