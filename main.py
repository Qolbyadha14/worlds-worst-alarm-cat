#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat — one caption-free PNG.

A huge orange cat sleeps blissfully with one heavy paw draped over a
tiny twin-bell alarm clock, pinning it to the rug like a snooze button.
The clock throws its whole body into escaping — bells shaking, arms
pushing at the paw, squeezed eyes, screaming mouth, sweat flying —
and the cat does not stir. No text, no numerals, no letters anywhere.

Deterministic, stdlib only: a small scanline rasteriser renders the
scene at 2x supersample and a zlib PNG writer emits the result.
No network, no random, no clock, no model call.
"""

import math
import os
import struct
import sys
import zlib

W = H = 1024
SS = 2                      # supersample factor
SW, SH = W * SS, H * SS

INK = (43, 32, 54)          # dark outline
WALL_TOP = (29, 38, 74)
WALL_BOT = (74, 52, 96)
HALO = (250, 226, 170)
FLOOR = (92, 58, 74)
RUG = (38, 128, 128)
RUG_RING = (240, 178, 92)
CAT = (244, 140, 44)
CAT_DARK = (214, 102, 26)
CAT_CREAM = (255, 226, 182)
PINK = (244, 140, 156)
CLOCK_RED = (222, 58, 64)
CLOCK_DARK = (168, 36, 48)
FACE = (255, 248, 230)
GOLD = (250, 190, 60)
SWEAT = (110, 200, 240)
WHITE = (255, 255, 255)


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SH * 3)

    def span(self, y, x0, x1, colour):
        if y < 0 or y >= SH:
            return
        x0 = max(0, int(x0))
        x1 = min(SW - 1, int(x1))
        if x1 < x0:
            return
        row = y * SW * 3
        self.px[row + x0 * 3:row + (x1 + 1) * 3] = bytes(colour) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, colour):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x * SS, (x + w) * SS - 1, colour)

    def ellipse(self, cx, cy, rx, ry, colour, rot=0.0):
        """Filled ellipse, optionally rotated (radians)."""
        reach = max(rx, ry)
        cosr, sinr = math.cos(rot), math.sin(rot)
        for yy in range(int((cy - reach) * SS), int((cy + reach) * SS) + 1):
            dy = yy / SS - cy
            # Solve ((x cos + dy sin)/rx)^2 + ((-x sin + dy cos)/ry)^2 = 1
            a = (cosr / rx) ** 2 + (sinr / ry) ** 2
            b = 2 * dy * (cosr * sinr / rx ** 2 - sinr * cosr / ry ** 2)
            c = (dy * sinr / rx) ** 2 + (dy * cosr / ry) ** 2 - 1
            disc = b * b - 4 * a * c
            if disc < 0:
                continue
            root = math.sqrt(disc)
            self.span(yy, (cx + (-b - root) / (2 * a)) * SS,
                      (cx + (-b + root) / (2 * a)) * SS, colour)

    def polygon(self, points, colour):
        ys = [p[1] for p in points]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for i, (x1, y1) in enumerate(points):
                x2, y2 = points[(i + 1) % len(points)]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(yy, nodes[i] * SS, nodes[i + 1] * SS, colour)

    def capsule(self, x1, y1, x2, y2, radius, colour):
        """Thick round-capped line segment."""
        lo_x, hi_x = min(x1, x2) - radius, max(x1, x2) + radius
        lo_y, hi_y = min(y1, y2) - radius, max(y1, y2) + radius
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for yy in range(int(lo_y * SS), int(hi_y * SS) + 1):
            y = yy / SS
            # x-extent of the capsule on this row, via sampling the
            # distance field at the row's closest approach is messy;
            # scan the row span directly (rows are short).
            run_start = None
            for xx in range(int(lo_x * SS), int(hi_x * SS) + 1):
                x = xx / SS
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length2))
                dist2 = (x - (x1 + t * dx)) ** 2 + (y - (y1 + t * dy)) ** 2
                inside = dist2 <= radius * radius
                if inside and run_start is None:
                    run_start = xx
                elif not inside and run_start is not None:
                    self.span(yy, run_start, xx - 1, colour)
                    run_start = None
            if run_start is not None:
                self.span(yy, run_start, int(hi_x * SS), colour)

    def arc(self, cx, cy, radius, start_deg, end_deg, width, colour):
        """Stroked circular arc (degrees, 0 = east, clockwise)."""
        reach = radius + width
        for yy in range(int((cy - reach) * SS), int((cy + reach) * SS) + 1):
            y = yy / SS
            run_start = None
            for xx in range(int((cx - reach) * SS), int((cx + reach) * SS) + 1):
                x = xx / SS
                dist = math.hypot(x - cx, y - cy)
                ang = math.degrees(math.atan2(y - cy, x - cx)) % 360
                lo, hi = start_deg % 360, end_deg % 360
                in_ang = lo <= ang <= hi if lo <= hi else (ang >= lo or ang <= hi)
                inside = in_ang and abs(dist - radius) <= width / 2
                if inside and run_start is None:
                    run_start = xx
                elif not inside and run_start is not None:
                    self.span(yy, run_start, xx - 1, colour)
                    run_start = None
            if run_start is not None:
                self.span(yy, run_start, int((cx + reach) * SS), colour)

    def outlined_ellipse(self, cx, cy, rx, ry, colour, rot=0.0, outline=9):
        self.ellipse(cx, cy, rx + outline, ry + outline, INK, rot)
        self.ellipse(cx, cy, rx, ry, colour, rot)

    def outlined_capsule(self, x1, y1, x2, y2, radius, colour, outline=8):
        self.capsule(x1, y1, x2, y2, radius + outline, INK)
        self.capsule(x1, y1, x2, y2, radius, colour)


def draw_scene(c):
    # Night wall: smooth vertical gradient in bands.
    bands = 48
    for i in range(bands):
        t = i / (bands - 1)
        colour = tuple(round(WALL_TOP[k] + (WALL_BOT[k] - WALL_TOP[k]) * t)
                       for k in range(3))
        c.rect(0, i * 820 / bands, W, 820 / bands + 1, colour)
    # Pale halo disc behind the cat: one simple focal backdrop.
    c.ellipse(610, 470, 395, 395, HALO)
    c.ellipse(610, 470, 355, 355, (252, 236, 196))
    # Floor and round rug.
    c.rect(0, 820, W, H - 820, FLOOR)
    c.ellipse(540, 880, 475, 125, INK)
    c.ellipse(540, 875, 465, 118, RUG)
    c.ellipse(540, 875, 380, 88, RUG_RING)
    c.ellipse(540, 875, 355, 78, RUG)

    # Tail curling round the front, striped, tip tucked by the hind paw.
    tail_pts = [(905, 640), (945, 740), (905, 830), (800, 885), (690, 895)]
    for (x1, y1), (x2, y2) in zip(tail_pts, tail_pts[1:]):
        c.outlined_capsule(x1, y1, x2, y2, 40, CAT)
    for x, y in [(930, 700), (920, 790), (855, 855), (755, 888)]:
        c.capsule(x - 18, y - 26, x + 18, y + 26, 11, CAT_DARK)

    # The cat: one huge body filling the right two-thirds of the frame.
    c.outlined_ellipse(645, 615, 368, 262, CAT, rot=-0.10, outline=10)
    c.ellipse(665, 690, 248, 162, CAT_CREAM, rot=-0.08)          # belly
    for x, y, tilt in [(560, 385, -0.5), (660, 360, -0.25),
                       (765, 375, 0.0), (855, 425, 0.35)]:       # back stripes
        c.capsule(x, y, x + 34 * math.sin(tilt), y + 74, 13, CAT_DARK)
    # Hind paw flopped out front, pink toe beans up.
    c.outlined_ellipse(825, 805, 112, 62, CAT, rot=-0.18)
    for x, y in [(770, 790), (820, 778), (868, 788)]:
        c.ellipse(x, y, 17, 13, PINK, rot=-0.18)
    c.ellipse(822, 822, 30, 20, PINK, rot=-0.18)

    # Head: ears first, then the big round face.
    for ear, inner in [([(268, 330), (300, 168), (408, 262)],
                        [(300, 300), (318, 212), (378, 262)]),
                       ([(452, 258), (562, 160), (580, 332)],
                        [(478, 260), (545, 206), (552, 302)])]:
        cx = sum(p[0] for p in ear) / 3
        cy = sum(p[1] for p in ear) / 3
        big = [(cx + (x - cx) * 1.13, cy + (y - cy) * 1.13) for x, y in ear]
        c.polygon(big, INK)
        c.polygon(ear, CAT)
        c.polygon(inner, PINK)
    c.outlined_ellipse(425, 405, 188, 178, CAT, outline=10)
    for x in (375, 425, 475):                                    # forehead stripes
        c.capsule(x, 238, x, 292, 11, CAT_DARK)
    c.ellipse(425, 478, 108, 72, CAT_CREAM)                      # muzzle
    c.ellipse(300, 455, 34, 20, PINK, rot=0.2)                   # blush
    c.ellipse(552, 455, 34, 20, PINK, rot=-0.2)
    # Blissfully closed happy eyes: two contented arcs.
    c.arc(348, 392, 40, 15, 165, 12, INK)
    c.arc(502, 392, 40, 15, 165, 12, INK)
    c.polygon([(404, 440), (446, 440), (425, 466)], PINK)        # nose
    c.arc(403, 466, 23, 10, 150, 8, INK)                         # mouth
    c.arc(448, 466, 23, 30, 170, 8, INK)
    for x1, y1, x2, y2 in [(318, 462, 228, 440), (318, 486, 232, 492),
                           (532, 462, 622, 440), (532, 486, 618, 492)]:
        c.capsule(x1, y1, x2, y2, 5, WHITE)                      # whiskers

    # The tiny alarm clock, pinned at bottom-left. Twin bells, dot
    # ticks and hands only — no numerals, no letters.
    for x, y in [(172, 948), (318, 948)]:                        # legs
        c.capsule(x, 920, x + (16 if x > 245 else -16), 974, 14, INK)
    c.capsule(245, 716, 245, 680, 10, INK)                       # hammer stem
    c.ellipse(245, 670, 19, 19, CLOCK_RED)
    c.outlined_ellipse(245, 838, 126, 126, CLOCK_RED, outline=11)
    c.ellipse(245, 838, 102, 102, FACE)
    for k in range(12):                                          # dot ticks
        ang = math.radians(k * 30)
        c.ellipse(245 + 86 * math.sin(ang), 838 - 86 * math.cos(ang),
                  7, 7, CLOCK_DARK)
    c.capsule(245, 838, 204, 788, 9, INK)                        # hands
    c.capsule(245, 838, 292, 794, 9, INK)
    c.ellipse(245, 838, 12, 12, CLOCK_RED)
    # Squeezed-shut eyes and a wide screaming mouth on the clock face.
    c.capsule(176, 866, 206, 882, 9, INK)
    c.capsule(206, 882, 176, 898, 9, INK)
    c.capsule(314, 866, 284, 882, 9, INK)
    c.capsule(284, 882, 314, 898, 9, INK)
    c.ellipse(245, 918, 27, 19, (120, 30, 40))
    c.ellipse(245, 926, 17, 10, PINK)
    # The heavy forepaw draped over the top of the clock, pinning it
    # down. The leg bends at the elbow so it reads as a leg, not a log.
    c.outlined_capsule(645, 682, 505, 716, 58, CAT)
    c.outlined_capsule(505, 716, 372, 738, 54, CAT)
    for x, y in [(560, 694), (452, 724)]:
        c.capsule(x, y - 30, x + 14, y + 30, 11, CAT_DARK)
    c.outlined_ellipse(298, 722, 100, 50, CAT, rot=0.08)
    for x in (248, 300, 350):                                    # toe lines
        c.capsule(x, 748, x - 6, 772, 6, CAT_DARK)

    # Twin bells drawn over the paw's edges so both read clearly,
    # shaking free either side while the clock body stays pinned.
    c.outlined_ellipse(122, 694, 60, 42, GOLD, rot=-0.6)
    c.outlined_ellipse(372, 688, 60, 42, GOLD, rot=0.6)

    # Clock arms fighting back: one flailing, one shoving at the paw.
    c.outlined_capsule(132, 856, 66, 788, 13, CLOCK_RED, outline=6)
    c.ellipse(60, 778, 21, 21, FACE)
    c.outlined_capsule(352, 850, 418, 782, 13, CLOCK_RED, outline=6)
    c.ellipse(426, 774, 23, 19, FACE, rot=0.5)
    # Bells shaking: gold motion arcs; sweat drops flying off.
    c.arc(122, 694, 86, 150, 285, 10, GOLD)
    c.arc(122, 694, 112, 165, 270, 10, GOLD)
    c.arc(372, 688, 86, 255, 30, 10, GOLD)
    c.arc(372, 688, 112, 262, 18, 10, GOLD)
    for x, y, s in [(84, 622, 19), (196, 596, 15), (398, 606, 17),
                    (52, 896, 14)]:
        c.polygon([(x, y - s * 1.5), (x - s * 0.75, y + s * 0.6),
                   (x + s * 0.75, y + s * 0.6)], SWEAT)
        c.ellipse(x, y + s * 0.55, s * 0.78, s * 0.78, SWEAT)

    # Snore bubbles drifting from the cat's nose — sleep, wordlessly.
    for x, y, r in [(262, 512, 11), (192, 472, 18), (124, 410, 27),
                    (72, 330, 38)]:
        c.outlined_ellipse(x, y, r, r, (205, 232, 252), outline=5)
        c.ellipse(x - r * 0.35, y - r * 0.35, r * 0.28, r * 0.28, WHITE)


def downsample(canvas):
    """Average each 2x2 supersampled block into one output pixel."""
    src, out = canvas.px, bytearray(W * H * 3)
    stride = SW * 3
    for y in range(H):
        top = (2 * y) * stride
        bot = top + stride
        dst = y * W * 3
        for x in range(W):
            i = 6 * x
            j = dst + 3 * x
            out[j] = (src[top + i] + src[top + i + 3]
                      + src[bot + i] + src[bot + i + 3] + 2) // 4
            out[j + 1] = (src[top + i + 1] + src[top + i + 4]
                          + src[bot + i + 1] + src[bot + i + 4] + 2) // 4
            out[j + 2] = (src[top + i + 2] + src[top + i + 5]
                          + src[bot + i + 2] + src[bot + i + 5] + 2) // 4
    return out


def write_png(path, pixels):
    def chunk(kind, data):
        body = kind + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    raw = bytearray()
    for y in range(H):
        raw.append(0)                       # filter: none
        raw += pixels[y * W * 3:(y + 1) * W * 3]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def main(argv):
    if len(argv) > 1:
        path = argv[1]
    else:
        out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "entry.png")
    canvas = Canvas()
    draw_scene(canvas)
    write_png(path, downsample(canvas))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
