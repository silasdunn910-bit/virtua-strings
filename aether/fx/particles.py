"""Vectorised particle system (numpy). Thousands of particles for ~1 ms per frame."""
from __future__ import annotations

import numpy as np


class Particles:
    def __init__(self, capacity: int = 9000):
        self.cap = capacity
        self.pos = np.zeros((capacity, 2), np.float32)
        self.vel = np.zeros((capacity, 2), np.float32)
        self.life = np.zeros(capacity, np.float32)
        self.max_life = np.ones(capacity, np.float32)
        self.col = np.zeros((capacity, 3), np.float32)
        self.drag = np.zeros(capacity, np.float32)
        self.big = np.zeros(capacity, bool)
        self.head = 0
        self.rng = np.random.default_rng()

    def clear(self):
        self.life[:] = 0

    @property
    def alive(self) -> int:
        return int(np.count_nonzero(self.life > 0))

    def emit(self, pos, count: int, color, speed=(50, 300), life=(0.4, 1.2), direction=None,
             spread=np.pi * 2, drag=1.5, base_vel=(0, 0), jitter=0.0, big_frac=0.3, color2=None):
        count = int(count)
        if count <= 0:
            return
        count = min(count, self.cap)
        r = self.rng
        idx = (self.head + np.arange(count)) % self.cap
        self.head = int((self.head + count) % self.cap)
        pos = np.asarray(pos, np.float32)
        if pos.ndim == 1:
            p = np.repeat(pos[None], count, 0)
        else:  # emit along a set of points (e.g. a beam)
            p = pos[r.integers(0, len(pos), count)]
        if jitter:
            p = p + r.normal(0, jitter, (count, 2)).astype(np.float32)
        if direction is None:
            ang = r.uniform(0, 2 * np.pi, count)
        else:
            ang = direction + r.uniform(-spread / 2, spread / 2, count)
        sp = r.uniform(speed[0], speed[1], count)
        self.pos[idx] = p
        self.vel[idx, 0] = np.cos(ang) * sp + base_vel[0]
        self.vel[idx, 1] = np.sin(ang) * sp + base_vel[1]
        lf = r.uniform(life[0], life[1], count).astype(np.float32)
        self.life[idx] = lf
        self.max_life[idx] = lf
        c = np.asarray(color, np.float32)[None].repeat(count, 0)
        if color2 is not None:
            m = r.random(count)[:, None].astype(np.float32)
            c = c * (1 - m) + np.asarray(color2, np.float32)[None] * m
        self.col[idx] = c
        self.drag[idx] = drag
        self.big[idx] = r.random(count) < big_frac

    def update(self, dt: float, attractors=()):
        a = self.life > 0
        if not a.any():
            return
        ii = np.nonzero(a)[0]
        pos, vel = self.pos[ii], self.vel[ii]
        for (cx, cy), strength, radius, swirl in attractors:
            d = np.array([cx, cy], np.float32) - pos
            dist = np.sqrt((d * d).sum(1)) + 1e-3
            m = dist < radius
            if not m.any():
                continue
            fall = (1 - dist[m] / radius)[:, None]
            nd = d[m] / dist[m, None]
            tang = np.stack([-nd[:, 1], nd[:, 0]], 1)
            vel[m] += (nd * strength + tang * swirl) * fall * dt
            # keep captured particles alive while held
            self.life[ii[m]] = np.maximum(self.life[ii[m]], 0.25 * self.max_life[ii[m]])
        vel *= np.exp(-self.drag[ii] * dt)[:, None]
        pos += vel * dt
        self.pos[ii], self.vel[ii] = pos, vel
        self.life[ii] -= dt

    def draw(self, img: np.ndarray, gain: float = 1.0):
        h, w = img.shape[:2]
        ii = np.nonzero(self.life > 0)[0]
        if not len(ii):
            return
        frac = np.clip(self.life[ii] / self.max_life[ii], 0, 1)
        c = np.clip(self.col[ii] * (frac ** 0.6)[:, None] * gain, 0, 255).astype(np.uint8)
        xy = self.pos[ii]
        x, y = xy[:, 0].astype(np.int32), xy[:, 1].astype(np.int32)
        # motion streak tail
        tail = xy - self.vel[ii] * 0.014
        tx, ty = tail[:, 0].astype(np.int32), tail[:, 1].astype(np.int32)
        for xx, yy, cc in ((tx, ty, c // 2), (x, y, c)):
            m = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
            img[yy[m], xx[m]] = np.maximum(img[yy[m], xx[m]], cc[m])
        b = self.big[ii]
        for ox, oy in ((1, 0), (0, 1), (1, 1)):
            xx, yy = x[b] + ox, y[b] + oy
            m = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
            img[yy[m], xx[m]] = np.maximum(img[yy[m], xx[m]], c[b][m])
