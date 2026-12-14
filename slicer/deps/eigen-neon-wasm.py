#!/usr/bin/env python3
"""WebAssembly only: let Eigen take its ARM64 NEON code path when MINISLICER_EIGEN_NEON is defined.
On the Mac, Eigen computes with NEON (two doubles per packet, fused multiply-add); WebAssembly
would use Eigen's scalar code, which sums in a different order and changes the G-code (Etappe 3).
The NEON intrinsics come from slicer/stubs/wasm-neon/arm_neon.h (SIMDe + fused multiply-add).
usage: eigen-neon-wasm.py EIGEN_INCLUDE_DIR   (…/include/eigen3)"""
import sys, os
root = os.path.join(sys.argv[1], 'Eigen', 'src', 'Core')
def patch(rel, old, new):
    p = os.path.join(root, rel); s = open(p).read()
    if new in s: return
    assert s.count(old) == 1, (rel, old)
    open(p, 'w').write(s.replace(old, new))
patch('util/Macros.h', '#if defined(__aarch64__) || defined(_M_ARM64) || defined(_M_ARM64EC)',
      '#if defined(__aarch64__) || defined(_M_ARM64) || defined(_M_ARM64EC) || defined(MINISLICER_EIGEN_NEON)')
patch('util/Macros.h', '#if EIGEN_ARCH_ARM_OR_ARM64 && defined(__ARM_ARCH) && __ARM_ARCH >= 8',
      '#if EIGEN_ARCH_ARM_OR_ARM64 && ((defined(__ARM_ARCH) && __ARM_ARCH >= 8) || defined(MINISLICER_EIGEN_NEON))')
patch('util/ConfigureVectorization.h', '#elif ((defined __ARM_NEON) || (defined __ARM_NEON__)) && !(defined EIGEN_ARM64_USE_SVE)',
      '#elif ((defined __ARM_NEON) || (defined __ARM_NEON__) || (defined MINISLICER_EIGEN_NEON)) && !(defined EIGEN_ARM64_USE_SVE)')
patch('util/ConfigureVectorization.h', '#if defined(__ARM_FEATURE_FMA)\n',
      '#if defined(__ARM_FEATURE_FMA) || defined(MINISLICER_EIGEN_NEON)\n')
patch('arch/NEON/PacketMath.h', '#if EIGEN_ARCH_ARM64 && EIGEN_COMP_GNUC\n// __builtin_prefetch',
      '#if EIGEN_ARCH_ARM64 && EIGEN_COMP_GNUC && !defined(MINISLICER_EIGEN_NEON)\n// __builtin_prefetch')
print('eigen: NEON path for WebAssembly enabled')
