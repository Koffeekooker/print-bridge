# Mini-Slicer: trimmed libslic3r from OrcaSlicer 2.5.3 plus a small command line front end.
# Native:  cmake -S . -B build/native -G Ninja -DCMAKE_PREFIX_PATH=~/Projekte/tools/deps/native
# Wasm:    emcmake cmake ... (Etappe 3)
cmake_minimum_required(VERSION 3.20)
project(minislicer C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif ()
find_program(CCACHE ccache)
if (CCACHE)
    set(CMAKE_C_COMPILER_LAUNCHER ${CCACHE})
    set(CMAKE_CXX_COMPILER_LAUNCHER ${CCACHE})
endif ()

set(ORCA ${CMAKE_CURRENT_SOURCE_DIR}/orca)
include(${ORCA}/version.inc)
set(ORCA_CHECK_GCODE_PLACEHOLDERS 0)

# Same global flags as OrcaSlicer's own build (top-level CMakeLists.txt) so the arithmetic matches.
add_compile_options(-fsigned-char)
add_compile_definitions(BOOST_NO_CXX98_FUNCTION_BASE _HAS_AUTO_PTR_ETC=0)
add_compile_definitions(MINISLICER=1 CGAL_DISABLE_GMP=1 CGAL_NO_GMP=1)
add_compile_options(-Wno-deprecated-declarations -Wno-unused-variable -Wno-unused-but-set-variable
                    -Wno-unused-function -Wno-sign-compare -Wno-reorder-ctor -Wno-switch)

set(Boost_NO_SYSTEM_PATHS TRUE)
find_package(Boost 1.84 REQUIRED CONFIG COMPONENTS system filesystem thread log log_setup locale regex chrono
             atomic date_time iostreams program_options nowide)
find_package(Eigen3 REQUIRED CONFIG)
find_package(TBB REQUIRED CONFIG)
find_package(cereal REQUIRED CONFIG)
find_package(EXPAT REQUIRED)
find_package(ZLIB REQUIRED)
find_package(PNG REQUIRED)
find_package(NLopt REQUIRED CONFIG)
find_path(LIBNOISE_INCLUDE_DIR libnoise/noise.h REQUIRED)
find_library(LIBNOISE_LIBRARY NAMES liblibnoise_static libnoise_static libnoise REQUIRED)
add_library(noise::noise STATIC IMPORTED)
set_target_properties(noise::noise PROPERTIES IMPORTED_LOCATION ${LIBNOISE_LIBRARY}
                      INTERFACE_INCLUDE_DIRECTORIES ${LIBNOISE_INCLUDE_DIR})

add_library(boost_headeronly INTERFACE)
target_link_libraries(boost_headeronly INTERFACE Boost::headers)
target_compile_definitions(boost_headeronly INTERFACE BOOST_ASIO_DISABLE_KQUEUE)
add_library(boost_libs INTERFACE)
target_link_libraries(boost_libs INTERFACE boost_headeronly Boost::system Boost::filesystem Boost::thread
    Boost::log Boost::log_setup Boost::locale Boost::regex Boost::chrono Boost::atomic Boost::date_time
    Boost::iostreams Boost::program_options Boost::nowide)
if (NOT TARGET Boost::boost)
    add_library(Boost::boost ALIAS boost_headeronly)
endif ()

# Bundled third-party code from OrcaSlicer's deps_src (only what libslic3r needs)
set(SLIC3R_BUNDLED_WARNINGS 0)
include_directories(${ORCA}/src ${ORCA}/deps_src ${CMAKE_CURRENT_BINARY_DIR})
foreach (d ankerl earcut fast_float nlohmann nanosvg admesh clipper2 glu-libtess libigl miniz qhull qoi semver)
    add_subdirectory(${ORCA}/deps_src/${d} deps_src/${d})
endforeach ()

# libslic3r
include(${CMAKE_CURRENT_SOURCE_DIR}/libslic3r-sources.cmake)
list(TRANSFORM MINISLICER_LIBSLIC3R_SOURCES PREPEND ${ORCA}/src/libslic3r/)
configure_file(${ORCA}/src/libslic3r/libslic3r_version.h.in ${CMAKE_CURRENT_BINARY_DIR}/libslic3r_version.h @ONLY)
add_library(libslic3r STATIC ${MINISLICER_LIBSLIC3R_SOURCES} ${CMAKE_CURRENT_SOURCE_DIR}/stubs/stubs.cpp)
target_include_directories(libslic3r PRIVATE ${ORCA}/src/libslic3r
    PUBLIC ${CMAKE_CURRENT_BINARY_DIR} ${ORCA}/src ${ORCA}/deps_src ${CMAKE_CURRENT_SOURCE_DIR}/stubs/include)
target_compile_definitions(libslic3r PUBLIC -DUSE_TBB -DTBB_USE_CAPTURED_EXCEPTION=0 CGAL_LINKED_WITH_TBB)
target_link_libraries(libslic3r PUBLIC
    boost_libs Eigen3::Eigen TBB::tbb TBB::tbbmalloc cereal EXPAT::EXPAT PNG::PNG ZLIB::ZLIB NLopt::nlopt noise::noise
    admesh Clipper2 glu-libtess libigl miniz qhull qoi semver nlohmann_json fast_float ankerl earcut nanosvg)

add_subdirectory(${ORCA}/deps_src/libnest2d deps_src/libnest2d)
target_link_libraries(libslic3r PUBLIC libnest2d)

# Command line front end
add_executable(minislicer cli/minislicer.cpp cli/cli_config.cpp)
target_link_libraries(minislicer PRIVATE libslic3r)
if (APPLE)
    target_link_options(minislicer PRIVATE -Wl,-dead_strip -Wl,-map,${CMAKE_CURRENT_BINARY_DIR}/minislicer.map)
endif ()
