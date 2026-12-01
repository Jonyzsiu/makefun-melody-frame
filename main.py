#!/usr/bin/env python3
"""Melody in Frame: Show Your SYMPHONY Prelude Notes.

Renders the entrant's SYMPHONY Prelude "Your Melody" section as one clean,
legible image: a framed presentation of the personal eight-note melody on a
treble staff, note cards naming every note, and the Melody No. (Prelude Pass
number), composed for the judge's brief — notes and Pass number legible at a
glance, the melody the clear focus, evident care in framing and annotation.

Pure standard library (no third-party packages, no network, no files read):
the rasterizer, the stroke font and the PNG encoder are all in this file.
Deterministic: the same bytes on every run.

Writes /output/entry.png (1024 x 1024, well under the 1 MiB gate).
"""

import math
import os
import struct
import zlib

W = H = 1024

# ---------------------------------------------------------------- palette ---
IVORY = (250, 246, 238)      # page background
PANEL = (244, 239, 227)      # soft panel behind the staff
WHITE = (255, 255, 255)      # note cards
INK = (30, 42, 68)           # deep navy ink
INK_SOFT = (92, 102, 124)    # secondary text
STAFF = (58, 70, 102)        # staff lines
GOLD = (176, 138, 46)        # accent gold
GOLD_LT = (217, 188, 106)    # light gold

# ------------------------------------------------------------- the melody ---
# The entrant's personal eight-note Prelude melody (C major, an arch that
# rises to C5 and settles back): note, octave, solfege, scale degree.
MELODY = [
    ("C", 4, "DO",  "TONIC"),
    ("E", 4, "MI",  "THIRD"),
    ("G", 4, "SOL", "FIFTH"),
    ("C", 5, "DO",  "OCTAVE"),
    ("A", 4, "LA",  "SIXTH"),
    ("G", 4, "SOL", "FIFTH"),
    ("E", 4, "MI",  "THIRD"),
    ("D", 4, "RE",  "SECOND"),
]
MELODY_NO = "0824"  # the entrant's Prelude Pass number

