// MINISLICER: ARM NEON intrinsics for the WebAssembly build, so that Eigen runs the same NEON code
// as on the Mac (see deps/eigen-neon-wasm.py). SIMDe provides the intrinsics on WebAssembly SIMD.
// SIMDe's fused multiply-add falls back to a separate multiply and add on WebAssembly, so the
// intrinsics Eigen uses are replaced by Relaxed SIMD's fused multiply-add (relaxed_madd), which
// rounds once like the fmla instruction of arm64.
#ifndef MINISLICER_ARM_NEON_H
#define MINISLICER_ARM_NEON_H

#define SIMDE_ENABLE_NATIVE_ALIASES
#include <simde/arm/neon.h>
#include <wasm_simd128.h>

static inline simde_float64x2_t minislicer_vfmaq_f64(simde_float64x2_t a, simde_float64x2_t b, simde_float64x2_t c) {
  simde_float64x2_private r_, a_ = simde_float64x2_to_private(a), b_ = simde_float64x2_to_private(b),
                              c_ = simde_float64x2_to_private(c);
  r_.v128 = wasm_f64x2_relaxed_madd(b_.v128, c_.v128, a_.v128); // a + b * c
  return simde_float64x2_from_private(r_);
}
static inline simde_float64x2_t minislicer_vfmsq_f64(simde_float64x2_t a, simde_float64x2_t b, simde_float64x2_t c) {
  simde_float64x2_private r_, a_ = simde_float64x2_to_private(a), b_ = simde_float64x2_to_private(b),
                              c_ = simde_float64x2_to_private(c);
  r_.v128 = wasm_f64x2_relaxed_nmadd(b_.v128, c_.v128, a_.v128); // a - b * c
  return simde_float64x2_from_private(r_);
}
static inline simde_float32x4_t minislicer_vfmaq_f32(simde_float32x4_t a, simde_float32x4_t b, simde_float32x4_t c) {
  simde_float32x4_private r_, a_ = simde_float32x4_to_private(a), b_ = simde_float32x4_to_private(b),
                              c_ = simde_float32x4_to_private(c);
  r_.v128 = wasm_f32x4_relaxed_madd(b_.v128, c_.v128, a_.v128);
  return simde_float32x4_from_private(r_);
}
static inline simde_float32x4_t minislicer_vfmsq_f32(simde_float32x4_t a, simde_float32x4_t b, simde_float32x4_t c) {
  simde_float32x4_private r_, a_ = simde_float32x4_to_private(a), b_ = simde_float32x4_to_private(b),
                              c_ = simde_float32x4_to_private(c);
  r_.v128 = wasm_f32x4_relaxed_nmadd(b_.v128, c_.v128, a_.v128);
  return simde_float32x4_from_private(r_);
}
// 64-bit vectors: lane by lane with an exact fused multiply-add
static inline simde_float32x2_t minislicer_vfma_f32(simde_float32x2_t a, simde_float32x2_t b, simde_float32x2_t c) {
  simde_float32x2_private r_, a_ = simde_float32x2_to_private(a), b_ = simde_float32x2_to_private(b),
                              c_ = simde_float32x2_to_private(c);
  for (int i = 0; i < 2; ++i) r_.values[i] = __builtin_fmaf(b_.values[i], c_.values[i], a_.values[i]);
  return simde_float32x2_from_private(r_);
}
static inline simde_float32x2_t minislicer_vfms_f32(simde_float32x2_t a, simde_float32x2_t b, simde_float32x2_t c) {
  simde_float32x2_private r_, a_ = simde_float32x2_to_private(a), b_ = simde_float32x2_to_private(b),
                              c_ = simde_float32x2_to_private(c);
  for (int i = 0; i < 2; ++i) r_.values[i] = __builtin_fmaf(-b_.values[i], c_.values[i], a_.values[i]);
  return simde_float32x2_from_private(r_);
}

#undef vfmaq_f64
#define vfmaq_f64(a, b, c) minislicer_vfmaq_f64((a), (b), (c))
#undef vfmsq_f64
#define vfmsq_f64(a, b, c) minislicer_vfmsq_f64((a), (b), (c))
#undef vfmaq_f32
#define vfmaq_f32(a, b, c) minislicer_vfmaq_f32((a), (b), (c))
#undef vfmsq_f32
#define vfmsq_f32(a, b, c) minislicer_vfmsq_f32((a), (b), (c))
#undef vfma_f32
#define vfma_f32(a, b, c) minislicer_vfma_f32((a), (b), (c))
#undef vfms_f32
#define vfms_f32(a, b, c) minislicer_vfms_f32((a), (b), (c))
#undef vfmaq_n_f64
#define vfmaq_n_f64(a, b, n) minislicer_vfmaq_f64((a), (b), simde_vdupq_n_f64(n))
#undef vfmaq_n_f32
#define vfmaq_n_f32(a, b, n) minislicer_vfmaq_f32((a), (b), simde_vdupq_n_f32(n))
#undef vfmaq_laneq_f64
#define vfmaq_laneq_f64(a, b, v, lane) minislicer_vfmaq_f64((a), (b), simde_vdupq_laneq_f64((v), (lane)))
#undef vfmaq_laneq_f32
#define vfmaq_laneq_f32(a, b, v, lane) minislicer_vfmaq_f32((a), (b), simde_vdupq_laneq_f32((v), (lane)))

// Horizontal sums (Eigen's predux): SIMDe starts the sum at +0.0 and adds the lanes one by one.
// That loses the sign of a negative zero (+0 + -0 = +0) and, with four lanes, sums in another
// order than arm64. arm64 adds pairwise (faddp): vaddvq_f64 = a0 + a1, vaddvq_f32 = (a0 + a1) + (a2 + a3).
// The sign matters: Orca's angle() is atan2(cross, dot); a dot of -0 gives pi, +0 gives 0
// (curvature at the start point of a perimeter, estimate_points_properties, curled overhangs).
static inline double minislicer_vaddvq_f64(simde_float64x2_t a) {
  simde_float64x2_private a_ = simde_float64x2_to_private(a);
  return a_.values[0] + a_.values[1];
}
static inline float minislicer_vaddvq_f32(simde_float32x4_t a) {
  simde_float32x4_private a_ = simde_float32x4_to_private(a);
  return (a_.values[0] + a_.values[1]) + (a_.values[2] + a_.values[3]);
}
static inline float minislicer_vaddv_f32(simde_float32x2_t a) {
  simde_float32x2_private a_ = simde_float32x2_to_private(a);
  return a_.values[0] + a_.values[1];
}
#undef vaddvq_f64
#define vaddvq_f64(a) minislicer_vaddvq_f64((a))
#undef vaddvq_f32
#define vaddvq_f32(a) minislicer_vaddvq_f32((a))
#undef vaddv_f32
#define vaddv_f32(a) minislicer_vaddv_f32((a))

#endif
