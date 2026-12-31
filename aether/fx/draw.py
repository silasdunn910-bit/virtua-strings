"""Drawing primitives for neon effects (OpenCV, anti-aliased, sub-pixel)."""
from __future__ import annotations

import colorsys
import math

import cv2
import numpy as np

AA = cv2.LINE_AA
SHIFT = 4
SCALE = 1 << SHIFT


def hex_to_bgr(h: str) -> tuple:
    h = h.lstrip("#")
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        r, g, b = 255, 0, 255
    return (b, g, r)


def hue_shift(bgr, deg: float) -> tuple:
    b, g, r = [c / 255.0 for c in bgr]
    hh, ss, vv = colorsys.rgb_to_hsv(r, g, b)
    hh = (hh + deg / 360.0) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hh, ss, vv)
    return (int(b * 255), int(g * 255), int(r * 255))


def scale(c, k: float) -> tuple:
    return tuple(int(max(0, min(255, v * k))) for v in c)


def mix(a, b, t: float) -> tuple:
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _sp(pts: np.ndarray) -> np.ndarray:
    return np.round(np.asarray(pts, np.float32) * SCALE).astype(np.int32)


def poly(img, pts, color, thick=1, closed=False):
    pts = np.asarray(pts, np.float32)
    if len(pts) < 2 or not np.isfinite(pts).all():
        return
    cv2.polylines(img, [_sp(pts)], closed, color, max(1, int(thick)), AA, SHIFT)


def line(img, p0, p1, color, thick=1):
    a, b = _sp(p0), _sp(p1)
    cv2.line(img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), color, max(1, int(thick)), AA, SHIFT)


def circle(img, c, r, color, thick=1):
    cc = _sp(c)
    cv2.circle(img, (int(cc[0]), int(cc[1])), max(1, int(r * SCALE)), color, int(thick), AA, SHIFT)


def plasma_points(p0, p1, t, seed, amp, freq=(2.3, 5.1), speed=(6.0, 9.0), jitter=0.0, rng=None):
    """Points of one wavy energy strand between p0 and p1 (envelope pinned at both ends)."""
    p0, p1 = np.asarray(p0, np.float32), np.asarray(p1, np.float32)
    v = p1 - p0
    L = float(np.linalg.norm(v)) + 1e-3
    n = int(max(12, min(140, L / 6)))
    s = np.linspace(0, 1, n, dtype=np.float32)
    d = v / L
    perp = np.array([-d[1], d[0]], np.float32)
    env = np.clip(np.sin(np.pi * s), 0.0, 1.0) ** 0.75
    off = (0.62 * np.sin(s * freq[0] * 2 * np.pi + t * speed[0] + seed * 1.7)
           + 0.38 * np.sin(s * freq[1] * 2 * np.pi - t * speed[1] + seed * 3.1)) * amp * env
    if jitter and rng is not None:
        off = off + rng.normal(0, jitter, n).astype(np.float32) * env
    return p0[None] + s[:, None] * v[None] + perp[None] * off[:, None]


def plasma_beam(fx, p0, p1, t, colors, intensity=1.0, rng=None, amp_scale=1.0):
    """Multi-strand plasma beam like the reference video (pink / violet / cyan / white core)."""
    L = float(np.linalg.norm(np.subtract(p1, p0)))
    amp = (6 + L * 0.045) * amp_scale
    c1, c2, c3 = colors
    k = intensity
    pts_all = []
    poly(fx, plasma_points(p0, p1, t, 0.0, amp * 0.8), scale(c1, 0.22 * k), 6)          # wide halo
    for i, (c, th, am, fr) in enumerate(((c1, 2, 1.0, (2.3, 5.1)), (c2, 2, 0.75, (3.1, 6.7)),
                                         (c3, 1, 1.25, (1.7, 4.3)))):
        pts = plasma_points(p0, p1, t * (1 + 0.13 * i), i + 1.0, amp * am, fr, jitter=1.2, rng=rng)
        poly(fx, pts, scale(c, k), th)
        pts_all.append(pts)
    core = plasma_points(p0, p1, t * 1.4, 7.0, amp * 0.25, (4.0, 9.0), jitter=0.8, rng=rng)
    poly(fx, core, scale((255, 255, 255), 0.8 * k), 1)
    for p in (p0, p1):
        circle(fx, p, 5, scale((255, 255, 255), k), -1)
        circle(fx, p, 10, scale(c1, 0.8 * k), 1)
    return np.concatenate(pts_all, 0)


