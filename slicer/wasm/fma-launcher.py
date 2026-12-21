#!/usr/bin/env python3
"""Compiler launcher for the WebAssembly build: makes floating-point contraction match arm64.

On the Mac (and on the phone) clang contracts a*b+c inside one expression into a single fused
multiply-add (llvm.fmuladd -> fmadd, no intermediate rounding); OrcaSlicer 2.5.3 is built that way.
WebAssembly has no scalar FMA, so the same source would round twice and the G-code drifts.
This launcher compiles each C/C++ file to LLVM IR, replaces every llvm.fmuladd by the Relaxed SIMD
fused multiply-add (relaxed_madd: fused on ARM and on x86 with FMA3), and compiles the IR to the object.
Orca's source code is not touched.  usage (CMake): CMAKE_<LANG>_COMPILER_LAUNCHER=fma-launcher.py
"""
import os, re, subprocess, sys

def run(cmd):
    r = subprocess.run(cmd)
    if r.returncode:
        sys.exit(r.returncode)

HELPERS = {
    # scalar: put the operands in lane 0, fused multiply-add, take lane 0
    'double': ('v2f64', '<2 x double>'),
    'float':  ('v4f32', '<4 x float>'),
}
FEATURES = '"target-features"="+simd128,+relaxed-simd"'

def helper(scalar):
    suffix, vty = HELPERS[scalar]
    name = f'@__minislicer_madd_{scalar}'
    return name, (
        f'define internal {scalar} {name}({scalar} %a, {scalar} %b, {scalar} %c) alwaysinline {FEATURES} {{\n'
        f'  %va = insertelement {vty} poison, {scalar} %a, i32 0\n'
        f'  %vb = insertelement {vty} poison, {scalar} %b, i32 0\n'
        f'  %vc = insertelement {vty} poison, {scalar} %c, i32 0\n'
        f'  %vr = call {vty} @llvm.wasm.relaxed.madd.{suffix}({vty} %va, {vty} %vb, {vty} %vc)\n'
        f'  %r = extractelement {vty} %vr, i32 0\n'
        f'  ret {scalar} %r\n}}\n'
        f'declare {vty} @llvm.wasm.relaxed.madd.{suffix}({vty}, {vty}, {vty})\n')

def transform(ir):
    count = 0
    defs = []
    if os.environ.get('MINISLICER_FMA') == 'soft':  # diagnosis: exact software fma (libm) instead of relaxed_madd
        ir, n = re.subn(r'@llvm\.fmuladd\.', '@llvm.fma.', ir)
        return dedupe_declares(ir), n
    for scalar, (suffix, vty) in HELPERS.items():
        name, body = helper(scalar)
        # vector forms map directly onto relaxed_madd
        if f'@llvm.fmuladd.{suffix}(' in ir:
            ir, n = re.subn(rf'@llvm\.fmuladd\.{suffix}\(', f'@llvm.wasm.relaxed.madd.{suffix}(', ir); count += n
        key = '@llvm.fmuladd.f64(' if scalar == 'double' else '@llvm.fmuladd.f32('
        if key in ir:
            ir = re.sub(rf'^declare .*{re.escape(key)}.*$', '', ir, flags=re.M)
            ir, n = re.subn(re.escape(key), name + '(', ir); count += n
            defs.append(body)
    # any other width (e.g. <4 x double>): exact fused multiply-add from libm/compiler-rt
    ir, n = re.subn(r'@llvm\.fmuladd\.', '@llvm.fma.', ir); count += n
    return dedupe_declares(ir + '\n' + '\n'.join(defs)), count

def dedupe_declares(ir):
    # renaming can leave two declarations of the same intrinsic; keep the first
    seen = set(); lines = []
    for l in ir.split('\n'):
        m = re.match(r'declare .*?(@[\w.]+)\(', l)
        if m:
            if m.group(1) in seen: continue
            seen.add(m.group(1))
        lines.append(l)
    return '\n'.join(lines)

def main():
    cmd = sys.argv[1:]
    srcs = [a for a in cmd if re.search(r'\.(c|cc|cpp|cxx)$', a)]
    if '-c' not in cmd or '-o' not in cmd or len(srcs) != 1:
        os.execvp(cmd[0], cmd)
    i = cmd.index('-o'); obj = cmd[i + 1]
    ll = obj + '.ll'
    front = [a for a in cmd[:i] + cmd[i + 2:] if a != '-c']
    run(front + ['-S', '-emit-llvm', '-o', ll])
    ir, count = transform(open(ll).read())
    open(ll, 'w').write(ir)
    # back end: same code-generation flags, no preprocessor or dependency options
    skip_next = {'-MF', '-MT', '-MQ', '-include', '-I', '-isystem', '-D', '-o'}
    back, k = [], 1
    while k < len(cmd):
        a = cmd[k]
        if a in skip_next: k += 2; continue
        # sanitizers instrument in the front end already (else they would run twice)
        if a in srcs or a in ('-c', '-MD', '-MMD') or re.match(r'-(I|D|isystem|std=|fsanitize)', a): k += 1; continue
        back.append(a); k += 1
    run([cmd[0]] + back + ['-Wno-unused-command-line-argument', '-c', ll, '-o', obj])
    if not os.environ.get('MINISLICER_KEEP_LL'):
        os.remove(ll)

main()
