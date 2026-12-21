"""
Printer display thumbnails for G-code sliced on the Mac.

OrcaSlicer without its window writes no thumbnails, although printer profiles such as the
CORE One ask for them. The phone renders the pictures (the same way as for the Mini-Slicer)
and sends them along; this module encodes them in the formats of the printer profile
("thumbnails" = "16x16/QOI, 313x173/QOI, ..., 640x480/PNG") and puts them into the G-code
exactly where and how Orca writes them (GCodeThumbnails.cpp): after the header block, one
THUMBNAIL_BLOCK per size, base64 in lines of 78 characters.
"""
from __future__ import annotations

import base64
import re
import struct
import zlib

LINE = 78


def profile_sizes(machine: dict) -> list[tuple[int, int, str]]:
    """[(w, h, "QOI"|"PNG"|"JPG"), ...] from the merged machine profile."""
    raw = machine.get("thumbnails") or []
    items = raw if isinstance(raw, list) else str(raw).split(",")
    default = str(machine.get("thumbnails_format") or "PNG").upper()
    out = []
    for item in items:
        m = re.match(r"\s*(\d+)\s*x\s*(\d+)\s*(?:/\s*(\w+))?\s*$", str(item))
        if m:
            out.append((int(m[1]), int(m[2]), (m[3] or default).upper()))
    return out


def _flip(rgba: bytes, w: int, h: int) -> bytes:
    """The phone sends rows bottom-up (as Orca keeps them); the files want top-down."""
    row = w * 4
    return b"".join(rgba[(h - 1 - y) * row:(h - y) * row] for y in range(h))


def encode_png(rgba: bytes, w: int, h: int) -> bytes:
    raw = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def encode_qoi(rgba: bytes, w: int, h: int) -> bytes:
    """QOI as in the reference qoi.h (which Orca uses), RGBA, sRGB."""
    out = bytearray(b"qoif" + struct.pack(">IIBB", w, h, 4, 0))
    index = [(0, 0, 0, 0)] * 64
    pr, pg, pb, pa = 0, 0, 0, 255
    run = 0
    n = w * h
    s8 = lambda v: ((v + 128) & 255) - 128
    for i in range(n):
        o = i * 4
        r, g, b, a = rgba[o], rgba[o + 1], rgba[o + 2], rgba[o + 3]
        if (r, g, b, a) == (pr, pg, pb, pa):
            run += 1
            if run == 62 or i == n - 1:
                out.append(0xC0 | (run - 1))
                run = 0
        else:
            if run:
                out.append(0xC0 | (run - 1))
                run = 0
            h6 = (r * 3 + g * 5 + b * 7 + a * 11) % 64
            if index[h6] == (r, g, b, a):
                out.append(h6)
            else:
                index[h6] = (r, g, b, a)
                if a == pa:
                    vr, vg, vb = s8(r - pr), s8(g - pg), s8(b - pb)
                    vg_r, vg_b = vr - vg, vb - vg
                    if -3 < vr < 2 and -3 < vg < 2 and -3 < vb < 2:
                        out.append(0x40 | (vr + 2) << 4 | (vg + 2) << 2 | (vb + 2))
                    elif -33 < vg < 32 and -9 < vg_r < 8 and -9 < vg_b < 8:
                        out += bytes((0x80 | (vg + 32), (vg_r + 8) << 4 | (vg_b + 8)))
                    else:
                        out += bytes((0xFE, r, g, b))
                else:
                    out += bytes((0xFF, r, g, b, a))
        pr, pg, pb, pa = r, g, b, a
    out += b"\0" * 7 + b"\1"
    return bytes(out)


def blocks(images: list[tuple[int, int, str, bytes]]) -> str:
    """Thumbnail blocks as Orca writes them; images = [(w, h, fmt, rgba bottom-up)]."""
    text = []
    for w, h, fmt, rgba in images:
        top = _flip(rgba, w, h)
        if fmt == "QOI":
            data, tag = encode_qoi(top, w, h), "thumbnail_QOI"
        else:                                   # PNG; JPG is not used by the printers here
            data, tag = encode_png(top, w, h), "thumbnail"
        b64 = base64.b64encode(data).decode()
        lines = "".join(f"; {b64[i:i + LINE]}\n" for i in range(0, len(b64), LINE))
        text.append(f"; THUMBNAIL_BLOCK_START\n\n;\n; {tag} begin {w}x{h} {len(b64)}\n{lines}"
                    f"; {tag} end\n; THUMBNAIL_BLOCK_END\n\n")
    return "".join(text)


def insert(gcode_path, images) -> bool:
    """Puts the blocks after the header block, if the G-code has none yet."""
    text = gcode_path.read_text(encoding="utf-8", errors="surrogateescape")
    mark = "; HEADER_BLOCK_END\n\n"
    if "; THUMBNAIL_BLOCK_START" in text[:200000] or mark not in text or not images:
        return False
    i = text.index(mark) + len(mark)
    gcode_path.write_text(text[:i] + blocks(images) + text[i:], encoding="utf-8", errors="surrogateescape")
    return True


def parse_upload(data: bytes, sizes_json: str) -> list[tuple[int, int, bytes]]:
    """The phone's pictures: raw RGBA, one after another, sizes as JSON [[w, h], ...]."""
    import json
    sizes = json.loads(sizes_json or "[]")
    out, pos = [], 0
    for w, h in sizes:
        w, h = int(w), int(h)
        n = w * h * 4
        if w <= 0 or h <= 0 or w * h > 2_000_000 or pos + n > len(data):
            raise ValueError("thumbnails do not match their sizes")
        out.append((w, h, data[pos:pos + n]))
        pos += n
    return out
