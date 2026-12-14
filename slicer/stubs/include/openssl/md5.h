// MINISLICER: tiny MD5 replacing OpenSSL's (libslic3r only uses it for bbl_calc_md5).
#pragma once
#include <cstddef>
#include <cstdint>
#define MD5_DIGEST_LENGTH 16
struct MD5_CTX { uint32_t a, b, c, d; uint64_t len; unsigned char buf[64]; };
int MD5_Init(MD5_CTX *c);
int MD5_Update(MD5_CTX *c, const void *data, size_t len);
int MD5_Final(unsigned char *md, MD5_CTX *c);
