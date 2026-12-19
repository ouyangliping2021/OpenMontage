"""Horizon. A procedural 24 fps short. Units in screen pixels at 1920 × 1080."""

import json
import math
import os
import random
import subprocess
import sys
import time
from functools import lru_cache
from math import cos, exp, pi, sin, tau
from pathlib import Path

import numpy as np
import skia as s

BASE = Path(__file__).resolve().parent
W = Path(os.environ["W"])
D = json.loads((BASE / "timing.json").read_text())
T = {k: v["t"] for k, v in D["cues"].items()}
T["end"] = D["length"]
FPS = 24
SKY = s.Image.open(str(W / "sky.png")).makeRasterImage()
HOLE = s.Image.open(str(W / "hole.png")).makeRasterImage()
sample = s.SamplingOptions(s.FilterMode.kLinear)
fonts = [
    s.Typeface.MakeFromFile(
        "/usr/share/fonts/opentype/noto/NotoSansCJK-" + st + ".ttc", 2
    )
    for st in ["Regular", "Bold"]
]
fonts.append(
    s.Typeface.MakeFromFile("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
)
ink = 0x071325
white = 0xF6F5E8
blue = 0x69EEFF
pale = 0xA6C9D9
gold = 0xFFBA69
red = 0xFF6A48
steel = 0x447491
ice = 0xC5E5EC


def sat(x):
    return min(1, max(0, x))


def smooth(x):
    x = sat(x)
    return x * x * (3 - 2 * x)


def col(c, a=1):
    return int(c) + (round(255 * sat(a)) << 24)


def paint(c, a=1, w=0):
    p = s.Paint(AntiAlias=True, Color=col(c, a))
    if w:
        p.setStyle(s.Paint.kStroke_Style)
        p.setStrokeWidth(w)
        p.setStrokeCap(s.Paint.kRound_Cap)
        p.setStrokeJoin(s.Paint.kRound_Join)
    return p


def fade(c0, c1, t):
    t = sat(t)
    return sum(
        round((c0 >> i & 255) * (1 - t) + (c1 >> i & 255) * t) << i for i in (0, 8, 16)
    )


def gradient(a, b, colors):
    return s.Paint(AntiAlias=True, Shader=s.GradientShader.MakeLinear([a, b], colors))


def box(x, y, w, h, c, a=1, r=0, l=0):
    rect = s.Rect.MakeXYWH(x, y, w, h)
    p = paint(c, a, l)
    if r:
        C.drawRoundRect(rect, r, r, p)
    else:
        C.drawRect(rect, p)


def circ(x, y, r, c, a=1, l=0):
    if r > 0:
        C.drawCircle(x, y, r, paint(c, a, l))


def oval(x, y, w, h, c, a=1, l=0):
    C.drawOval(s.Rect.MakeLTRB(x - w, y - h, x + w, y + h), paint(c, a, l))


def line(x, y, X, Y, c, a=1, w=2):
    C.drawLine(x, y, X, Y, paint(c, a, w))


def path(pts, c, a=1, l=0, close=True):
    p = s.Path()
    p.moveTo(*pts[0])
    for point in pts[1:]:
        if len(point) == 2:
            p.lineTo(*point)
        elif len(point) == 4:
            p.quadTo(*point)
        else:
            p.cubicTo(*point)
    if close:
        p.close()
    C.drawPath(p, paint(c, a, l))


def arc(x, y, rx, ry, a, b, c, alpha, w):
    C.drawArc(
        s.Rect.MakeLTRB(x - rx, y - ry, x + rx, y + ry),
        a,
        b - a,
        False,
        paint(c, alpha, w),
    )


def glow(x, y, r, c, a):
    if a < 0.003:
        return
    shader = s.GradientShader.MakeRadial(
        (x, y),
        r,
        [col(c, a), col(c, a * 0.38), col(c, 0.085 * a), col(c, 0)],
        [0, 0.18, 0.53, 1],
    )
    C.drawCircle(x, y, r, s.Paint(Shader=shader))


def push(x, y, k=1, angle=0):
    C.save()
    C.translate(x, y)
    C.rotate(angle)
    C.scale(k, k)


def pop():
    C.restore()


@lru_cache(maxsize=150)
def font(sz, wt):
    f = s.Font(fonts[wt], sz)
    f.setSubpixel(True)
    f.setEdging(s.Font.Edging.kAntiAlias)
    return f


def text(st, x, y, sz, c=white, a=1, wt=1, align="l", outline=0):
    f = font(sz, wt)
    if align == "c":
        x -= f.measureText(st) / 2
    if align == "r":
        x -= f.measureText(st)
    if outline:
        C.drawString(st, x, y, f, paint(0x030817, a * 0.85, outline))
    C.drawString(st, x, y, f, paint(c, a))


def image(im, x, y, w, h, a=1):
    C.drawImageRect(im, s.Rect.MakeXYWH(x, y, w, h), sample, s.Paint(Alphaf=a))


def arrow(x, y, X, Y, c, a=1, w=5, h=21):
    ang = math.atan2(Y - y, X - x)
    line(x, y, X - h * 0.55 * cos(ang), Y - h * 0.55 * sin(ang), c, a, w)
    push(X, Y, 1, ang * 180 / pi)
    path([(0, 0), (-h, -h * 0.52), (-h * 0.78, 0), (-h, h * 0.52)], c, a)
    pop()


def star(x, y, r, c, a=1):
    glow(x, y, 9 * r, c, a * 0.5)
    path(
        [
            (x, y - 4.6 * r),
            (x + 0.2 * r, y - 0.4 * r),
            (x + 3.7 * r, y),
            (x + 0.3 * r, y + 0.4 * r),
            (x, y + 4.6 * r),
            (x - 0.3 * r, y + 0.37 * r),
            (x - 3.7 * r, y),
            (x - 0.3 * r, y - 0.37 * r),
        ],
        c,
        a,
    )
    circ(x, y, r, white, a)


rng = random.Random(27)
stars = [
    (rng.uniform(-100, 2100), rng.uniform(0, 1080), rng.uniform(0.7, 3.3))
    for _ in range(83)
]


def backdrop(t, dim=0.0):
    x = -230 - 173 * sin(t * 0.032)
    y = -210 - 89 * cos(t * 0.048)
    image(SKY, x, y, 2590, 1460)
    for i, (sx, sy, k) in enumerate(stars):
        pos = (sx - t * 2.76 * k) % 2100
        a = 0.43 + 0.37 * sin(i + t * 1.18)
        if i % 9 == 0:
            star(pos, sy, k, white, a)
        else:
            circ(pos, sy, k * 0.73, ice, a)
    if dim:
        box(0, 0, 1920, 1080, 0x010614, dim)


def shade(left=True):
    a, b = ((0, 0), (1310, 0)) if left else ((1920, 0), (820, 0))
    C.drawRect(
        s.Rect.MakeWH(1920, 1080),
        gradient(a, b, [col(0x01081A, 0.96), col(ink, 0.71), col(ink, 0)]),
    )


def blackhole(x, y, r, t, angle=-11, opacity=1):
    push(x, y, r / 398, angle)
    image(HOLE, -1500, -845, 3000, 1690, opacity)
    for i in range(65):
        f = (i * 0.618034) % 1
        radius = 456 + 866 * f
        ang = (t * (0.54 / (0.73 + f) ** 1.5) + i * 4.1) % tau
        if ang < 0.15 or ang > pi - 0.15:
            continue
        a = opacity * max(0, sin(ang) * (0.64 - f * 0.59))
        arc(
            0,
            25,
            radius,
            radius * 0.184,
            ang * 180 / pi - 6,
            ang * 180 / pi + 5,
            white,
            a,
            2.2,
        )
    for i in range(13):
        ang = (i * 2.4 + t * 0.48) % tau
        arc(
            0,
            0,
            399 + (i % 3 - 1) * 6,
            399 + (i % 3 - 1) * 6,
            ang * 180 / pi,
            ang * 180 / pi + 9,
            white,
            0.61 * opacity,
            1.45,
        )
    pop()


def flash(x, y, r, b, c=blue):
    glow(x, y, r * 8, c, b * 0.8)
    glow(x, y, r * 2, c, b)
    circ(x, y, r, c, 0.36 + 0.64 * b)
    circ(x, y, r * 0.72, white, b)
    if b > 0.08:
        line(x - r * (2 + 6 * b), y, x + r * (2 + 6 * b), y, c, b * 0.55, r * 0.105)
        line(x, y - 2 * r, x, y + 2 * r, white, b * 0.47, r * 0.09)


def pulse(t, events):
    return max([0] + [exp(-max(0, t - t0) * 6.5) for t0 in events if t + 0.018 >= t0])


# An articulated EVA suit. Each joint has its own local pivot and animation curve.
def shell(x, y, w, h, r, lit=white):
    box(x, y, w, h, ink, 1, r)
    box(x + 3, y + 3, w - 6, h - 6, steel, 1, max(1, r - 2))
    box(x + 6, y + 4, w - 12, h * 0.74, ice, 1, max(1, r - 4))
    box(x + 9, y + 4, w - 18, h * 0.44, lit, 1, max(1, r - 5))


def limb(x, y, arm, side, t, open_arm):
    a = side
    push(
        x,
        y,
        1,
        a
        * (
            -(26 + 14 * sin(t * 0.95 + a) + open_arm * 38)
            if arm
            else -(10 + 6 * sin(t * 0.68 + a))
        ),
    )
    wid = 41 if arm else 48
    u = wid / 2
    L = 61 if arm else 72
    shell(-u, -15, wid, L + 17, 16)
    box(-u - 1, 5, wid + 2, 13, 0xEC642E, 1, 4)
    box(-u, 7, wid - 4, 4, 0xFFB94B)
    if arm:
        box(-u + 9, 22, 21, 14, ink, 0.92, 3)
        line(-6, 27, 4, 27, blue, 0.9, 2)
        line(-6, 31, 1, 31, blue, 0.9, 2)
    circ(0, L, 19, ink)
    push(
        0,
        L,
        1,
        (-a * (38 + 24 * sin(t * 0.71 + a) + open_arm * 24))
        if arm
        else a * (15 + 11 * cos(0.7 * t + a)),
    )
    for j in range(3):
        box(-u + 2, -9 + j * 6, wid - 4, 5, steel, 0.8, 2)
    shell(-u, 8, wid, 55, 13)
    box(-u + 1, 46, wid - 2, 16, ink, 1, 4)
    box(-u + 1, 48, wid - 3, 6, 0xF38336)
    if arm:
        box(-15, 62, 31, 23, ink, 1, 10)
        for i in range(4):
            box(-14 + i * 7, 65, 6, 15 + 3 * sin(i), ice, 1, 3)
        oval(-a * 16, 68, 6, 11, white)
        if side == 1:
            circ(0, 33, 16, ink)
            circ(0, 33, 12, blue, 1, 2)
            line(0, 33, 6, 27, white, 1, 2)
    else:
        box(-27, 60, 54, 35, ink, 1, 9)
        box(-24, 61, 48, 23, ice, 1, 8)
        box(-27, 81, 54, 8, steel, 1, 3)
        for i in range(6):
            box(-23 + i * 8, 89, 6, 4, ink)
    pop()
    pop()


def helmet(t, back=False):
    # Helmet, pressure ring, visor reflected horizon and sun glints
    oval(0, 0, 89, 84, ink)
    oval(0, -1, 85, 80, steel)
    oval(2, -6, 82, 74, ice)
    oval(6, -10, 76, 68, white)
    for side in (-1, 1):
        box(side * 84 - 12, -23, 23, 48, ink, 1, 8)
        box(side * 84 - 10, -18, 18, 37, steel, 1, 6)
        box(side * 84 - 8, -16, 12, 25, ice, 1, 4)
        circ(side * 84, -2, 4, 0xFF923C)
    if back:
        box(-38, -34, 76, 44, steel, 1, 12)
        box(-32, -26, 64, 29, ice, 1, 6)
        box(-14, 29, 28, 6, red, 1, 3)
        return
    oval(8, 0, 72, 61, ink)
    oval(9, -1, 68, 56, 0xBD6226)
    visor = s.Path()
    visor.addOval(s.Rect.MakeLTRB(-56, -55, 74, 51))
    C.save()
    C.clipPath(visor, True)
    C.drawRect(
        s.Rect.MakeXYWH(-64, -60, 150, 122),
        gradient(
            (-10, -53),
            (2, 54),
            [col(0x29506B), col(0x040E1E), col(0x0A1728), col(0x773720)],
        ),
    )
    path(
        [(-64, 15), (-22, -7, 24, -2, 83, -33), (83, -27), (24, 1, -18, -1, -66, 22)],
        0xFF9E33,
    )
    path([(-60, 16), (5, 2, 31, 0, 79, -26)], white, 0.98, 2.7, False)
    arc(15, -3, 32, 28, 185, 342, gold, 0.86, 5)
    arc(15, -2, 30, 26, 184, 344, white, 0.99, 1.7)
    arc(15, -2, 30, 25, 0, 165, gold, 0.47, 2)
    arc(8, -2, 58, 47, 202, 251, white, 0.73, 5)
    arc(8, -2, 59, 47, 151, 176, blue, 0.75, 2)
    star(57, -23, 2.5, white)
    for i in range(11):
        circ(-47 + (17 * i) % 96, 22 + (9 * i) % 14, 0.8, ice, 0.73)
    C.restore()
    for side in (-1, 1):
        path(
            [(side * 42, 51), (side * 53, 44), (side * 58, 49), (side * 47, 57)],
            ink,
            0.9,
        )


def eva(x, y, k, ang, t, b=0, open_arm=0, back=False, stretch=1):
    push(x, y, k, ang)
    C.scale(stretch**-0.49, stretch)
    box(-80, -119, 153, 219, ink, 1, 26)
    box(-76, -114, 145, 207, steel, 1, 22)
    for i in range(5):
        box(-74, -67 + i * 25, 145, 14, ice, 0.65, 5)
    line(-67, -105, -79, -202, white, 1, 4)
    circ(-79, -202, 5, red)
    for a in (-1, 1):
        limb(a * 32, 81, False, a, t, 0)
    for a in (-1, 1):
        limb(a * 62, -30, True, a, t, open_arm)
    shell(-61, -62, 122, 155, 25)
    box(-59, 50, 118, 23, ink, 1, 4)
    for i in range(4):
        box(-52 + 28 * i, 54, 21, 13, steel, 1, 2)
    for a in (-1, 1):
        line(39 * a, -49, 43 * a, 52, ink, 0.92, 12)
        line(39 * a, -49, 43 * a, 52, 0xFF963D, 0.93, 5)
    oval(0, -55, 69, 27, ink)
    oval(0, -59, 66, 23, steel)
    oval(0, -60, 62, 20, 0xFF7835)
    push(0, -119, 1, 4 * sin(t * 0.94) - 4)
    helmet(t, back)
    pop()
    if back:
        shell(-68, -43, 136, 161, 14)
        for j in range(7):
            box(-43, -20 + j * 7, 86, 4, ink, 0.85, 2)
        box(-61, 41, 122, 19, red)
        for j in range(3):
            circ(-44 + j * 14, 81, 4, ink)
    else:
        box(-44, -35, 88, 76, ink, 1, 13)
        box(-39, -30, 78, 65, steel, 1, 11)
        box(-34, -24, 68, 50, ink, 1, 8)
        for i in range(3):
            box(-28 + 20 * i, 29, 14, 4, [red, white, blue][i])
        circ(0, 0, 21, blue, 1, 2.5)
        flash(0, 0, 15, b)
    pop()


def caption(t):
    C.drawRect(
        s.Rect.MakeXYWH(0, 813, 1920, 267),
        gradient(
            (0, 813),
            (0, 1080),
            [col(0x010414, 0), col(0x010513, 0.64), col(0x010410, 0.91)],
        ),
    )
    for a, b, words in D["subtitles"]:
        if a <= t < b:
            text(words, 960, 985, 53, white, 1, 1, "c", 7)
            break


def badge(st, x=108, y=95, c=blue):
    line(x, y - 24, x, y + 7, c, 1, 6)
    text(st, x + 22, y, 31, c, 1, 1, "l", 3)


def label(st, x, y, c=white):
    text(st, x, y, 41, c, 1, 1, "c", 5)


def hero(t):
    a = smooth(t / 5.1)
    backdrop(t)
    blackhole(1430 - 66 * a, 490 + 26 * a, 354 + 70 * a, t, -14 + 3 * a)
    shade()
    # title reveal
    q = smooth((t - 0.06) / 0.72)
    text("如果你", 125, 353 - 22 * q, 85, white, q)
    rr = smooth((t - 0.36) / 0.74)
    text("掉进", 116, 560 - 35 * rr, 154, white, rr)
    text("黑洞", 437, 560 - 35 * rr, 154, gold, rr)
    text("会发生什么？", 128, 663 - 32 * rr, 65, ice, rr, 0)
    line(134, 207, 132 + 240 * q, 207, gold, q, 6)
    star(137 + 243 * q, 207, 4, white, q)
    eva(
        1010 + 110 * a,
        645 + 24 * sin(t * 0.94),
        0.69 - 0.2 * a,
        -38 + 28 * a,
        t,
        0.1 + 0.83 * pulse(t, [0.6, 1.6, 2.6, 3.6]),
        0.42,
    )


def drop(t):
    u = t - 4.73
    wide = smooth((u - 2.38) / 2.95)
    backdrop(t, 0.07)
    blackhole(1990 - 545 * wide, 295 + 166 * wide, 731 - 386 * wide, t, -27 + 11 * wide)
    shade()
    k = 2.19 - 1.54 * wide
    x = 622 + 72 * u
    y = 565 + 60 * cos(t * 0.93)
    b = pulse(t, D["transmit"])
    eva(x, y, k, -7 - 39 * wide + 4 * sin(t), t, b, 0.24)
    for event in D["transmit"]:
        d = t - event
        if 0 < d < 1:
            circ(x, y, k * (25 + 180 * d), blue, (1 - d) ** 2, 5)
    if u > 1.88:
        q = smooth((u - 1.88) / 0.46) * (1 - smooth((u - 3.43) / 0.45))
        line(x - 40, y, 312, y + 75, blue, q, 2)
        line(312, y + 75, 139, y + 75, blue, q, 2)
        text("每秒一次", 135, y + 49, 46, blue, q, 1, "l", 4)
    if wide > 0.62:
        text("超大质量黑洞", 137, 242, 61, white, smooth((wide - 0.62) / 0.25))


def horizon(t):
    # Section representation separate from the physical appearance of the lensed disk
    u = t - 11.08
    backdrop(t, 0.32)
    badge("视界剖面示意")
    x = 1970 - 21 * u
    y = 529
    R = 794
    glow(x - 400, y, 950, 0x6A5DED, 0.39)
    circ(x, y, R, 0x01020A)
    z = smooth((u - 0.28) / 1.65)
    arc(x, y, R, R, 180 - 49 * z, 180 + 49 * z, gold, 0.85, 4)
    arc(x, y, R + 8, R + 8, 130, 230, gold, 0.17, 10)
    for i in range(-15, 16):
        ang = pi + i * 0.043
        line(
            x + R * cos(ang),
            y + R * sin(ang),
            x + (R - 14) * cos(ang),
            y + (R - 14) * sin(ang),
            gold,
            z * 0.78,
            2,
        )
    q = smooth((u - 1.52) / 0.73)
    path(
        [(x - R + 65, y - 313), (x - R + 167, y - 414), (x - R + 454, y - 414)],
        gold,
        q,
        2,
        False,
    )
    text("事件视界", x - R + 176, y - 431, 57, gold, q)
    text("外侧", 160, 862, 34, ice, z, 1)
    text("内侧", 1735, 862, 34, ice, z, 1, "r")
    ax = 330 + 65 * u
    eva(ax, 497 + 52 * sin(0.8 * u), 0.82, -67 + 8 * sin(u * 0.86), t, 0.26, 0.22)
    if u > 3.55:
        p = smooth((u - 3.55) / 0.44)
        text("连光也无法逃离", 1465, 325, 45, white, p, 1, "c")
        rays(t - 14.64, 1388, 545, p)


def rays(t, x, y, opacity=1):
    # Outgoing radial light inside the horizon heads to smaller r.
    for j in range(-2, 3):
        pts = [(x, y), (x + 60, y + j * 97, x + 378, y + j * 122)]
        path(pts, gold, 0.49 * opacity, 3, False)
        q = (t * 0.48 + abs(j) * 0.09) % 1
        xx = x + 120 * q * (1 - q) + 378 * q * q
        yy = y + j * (194 * q * (1 - q) + 122 * q * q)
        flash(xx, yy, 5, 0.98 * opacity, gold)
    flash(x, y, 13, 0.96 * opacity, gold)


def window(t, end=False):
    # Cabin rear view, floating instrument reflections on a multi-pane viewport.
    u = t - (66.13 if end else 18.15)
    backdrop(t, 0.05)
    blackhole(
        1175 - 12 * u,
        417 + 11 * sin(0.7 * u),
        180 + 7 * u if not end else 206 - 4.2 * u,
        t,
        -12,
    )
    b = pulse(t, D["receive"])
    if not end:
        eva(936 + 18 * u, 488 + 12 * cos(t), 0.25, -36, t, b)
    for off, c in ((31, steel), (23, 0x19324A), (0, ink)):
        path([(0, 0), (275 + off, 0), (134 + off, 470), (370 + off, 915), (0, 970)], c)
        path(
            [
                (1920, 0),
                (1704 - off, 0),
                (1840 - off, 340),
                (1640 - off, 909),
                (1920, 995),
            ],
            c,
        )
        path(
            [
                (0, 1080),
                (0, 830 - off),
                (564, 801 - off),
                (1024, 849 - off),
                (1770, 779 - off),
                (1920, 800 - off),
                (1920, 1080),
            ],
            c,
        )
    path([(0, 0), (1920, 0), (1920, 170), (1515, 82), (550, 68), (0, 246)], ink)
    line(332, 92, 1657, 113, ice, 0.21, 4)
    for j in range(9):
        line(1060 + j * 76, 878, 1110 + j * 76, 875, steel, 0.78, 9)
        line(1060 + j * 76, 876, 1083 + j * 76, 875, blue if j != 3 else gold, 0.66, 4)
    for i in range(3):
        box(733 + i * 105, 836, 89, 24, 0x233951, 1, 6)
        box(740 + i * 105, 842, 38, 6, gold if i == 0 else blue, 0.65)
    eva(
        364 + 10 * u,
        880 - 20 * sin(t * 0.36),
        2.28,
        10 + 3 * sin(t * 0.59),
        t,
        back=True,
    )
    if end:
        v = smooth((u - 3.56) / 1.28)
        text("信号消失", 1182, 727, 45, blue, v, 1, "c", 4)
        line(935, 710, 1043, 710, blue, v * 0.6, 2)
        line(1320, 710, 1428, 710, blue, v * 0.6, 2)
        if u < 4.4:
            star(939 + 19 * u, 491, 5, red, (1 - u / 4.4) ** 2)
    else:
        badge("远方的同伴")
        for event in D["receive"]:
            d = t - event
            if 0 < d < 1.3:
                circ(975, 490, 34 + 290 * d, blue, (1 - d / 1.3) ** 2, 4)


def reception(t):
    u = t - 21.45
    backdrop(t, 0.38)
    badge("远方的同伴  /  接收记录")
    # Magnified, slowed apparent infall fading out in the received image.
    x = 1264 + 36 * (1 - exp(-u * 0.35))
    y = 372
    r = sat((u - 0.5) / 8.3)
    colr = fade(blue, red, r)
    C.save()
    C.clipRect(s.Rect.MakeLTRB(0, 0, 1920, 692))
    alpha = 1 - smooth((u - 5) / 4.45)
    if alpha > 0.01:
        C.saveLayerAlpha(None, int(255 * alpha))
        eva(
            x,
            y,
            1.18,
            -14 + 6 * (1 - exp(-u * 0.4)),
            1 + 0.86 * (1 - exp(-u * 0.45)),
            0.1,
            0.2,
        )
        C.drawColor(col(0xFF4116, r * 0.88), s.BlendMode.kSrcATop)
        pop()
    pop()
    for i in (-1, 1):
        for j in (-1, 1):
            cx = x + i * 280
            cy = y + j * 278
            line(cx, cy, cx - i * 47, cy, ice, 0.56, 3)
            line(cx, cy, cx, cy - j * 47, ice, 0.56, 3)
    b = pulse(t, D["receive"])
    flash(x, 372, 20, alpha * b, colr) if alpha > 0.28 else None
    if u > 8.6:
        text("信号消失", x, 399, 54, pale, smooth((u - 8.6) / 0.91), 1, "c")
    text("收到的光", 146, 299, 54, white, 1)
    for j, (msg, on, c) in enumerate(
        [("间隔拉长", 0.08, ice), ("红移", 4.36, 0xFF9462), ("变暗", 6.2, 0xD3A599)]
    ):
        q = smooth((u - on) / 0.66)
        line(150, 393 + j * 91, 150 + 66 * q, 393 + j * 91, c, q, 5)
        text(msg, 246 - 12 * q, 415 + j * 91, 61, c, q)
    # Sweep across an absolute timeline. Ticks persist and intervals widen.
    left = 150
    y = 799
    speed = 102
    now = min(1770, left + speed * (t - 18.25))
    line(left, y, 1770, y, steel, 0.74, 2)
    for i in range(32):
        line(
            left + i * 51,
            y + 13,
            left + i * 51,
            y + (24 if i % 2 else 32),
            pale,
            0.48,
            2,
        )
    text("接收时间", 1771, 879, 29, pale, 1, 0, "r")
    for i, ev in enumerate(D["receive"]):
        if t < ev:
            continue
        cx = left + speed * (ev - 18.25)
        h = 101 - 15 * i
        hue = [blue, ice, 0xFFDF98, 0xFFA965, 0xFF7041, 0xF44935][i]
        path(
            [
                (cx - 28, y),
                (cx - 4, y, cx - 8, y - h, cx, y - h),
                (cx + 8, y - h, cx + 4, y, cx + 28, y),
            ],
            hue,
            0.4,
        )
        path(
            [
                (cx - 28, y),
                (cx - 4, y, cx - 8, y - h, cx, y - h),
                (cx + 8, y - h, cx + 4, y, cx + 28, y),
            ],
            hue,
            1,
            4,
            False,
        )
        glow(cx, y - h, 52, hue, 0.44)
    line(now, y - 106, now, y + 40, white, 0.75, 3)
    circ(now, y, 6, white)


def dial(t):
    u = t - 33.88
    local = t - D["local"][0]
    backdrop(t, 0.25)
    badge("你的视角")
    push(1078 + 28 * u, 509 + 16 * sin(u), 1.02 + 0.047 * u, -12 + 3 * u)
    shell(-1290, -191, 2330, 382, 103)
    for j in (-1, 1):
        for i in range(5):
            x = j * (415 + 59 * i)
            box(x - 17, -189, 34, 376, steel, 0.8, 11)
            box(x - 16, -181, 12, 352, ice, 0.84, 9)
    box(-417, -197, 834, 394, ink, 1, 44)
    box(-399, -187, 798, 376, 0xD15B24, 1, 42)
    for j in range(20):
        line(-370 + j * 38, -170, -370 + j * 38, 170, gold, 0.54, 5)
    for r, c in [(304, ink), (293, steel), (282, ice), (272, ink), (240, 0x0B2436)]:
        circ(0, 0, r, c)
    circ(0, 0, 242, blue, 0.75, 3)
    for j in range(60):
        a = tau * j / 60
        r = 207 if j % 5 == 0 else 222
        line(
            r * cos(a),
            r * sin(a),
            234 * cos(a),
            234 * sin(a),
            white,
            0.93 if j % 5 == 0 else 0.45,
            6 if j % 5 == 0 else 2,
        )
    a = tau * local - pi / 2
    arc(0, 0, 183, 183, local * 360 - 142, local * 360 - 90, blue, 0.61, 13)
    circ(183 * cos(a), 183 * sin(a), 11, white)
    flash(0, -182, 13, pulse(t, D["local"]))
    text("00:0" + str(max(0, int(local) + 1)), 0, 24, 84, white, 1, 2, "c")
    text("秒", 0, 95, 43, blue, 1, 1, "c")
    pop()
    text("每秒一闪", 169, 221, 66, white, smooth(u / 0.48), 1, "l", 5)
    for j in range(4):
        cx = 209 + j * 97
        dt = t - D["local"][j]
        circ(cx, 293, 17, blue, 0.32, 3)
        if dt >= 0:
            flash(cx, 293, 15, max(0.58, exp(-dt * 5)))


def crossing(t):
    u = t - 37.96
    backdrop(t, 0.16)
    xb = 1248 - u * 85
    X = 374 + u * 192
    Y = 528 + sin(u) * 31
    q = smooth((t - 42.72) / 0.41)
    # Side view follows the passenger as a coordinate boundary sweeps by.
    C.save()
    C.clipRect(s.Rect.MakeLTRB(xb, 0, 1920, 1080))
    box(0, 0, 1920, 1080, 0x010719, 0.82)
    glow(xb + 715, 736, 1032, 0x583273, 0.46)
    for j in range(29):
        y = (j * 317) % 1039
        x = xb + (j * 111 + 57 * u) % 1680
        line(x, y, x + 14 + j % 5 * 14, y, 0x857EA4, 0.5, 2)
    pop()
    for j in range(26):
        line(xb, j * 44, xb, j * 44 + 22, gold, 0.79 * (1 - q), 3)
    text("事件视界", xb, 185, 45, gold, 1 - q, 1, "c", 5)
    badge("你的视角  /  越界示意")
    b = pulse(t, D["local"])
    eva(X, Y, 1.02 + 0.14 * sin(u * 0.6), -74 + sin(u) * 12, t, b, 0.26)
    for ev in D["local"]:
        dt = t - ev
        if 0 < dt < 0.82:
            circ(X, Y, 36 + dt * 184, blue, 0.87 * (1 - dt / 0.82) ** 2, 3)
    # Local clock keeps its cadence regardless of position.
    text("你的表", 166, 812, 37, blue, 1, 1, "l", 3)
    text("00:0" + str(int(t - D["local"][0]) + 1), 315, 817, 52, white, 1, 2)
    flash(509, 797, 9, b)
    if X > xb:
        text("已越过视界", 1306, 845, 48, white, smooth((X - xb) / 164))


def interior(t):
    u = t - 43.03
    backdrop(t, 0.68)
    badge("视界内  /  光路示意")
    glow(1860, 521, 1200, 0x4F2F6A, 0.62)
    for j in range(19):
        v = (j * 95 + 93 * u) % 1570
        dz = 70 + v * 0.17
        path(
            [(325 + v, 90), (325 + v + dz, 539, 325 + v, 988)], 0x6783A6, 0.22, 2, False
        )
    for j in range(-5, 6):
        y = 545 + j * 69
        path([(349, y - 24 * j), (941, y, 1887, 545 + j * 17)], steel, 0.37, 2, False)
    xb = 298 - 27 * u
    line(xb, 0, xb, 1080, gold, 0.68, 3)
    text("事件视界", xb + 24, 206, 37, gold, 1, 1, "l", 3)
    text("深处", 1687, 202, 39, ice)
    arrow(1669, 236, 1842, 236, ice, 1, 4, 19)
    # Infalling emitter outruns the outward pulse in the decreasing-radius diagram.
    x = 729 + 202 * u
    y = 530
    for a in [0.36, 1.40, 2.44, 3.48]:
        dt = u - a
        if dt < 0:
            continue
        xx = 729 + 202 * a + 58 * dt
        r = dt * 135
        # Outgoing wavefront moves to the left relative to the falling source,
        # while the whole family of fronts still advances to the right.
        arc(xx + r, y, r, r, 132, 228, blue, 1 - dt * 0.136, 6)
        flash(xx, y, 7, 0.92, blue)
        line(xx, y + 34, xx, y + 72, blue, 0.55, 2)
        arrow(xx, y + 73, xx + 46, y + 73, blue, 0.89, 3, 12)
    if u > 1:
        opacity = smooth((u - 0.94) / 0.78)
        text("向外发出的光", 657, 774, 46, blue, opacity, 1, "c", 5)
        text("仍在靠近中心", 657, 844, 46, white, opacity, 1, "c", 5)
    eva(x, y, 0.69, -86 + sin(t) * 4, t, pulse(u, [0.36, 1.4, 2.44, 3.48]), 0.1)


def tidal(t):
    u = t - 47.83
    backdrop(t, 0.42)
    glow(958, 1160, 926, 0xDF593D, 0.39)
    # Tidal field and screen-space tracers accelerate towards the bottom.
    for i in range(85):
        q = (u * 0.23 + i * 0.0836) % 1
        x = 960 + ((i * 317) % 2100 - 1050) * (1 - 0.39 * q * q)
        y = -20 + 1178 * q * q
        line(
            x,
            y,
            x + (960 - x) * 0.03 * q,
            y + 8 + q * q * 51,
            ice,
            0.18 + 0.18 * q,
            1.35,
        )
    for i in range(-8, 9):
        path(
            [(960 + 157 * i, 0), (960 + i * 140, 502, 960 + i * 79, 1074)],
            pale,
            0.114,
            2,
            False,
        )
    for i in range(8):
        y = (i * 156 + u * 39) % 1248 - 55
        path([(0, y - 105), (960, y + 129, 1920, y - 105)], pale, 0.11, 2, False)
    badge("潮汐力  /  方向示意", c=gold)
    z = smooth((t - 53.66) / 3.28)
    breaks = smooth((t - 56.78) / 1.53)
    k = 1.04 - 0.19 * z
    stretch = 1 + 0.85 * z + 2.4 * breaks
    cx = 935 + 30 * cos(u * 0.82)
    cy = 425 + u * 10
    if breaks < 1:
        C.saveLayerAlpha(None, round(255 * (1 - breaks)))
        eva(cx, cy, k, 5 * cos(u * 0.73) * (1 - z), t, 0.49, 0.04, stretch=stretch)
        pop()
    opacity = smooth((u - 0.54) / 0.66) * (1 - smooth((u - 4.67) / 0.64))
    bottom = cy + 193
    top = cy - 139
    if opacity > 0:
        for y, h, txt, level in [
            (top, 77, "头部", smooth((u - 2.57) / 0.47)),
            (bottom, 170, "脚部", smooth((u - 0.63) / 0.44)),
        ]:
            a = level * opacity
            line(cx + 85, y, 1171, y, gold, a * 0.7, 3)
            arrow(1171, y, 1171, y + h, gold, a, 10, 30)
            text(txt, 1230, y + 32, 44, white, a)
        text("脚部引力更强", 155, 466, 60, gold, opacity * smooth((u - 2.62) / 0.66))
    if u > 4.2:
        b = smooth((u - 4.25) / 0.45) * (1 - smooth((u - 8.52) / 0.52))
        text("潮汐力", 148, 338, 92, gold, b)
        text("纵向拉长", 158, 464, 53, white, b * smooth((u - 5.74) / 0.62))
        text("横向挤窄", 158, 548, 53, white, b * smooth((u - 6.69) / 0.65))
        arrow(1255, 466, 1255, 215 - z * 90, gold, b, 8, 28)
        arrow(1255, 530, 1255, 759 + z * 88, gold, b, 8, 28)
        for side in (-1, 1):
            arrow(
                cx + side * (314 - 74 * z),
                499,
                cx + side * (191 - 98 * z),
                499,
                blue,
                b * smooth((u - 6.41) / 0.43),
                7,
                22,
            )
    if breaks > 0:
        for j in range(251):
            f = (j * 0.618033) % 1
            v = (j * 277.234) % 1
            age = t - 56.78 - 0.28 * v
            if age < 0:
                continue
            x = cx + (v - 0.5) * (138 - 75 * breaks) + 28 * sin(age * 1.06 + 5 * v)
            y = cy + (f - 0.48) * (642 + 230 * age) + age * age * (46 + 63 * v)
            L = (8 + v * 52) * (1 + age)
            color = [ice, gold, blue, white, red][j % 5]
            a = smooth(age / 0.95) * 0.94
            line(x, y, x - 4 * cos(v * 4), y + L, color, a, 1.45 + v * 3)
            if j % 6 == 0:
                glow(x, y, 34, color, 0.51 * a)
        a = smooth((t - 57.85) / 0.74)
        # A magnified bundle of separating strands traces the material after breakup.
        for i in range(52):
            dx = 1262 + 4.7 * i
            ball = (t * 1.2 + i * 0.53) % tau
            y = -118 + ((t - 57.9) * 417 + i * 115) % 1320
            color = [white, ice, blue, gold, red][i % 5]
            path(
                [
                    (dx + 110 * cos(ball), y - 370),
                    (
                        dx + 24 * sin(ball),
                        y - 110,
                        dx + 18 * sin(ball),
                        y + 54,
                        dx - 22 * cos(ball),
                        y + 203,
                    ),
                ],
                color,
                a * 0.44,
                1 + i % 4,
                False,
            )
            glow(dx - 22 * cos(ball), y + 203, 19, color, a * 0.6)
        text("意大利面化", 127, 414, 78, gold, a)
        text("潮汐力撕裂身体", 132, 514, 43, ice, a, 0)


def comparison(t):
    u = t - 61.13
    backdrop(t, 0.43)
    badge("两种黑洞  /  非等比例示意", c=gold)
    line(960, 147, 960, 865, ice, 0.24, 2)
    for index, x in enumerate([494, 1426]):
        large = index == 0
        text("超大质量黑洞" if large else "恒星级黑洞", x, 221, 64, white, 1, 1, "c", 4)
        text(
            "可能先越界" if large else "可能先被撕碎",
            x,
            300,
            46,
            blue if large else gold,
            1,
            1,
            "c",
        )
        h = 754 if large else 793
        r = 865 if large else 251
        C.save()
        C.clipRect(s.Rect.MakeXYWH(x - 448, 335, 896, 578))
        glow(x, h + 225, 635 if large else 443, 0xB76041, 0.68)
        circ(x, h + r, r, 0x010310)
        circ(x, h + r, r, gold, 1, 4)
        text(
            "视界",
            x - 304 if large else x - 114,
            h - 34 if large else h + 100,
            32,
            gold,
            1,
            1,
            "c",
            4,
        )
        if large:
            eva(x, 436 + 86 * u, 0.378, 5 * sin(u), t, 0.77, 0.12)
        else:
            v = smooth((u - 1.55) / 1.46)
            a = smooth((u - 2.73) / 0.65)
            if a < 1:
                C.saveLayerAlpha(None, round(255 * (1 - a)))
                eva(x, 433 + 49 * u, 0.37, 3, t, 0.7, 0.04, stretch=1 + v * 1.39)
                pop()
            if v > 0.33:
                for i in range(77):
                    f = (i * 4.317) % 1
                    y = 433 + 49 * u + 402 * (f - 0.45) + (u - 2.85) ** 2 * 44
                    dx = 41 * cos(i * 1.7) / (1 + 0.23 * u)
                    line(
                        x + dx,
                        y,
                        x + dx * 0.86,
                        y + 28 + 13 * sin(i),
                        [ice, red, gold, white][i % 4],
                        sat(v * 1.5 - 0.54),
                        3,
                    )
        pop()


def finish(t):
    window(t, True)


scenes = [
    (0, hero),
    (4.73, drop),
    (11.08, horizon),
    (18.15, window),
    (21.45, reception),
    (33.88, dial),
    (37.96, crossing),
    (43.03, interior),
    (47.83, tidal),
    (61.13, comparison),
    (66.13, finish),
]
surf = s.Surface(1920, 1080)
C = surf.getCanvas()


def frame(number):
    t = number / FPS
    i = max(i for i, (begin, _) in enumerate(scenes) if t >= begin)
    begin, func = scenes[i]
    C.clear(col(ink))
    func(t)
    # Short optically motivated blends at the changes of perspective.
    if i in (1, 2, 3, 5, 6, 7, 8, 9, 10) and t - begin < 0.22:
        q = 1 - smooth((t - begin) / 0.22)
        C.saveLayerAlpha(None, int(q * 255))
        scenes[i - 1][1](begin)
        pop()
    caption(t)
    if t > 74:
        box(0, 0, 1920, 1080, 0x00020A, smooth((t - 74) / 1.95))
    return surf.toarray()


def fill(no):
    buffer[no % len(buffer)] = frame(no)


def render():
    import multiprocessing as mp

    global buffer
    # Limit the frame queue. The parent alone submits frames to the encoder, in order.
    ctx = mp.get_context("fork")
    storage = ctx.RawArray("B", 12 * 1080 * 1920 * 4)
    buffer = np.frombuffer(storage, np.uint8).reshape(12, 1080, 1920, 4)
    target = Path(sys.argv[1])
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = D["length"] * FPS
    workers = ctx.Pool(3)
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pixel_format",
            "bgra",
            "-video_size",
            "1920x1080",
            "-framerate",
            str(FPS),
            "-i",
            "-",
            "-i",
            str(W / "mix.wav"),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-vf",
            "scale=out_color_matrix=bt709,format=yuv420p",
            "-colorspace",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_primaries",
            "bt709",
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-preset",
            "veryfast",
            "-threads",
            "3",
            "-maxrate",
            "7500k",
            "-bufsize",
            "15M",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-metadata",
            "title=如果你掉进黑洞",
            "-metadata",
            "artist=OpenMontage",
            str(target),
        ],
        stdin=subprocess.PIPE,
    )
    start = time.monotonic()
    queue = [workers.apply_async(fill, (i,)) for i in range(len(buffer))]
    for no in range(frames):
        j = no % len(buffer)
        queue[j].get()
        proc.stdin.write(buffer[j].data)
        if no + len(buffer) < frames:
            queue[j] = workers.apply_async(fill, (no + len(buffer),))
        if no % 120 == 0:
            print(no, "/", frames, round(time.monotonic() - start, 2), flush=True)
    workers.close()
    workers.join()
    proc.stdin.close()
    if proc.wait():
        raise RuntimeError("encode failed")
    print("seconds", round(time.monotonic() - start, 2))


if __name__ == "__main__":
    render()
