"""Compositing renderer: camera → effect layers → bloom → distortion → output frame."""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

from . import draw as D
from ..audio import midi_name, note_for_length
from ..config import ROOTS, SCALES
from .particles import Particles

HAND_CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
                    (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17),
                    (17, 18), (18, 19), (19, 20)]
POSE_CONNECTIONS = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
                    (15, 17), (15, 19), (17, 19), (16, 18), (16, 20), (18, 20)]
POSE_JOINTS = [11, 12, 13, 14, 15, 16, 23, 24]
TIPS = [4, 8, 12, 16, 20]


def _face_segments():
    try:
        from mediapipe.tasks.python import vision
        F = vision.FaceLandmarksConnections
        segs = []
        for name in ("FACE_LANDMARKS_FACE_OVAL", "FACE_LANDMARKS_LEFT_EYE", "FACE_LANDMARKS_RIGHT_EYE",
                     "FACE_LANDMARKS_LEFT_EYEBROW", "FACE_LANDMARKS_RIGHT_EYEBROW", "FACE_LANDMARKS_LIPS",
                     "FACE_LANDMARKS_LEFT_IRIS", "FACE_LANDMARKS_RIGHT_IRIS", "FACE_LANDMARKS_NOSE"):
            segs += [(c.start, c.end) for c in getattr(F, name)]
        return np.array(segs, np.int32)
    except Exception:
        return np.zeros((0, 2), np.int32)


FACE_SEGS = _face_segments()


def _cross(a, b, c, d):
    """If segment a→b crosses segment c→d return the parameter along c→d, else None."""
    r, q = b - a, d - c
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-6:
        return None
    ac = c - a
    t = (ac[0] * q[1] - ac[1] * q[0]) / den
    u = (ac[0] * r[1] - ac[1] * r[0]) / den
    if 0.0 <= t <= 1.0 and 0.03 <= u <= 0.97:
        return float(u)
    return None


@dataclass
class HungString:
    p0: np.ndarray
    p1: np.ndarray
    born: float
    hue: float
    seed: float
    pluck_t: float = -10.0
    pluck_amp: float = 0.0
    midi: int = 57


@dataclass
class Shockwave:
    c: tuple
    t0: float
    strength: float = 1.0
    life: float = 0.7


class _HandFx:
    def __init__(self):
        self.open = 0.0
        self.fist = 0.0
        self.pinch = 0.0
        self.fist_since = None
        self.prev_tips = None
        self.last_burst = 0.0
        self.last_emit_fid = -1
        self.grab = None          # (HungString, end index 0/1) while pinch-dragging an endpoint
        self.was_pinch = False


