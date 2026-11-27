#!/usr/bin/env python3
"""Build the integration's brand icons (custom_components/ov_vertrektijden/brand/).

The front of a bus with a round clock badge in the bottom-right corner (departure
times), drawn with plain Python (no image libraries), in two colour sets:

    icon.png / icon@2x.png            light theme
    dark_icon.png / dark_icon@2x.png  dark theme

    python tools/build_brand.py
"""
import math
import pathlib
import struct
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "custom_components" / "ov_vertrektijden" / "brand"

SIZE = 512  # @2x; the 1x icon is this halved
SAMPLES = 3  # per axis, for anti-aliasing

COLOURS = {
    "light": {"bus": (25, 118, 210), "glass": (255, 255, 255), "badge": (230, 126, 34), "hands": (255, 255, 255)},
    "dark": {"bus": (100, 181, 246), "glass": (38, 50, 56), "badge": (255, 167, 38), "hands": (38, 50, 56)},
}

BODY = (64, 40, 384, 410, 64)  # x0, y0, x1, y1, corner radius
WINDOW = (104, 100, 344, 240, 22)
SIGN = (144, 62, 304, 84, 10)
LIGHTS = ((128, 330), (320, 330))
LIGHT_R = 28
WHEELS = ((88, 400, 158, 470, 18), (290, 400, 360, 470, 18))
BADGE, BADGE_R, BADGE_GAP = (392, 392), 104, 18


def _in_round_rect(x, y, rect):
    x0, y0, x1, y1, r = rect
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return math.hypot(x - cx, y - cy) <= r


def _on_segment(x, y, x0, y0, x1, y1, width):
    dx, dy = x1 - x0, y1 - y0
    t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - (x0 + t * dx), y - (y0 + t * dy)) <= width


def _on_hands(x, y):
    """Clock hands pointing to 12 and 3, plus the centre dot."""
    bx, by = BADGE
    return (
        _on_segment(x, y, bx, by, bx, by - 62, 13)
        or _on_segment(x, y, bx, by, bx + 48, by, 13)
        or math.hypot(x - bx, y - by) <= 18
    )


def _colour_at(x, y, c):
    bx, by = BADGE
    d_badge = math.hypot(x - bx, y - by)
    if d_badge <= BADGE_R:
        return (c["hands"] if _on_hands(x, y) else c["badge"]) + (255,)
    if d_badge <= BADGE_R + BADGE_GAP:
        return (0, 0, 0, 0)
    if any(_in_round_rect(x, y, w) for w in WHEELS):
        return c["bus"] + (255,)
    if _in_round_rect(x, y, BODY):
        if _in_round_rect(x, y, WINDOW) or _in_round_rect(x, y, SIGN):
            return c["glass"] + (255,)
        if any(math.hypot(x - lx, y - ly) <= LIGHT_R for lx, ly in LIGHTS):
            return c["glass"] + (255,)
        return c["bus"] + (255,)
    return (0, 0, 0, 0)


def render(c):
    rows, step, n = [], 1 / SAMPLES, SAMPLES * SAMPLES
    for py in range(SIZE):
        row = []
        for px in range(SIZE):
            r = g = b = a = 0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    cr, cg, cb, ca = _colour_at(px + (sx + 0.5) * step, py + (sy + 0.5) * step, c)
                    r += cr * ca
                    g += cg * ca
                    b += cb * ca
                    a += ca
            row.append((r / n, g / n, b / n, a / n))
        rows.append(row)
    return rows


def halve(rows):
    return [
        [tuple(sum(p[i] for p in (rows[y][x], rows[y][x + 1], rows[y + 1][x], rows[y + 1][x + 1])) / 4 for i in range(4))
         for x in range(0, len(rows[0]), 2)]
        for y in range(0, len(rows), 2)
    ]


def write_png(path, rows):
    raw = bytearray()
    for row in rows:
        raw.append(0)
        for r, g, b, a in row:
            raw += bytes((round(r / a), round(g / a), round(b / a), round(a))) if a else b"\0\0\0\0"

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for theme, colours in COLOURS.items():
        prefix = "" if theme == "light" else "dark_"
        big = render(colours)
        write_png(OUT / f"{prefix}icon@2x.png", big)
        write_png(OUT / f"{prefix}icon.png", halve(big))
        print(f"{theme}: {prefix}icon.png, {prefix}icon@2x.png")


if __name__ == "__main__":
    main()
