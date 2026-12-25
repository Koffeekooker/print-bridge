// Replacements for OrcaSlicer code whose dependencies were removed in the Mini-Slicer (see README.md).
#include <openssl/md5.h>
#include <cstring>

// ---- MD5 (RFC 1321), used by bbl_calc_md5 instead of OpenSSL ----
namespace {
const uint32_t K[64] = {
    0xd76aa478,0xe8c7b756,0x242070db,0xc1bdceee,0xf57c0faf,0x4787c62a,0xa8304613,0xfd469501,0x698098d8,0x8b44f7af,0xffff5bb1,0x895cd7be,
    0x6b901122,0xfd987193,0xa679438e,0x49b40821,0xf61e2562,0xc040b340,0x265e5a51,0xe9b6c7aa,0xd62f105d,0x02441453,0xd8a1e681,0xe7d3fbc8,
    0x21e1cde6,0xc33707d6,0xf4d50d87,0x455a14ed,0xa9e3e905,0xfcefa3f8,0x676f02d9,0x8d2a4c8a,0xfffa3942,0x8771f681,0x6d9d6122,0xfde5380c,
    0xa4beea44,0x4bdecfa9,0xf6bb4b60,0xbebfbc70,0x289b7ec6,0xeaa127fa,0xd4ef3085,0x04881d05,0xd9d4d039,0xe6db99e5,0x1fa27cf8,0xc4ac5665,
    0xf4292244,0x432aff97,0xab9423a7,0xfc93a039,0x655b59c3,0x8f0ccc92,0xffeff47d,0x85845dd1,0x6fa87e4f,0xfe2ce6e0,0xa3014314,0x4e0811a1,
    0xf7537e82,0xbd3af235,0x2ad7d2bb,0xeb86d391};
const int R[64] = {7,12,17,22,7,12,17,22,7,12,17,22,7,12,17,22,5,9,14,20,5,9,14,20,5,9,14,20,5,9,14,20,
                   4,11,16,23,4,11,16,23,4,11,16,23,4,11,16,23,6,10,15,21,6,10,15,21,6,10,15,21,6,10,15,21};
inline uint32_t rotl(uint32_t x, int c) { return (x << c) | (x >> (32 - c)); }
void block(MD5_CTX *c, const unsigned char *p)
{
    uint32_t w[16];
    for (int i = 0; i < 16; ++i) w[i] = uint32_t(p[i*4]) | uint32_t(p[i*4+1]) << 8 | uint32_t(p[i*4+2]) << 16 | uint32_t(p[i*4+3]) << 24;
    uint32_t a = c->a, b = c->b, cc = c->c, d = c->d;
    for (int i = 0; i < 64; ++i) {
        uint32_t f; int g;
        if (i < 16)      { f = (b & cc) | (~b & d); g = i; }
        else if (i < 32) { f = (d & b) | (~d & cc); g = (5 * i + 1) % 16; }
        else if (i < 48) { f = b ^ cc ^ d;          g = (3 * i + 5) % 16; }
        else             { f = cc ^ (b | ~d);       g = (7 * i) % 16; }
        uint32_t t = d; d = cc; cc = b; b = b + rotl(a + f + K[i] + w[g], R[i]); a = t;
    }
    c->a += a; c->b += b; c->c += cc; c->d += d;
}
} // namespace

int MD5_Init(MD5_CTX *c) { c->a = 0x67452301; c->b = 0xefcdab89; c->c = 0x98badcfe; c->d = 0x10325476; c->len = 0; return 1; }
int MD5_Update(MD5_CTX *c, const void *data, size_t len)
{
    const unsigned char *p = static_cast<const unsigned char*>(data);
    size_t used = size_t(c->len % 64);
    c->len += len;
    while (len > 0) {
        size_t n = 64 - used < len ? 64 - used : len;
        std::memcpy(c->buf + used, p, n); used += n; p += n; len -= n;
        if (used == 64) { block(c, c->buf); used = 0; }
    }
    return 1;
}
int MD5_Final(unsigned char *md, MD5_CTX *c)
{
    uint64_t bits = c->len * 8;
    unsigned char pad = 0x80, zero = 0;
    MD5_Update(c, &pad, 1);
    while (c->len % 64 != 56) MD5_Update(c, &zero, 1);
    unsigned char l[8];
    for (int i = 0; i < 8; ++i) l[i] = (unsigned char)(bits >> (8 * i));
    MD5_Update(c, l, 8);
    uint32_t v[4] = {c->a, c->b, c->c, c->d};
    for (int i = 0; i < 16; ++i) md[i] = (unsigned char)(v[i / 4] >> (8 * (i % 4)));
    return 1;
}

// ---- Model import paths that need removed libraries (Assimp, Draco, SVG/OCCT, Apple ModelIO) ----
#include "libslic3r/Exception.hpp"
#include "libslic3r/Model.hpp"
#include "libslic3r/TextureDisplacement.hpp"
#include "libslic3r/Format/AssimpImport.hpp"
#include "libslic3r/Format/DRC.hpp"
#include "libslic3r/Format/svg.hpp"

namespace Slic3r {
static void not_available(const char *what)
{
    throw Slic3r::RuntimeError(std::string(what) + " is not available in the Mini-Slicer");
}
bool load_assimp_textured_model(const std::string &, TexturedMesh &, std::string *) { not_available("Assimp import"); return false; }
bool load_drc(const char *, Model *, const char *) { not_available("Draco import"); return false; }
bool load_svg(const char *, Model *, std::string &) { not_available("SVG import"); return false; }
std::string make_temp_stl_with_modelio(const std::string &) { not_available("ModelIO import"); return {}; }
void delete_temp_file(const std::string &) {}
bool texture_displacement_layers_from_json(const std::string &, std::vector<TextureDisplacementLayer> &, TextureDisplacementOptions &) { return false; }
} // namespace Slic3r

// ---- RGB2HSV, copied from OrcaSlicer 2.5.3 src/slic3r/Utils/ColorSpaceConvert.cpp (for FlushVolCalc.cpp) ----
#include "slic3r/Utils/ColorSpaceConvert.hpp"
#include <algorithm>
#include <cmath>
void RGB2HSV(float r, float g, float b, float* h, float* s, float* v)
{
    float Cmax = std::max(std::max(r, g), b);
    float Cmin = std::min(std::min(r, g), b);
    float delta = Cmax - Cmin;

    if (std::abs(delta) < 0.001) {
        *h = 0.f;
    }
    else if (Cmax == r) {
        *h = 60.f * fmod((g - b) / delta, 6.f);
    }
    else if (Cmax == g) {
        *h = 60.f * ((b - r) / delta + 2);
    }
    else {
        *h = 60.f * ((r - g) / delta + 4);
    }

    if (std::abs(Cmax) < 0.001) {
        *s = 0.f;
    }
    else {
        *s = delta / Cmax;
    }

    *v = Cmax;
}

#ifdef __EMSCRIPTEN__
// Emscripten's libc has no pthread_setname_np; Orca only uses it to name worker threads (Thread.cpp).
#include <pthread.h>
extern "C" int pthread_setname_np(pthread_t, const char *) { return 0; }
#endif