class Renderer:
    def __init__(self):
        self.particles = Particles()
        self.strings: list[HungString] = []
        self.waves: list[Shockwave] = []
        self.hand_fx: dict[int, _HandFx] = {}
        self.rng = np.random.default_rng()
        self.size = (0, 0)
        self.fx = self.trail = self.paint = None
        self.beam = None           # (p0, p1, since)
        self.beam_hands = None
        self.hue_offset = 0.0
        self.events: deque = deque(maxlen=50)
        self.last_fid = -1
        self.last_clap = 0.0
        self.close_prev = False
        self.last_out = None
        self.render_ms = 0.0
        self._grid = None
        self.synth = None          # set by the engine (aether.audio.StringSynth)
        self.labels = []           # (text, pos, color) drawn crisp on top
        self.strums = []           # fingertip moves this tracking frame: (prev, cur, velocity)
        self.ripples = []          # (pos, t0, color) small rings where a string was hit
        self._trail_live = False
        self._paint_live = False
        self.note_history = deque(maxlen=12)   # (name, rgb hex, time) for the UI "now playing" strip
        self._s = None

    # ------------------------------------------------------------------ util
    def note_color(self, midi: int, s) -> tuple:
        """Spread the scale's notes evenly around the colour wheel so every note looks different."""
        steps = SCALES.get(s.scale, SCALES["Pentatonic minor"])
        r = ROOTS.index(s.root) if s.root in ROOTS else 9
        pc = (midi - r) % 12
        if pc in steps:
            deg, n = steps.index(pc), len(steps)
        else:
            deg, n = pc, 12
        import colorsys
        hh = (0.87 + deg / n) % 1.0                   # root = pink, then violet, blue, cyan, green, amber…
        rr, gg, bb = colorsys.hsv_to_rgb(hh, 0.72, 1.0)
        return (int(bb * 255), int(gg * 255), int(rr * 255))

    def undo(self):
        if self.strings:
            st = self.strings.pop()
            for hf in self.hand_fx.values():
                if hf.grab and hf.grab[0] is st:
                    hf.grab = None

    def clear(self):
        self.beam = None
        for hf in self.hand_fx.values():
            hf.grab = None
        self.strings.clear()
        self.particles.clear()
        self.waves.clear()
        if self.trail is not None:
            self.trail[:] = 0
            self.paint[:] = 0

    def _alloc(self, w, h):
        self.size = (w, h)
        self.fx = np.zeros((h, w, 3), np.uint8)
        self.trail = np.zeros_like(self.fx)
        self.paint = np.zeros_like(self.fx)
        self._grid = None

    def _palette(self, s, t):
        drift = 0.0
        if s.hue_cycle:
            drift = 35 * math.sin(t * 0.45)
        off = self.hue_offset + drift
        P = D.hue_shift(D.hex_to_bgr(s.primary), off)
        S = D.hue_shift(D.hex_to_bgr(s.secondary), off)
        A = D.hex_to_bgr(s.accent)
        return P, S, A

    def _beam_colors(self, s, t, hue=None):
        """Reference beam slowly cycles pink → violet → cyan → green."""
        P, S, _ = self._palette(s, t)
        if s.hue_cycle:
            h = (t * 30.0 if hue is None else hue)
            return (D.hue_shift(P, h), D.hue_shift(D.mix(P, S, 0.5), h), D.hue_shift(S, h))
        return (P, D.mix(P, S, 0.5), S)

    def _burst(self, c, count, colors, speed=(250, 900), wave=True, strength=1.0, s=None):
        self.particles.emit(c, count, colors[0], speed=speed, life=(0.4, 1.3), drag=2.2,
                            color2=colors[1], big_frac=0.5)
        if wave and s is not None and s.fx("shockwave"):
            self.waves.append(Shockwave((float(c[0]), float(c[1])), time.perf_counter(), strength))

    # ------------------------------------------------------------------ main
    def render(self, tf, s, now: float, dt: float) -> np.ndarray:
        t0 = time.perf_counter()
        self._s = s
        frame = tf.frame
        h, w = frame.shape[:2]
        if self.size != (w, h):
            self._alloc(w, h)
        fresh = tf.frame_id != self.last_fid
        self.last_fid = tf.frame_id
        fx, trail, paint = self.fx, self.trail, self.paint
        fx[:] = 0
        k_int = float(s.particle_intensity)
        P, S, A = self._palette(s, now)
        WHITE = (255, 255, 255)

        # persistent feedback buffers fade over time
        tp = max(0.05, float(s.trail_persistence))
        # feedback buffers only cost time while they're in use (or still fading out)
        use_trail = s.fx("fingertip_trails") or self._trail_live
        use_paint = s.fx("light_painting") or self._paint_live
        if use_trail:
            f = 0.04 ** (dt / tp)
            cv2.addWeighted(trail, f, trail, 0, -1.0, dst=trail)
            self._trail_live = s.fx("fingertip_trails") or bool(trail[::8, ::8].any())
        if use_paint:
            f2 = 0.04 ** (dt / (tp * 4 + 1.5))
            cv2.addWeighted(paint, f2, paint, 0, -1.0, dst=paint)
            self._paint_live = s.fx("light_painting") or bool(paint[::8, ::8].any())

        self.labels = []
        if fresh:
            self.strums = []
        hands = tf.hands
        scale = np.array([w, h], np.float32)
        hp = {hd.id: hd.pts[:, :2] * scale for hd in hands}
        attractors = []

        # ---------------------------------------------------------- per hand
        live_ids = set()
        for hd in hands:
            g = hd.gesture
            if g is None:
                continue
            live_ids.add(hd.id)
            st = self.hand_fx.setdefault(hd.id, _HandFx())
            p = hp[hd.id]
            ease = min(1.0, dt * 8)
            st.open += ((1.0 if g.name == "open" else 0.0) - st.open) * ease
            st.fist += ((1.0 if g.name == "fist" else 0.0) - st.fist) * ease
            st.pinch += ((1.0 if g.pinch else 0.0) - st.pinch) * min(1.0, dt * 14)

            # fingertip moves for strumming the strings (not while that hand is pinching)
            if fresh and st.prev_tips is not None and not g.pinch and st.grab is None:
                dtf = max(1e-3, tf.t - getattr(st, "prev_t", tf.t - 1 / 30))
                for i in (1, 2, 3, 4):
                    a0, a1 = st.prev_tips[i], p[TIPS[i]]
                    mv = float(np.linalg.norm(a1 - a0))
                    spd = mv / dtf
                    # only deliberate swipes play: slow drifting hands pass through silently
                    if spd > w * 0.35 and mv < w * 0.35:
                        vel = float(np.clip(spd / (w * 2.2), 0.2, 1.0))
                        self.strums.append((a0.copy(), a1.copy(), vel))
            if fresh:
                st.prev_t = tf.t

            # fingertip trails (feedback buffer)
            if fresh and s.fx("fingertip_trails"):
                if st.prev_tips is not None:
                    for i, tip in enumerate(TIPS):
                        c = D.mix(S, P, i / 4)
                        D.line(trail, st.prev_tips[i], p[tip], c, 2)
                st.prev_tips = p[TIPS].copy()
            elif fresh:
                st.prev_tips = p[TIPS].copy()

            # light painting with the index finger
            if s.fx("light_painting") and g.name == "point":
                c = D.hue_shift(P, now * 90)
                prev = getattr(st, "paint_prev", None)
                if prev is not None and np.linalg.norm(prev - p[8]) < w * 0.2:
                    D.line(paint, prev, p[8], c, 4)
                    D.line(paint, prev, p[8], WHITE, 1)
                st.paint_prev = p[8].copy()
            else:
                st.paint_prev = None

            # movement particles
            if s.fx("particles"):
                sp = g.speed
                rate = k_int * min(3.0, sp / 500.0) * dt * 60
                if rate > 0.2:
                    for tip in (8, 12):
                        self.particles.emit(p[tip], self.rng.poisson(rate * 2), D.mix(S, WHITE, 0.3),
                                            speed=(20, 160), life=(0.3, 0.9), drag=1.8,
                                            base_vel=tuple(g.velocity * 0.25), color2=P)
                if g.fast and now - st.last_burst > 0.35:
                    st.last_burst = now
                    n = int(140 * k_int * min(2.0, g.speed / 1500))
                    self._burst(g.palm, n, (P, S), speed=(200, 800), wave=False, s=s)
                    self.events.append("FAST MOVE")

            # open palm energy field
            if s.fx("geometry"):
                D.energy_field(fx, g.palm, g.size * 0.95, now, P, S, A, st.open)
                if st.open > 0.5 and s.fx("particles"):
                    self.particles.emit(g.palm, self.rng.poisson(1.5 * k_int * dt * 60), S,
                                        speed=(60, 160), life=(0.5, 1.0), drag=0.5, color2=P)

            # fist: compress particles into a sphere
            if g.name == "fist":
                if st.fist_since is None:
                    st.fist_since = now
                held = now - st.fist_since
                comp = min(1.0, held / 0.8)
                if s.fx("fist_sphere"):
                    D.sphere(fx, g.palm, g.size * (0.95 - 0.5 * comp), now * (1 + 2 * comp), P, S, st.fist)
                    attractors.append((tuple(g.palm), 2600.0 * (0.5 + comp), w * 0.35, 900.0))
                    if s.fx("particles"):
                        ang = self.rng.uniform(0, 2 * np.pi, 3)
                        src = g.palm + np.stack([np.cos(ang), np.sin(ang)], 1) * g.size * 2.2
                        self.particles.emit(src, int(3 * k_int), S, speed=(0, 30), life=(0.8, 1.4),
                                            drag=0.8, color2=P)
            else:
                if st.fist_since is not None and now - st.fist_since > 0.6 and s.fx("fist_sphere"):
                    self._burst(g.palm, int(320 * k_int), (P, WHITE), speed=(300, 1100), s=s, strength=1.2)
                    self.events.append("RELEASE")
                st.fist_since = None

            # pinch an existing string's end to drag it (re-tune) — drop it on the other end to delete
            if s.fx("plasma_beam"):
                self._grab(st, g, now, w, s)

            # single-hand pinch energy core
            if s.fx("pinch_core") and not tf.two_hand.get("both_pinch") and st.grab is None:
                D.energy_core(fx, g.pinch_point, now, P, S, st.pinch, size=max(0.6, g.size / 120))
                if g.pinch and s.fx("particles"):
                    self.particles.emit(g.pinch_point, self.rng.poisson(1.2 * k_int * dt * 60), WHITE,
                                        speed=(40, 200), life=(0.2, 0.6), drag=2.0, color2=P)

            # peace: shift palette
            if g.name == "peace" and g.held > 0.3 and not getattr(st, "peace_done", False):
                st.peace_done = True
                self.hue_offset = (self.hue_offset + 60) % 360
                self._burst((p[8] + p[12]) / 2, int(120 * k_int), (S, P), speed=(150, 500), wave=False, s=s)
                self.events.append("PALETTE SHIFT")
            if g.name != "peace":
                st.peace_done = False

        for hid in [k for k in self.hand_fx if k not in live_ids]:
            del self.hand_fx[hid]

        # ---------------------------------------------------------- two hands
        th = tf.two_hand
        if len(hands) >= 2 and th:
            a, b = hands[0], hands[1]
            ga, gb = a.gesture, b.gesture
            pa, pb = hp[a.id], hp[b.id]
            dn = th["dist_norm"]
            grabbing = any(hf.grab is not None for hf in self.hand_fx.values())
            both = th["both_pinch"] and s.fx("plasma_beam") and not grabbing
            if both:
                p0, p1 = ga.pinch_point, gb.pinch_point
                if self.beam is None:
                    self.beam = [p0, p1, now]
                    self.beam_hands = (a.id, b.id)
                    self.events.append("BEAM")
                self.beam[0], self.beam[1] = p0, p1
                k_in = float(np.clip((now - self.beam[2]) / 0.25, 0.0, 1.0))   # fade in: brief pinches stay subtle
                m = note_for_length(float(np.linalg.norm(p1 - p0)) / w, s.scale, s.root, s.instrument)
                nc = self.note_color(m, s)
                cols = (nc, D.mix(nc, (255, 255, 255), 0.35), self._beam_colors(s, now)[2])
                pts = D.plasma_beam(fx, p0, p1, now, cols, 0.35 + 0.65 * k_in, self.rng)
                if s.fx("note_labels") and k_in > 0.5:
                    self._label(midi_name(m), p0, p1, nc)
                if s.fx("particles") and k_in >= 1.0:
                    self.particles.emit(pts, self.rng.poisson(5 * k_int * dt * 60), WHITE, speed=(30, 220),
                                        life=(0.2, 0.7), drag=2.5, color2=self._beam_colors(s, now)[0])
            else:
                self._release_beam(now, s)

            close = dn < 0.14
            if not both and s.fx("lightning"):
                k = float(np.clip((0.5 - dn) / 0.32, 0, 1))
                if th["state"] == "approaching":
                    k = min(1.0, k + 0.35)
                if k > 0:
                    nb = 1 + int(k * 4)
                    for tip in TIPS[:nb] if nb < 5 else TIPS:
                        if self.rng.random() < 0.55 + 0.45 * k:
                            D.lightning(fx, pa[tip], pb[tip], D.mix(S, P, self.rng.random()), self.rng, 0.5 + 0.5 * k)
            if close and not self.close_prev and now - self.last_clap > 0.7 and not both:
                self.last_clap = now
                mid = (ga.palm + gb.palm) / 2
                self._burst(mid, int(380 * k_int), (S, P), speed=(300, 1200), s=s, strength=1.4)
                self.events.append("ENERGY BURST")
            self.close_prev = close

            if s.fx("hand_web") and not both:
                kw = float(np.clip((dn - 0.2) / 0.25, 0.25, 1.0))
                for i, tip in enumerate(TIPS):
                    c = D.scale(D.mix(S, P, i / 4), 0.55 * kw)
                    D.line(fx, pa[tip], pb[TIPS[4 - i]], c, 1)       # crossed web (like the X lines)
                    D.line(fx, pa[tip], pb[tip], D.scale(c, 0.6), 1)
                    u = (now * 0.6 + i * 0.2) % 1.0
                    D.circle(fx, pa[tip] + (pb[TIPS[4 - i]] - pa[tip]) * u, 2.5, D.scale(WHITE, kw), -1)
        else:
            self._release_beam(now, s)
            self.close_prev = False

        # ---------------------------------------------------------- hung strings
        if s.fx("plasma_beam") and self.strings:
            self._update_strings(fx, s, hands, hp, now, dt, fresh)
        self.ripples = [r for r in self.ripples if now - r[1] < 0.45]
        for pos, t0r, col in self.ripples:
            a = (now - t0r) / 0.45
            D.circle(fx, pos, 6 + 34 * a, D.scale(col, 1 - a), 2)

        # ---------------------------------------------------------- body / face
        pose = tf.pose
        if pose is not None and (s.fx("skeleton_body") or s.fx("body_links")):
            pp = pose[:, :2] * scale
            vis = pose[:, 3] > 0.5
            if s.fx("body_links"):
                anchors = []
                for side, (sh, wr) in enumerate(((11, 15), (12, 16))):
                    if vis[sh]:
                        tgt = None
                        for hd in hands:  # snap link to the tracked hand nearest the pose wrist
                            if np.linalg.norm(hd.gesture.palm - pp[wr]) < w * 0.12:
                                tgt = hd.gesture.palm
                        if tgt is None and vis[wr]:
                            tgt = pp[wr]
                        if tgt is not None:
                            anchors.append(tgt)
                            self._pulse_link(fx, pp[sh], tgt, now, side, S, P)
                if len(anchors) == 2:
                    self._pulse_link(fx, anchors[0], anchors[1], now, 3, P, S)
                if vis[0] and vis[11] and vis[12]:
                    neck = (pp[11] + pp[12]) / 2
                    self._pulse_link(fx, neck, pp[0], now, 5, A, S)
            if s.fx("skeleton_body"):
                for i, j in POSE_CONNECTIONS:
                    if vis[i] and vis[j]:
                        D.line(fx, pp[i], pp[j], D.scale(S, 0.9), 2)
                for j in POSE_JOINTS:
                    if vis[j]:
                        D.circle(fx, pp[j], 4, WHITE, 1)

        if tf.face is not None and s.fx("face_mesh") and len(FACE_SEGS):
            fp = tf.face[:, :2] * scale
            segs = fp[FACE_SEGS]
            if FACE_SEGS.max() < len(fp):
                cv2.polylines(fx, list(D._sp(segs)), False, D.scale(S, 0.75), 1, D.AA, D.SHIFT)

        # ---------------------------------------------------------- particles
        self.particles.update(dt, attractors)
        if s.fx("particles") or self.particles.alive:
            self.particles.draw(fx, 1.0)

        # light painting + trails into the fx layer (so they bloom too)
        if use_trail:
            cv2.add(fx, trail, dst=fx)
        if use_paint:
            cv2.add(fx, paint, dst=fx)

        # ---------------------------------------------------------- shockwave rings
        self.waves = [wv for wv in self.waves if now - wv.t0 < wv.life]
        for wv in self.waves:
            age = (now - wv.t0) / wv.life
            R = age * w * 0.45 * wv.strength
            D.circle(fx, wv.c, R, D.scale(WHITE, (1 - age) * 0.8), 2)

        # ---------------------------------------------------------- composite
        dim = float(np.clip(s.camera_dim, 0, 0.95))
        out = cv2.convertScaleAbs(frame, alpha=1.0 - dim) if dim > 0 else frame.copy()
        if s.fx("bloom") and s.glow > 0:
            q = cv2.resize(fx, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
            b1 = cv2.GaussianBlur(q, (0, 0), 3)
            if getattr(s, "performance", False):
                bloom = cv2.convertScaleAbs(b1, alpha=2.6 * s.glow)        # single-level glow
            else:
                e = cv2.resize(q, (w // 16, h // 16), interpolation=cv2.INTER_AREA)
                e = cv2.GaussianBlur(e, (0, 0), 3)
                e = cv2.resize(e, (w // 4, h // 4), interpolation=cv2.INTER_LINEAR)
                bloom = cv2.addWeighted(b1, 1.5 * s.glow, e, 2.2 * s.glow, 0)
            bloom = cv2.resize(bloom, (w, h), interpolation=cv2.INTER_LINEAR)
            cv2.add(out, bloom, dst=out)
        cv2.add(out, fx, dst=out)

        if self.waves and s.fx("shockwave"):
            out = self._distort(out, now)

        # crisp skeleton on top (reference look: green bones, red joints)
        if s.fx("skeleton_hands"):
            for hd in hands:
                self._skeleton(out, hp[hd.id], hd, s, A)

        for text, pos, color, pop in self.labels:
            self._tag(out, text, pos, color, pop)

        self.render_ms = (time.perf_counter() - t0) * 1000
        self.last_out = out
        return out

    # ------------------------------------------------------------------ pieces
    def _skeleton(self, out, p, hd, s, A):
        if s.skeleton_style == "Classic":
            bone, joint, jr = (40, 215, 40), (30, 30, 225), 4
        else:
            bone, joint, jr = A, (255, 255, 255), 3
        segs = np.array([[p[i], p[j]] for i, j in HAND_CONNECTIONS], np.float32)
        cv2.polylines(out, list(D._sp(segs)), False, bone, 2, D.AA, D.SHIFT)
        for i in range(21):
            D.circle(out, p[i], jr, joint, -1)
        g = hd.gesture
        if g is not None and g.pinch:
            D.circle(out, g.pinch_point, 7, (255, 255, 255), 1)
        else:
            D.circle(out, p[8], 6, (255, 255, 255), 1)

    def _pulse_link(self, fx, a, b, t, seed, c1, c2):
        D.line(fx, a, b, D.scale(c1, 0.45), 1)
        for j in range(3):
            u = (t * 0.7 + j / 3 + seed * 0.13) % 1.0
            D.circle(fx, a + (b - a) * u, 3, c2, -1)

    def _play(self, st, vel):
        syn = self.synth
        if syn is None:
            return
        mid = (st.p0 + st.p1) / 2
        pan = float(mid[0] / max(1, self.size[0]) * 2 - 1) * 0.8
        syn.pluck(st.midi, vel, pan)
        if self._s is not None:
            b, g, r = self.note_color(st.midi, self._s)
            self.note_history.append((midi_name(st.midi), f"#{r:02x}{g:02x}{b:02x}", time.time(), vel))

    @staticmethod
    def _tag(out, text, pos, color, pop):
        """Note name on a small dark rounded tag with a coloured outline — readable on any background."""
        fs = 0.62 + 0.3 * pop
        th_ = 2 if pop > 0.4 else 1
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, fs, th_)
        px, py = 9, 6
        x0, y0 = int(pos[0] - tw / 2 - px), int(pos[1] - th / 2 - py)
        x1, y1 = int(pos[0] + tw / 2 + px), int(pos[1] + th / 2 + py)
        h, w = out.shape[:2]
        if x1 < 0 or y1 < 0 or x0 >= w or y0 >= h:
            return
        if x0 < 0 or y0 < 0 or x1 >= w or y1 >= h:
            return
        r = (y1 - y0) // 2
        cy = (y0 + y1) // 2
        roi = out[y0:y1 + 1, x0:x1 + 1]
        mask = np.zeros(roi.shape[:2], np.uint8)
        cv2.rectangle(mask, (r, 0), (x1 - x0 - r, y1 - y0), 255, -1)
        cv2.circle(mask, (r, r), r, 255, -1, cv2.LINE_AA)
        cv2.circle(mask, (x1 - x0 - r, r), r, 255, -1, cv2.LINE_AA)
        m = (mask.astype(np.float32) / 255.0 * 0.78)[:, :, None]
        roi[:] = (roi * (1 - m)).astype(np.uint8)             # dark translucent pill
        cv2.line(out, (x0 + r, y0), (x1 - r, y0), color, 1, cv2.LINE_AA)
        cv2.line(out, (x0 + r, y1), (x1 - r, y1), color, 1, cv2.LINE_AA)
        cv2.ellipse(out, (x0 + r, cy), (r, r), 0, 90, 270, color, 1, cv2.LINE_AA)
        cv2.ellipse(out, (x1 - r, cy), (r, r), 0, -90, 90, color, 1, cv2.LINE_AA)
        org = (int(pos[0] - tw / 2), int(pos[1] + th / 2))
        cv2.putText(out, text, org, cv2.FONT_HERSHEY_DUPLEX, fs, D.mix(color, (255, 255, 255), 0.45 + 0.5 * pop),
                    th_, cv2.LINE_AA)

    def _label(self, text, p0, p1, color, pop=0.0):
        p0, p1 = np.asarray(p0, np.float32), np.asarray(p1, np.float32)
        d = p1 - p0
        L = float(np.linalg.norm(d)) + 1e-3
        n = np.array([d[1], -d[0]], np.float32) / L
        if n[1] > 0:
            n = -n                                   # always put the label above the string
        # slide along the string until it doesn't collide with an existing label
        pos = None
        for u in (0.5, 0.35, 0.65, 0.22, 0.78, 0.1, 0.9):
            for side in (1, -1):
                c = p0 + d * u + n * 22 * side
                if all(abs(c[0] - q[0]) > 60 or abs(c[1] - q[1]) > 28 for _, q, _, _ in self.labels):
                    pos = c
                    break
            if pos is not None:
                break
        if pos is None:
            pos = (p0 + p1) / 2 + n * 18
        self.labels.append((text, pos, color, pop))

    def _grab(self, hf, g, now, w, s):
        started = g.pinch and not hf.was_pinch
        hf.was_pinch = g.pinch
        if hf.grab is None:
            if not started or not self.strings:
                return
            best, bd = None, max(30.0, w * 0.03)
            for st in self.strings:
                for e, ep in enumerate((st.p0, st.p1)):
                    dd = float(np.linalg.norm(ep - g.pinch_point))
                    if dd < bd:
                        best, bd = (st, e), dd
            if best:
                hf.grab = best
                self.events.append("GRAB")
            return
        st, e = hf.grab
        if st not in self.strings:
            hf.grab = None
            return
        if g.pinch:
            if e == 0:
                st.p0 = g.pinch_point.copy()
            else:
                st.p1 = g.pinch_point.copy()
            st.born = now
            L = float(np.linalg.norm(st.p1 - st.p0))
            if L > w * 0.04:
                m = note_for_length(L / w, s.scale, s.root, s.instrument)
                if m != st.midi:                    # slide through the notes while re-tuning
                    st.midi = m
                    st.pluck_t, st.pluck_amp = now, min(10.0, L * 0.02)
                    self._play(st, 0.3)
        else:
            hf.grab = None
            if float(np.linalg.norm(st.p1 - st.p0)) < w * 0.04:   # collapsed onto itself → delete
                self.strings.remove(st)
                if s.fx("particles"):
                    self.particles.emit(st.p0, 40, self.note_color(st.midi, s), speed=(80, 400), life=(0.2, 0.6))
                self.events.append("STRING REMOVED")

    def _release_beam(self, now, s):
        if self.beam is None:
            return
        p0, p1, since = self.beam
        self.beam = None
        w = self.size[0]
        if now - since > 0.35 and np.linalg.norm(p1 - p0) > w * 0.08:
            midi = note_for_length(float(np.linalg.norm(p1 - p0)) / w, s.scale, s.root, s.instrument)
            st = HungString(p0.copy(), p1.copy(), now, (now * 30.0) % 360,
                            float(self.rng.uniform(0, 10)), now, 8.0, midi)
            self.strings.append(st)
            if len(self.strings) > 12:
                self.strings.pop(0)
            self._play(st, 0.45)
            self.events.append("STRING HUNG")

    def _update_strings(self, fx, s, hands, hp, now, dt, fresh):
        life = max(1.0, float(s.string_lifetime))
        keep = []
        tips = []
        for hd in hands:
            if hd.gesture is not None:
                for tip in (8, 12):
                    tips.append((hp[hd.id][tip], hd.gesture.speed))
        for st in self.strings:
            age = now - st.born
            if age > life:
                continue
            keep.append(st)
            fade = 1.0 if age < life * 0.6 else max(0.0, 1 - (age - life * 0.6) / (life * 0.4))
            # strum: a fingertip path crossing the string plucks it
            if fresh and self.strums and now - st.pluck_t > 0.09:
                for a0, a1, vel in self.strums:
                    u = _cross(a0, a1, st.p0, st.p1)
                    if u is not None:
                        L = float(np.linalg.norm(st.p1 - st.p0))
                        st.pluck_t, st.pluck_amp = now, min(22.0, L * 0.035) * (0.4 + 0.6 * vel)
                        self.ripples.append((st.p0 + (st.p1 - st.p0) * u, now, self.note_color(st.midi, s)))
                        st.born = max(st.born, now - life * 0.5)   # playing a string keeps it alive
                        self._play(st, vel)
                        if s.fx("particles"):
                            hit = st.p0 + (st.p1 - st.p0) * u
                            self.particles.emit(hit, int(18 * s.particle_intensity * (0.5 + vel)),
                                                (255, 255, 255), speed=(60, 300), life=(0.15, 0.45),
                                                color2=self.note_color(st.midi, s))
                        break
            age_p = now - st.pluck_t
            amp = st.pluck_amp * math.exp(-age_p * 3.2)
            flash = math.exp(-age_p * 4.0)
            col = self.note_color(st.midi, s)
            grabbed = any(hf.grab is not None and hf.grab[0] is st for hf in self.hand_fx.values())
            bright = (0.55 + 0.45 * flash) * fade
            if grabbed:
                bright = 1.0
            wob = 5.0 + 8.0 * (st.midi - 33) / 51.0        # higher notes wobble faster
            D.taut_string(fx, st.p0, st.p1, age_p, col, amp, wob, bright)
            if s.fx("note_labels"):
                self._label(midi_name(st.midi), st.p0, st.p1, D.scale(col, max(0.45, fade)),
                            pop=flash if not grabbed else 1.0)
        self.strings = keep

    def _distort(self, out, now):
        h, w = out.shape[:2]
        qw, qh = w // 4, h // 4
        if self._grid is None:
            gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
            qx, qy = np.meshgrid(np.arange(qw, dtype=np.float32) * 4, np.arange(qh, dtype=np.float32) * 4)
            self._grid = (gx, gy, qx, qy)
        gx, gy, qx, qy = self._grid
        dx = np.zeros((qh, qw), np.float32)
        dy = np.zeros((qh, qw), np.float32)
        for wv in self.waves:
            age = (now - wv.t0) / wv.life
            R = age * w * 0.45 * wv.strength
            amp = 22.0 * wv.strength * (1 - age) ** 1.5
            rx, ry = qx - wv.c[0], qy - wv.c[1]
            r = np.sqrt(rx * rx + ry * ry) + 1e-3
            ring = np.exp(-((r - R) / 38.0) ** 2) * amp
            dx += rx / r * ring
            dy += ry / r * ring
        mx = gx - cv2.resize(dx, (w, h), interpolation=cv2.INTER_LINEAR)
        my = gy - cv2.resize(dy, (w, h), interpolation=cv2.INTER_LINEAR)
        return cv2.remap(out, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