def lightning_points(p0, p1, rng, disp=None, detail=6.0):
    """Midpoint-displacement bolt."""
    p0, p1 = np.asarray(p0, np.float32), np.asarray(p1, np.float32)
    L = float(np.linalg.norm(p1 - p0)) + 1e-3
    disp = L * 0.18 if disp is None else disp
    pts = np.stack([p0, p1])
    while True:
        seg = pts[1:] - pts[:-1]
        sl = np.sqrt((seg ** 2).sum(1))
        if sl.max() < detail or len(pts) > 257:
            break
        mid = (pts[1:] + pts[:-1]) * 0.5
        nrm = np.stack([-seg[:, 1], seg[:, 0]], 1) / (sl[:, None] + 1e-3)
        mid += nrm * rng.uniform(-disp, disp, (len(mid), 1)).astype(np.float32)
        out = np.empty((len(pts) + len(mid), 2), np.float32)
        out[0::2], out[1::2] = pts, mid
        pts = out
        disp *= 0.55
    return pts


def lightning(fx, p0, p1, color, rng, intensity=1.0, branches=True):
    pts = lightning_points(p0, p1, rng)
    poly(fx, pts, scale(color, 0.45 * intensity), 4)
    poly(fx, pts, scale(color, intensity), 2)
    poly(fx, pts, scale((255, 255, 255), intensity), 1)
    if branches and len(pts) > 8:
        for _ in range(rng.integers(0, 3)):
            i = int(rng.integers(2, len(pts) - 2))
            a = pts[i]
            L = float(np.linalg.norm(np.subtract(p1, p0)))
            ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0]) + rng.uniform(-1.0, 1.0)
            b = a + np.array([math.cos(ang), math.sin(ang)], np.float32) * L * rng.uniform(0.12, 0.3)
            bp = lightning_points(a, b, rng, detail=5)
            poly(fx, bp, scale(color, 0.6 * intensity), 1)
    return pts


def regular_polygon(c, r, n, rot):
    a = rot + np.arange(n) * 2 * np.pi / n
    return np.stack([c[0] + r * np.cos(a), c[1] + r * np.sin(a)], 1).astype(np.float32)


def energy_field(fx, c, r, t, c1, c2, c3, k):
    """Rotating sacred-geometry style field for the open palm."""
    if k <= 0.02:
        return
    pulse = 1 + 0.06 * math.sin(t * 6)
    r = r * pulse
    poly(fx, regular_polygon(c, r, 6, t * 0.9), scale(c1, k), 2, True)
    poly(fx, regular_polygon(c, r * 0.62, 3, -t * 1.4), scale(c3, k), 1, True)
    poly(fx, regular_polygon(c, r * 0.62, 3, -t * 1.4 + math.pi), scale(c3, 0.7 * k), 1, True)
    circle(fx, c, r * 1.18, scale(c2, 0.8 * k), 1)
    # rotating dashed outer ring
    cc = _sp(c)
    for i in range(8):
        a0 = math.degrees(t * -0.7) + i * 45
        cv2.ellipse(fx, (int(cc[0]), int(cc[1])), (int(r * 1.35 * SCALE),) * 2, 0, a0, a0 + 22,
                    scale(c2, k), 2, AA, SHIFT)
    # radial ticks
    for i in range(24):
        a = t * 0.5 + i * (2 * math.pi / 24)
        ca, sa = math.cos(a), math.sin(a)
        p0 = (c[0] + ca * r * 1.45, c[1] + sa * r * 1.45)
        p1 = (c[0] + ca * r * (1.55 if i % 3 else 1.68), c[1] + sa * r * (1.55 if i % 3 else 1.68))
        line(fx, p0, p1, scale(c1, 0.7 * k), 1)


