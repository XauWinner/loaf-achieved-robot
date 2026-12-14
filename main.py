#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted kitchen robot hoists its first sourdough.

Stdlib-only procedural illustration (the grader sandbox guarantees no PIL):
a scanline rasterizer paints flat, cel-shaded shapes at 2x supersampling,
then box-downsamples to a 1024x1024 PNG written to /output/entry.png.
Fully deterministic: no clock, no network, no unseeded randomness.
"""
import math
import os
import struct
import zlib

SIZE = 1024            # final image edge (gate: at most 1024x1024)
SS = 2                 # supersampling factor for anti-aliased edges
W = SIZE * SS          # internal canvas edge
MAX_BYTES = 1_048_576  # gate: at most 1 MiB


def hx(code):
    """'#rrggbb' -> (r, g, b) tuple."""
    return (int(code[1:3], 16), int(code[3:5], 16), int(code[5:7], 16))


def mix(a, b, t):
    """Linear blend of two RGB tuples, t in [0, 1]."""
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """RGB canvas as a list of bytearray rows; shapes fill opaque spans."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.rows = [bytearray(w * 3) for _ in range(h)]
        self.lean = 0.0  # shear: top of the robot tips left vs the loaf

    def _tx(self, x, y):
        return x - (700 - y) * self.lean

    def span(self, y, x0, x1, color):
        """Fill one horizontal run [x0, x1) on row y with an opaque color."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w, x1)
        if x1 <= x0:
            return
        self.rows[y][x0 * 3:x1 * 3] = bytes(color) * (x1 - x0)

    def vgradient(self, top, bottom, y0=0, y1=None):
        """Vertical two-stop gradient over rows [y0, y1) in design units."""
        y1 = SIZE if y1 is None else y1
        for dy in range(y0, y1):
            t = (dy - y0) / max(1, (y1 - y0 - 1))
            row = bytes(mix(top, bottom, t)) * self.w
            for y in range(dy * SS, (dy + 1) * SS):
                self.rows[y][:] = row

    def ellipse(self, cx, cy, rx, ry, color):
        """Filled axis-aligned ellipse (design units)."""
        cx = self._tx(cx, cy)
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for y in range(int(cy - ry), int(cy + ry) + 1):
            d = (y + 0.5 - cy) / ry
            if abs(d) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - d * d)
            self.span(y, int(cx - half), int(cx + half), color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def polygon(self, pts, color):
        """Filled polygon via even-odd scanline crossings (design units)."""
        pts = [(self._tx(x, y) * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            yc = y + 0.5
            nodes = []
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                if (y0 <= yc < y1) or (y1 <= yc < y0):
                    nodes.append(x0 + (yc - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, int(nodes[i]), int(nodes[i + 1]), color)

    def rrect(self, x, y, w, h, r, color):
        """Filled rounded rectangle (design units)."""
        self.polygon([(x + r, y), (x + w - r, y), (x + w, y + r),
                      (x + w, y + h - r), (x + w - r, y + h), (x + r, y + h),
                      (x, y + h - r), (x, y + r)], color)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color)
        self.polygon([(x + r, y), (x + w - r, y), (x + w - r, y + h),
                      (x + r, y + h)], color)
        self.polygon([(x, y + r), (x + w, y + r), (x + w, y + h - r),
                      (x, y + h - r)], color)

    def capsule(self, x0, y0, x1, y1, r, color):
        """Thick line segment with round caps (design units)."""
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) / 3))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, color)

    def stroke(self, pts, r, color):
        """Polyline stroke through pts with round joints (design units)."""
        for i in range(len(pts) - 1):
            self.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                         r, color)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color):
        """Elliptical arc stroke, angles in degrees (design units)."""
        steps = max(4, int(abs(a1 - a0) / 6))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.stroke(pts, r, color)

    def blob(self, cx, cy, r, color, wobble=0.22, seed=0.0, squash=1.0):
        """Organic scalloped blob: polar radius modulated by fixed sines."""
        pts = []
        for i in range(48):
            a = 2 * math.pi * i / 48
            rad = r * (1 + wobble * math.sin(3 * a + seed)
                       + 0.6 * wobble * math.sin(5 * a + seed * 2.7))
            pts.append((cx + rad * math.cos(a),
                        cy + rad * squash * math.sin(a)))
        self.polygon(pts, color)

    def heart(self, cx, cy, s, color):
        """Small heart from the classic parametric curve (design units)."""
        pts = []
        for i in range(40):
            t = 2 * math.pi * i / 40
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * s / 16, cy - y * s / 16))
        self.polygon(pts, color)

    def downsample(self):
        """Box-average the 2x canvas to SIZE x SIZE raw RGB rows."""
        out = []
        for y in range(SIZE):
            top, bot = self.rows[2 * y], self.rows[2 * y + 1]
            row = bytearray(SIZE * 3)
            for x in range(SIZE):
                i, j = x * 6, x * 3
                row[j] = (top[i] + top[i + 3] + bot[i] + bot[i + 3]) >> 2
                row[j + 1] = (top[i + 1] + top[i + 4]
                              + bot[i + 1] + bot[i + 4]) >> 2
                row[j + 2] = (top[i + 2] + top[i + 5]
                              + bot[i + 2] + bot[i + 5]) >> 2
            out.append(bytes(row))
        return out


def encode_png(rows):
    """Encode raw RGB rows as a PNG byte string (filter 0, zlib level 9)."""
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def guard(png):
    """Enforce the sealed gate; raise ValueError on any violation."""
    if len(png) > MAX_BYTES:
        raise ValueError(f"PNG is {len(png)} bytes, over the 1 MiB gate")
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    width, height = struct.unpack(">II", png[16:24])
    if width > 1024 or height > 1024:
        raise ValueError(f"PNG is {width}x{height}, over the 1024 gate")
    return png
INK = hx("#5b3a29")        # soft brown outline
CREAM = hx("#fdf6ec")      # robot enamel
CREAM_SH = hx("#eeddc2")
TEAL = hx("#3fa7a0")       # robot body
TEAL_SH = hx("#2c7f79")
PANEL = hx("#33302e")      # face screen
AMBER = hx("#ffb63d")      # glowing eyes
GLOW = hx("#ffd97a")
CHEEK = hx("#ff9d8a")
TERRA = hx("#e2725b")      # terracotta accents
APRON = hx("#fff8ee")
APRON_SH = hx("#f0dfc6")
FLOUR = hx("#fffdf7")
FLOUR_SH = hx("#eee0ca")
CRUST = hx("#d98e3f")      # sourdough
CRUST_DK = hx("#b96f2a")
CRUST_LT = hx("#f2b95e")
SCORE = hx("#fff1d6")
WOOD = hx("#c99a63")
WOOD_DK = hx("#a97c4c")


def star(c, cx, cy, r, color):
    """Four-point sparkle."""
    pts = []
    for i in range(8):
        a = math.pi * i / 4
        rad = r if i % 2 == 0 else r * 0.32
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    c.polygon(pts, color)


def kitchen(c):
    """Warm, uncluttered kitchen: gradient wall, window, shelf, floor."""
    c.vgradient(hx("#f9e7c8"), hx("#efc08a"))
    c.ellipse(512, 480, 420, 440, hx("#fae7c2"))       # halo behind robot
    c.ellipse(512, 480, 368, 388, hx("#fcecc9"))
    c.ellipse(512, 480, 318, 338, hx("#fdf3da"))
    # Arched window, top left, with morning sun.
    c.rrect(64, 84, 216, 316, 96, hx("#a9714b"))
    c.rrect(82, 102, 180, 280, 82, hx("#ffe3a3"))
    c.circle(150, 185, 40, hx("#fff3c4"))
    c.polygon([(82, 300), (262, 240), (262, 382), (82, 382)], hx("#ffd98f"))
    c.capsule(172, 108, 172, 382, 7, hx("#a9714b"))
    c.capsule(84, 252, 260, 252, 7, hx("#a9714b"))
    c.rrect(52, 392, 240, 20, 9, hx("#b07a4f"))        # sill
    c.circle(120, 378, 17, TERRA)                      # tiny plant pot
    c.blob(120, 352, 24, hx("#7fae6d"), seed=1.3)
    # Shelf with three jars, top right.
    c.rrect(788, 308, 188, 16, 7, hx("#b07a4f"))
    for x, w, h, col in ((802, 42, 60, hx("#d9a05b")),
                         (854, 50, 78, hx("#c96f4a")),
                         (914, 44, 54, hx("#8fae94"))):
        c.rrect(x, 308 - h, w, h, 12, col)
        c.rrect(x + 6, 308 - h - 12, w - 12, 14, 6, hx("#8a5a3b"))
    c.rrect(788, 420, 188, 14, 7, hx("#b07a4f"))
    c.polygon([(812, 396), (876, 396), (864, 420), (824, 420)],
              hx("#8fae94"))                           # mixing bowl
    c.circle(932, 402, 18, TERRA)
    c.blob(932, 378, 20, hx("#7fae6d"), seed=2.2)
    # Wooden floor + rug.
    c.vgradient(hx("#d29a66"), hx("#b97847"), y0=868)
    for y in (896, 930, 968):
        c.capsule(0, y, 1024, y, 3, hx("#a5683c"))
    for x in (140, 420, 700, 940):
        c.capsule(x, 870, x - 60, 1024, 3, hx("#a5683c"))
    c.ellipse(512, 940, 345, 58, hx("#e8a37c"))
    c.ellipse(512, 940, 300, 46, hx("#efb48d"))
    c.ellipse(512, 918, 245, 34, hx("#d9a06b"))        # soft shadow


def props(c):
    """The lost fight: tipped flour bag, spill, footprints, rolling pin."""
    # Tipped flour bag, lower left, mouth spilling toward the robot.
    bag = [(66, 782), (204, 722), (306, 778), (318, 884), (132, 916),
           (60, 862)]
    c.polygon([(x, y + 6) for x, y in bag], INK)
    c.polygon(bag, hx("#e8d3ae"))
    c.polygon([(96, 798), (210, 750), (282, 788), (276, 830), (140, 852),
               (92, 834)], hx("#dec49a"))
    c.polygon([(66, 782), (140, 744), (198, 764), (140, 808), (76, 820)],
              hx("#d9bd93"))                           # folded-over sack top
    c.ellipse(304, 844, 36, 32, hx("#b98d5f"))         # open bag mouth
    c.ellipse(308, 848, 28, 22, FLOUR)
    c.capsule(118, 812, 244, 776, 10, hx("#c96f4a"))   # printed stripe
    c.ellipse(182, 862, 44, 28, hx("#f4e6c8"))         # sack label
    c.capsule(182, 882, 182, 850, 4, hx("#c96f4a"))    # wheat stalk
    for dy in (0, 10, 20):
        c.ellipse(169, 866 - dy, 10, 6, hx("#c96f4a"))  # grain pairs
        c.ellipse(195, 866 - dy, 10, 6, hx("#c96f4a"))
    c.blob(342, 898, 66, FLOUR_SH, seed=0.7, squash=0.4)
    c.blob(334, 890, 56, hx("#f7ecd9"), seed=2.9, squash=0.4)
    c.blob(215, 916, 42, hx("#f7ecd9"), seed=5.1, squash=0.38)
    for x, y, r in ((392, 922, 15), (438, 938, 13), (600, 940, 13),
                    (648, 924, 15)):                   # floury footprints
        c.ellipse(x, y, r, r * 0.55, FLOUR)
    # Rolling pin abandoned on the floor, lower right.
    c.capsule(772, 902, 918, 856, 17, INK)
    c.capsule(772, 902, 918, 856, 13, WOOD)
    c.capsule(738, 913, 776, 900, 8, WOOD_DK)
    c.capsule(914, 858, 952, 846, 8, WOOD_DK)
    c.blob(845, 866, 30, FLOUR, seed=3.3, squash=0.5)


def arms(c):
    """Skinny arms hoisting the board overhead, elbows out with effort."""
    for sx, ex, hx_, hy in ((368, 252, 302, 172), (656, 752, 700, 290)):
        c.capsule(sx, 668, ex, 470, 25, INK)
        c.capsule(sx, 668, ex, 470, 19, TEAL_SH)
        c.capsule(ex, 470, hx_, hy, 23, INK)
        c.capsule(ex, 470, hx_, hy, 17, TEAL)
        for fx, fy in ((ex + 16, 430), (ex + 24, 386)):  # flour on the arm
            c.circle(fx, fy, 7, FLOUR)
        c.circle(ex, 470, 24, TEAL_SH)                 # elbow joint
        c.circle(ex, 470, 10, GLOW)


def body(c):
    """Chibi teal body, flour-dusted apron, stubby legs and shoes."""
    for lx, lift in ((424, 0), (600, 14)):             # feet clear of apron
        c.capsule(lx, 838, lx, 896 - lift, 24, INK)
        c.capsule(lx, 838, lx, 896 - lift, 18, TEAL_SH)
        if lift:                                       # heel truly raised
            c.polygon([(lx - 44, 884), (lx + 30, 862), (lx + 46, 884),
                       (lx + 40, 910), (lx - 30, 916)], INK)
            c.polygon([(lx - 40, 884), (lx + 28, 866), (lx + 42, 884),
                       (lx + 36, 906), (lx - 28, 912)], TERRA)
        else:
            c.ellipse(lx, 908, 46, 20, INK)
            c.ellipse(lx, 904, 42, 17, TERRA)          # planted shoe
        c.blob(lx - 14, 894 - lift, 16, FLOUR, seed=lx, squash=0.55)
    c.ellipse(512, 728, 186, 176, INK)
    c.ellipse(512, 728, 179, 169, TEAL)
    c.ellipse(452, 648, 82, 96, hx("#47ada5"))       # enamel sheen
    c.circle(368, 668, 34, INK)                        # shoulder caps
    c.circle(656, 668, 34, INK)
    c.circle(368, 668, 28, TEAL)
    c.circle(656, 668, 28, TEAL)
    # Apron: straps, bib, skirt, pocket, stitched heart, flour smears.
    c.capsule(448, 618, 470, 668, 11, TERRA)
    c.capsule(576, 618, 554, 668, 11, TERRA)
    skirt = [(424, 656), (576, 656), (646, 868), (378, 868)]
    c.polygon([(x + (6 if x > 512 else -6), y + 5) for x, y in skirt], INK)
    c.polygon(skirt, APRON)
    c.polygon([(424, 656), (576, 656), (606, 742), (418, 742)], APRON_SH)
    c.polygon([(424, 656), (576, 656), (600, 720), (424, 720)], APRON)
    c.capsule(412, 742, 612, 742, 8, TERRA)            # waist tie
    c.rrect(464, 774, 96, 70, 14, hx("#d9bd93"))       # pocket
    c.rrect(472, 782, 80, 54, 10, APRON)
    for px in range(484, 544, 14):
        c.capsule(px, 790, px + 7, 790, 3, hx("#d9bd93"))  # stitching
    c.heart(512, 700, 21, TERRA)
    # Flour that reads on the cream apron: tan-shadowed smears + handprint.
    c.blob(456, 816, 34, hx("#d8c7a8"), seed=1.9, squash=0.7)
    c.blob(452, 810, 32, hx("#f7ecd9"), seed=1.9, squash=0.7)
    c.blob(444, 778, 24, hx("#fbf3e2"), seed=3.7, squash=0.5)
    c.blob(582, 842, 28, hx("#d8c7a8"), seed=4.4, squash=0.7)
    c.blob(578, 836, 26, hx("#f7ecd9"), seed=4.4, squash=0.7)
    c.blob(512, 862, 40, hx("#f7ecd9"), seed=0.3, squash=0.45)
    for sx, sy in ((396, 700), (640, 724), (618, 640)):  # dust on teal torso
        c.circle(sx, sy, 8, FLOUR)


def head(c):
    """Big enamel head, dark face panel, one proud squinting glowing eye."""
    c.circle(318, 472, 38, INK)                        # ear caps
    c.circle(706, 472, 38, INK)
    c.circle(318, 472, 31, TEAL)
    c.circle(706, 472, 31, TEAL)
    c.circle(318, 472, 13, GLOW)
    c.circle(706, 472, 13, GLOW)
    c.ellipse(512, 452, 204, 188, INK)
    c.ellipse(512, 452, 197, 181, CREAM)
    c.ellipse(430, 372, 120, 92, hx("#fffaf1"))        # sheen
    c.blob(540, 302, 62, FLOUR, seed=2.4, squash=0.4)   # flour on crown
    c.blob(386, 362, 32, FLOUR, seed=5.6, squash=0.8)     # flour on cheek side
    c.rrect(368, 364, 288, 204, 88, INK)
    c.rrect(375, 371, 274, 190, 82, PANEL)
    # Flour smears that read against the dark panel: brow, cheek, chin.
    c.blob(428, 400, 31, hx("#e8dcc8"), seed=3.8, squash=0.55)
    c.blob(428, 396, 28, hx("#f7ecd9"), seed=3.8, squash=0.55)
    c.blob(622, 480, 25, hx("#e8dcc8"), seed=1.2, squash=0.7)
    c.blob(622, 476, 22, hx("#f7ecd9"), seed=1.2, squash=0.7)
    c.blob(470, 554, 29, hx("#e8dcc8"), seed=5.4, squash=0.5)
    c.blob(470, 550, 26, hx("#f7ecd9"), seed=5.4, squash=0.5)
    # Left eye: big, round, hopeful, gazing up at the loaf.
    c.circle(452, 452, 40, hx("#8a5a2b"))
    c.circle(452, 452, 33, AMBER)
    c.circle(470, 432, 19, hx("#ffcf6e"))              # gaze up at the loaf
    c.circle(458, 422, 9, FLOUR)
    c.arc(452, 398, 34, 16, 200, 320, 6, GLOW)         # raised brow
    # Right eye: squinting crescent of pure pride.
    c.arc(578, 466, 34, 26, 185, 355, 13, hx("#8a5a2b"))
    c.arc(578, 466, 34, 26, 185, 355, 8, AMBER)
    c.arc(578, 414, 32, 14, 215, 330, 6, GLOW)
    # Rosy cheeks shining through the flour, open delighted mouth.
    c.ellipse(410, 516, 27, 15, CHEEK)
    c.ellipse(618, 516, 27, 15, CHEEK)
    c.blob(402, 504, 13, FLOUR, seed=1.1, squash=0.6)
    c.ellipse(514, 524, 30, 23, hx("#7a3b2e"))
    c.ellipse(514, 536, 18, 11, hx("#ff8f7d"))
    c.arc(514, 516, 26, 14, 15, 165, 5, FLOUR)         # floury upper lip
    # Irregular flour dust slapped on the crown: the bag fought back.
    c.blob(356, 322, 34, hx("#f3e7d2"), seed=0.9, squash=0.6)
    c.blob(330, 344, 22, hx("#fbf3e2"), seed=2.6, squash=0.55)


def loaf(c):
    """The punchline: lopsided sourdough sagging off a tilted board."""
    c.ellipse(566, 294, 132, 17, hx("#f0dcba"))        # loaf shadow on helm
    # Peel held high with clear air under it, tilted down to the right.
    board = [(188, 108), (812, 252), (822, 288), (198, 146)]
    c.polygon([(x, y + 7) for x, y in board], INK)
    c.polygon(board, WOOD)
    c.polygon([(188, 108), (812, 252), (817, 270), (193, 126)], hx("#dcb47e"))
    c.capsule(276, 134, 756, 248, 3, WOOD_DK)          # wood grain
    c.circle(226, 124, 9, WOOD_DK)                     # handle hole
    for hx_, hy in ((302, 166), (700, 284)):           # hands gripping board
        c.circle(hx_, hy, 29, INK)
        c.circle(hx_, hy, 23, CREAM)
        for fx in (-15, 0, 15):                        # finger bumps on top
            c.circle(hx_ + fx, hy - 26, 9, CREAM)
        c.blob(hx_, hy + 7, 14, FLOUR, seed=hx_, squash=0.7)
    # Boule slid right on the peel: oval dome, right third folding down.
    pts = [(412, 168), (406, 112), (448, 66), (526, 40), (612, 46),
           (682, 78), (734, 128), (762, 188), (766, 240), (740, 272),
           (712, 258), (700, 228), (636, 240), (548, 240), (466, 216),
           (430, 192)]
    c.polygon([(x, y + 8) for x, y in pts], INK)
    c.polygon(pts, CRUST)
    c.polygon([(430, 192), (466, 216), (548, 240), (636, 240), (700, 228),
               (712, 258), (652, 274), (540, 272), (452, 240),
               (418, 214)], CRUST_DK)
    c.blob(540, 104, 84, CRUST_LT, seed=1.4, squash=0.5)     # baked sheen
    c.blob(516, 72, 22, SCORE, seed=3.1, squash=0.38)        # flour dusting
    c.blob(632, 80, 16, SCORE, seed=5.9, squash=0.38)
    for sx, sy in ((464, 88), (562, 64), (682, 92), (606, 108)):
        c.circle(sx, sy, 6, SCORE)                           # flour speckles
    # Crescent score in the upper third, ear lifted on its upper lip.
    c.arc(556, 158, 104, 50, 202, 338, 12, CRUST_DK)
    c.arc(556, 152, 104, 50, 202, 338, 9, SCORE)
    c.arc(556, 140, 104, 50, 218, 322, 7, hx("#e8a34c"))
    # Stretch folds where the overhanging third folds down.
    c.stroke([(700, 196), (716, 232), (712, 258)], 6, CRUST_DK)
    c.stroke([(664, 188), (684, 224), (682, 250)], 6, CRUST_DK)
    # Steam S-curls: fresh from the oven, loved anyway.
    for sx in (500, 642):
        pts = [(sx + 11 * math.sin(i * 1.15), 52 - i * 6) for i in range(8)]
        c.stroke(pts, 5, hx("#fffaf0"))
    star(c, 252, 108, 16, GLOW)
    star(c, 868, 470, 13, hx("#f6cf8f"))


def render():
    c = Canvas(W, W)
    kitchen(c)
    props(c)
    c.lean = 0.11  # body counter-leans left against the sliding loaf
    arms(c)
    body(c)
    head(c)
    loaf(c)
    c.lean = 0.0
    # Flour dust settled on the shoulders, sealing the story.
    c.blob(352, 636, 24, FLOUR, seed=4.9, squash=0.55)
    c.blob(678, 628, 21, FLOUR, seed=1.6, squash=0.55)
    c.blob(512, 896, 34, FLOUR, seed=2.8, squash=0.35)
    return guard(encode_png(c.downsample()))


def main():
    png = render()
    out = "/output/entry.png"
    if not os.path.isdir("/output"):
        out = os.path.join(os.getcwd(), "entry.png")
    with open(out, "wb") as fh:
        fh.write(png)
    print(f"wrote {out}: {len(png)} bytes, {SIZE}x{SIZE}")


if __name__ == "__main__":
    main()
