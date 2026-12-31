"""Rule-based gesture recognition on MediaPipe hand landmarks.

Works in pixel space (so aspect ratio does not skew distances) and is scale invariant:
every distance is measured relative to the hand's own size (wrist → middle-finger MCP).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

TIPS = [4, 8, 12, 16, 20]
PIPS = [3, 6, 10, 14, 18]
MCPS = [2, 5, 9, 13, 17]
PALM = [0, 5, 9, 13, 17]

GESTURES = ["open", "fist", "point", "peace", "pinch", "relaxed"]
LABELS = {"open": "OPEN PALM", "fist": "FIST", "point": "POINT", "peace": "PEACE",
          "pinch": "PINCH", "relaxed": "—"}


@dataclass
class HandGesture:
    name: str = "relaxed"
    onset: bool = False             # gesture became active this frame
    released: str = ""              # name of gesture that ended this frame
    held: float = 0.0               # seconds held
    pinch: bool = False
    pinch_point: np.ndarray = field(default_factory=lambda: np.zeros(2, np.float32))
    palm: np.ndarray = field(default_factory=lambda: np.zeros(2, np.float32))
    size: float = 1.0
    speed: float = 0.0              # px / s (palm)
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(2, np.float32))
    extended: tuple = (False,) * 5
    fast: bool = False


class _HandState:
    def __init__(self):
        self.candidate = "relaxed"
        self.count = 0
        self.current = "relaxed"
        self.since = 0.0
        self.pinch = False
        self.prev_palm = None
        self.prev_t = None
        self.vel = np.zeros(2, np.float32)


class GestureTracker:
    def __init__(self):
        self.state: dict[int, _HandState] = {}
        self.prev_dist = None
        self.prev_t = None
        self.dist_vel = 0.0

    def update(self, tf, w: int, h: int, sensitivity: float):
        t = tf.t
        scale = np.array([w, h], np.float32)
        debounce = 2 if sensitivity > 0.5 else 3
        pinch_on = float(np.interp(sensitivity, [0, 1], [0.2, 0.32]))
        pinch_off = pinch_on * 1.45
        fast_thr = float(np.interp(sensitivity, [0, 1], [2600, 1200]))  # px/s at 1280 width
        fast_thr *= w / 1280.0
        seen = set()
        for hand in tf.hands:
            seen.add(hand.id)
            st = self.state.setdefault(hand.id, _HandState())
            p = hand.pts[:, :2] * scale
            size = float(np.linalg.norm(p[9] - p[0])) + 1e-3
            wrist = p[0]

            def d(a, b):
                return float(np.linalg.norm(p[a] - p[b]))

            ext = []
            for i, (tip, pip) in enumerate(zip(TIPS, PIPS)):
                if i == 0:  # thumb: tip far from the index MCP / pinky base
                    ext.append(d(4, 17) > d(3, 17) * 1.05 and d(4, 5) > 0.45 * size)
                else:
                    ext.append(float(np.linalg.norm(p[tip] - wrist)) > float(np.linalg.norm(p[pip] - wrist)) * 1.12)
            pinch_ratio = d(4, 8) / size
            index_out = float(np.linalg.norm(p[8] - wrist)) > float(np.linalg.norm(p[5] - wrist)) * 1.0
            thr = pinch_off if st.pinch else pinch_on
            st.pinch = pinch_ratio < thr and index_out

            n4 = sum(ext[1:])
            if st.pinch:
                raw = "pinch"
            elif n4 == 0:
                raw = "fist"
            elif n4 == 4 and ext[0]:
                raw = "open"
            elif n4 == 4:
                raw = "open"
            elif ext[1] and ext[2] and not ext[3] and not ext[4]:
                raw = "peace"
            elif ext[1] and not ext[2] and not ext[3] and not ext[4]:
                raw = "point"
            else:
                raw = "relaxed"

            g = HandGesture()
            # debounce
            if raw == st.candidate:
                st.count += 1
            else:
                st.candidate, st.count = raw, 1
            if st.count >= debounce and st.current != raw:
                g.released = st.current
                st.current = raw
                st.since = t
                g.onset = True
            g.name = st.current
            g.held = t - st.since
            g.pinch = st.pinch
            g.pinch_point = (p[4] + p[8]) * 0.5
            g.palm = p[PALM].mean(axis=0)
            g.size = size
            g.extended = tuple(ext)
            if st.prev_palm is not None and t > st.prev_t:
                dt = t - st.prev_t
                v = (g.palm - st.prev_palm) / dt
                st.vel = 0.6 * st.vel + 0.4 * v
            st.prev_palm, st.prev_t = g.palm.copy(), t
            g.velocity = st.vel.copy()
            g.speed = float(np.linalg.norm(st.vel))
            g.fast = g.speed > fast_thr
            hand.gesture = g
        for hid in [k for k in self.state if k not in seen]:
            del self.state[hid]

        # ---- two-hand relationship
        tf.two_hand = {}
        if len(tf.hands) >= 2:
            a, b = tf.hands[0].gesture, tf.hands[1].gesture
            dist = float(np.linalg.norm(a.palm - b.palm))
            if self.prev_dist is not None and t > self.prev_t:
                v = (dist - self.prev_dist) / (t - self.prev_t)
                self.dist_vel = 0.6 * self.dist_vel + 0.4 * v
            self.prev_dist, self.prev_t = dist, t
            thr = 0.35 * w
            state = "steady"
            if self.dist_vel < -thr:
                state = "approaching"
            elif self.dist_vel > thr:
                state = "separating"
            tf.two_hand = {"dist": dist, "dist_norm": dist / w, "vel": self.dist_vel, "state": state,
                           "both_pinch": a.pinch and b.pinch}
        else:
            self.prev_dist = None
            self.dist_vel = 0.0