_FIB = None


def fib_sphere(n=90):
    global _FIB
    if _FIB is None or len(_FIB) != n:
        i = np.arange(n) + 0.5
        phi = np.arccos(1 - 2 * i / n)
        th = np.pi * (1 + 5 ** 0.5) * i
        _FIB = np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1).astype(np.float32)
    return _FIB


def sphere(fx, c, r, t, c1, c2, k):
    if k <= 0.02:
        return
    v = fib_sphere()
    ay, ax = t * 1.6, t * 0.9
    cy, sy, cx, sx = math.cos(ay), math.sin(ay), math.cos(ax), math.sin(ax)
    x = v[:, 0] * cy + v[:, 2] * sy
    z = -v[:, 0] * sy + v[:, 2] * cy
    y = v[:, 1] * cx - z * sx
    z = v[:, 1] * sx + z * cx
    br = (0.35 + 0.65 * (z + 1) / 2) * k
    for xi, yi, b in zip(x, y, br):
        circle(fx, (c[0] + xi * r, c[1] + yi * r), 1.6, mix(scale(c2, b), scale(c1, b), float(b)), -1)
    circle(fx, c, r * 1.05, scale(c1, 0.5 * k), 1)
    circle(fx, c, max(2.0, r * 0.22), scale((255, 255, 255), k), -1)
    circle(fx, c, max(4.0, r * 0.4), scale(c1, 0.6 * k), 2)


def energy_core(fx, c, t, c1, c2, k, size=1.0):
    if k <= 0.02:
        return
    p = 1 + 0.25 * math.sin(t * 14)
    circle(fx, c, 16 * size * p, scale(c1, 0.35 * k), -1)
    circle(fx, c, 9 * size * p, scale(c1, 0.9 * k), -1)
    circle(fx, c, 4 * size, scale((255, 255, 255), k), -1)
    for i in range(4):
        a = t * 5 + i * math.pi / 2
        L = (22 + 6 * math.sin(t * 9 + i)) * size
        line(fx, c, (c[0] + math.cos(a) * L, c[1] + math.sin(a) * L), scale(c2, k), 1)


def note_color(midi: int) -> tuple:
    """Each pitch class gets its own hue (every A is the same colour), BGR."""
    hh = ((midi % 12) * 7 % 12) / 12.0          # circle of fifths → neighbouring notes differ
    r, g, b = colorsys.hsv_to_rgb(hh, 0.7, 1.0)
    return (int(b * 255), int(g * 255), int(r * 255))


def taut_string(fx, p0, p1, t, color, amp, wobble_hz, bright):
    """A clean, taut string: straight at rest, standing-wave vibration when plucked."""
    p0, p1 = np.asarray(p0, np.float32), np.asarray(p1, np.float32)
    v = p1 - p0
    L = float(np.linalg.norm(v)) + 1e-3
    d = v / L
    perp = np.array([-d[1], d[0]], np.float32)
    if amp > 0.4:
        n = 48
        s = np.linspace(0, 1, n, dtype=np.float32)
        w = 2 * np.pi * wobble_hz * t
        off = amp * (np.sin(np.pi * s) * math.cos(w) + 0.35 * np.sin(2 * np.pi * s) * math.cos(2 * w + 1.3))
        pts = p0[None] + s[:, None] * v[None] + perp[None] * off[:, None]
        # ghost of the opposite swing gives the blurred look of a fast-vibrating string
        ghost = p0[None] + s[:, None] * v[None] - perp[None] * off[:, None] * 0.8
        poly(fx, ghost, scale(color, 0.35 * bright), 1)
    else:
        pts = np.stack([p0, p1])
    if bright > 0.6:                                   # wide halo only while freshly played
        poly(fx, pts, scale(color, 0.30 * bright), 5)
    poly(fx, pts, scale(color, 0.85 * bright), 2)
    poly(fx, pts, scale((255, 255, 255), 0.75 * bright), 1)
    for p in (p0, p1):
        circle(fx, p, 6, scale(color, 0.9), 1)
        circle(fx, p, 2.5, scale((255, 255, 255), 0.9), -1)
