// MINISLICER: WebAssembly has no rounding-mode control (Boost marks it BOOST_NO_FENV_H), so Boost's
// hw_rounding.hpp stops with "Please specify rounding control mechanism". Boost.Interval is only
// pulled in through CGAL headers (Algebraic_kernel_d) and never used by the slicer, so the generic
// rounding_control<T> from rounding.hpp is enough. Only on the include path of the wasm build.
#ifndef BOOST_NUMERIC_INTERVAL_HW_ROUNDING_HPP
#define BOOST_NUMERIC_INTERVAL_HW_ROUNDING_HPP
#include <boost/config.hpp>
#include <boost/numeric/interval/rounding.hpp>
#include <boost/numeric/interval/rounded_arith.hpp>
#endif
