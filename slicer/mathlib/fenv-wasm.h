// WebAssembly has no floating-point exception flags; Emscripten's <fenv.h> omits the FE_* flag
// names that CORE-MATH uses to raise them. Raising "no flag" is what the hardware would do anyway.
#include <fenv.h>
#ifndef FE_INEXACT
#define FE_INEXACT 0
#endif
#ifndef FE_UNDERFLOW
#define FE_UNDERFLOW 0
#endif
#ifndef FE_OVERFLOW
#define FE_OVERFLOW 0
#endif
#ifndef FE_DIVBYZERO
#define FE_DIVBYZERO 0
#endif
#ifndef FE_INVALID
#define FE_INVALID 0
#endif