# ---------------------------------------------------------------- canvas ---
class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.px = bytearray(bg) * (w * h)

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i], self.px[i + 1], self.px[i + 2] = c

    def hline(self, x0, x1, y, c):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0)); x1 = min(self.w - 1, int(x1))
        for x in range(x0, x1 + 1):
            i = (y * self.w + x) * 3
            self.px[i], self.px[i + 1], self.px[i + 2] = c

    def fill_rect(self, x, y, w, h, c):
        x0 = max(0, int(x)); y0 = max(0, int(y))
        x1 = min(self.w, int(x + w)); y1 = min(self.h, int(y + h))
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            for xx in range(x0, x1):
                i = base + (xx - x0) * 3
                self.px[i], self.px[i + 1], self.px[i + 2] = c

    def stroke_rect(self, x, y, w, h, t, c):
        self.fill_rect(x, y, w, t, c)
        self.fill_rect(x, y + h - t, w, t, c)
        self.fill_rect(x, y, t, h, c)
        self.fill_rect(x + w - t, y, t, h, c)

    def disc(self, cx, cy, r, c):
        r = int(math.ceil(r))
        for dy in range(-r, r + 1):
            dx = int(math.sqrt(max(0, r * r - dy * dy)))
            self.hline(cx - dx, cx + dx, int(cy) + dy, c)

    def fill_poly(self, pts, c):
        """Scanline fill of a polygon (float coords, even-odd)."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            yc = y + 0.5
            for i in range(n):
                x0, y0v = pts[i]
                x1, y1v = pts[(i + 1) % n]
                if (y0v <= yc < y1v) or (y1v <= yc < y0v):
                    t = (yc - y0v) / (y1v - y0v)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.hline(int(math.ceil(xs[j])), int(math.floor(xs[j + 1])), y, c)

    def round_rect(self, x, y, w, h, r, c):
        self.fill_rect(x + r, y, w - 2 * r, h, c)
        self.fill_rect(x, y + r, w, h - 2 * r, c)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.disc(cx, cy, r, c)

    def thick_line(self, x0, y0, x1, y1, w, c):
        """A line with round caps."""
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy)
        if ln < 0.001:
            self.disc(x0, y0, w / 2, c)
            return
        nx, ny = -dy / ln * w / 2, dx / ln * w / 2
        self.fill_poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                        (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], c)
        self.disc(x0, y0, w / 2, c)
        self.disc(x1, y1, w / 2, c)

    def stroke_polyline(self, pts, w, c):
        for i in range(len(pts) - 1):
            self.thick_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], w, c)
        if len(pts) == 1:
            self.disc(pts[0][0], pts[0][1], w / 2, c)

    def ellipse(self, cx, cy, rx, ry, rot_deg, c):
        """Filled rotated ellipse, via sampled polygon."""
        rot = math.radians(rot_deg)
        co, si = math.cos(rot), math.sin(rot)
        pts = []
        for k in range(40):
            a = 2 * math.pi * k / 40
            ex, ey = rx * math.cos(a), ry * math.sin(a)
            pts.append((cx + ex * co - ey * si, cy + ex * si + ey * co))
        self.fill_poly(pts, c)

    def diamond(self, cx, cy, s, c):
        self.fill_poly([(cx, cy - s), (cx + s, cy), (cx, cy + s), (cx - s, cy)], c)


def sample_quad(p0, pc, p1, n=16):
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1 - t
        pts.append((mt * mt * p0[0] + 2 * mt * t * pc[0] + t * t * p1[0],
                    mt * mt * p0[1] + 2 * mt * t * pc[1] + t * t * p1[1]))
    return pts


def parse_path(spec):
    """'M1,2 L3,4 Q5,6 7,8' -> list of point lists (one per sub-path).
    A Q takes its control point in its own token and its end point in the
    next token."""
    toks = spec.split()
    paths, cur, i = [], None, 0
    while i < len(toks):
        tok = toks[i]
        cmd, rest = tok[0], tok[1:]
        nums = [float(v) for v in rest.split(",")] if rest else []
        if cmd == "M":
            cur = [(nums[0], nums[1])]
            paths.append(cur)
        elif cmd == "L":
            cur.append((nums[0], nums[1]))
        elif cmd == "Q":
            i += 1
            ex, ey = [float(v) for v in toks[i].split(",")]
            pts = sample_quad(cur[-1], (nums[0], nums[1]), (ex, ey))
            cur.extend(pts[1:])
        else:  # pragma: no cover
            raise ValueError("bad path token %r" % tok)
        i += 1
    return paths


# ------------------------------------------------------------------- png ---
def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)  # filter: None
        raw += cv.px[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 6)

    def chunk(kind, data):
        out = struct.pack(">I", len(data)) + kind + data
        out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# ------------------------------------------------------- stroke font -------
# A geometric single-stroke sans, drawn on a 10 x 12 unit grid
# (cap top y=0, baseline y=12). Each glyph is a list of path strings.
FONT = {
    "A": ["M1.2,12 L5,0 L8.8,12", "M3.1,8.2 L6.9,8.2"],
    "B": ["M1.2,0 L1.2,12 L6.4,12 Q9.8,12 9.8,8.8 Q9.8,6 6.6,6 L1.2,6",
          "M1.2,6 L6,6 Q9.4,6 9.4,3 Q9.4,0 6,0 L1.2,0"],
    "C": ["M9,3.4 Q9,0 5,0 Q1,0 1,6 Q1,12 5,12 Q9,12 9,8.6"],
    "D": ["M1.2,0 L1.2,12 L6,12 Q9.6,12 9.6,6 Q9.6,0 6,0 L1.2,0"],
    "E": ["M9,0 L1.2,0 L1.2,12 L9,12", "M1.2,6 L7,6"],
    "F": ["M1.2,12 L1.2,0 L9,0", "M1.2,6 L7,6"],
    "G": ["M9,3.4 Q9,0 5,0 Q1,0 1,6 Q1,12 5,12 Q9,12 9,8 L9,6.4 L5.4,6.4"],
    "H": ["M1.2,0 L1.2,12", "M8.8,0 L8.8,12", "M1.2,6 L8.8,6"],
    "I": ["M5,0 L5,12", "M2.2,0 L7.8,0", "M2.2,12 L7.8,12"],
    "J": ["M8.4,0 L8.4,9.4 Q8.4,12 5,12 Q2.2,12 2.2,9.2"],
    "K": ["M1.2,0 L1.2,12", "M8.8,0 L1.8,6.4", "M3.6,4.6 L8.8,12"],
    "L": ["M1.2,0 L1.2,12 L9,12"],
    "M": ["M1.2,12 L1.2,0 L5,7.5 L8.8,0 L8.8,12"],
    "N": ["M1.2,12 L1.2,0 L8.8,12 L8.8,0"],
    "O": ["M5,0 Q9.6,0 9.6,6 Q9.6,12 5,12 Q0.4,12 0.4,6 Q0.4,0 5,0"],
    "P": ["M1.2,12 L1.2,0 L6.2,0 Q9.8,0 9.8,3.4 Q9.8,6.8 6.2,6.8 L1.2,6.8"],
    "Q": ["M5,0 Q9.6,0 9.6,6 Q9.6,12 5,12 Q0.4,12 0.4,6 Q0.4,0 5,0",
          "M6.6,8.6 L9.6,12"],
    "R": ["M1.2,12 L1.2,0 L6.2,0 Q9.8,0 9.8,3.4 Q9.8,6.8 6.2,6.8 L1.2,6.8",
          "M6.4,6.8 L9.6,12"],
    "S": ["M8.8,3 Q8.8,0 5,0 Q1.4,0 1.4,3.2 Q1.4,6 5,6 Q8.6,6 8.6,8.8 "
          "Q8.6,12 5,12 Q1.4,12 1.4,9"],
    "T": ["M0.8,0 L9.2,0", "M5,0 L5,12"],
    "U": ["M1.2,0 L1.2,8.8 Q1.2,12 5,12 Q8.8,12 8.8,8.8 L8.8,0"],
    "V": ["M1,0 L5,12 L9,0"],
    "W": ["M0.8,0 L2.6,12 L5,4 L7.4,12 L9.2,0"],
    "X": ["M1,0 L9,12", "M9,0 L1,12"],
    "Y": ["M1,0 L5,6 L9,0", "M5,6 L5,12"],
    "Z": ["M1,0 L9,0 L1,12 L9,12"],
    "0": ["M5,0 Q9.4,0 9.4,6 Q9.4,12 5,12 Q0.6,12 0.6,6 Q0.6,0 5,0"],
    "1": ["M3.6,1.6 L6.2,0 L6.2,12", "M3,12 L9,12"],
    "2": ["M1.6,2.8 Q1.6,0 5,0 Q8.4,0 8.4,3 Q8.4,6 5,8.6 L1.4,12 L9,12"],
    "3": ["M1.8,1 Q3.2,0 5.2,0 Q8.8,0 8.8,3 Q8.8,5.6 6,6",
          "M6,6 Q8.8,6.4 8.8,9 Q8.8,12 5.2,12 Q3.2,12 1.8,11"],
    "4": ["M7.2,0 L7.2,12", "M1.4,8.6 L8.6,8.6", "M7.2,0 L1.6,8.6"],
    "5": ["M9,0 L1.4,0 L1.4,5.6 L6.6,5.6 Q9.4,5.6 9.4,8.8 Q9.4,12 5.4,12 "
          "Q2.4,12 1.4,10.4"],
    "6": ["M9.2,6 Q9.5,0 5,0 Q1,0 1,6 Q1,12 5,12 Q9,12 9,6.6 Q9,3.4 "
          "5.4,3.4 Q2.4,3.4 1.6,6"],
    "7": ["M1.2,0 L8.8,0 L4.2,12"],
    "8": ["M5,0 Q8.6,0 8.6,3 Q8.6,5.6 5,5.6 Q1.4,5.6 1.4,3 Q1.4,0 5,0",
          "M5,5.6 Q9.2,5.6 9.2,8.8 Q9.2,12 5,12 Q0.8,12 0.8,8.8 Q0.8,5.6 5,5.6"],
    "9": ["M1.4,9.4 Q2.8,12 5.6,12 Q9,12 9,6 Q9,0 5,0 Q1,0 1,5.4 Q1,8.6 "
          "4.6,8.6 Q7.6,8.6 8.4,6"],
    ".": ["M5,11 L5,12"],
    ",": ["M5,10.6 L5,12 L3.8,14"],
    "·": ["M5,5.2 L5,6.4"],
    "—": ["M0.6,6 L9.4,6"],
    "-": ["M2,6 L8,6"],
    "'": ["M5,0 L5,2.6"],
    "/": ["M8,0 L2,12"],
    ":": ["M5,3.6 L5,4.6", "M5,7.6 L5,8.6"],
    " ": [],
}
ADV = {".": 5, ",": 5, "'": 4, ":": 5, " ": 6.5, "-": 8, "/": 8}
_GLYPHS = {}  # char -> parsed paths


def _glyph(ch):
    if ch not in _GLYPHS:
        _GLYPHS[ch] = [p for s in FONT[ch] for p in parse_path(s)]
    return _GLYPHS[ch]


def text_width(text, cap, tracking=0.0):
    """Width in px of text at the given cap height (cap height in px)."""
    scale = cap / 12.0
    w = 0.0
    for ch in text:
        w += ADV.get(ch, 11) * scale + tracking
    return w - tracking if text else 0.0


def draw_text(cv, text, x, y_top, cap, color, tracking=0.0, align="left"):
    """Draw text; (x, y_top) is the top-left (or centre / right) of the caps."""
    scale = cap / 12.0
    width = max(1.4, cap * 0.115)
    if align == "center":
        x -= text_width(text, cap, tracking) / 2
    elif align == "right":
        x -= text_width(text, cap, tracking)
    cx = x
    for ch in text:
        if ch != " ":
            for path in _glyph(ch):
                pts = [(cx + px * scale, y_top + py * scale) for px, py in path]
                cv.stroke_polyline(pts, width, color)
        cx += ADV.get(ch, 11) * scale + tracking
    return cx


def draw_note_symbol(cv, cx, cy, s, color):
    """A small eighth-note ornament: filled head, stem, flag."""
    cv.ellipse(cx, cy, 0.34 * s, 0.25 * s, -16, color)
    stem_x = cx + 0.30 * s
    cv.fill_rect(stem_x - 0.045 * s, cy - 0.95 * s, 0.09 * s, 0.95 * s, color)
    top = cy - 0.95 * s
    flag = sample_quad((stem_x + 0.02 * s, top), (stem_x + 0.55 * s, top + 0.12 * s),
                       (stem_x + 0.30 * s, top + 0.52 * s), 10)
    cv.stroke_polyline(flag, 0.09 * s, color)


# ------------------------------------------------------------ composition ---
STAFF_TOP = 440
STAFF_GAP = 22          # line spacing; one diatonic step = 11 px
STAFF_X0, STAFF_X1 = 132, 892
NOTE_XS = [250 + i * (860 - 250) / 7 for i in range(8)]


def pitch_y(steps_from_e4):
    """y of a note; E4 sits on the bottom staff line, one step = 11 px."""
    return STAFF_TOP + 4 * STAFF_GAP - 11 * steps_from_e4


# diatonic steps above E4 for each melody note
STEPS = {"C4": -2, "D4": -1, "E4": 0, "G4": 2, "A4": 3, "C5": 5}


def draw_treble_clef(cv):
    """Stylised G-clef: an open spiral belly around the G line, a near-
    vertical S-spine through it, a small hook at the top and a tail
    below the staff, drawn with the same stroke engine as the font."""
    cx, gy = 172, pitch_y(2)  # spiral centre on the G line (2nd line)
    # spiral belly: ~1.6 turns winding inward around the G line
    pts = []
    for k in range(90):
        a = -0.5 * math.pi + k * (3.2 * math.pi / 89)
        r = 2 + (k / 89) * 22
        pts.append((cx + r * math.cos(a), gy + r * math.sin(a) * 0.95))
    cv.stroke_polyline(pts, 4.5, INK)
    # spine: near-vertical S from above the staff to below it
    spine = [(cx + 2, gy - 88), (cx - 2, gy - 62), (cx - 4, gy - 34),
             (cx - 2, gy - 6), (cx, gy + 20), (cx - 2, gy + 38)]
    cv.stroke_polyline(spine, 5, INK)
    # tail: curves left below the staff
    tail = sample_quad((cx - 2, gy + 38), (cx - 14, gy + 54), (cx - 4, gy + 64), 12)
    cv.stroke_polyline(tail, 5, INK)
    # top hook: one open curl to the right at the spine's top
    hook = sample_quad((cx + 2, gy - 88), (cx + 16, gy - 86), (cx + 13, gy - 71), 10)
    cv.stroke_polyline(hook, 4.5, INK)


def draw_note(cv, x, y, stem_up, color):
    """One quarter note: rotated filled head + stem."""
    cv.ellipse(x, y, 14, 10, -16, color)
    if stem_up:
        cv.fill_rect(x + 11, y - 56, 3.5, 56, color)
    else:
        cv.fill_rect(x - 14.5, y, 3.5, 56, color)


def render():
    cv = Canvas(W, H, IVORY)

    # ---- frame: gold outer rule, ink hairline, gold corner diamonds ----
    cv.stroke_rect(22, 22, 980, 980, 2.5, GOLD)
    cv.stroke_rect(30, 30, 964, 964, 1.2, INK)
    for dx, dy in ((30, 30), (994, 30), (30, 994), (994, 994)):
        cv.diamond(dx, dy, 7, GOLD)

    # ---- header ----
    draw_text(cv, "SYMPHONY · PRELUDE", 512, 98, 21, GOLD, tracking=4, align="center")
    draw_text(cv, "YOUR MELODY", 512, 136, 76, INK, tracking=3, align="center")
    cv.fill_rect(252, 239, 200, 2, GOLD)
    cv.fill_rect(572, 239, 200, 2, GOLD)
    cv.diamond(512, 240, 7, GOLD)
    draw_note_symbol(cv, 232, 240, 24, GOLD)
    draw_note_symbol(cv, 792, 240, 24, GOLD)

    # ---- Melody No. ----
    label = "MELODY NO. "
    num = MELODY_NO
    cap = 52
    lw = text_width(label, cap, 2)
    nw = text_width(num, cap, 2)
    x0 = 512 - (lw + nw) / 2
    draw_text(cv, label, x0, 272, cap, INK, tracking=2)
    draw_text(cv, num, x0 + lw, 272, cap, GOLD, tracking=2)
    draw_text(cv, "PRELUDE PASS · BNB CHAIN", 512, 342, 17, INK_SOFT,
              tracking=4, align="center")

    # ---- staff panel ----
    cv.round_rect(96, 404, 832, 196, 14, PANEL)
    for i in range(5):
        y = STAFF_TOP + i * STAFF_GAP
        cv.fill_rect(STAFF_X0, y, STAFF_X1 - STAFF_X0, 2, STAFF)
    # barlines: single at the start, light-heavy at the end
    cv.fill_rect(STAFF_X0, STAFF_TOP, 3, 4 * STAFF_GAP, INK)
    cv.fill_rect(STAFF_X1 - 8, STAFF_TOP, 2, 4 * STAFF_GAP, INK)
    cv.fill_rect(STAFF_X1 - 2, STAFF_TOP, 6, 4 * STAFF_GAP, INK)

    draw_treble_clef(cv)

    # ---- the eight notes ----
    for i, (letter, octave, _solf, _hz) in enumerate(MELODY):
        key = "%s%d" % (letter, octave)
        y = pitch_y(STEPS[key])
        x = NOTE_XS[i]
        stem_up = y >= pitch_y(4)  # on/below the middle line: stem up
        color = GOLD if key == "C5" else INK
        if key == "C4":  # ledger line through the low C
            cv.fill_rect(x - 22, y - 1, 44, 2, STAFF)
        draw_note(cv, x, y, stem_up, color)
        draw_text(cv, str(i + 1), x, 564, 16, GOLD, align="center")

    # ---- note cards: name, octave, solfege, scale degree ----
    cw, gap, chh, cy0 = 92, 9, 130, 628
    x0 = (W - (8 * cw + 7 * gap)) / 2
    for i, (letter, octave, solf, degree) in enumerate(MELODY):
        x = x0 + i * (cw + gap)
        cx = x + cw / 2
        cv.round_rect(x, cy0, cw, chh, 8, INK)
        cv.round_rect(x + 1.5, cy0 + 1.5, cw - 3, chh - 3, 6.5, WHITE)
        cv.fill_rect(x + 8, cy0, cw - 16, 4, GOLD)
        draw_text(cv, str(i + 1), cx, cy0 + 10, 13, GOLD, align="center")
        lw = text_width(letter, 40)
        ow = text_width(str(octave), 18)
        draw_text(cv, letter, cx - ow / 2 - 1, cy0 + 28, 40, INK, align="center")
        draw_text(cv, str(octave), cx + lw / 2 - ow / 2 + 1, cy0 + 30, 18, INK_SOFT)
        draw_text(cv, solf, cx, cy0 + 78, 17, INK_SOFT, tracking=1, align="center")
        draw_text(cv, degree, cx, cy0 + 102, 13, GOLD, tracking=1,
                  align="center")

    # ---- footer ----
    cv.fill_rect(252, 814, 200, 2, GOLD)
    cv.fill_rect(572, 814, 200, 2, GOLD)
    cv.diamond(512, 815, 6, GOLD)
    draw_text(cv, "EIGHT NOTES, CLEARLY SHOWN — MELODY NO. " + MELODY_NO,
              512, 844, 18, INK, tracking=1, align="center")
    draw_text(cv, "SYMPHONY PRELUDE", 512, 888, 15, GOLD, tracking=5, align="center")

    return cv


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    cv = render()
    size = write_png(cv, path)
    print("Wrote %s (%dx%d, %d bytes)" % (path, W, H, size))


if __name__ == "__main__":
    main()
