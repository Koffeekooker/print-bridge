// Correctly rounded math functions for the Mini-Slicer (native and WebAssembly).
//
// Orca's results depend on sin/cos/atan2/pow/... (seam visibility rays, angles). Every C library
// rounds some results differently (Apple's libm on the Mac, musl in Emscripten), which moves seams
// and changes the G-code. CORE-MATH (core-math/, MIT licence, commit in core-math/VERSION) returns
// the correctly rounded result, so both builds compute the same bits. These definitions replace the
// C library's functions of the same name in the minislicer program.
// Compiled with -ffp-contract=off (CORE-MATH's error-free transformations need exact operations).
#include <math.h>

float cr_acosf(float), cr_asinf(float), cr_atanf(float), cr_atan2f(float, float), cr_cosf(float),
      cr_sinf(float), cr_tanf(float), cr_expf(float), cr_powf(float, float);
double cr_acos(double), cr_asin(double), cr_atan(double), cr_atan2(double, double), cr_cbrt(double),
       cr_cos(double), cr_exp(double), cr_hypot(double, double), cr_log(double), cr_pow(double, double),
       cr_sin(double), cr_tan(double);

float acosf(float x) { return cr_acosf(x); }
float asinf(float x) { return cr_asinf(x); }
float atanf(float x) { return cr_atanf(x); }
float atan2f(float y, float x) { return cr_atan2f(y, x); }
float cosf(float x) { return cr_cosf(x); }
float sinf(float x) { return cr_sinf(x); }
float tanf(float x) { return cr_tanf(x); }
float expf(float x) { return cr_expf(x); }
float powf(float x, float y) { return cr_powf(x, y); }
double acos(double x) { return cr_acos(x); }
double asin(double x) { return cr_asin(x); }
double atan(double x) { return cr_atan(x); }
double atan2(double y, double x) { return cr_atan2(y, x); }
double cbrt(double x) { return cr_cbrt(x); }
double cos(double x) { return cr_cos(x); }
double exp(double x) { return cr_exp(x); }
double hypot(double x, double y) { return cr_hypot(x, y); }
double log(double x) { return cr_log(x); }
double pow(double x, double y) { return cr_pow(x, y); }
double sin(double x) { return cr_sin(x); }
double tan(double x) { return cr_tan(x); }

#ifdef __APPLE__
// Apple's compiler merges sin(x) and cos(x) of the same x into one call (types from <math.h>)
struct __double2 __sincos_stret(double x) { struct __double2 r = { cr_sin(x), cr_cos(x) }; return r; }
struct __float2 __sincosf_stret(float x) { struct __float2 r = { cr_sinf(x), cr_cosf(x) }; return r; }
#endif
