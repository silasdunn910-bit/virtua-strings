"""MediaPipe hand tracking on a background thread.

The tracker always processes the newest camera frame, never a backlog, so inference
can never stall the render loop. Results are smoothed with a One-Euro filter and
hands get stable ids across frames.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import models
from .gestures import GestureTracker, HandGesture

try:
    import mediapipe as mp
    from mediapipe.tasks.python import vision
    from mediapipe.tasks.python.core.base_options import BaseOptions
    MP_ERROR = ""
except Exception as exc:  # pragma: no cover
    mp = vision = BaseOptions = None
    MP_ERROR = f"MediaPipe failed to import: {exc}"


# ----------------------------------------------------------------------------- filters
class OneEuro:
    """Vectorised One-Euro filter (Casiez et al.) over an array of coordinates."""

    def __init__(self, min_cutoff=1.5, beta=0.02, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x = None
        self.dx = None
        self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: np.ndarray, t: float) -> np.ndarray:
        if self.x is None or self.x.shape != x.shape:
            self.x, self.dx, self.t = x.copy(), np.zeros_like(x), t
            return x
        dt = max(t - self.t, 1e-3)
        self.t = t
        dx = (x - self.x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        self.dx = a_d * dx + (1 - a_d) * self.dx
        cutoff = self.min_cutoff + self.beta * np.abs(self.dx)
        tau = 1.0 / (2 * math.pi * cutoff)
        a = 1.0 / (1.0 + tau / dt)
        self.x = a * x + (1 - a) * self.x
        return self.x


# ----------------------------------------------------------------------------- data
@dataclass
class Hand:
    id: int
    pts: np.ndarray            # (21, 3) normalised x, y in [0,1] of the (mirrored) frame, z relative
    label: str                 # "Left" / "Right" (as seen on screen)
    score: float
    gesture: HandGesture = None


@dataclass
class TrackFrame:
    frame: np.ndarray
    frame_id: int
    t: float
    hands: list = field(default_factory=list)
    pose: np.ndarray | None = None      # (33, 4) x, y, z, visibility
    face: np.ndarray | None = None      # (478, 3)
    infer_ms: float = 0.0
    brightness: float = 128.0
    two_hand: dict = field(default_factory=dict)


# ----------------------------------------------------------------------------- tracker
class Tracker(threading.Thread):
    def __init__(self, camera, settings):
        super().__init__(daemon=True, name="tracker")
        self.camera = camera
        self.settings = settings
        self._halt = threading.Event()
        self._lock = threading.Lock()
        self._latest: TrackFrame | None = None
        self.status = "loading"   # loading|ready|error
        self.error = MP_ERROR
        self.fps = 0.0
        self.infer_ms = 0.0
        self._rebuild = threading.Event()
        self.new_result = threading.Event()   # set whenever a fresh TrackFrame is ready
        self._hand_lm = self._pose_lm = self._face_lm = None
        self._slots: dict[int, dict] = {}
        self._next_id = 1
        self._pose_f = OneEuro()
        self._face_f = OneEuro()
        self._ts = 0
        self.gestures = GestureTracker()

    # -- public -------------------------------------------------------------
    def latest(self) -> TrackFrame | None:
        with self._lock:
            return self._latest

    def request_rebuild(self):
        self._rebuild.set()

    def stop(self):
        self._halt.set()

    # -- model management ---------------------------------------------------
    def _close_models(self):
        for lm in (self._hand_lm, self._pose_lm, self._face_lm):
            try:
                if lm:
                    lm.close()
            except Exception:
                pass
        self._hand_lm = self._pose_lm = self._face_lm = None

    def _base(self, kind):
        path = models.model_path(kind)
        if not models.is_valid(path):
            raise FileNotFoundError(f"Model file missing or damaged: {path.name}")
        return BaseOptions(model_asset_path=str(path))

    def _build(self):
        if vision is None:
            raise RuntimeError(MP_ERROR)
        self._close_models()
        s = self.settings
        det = float(np.interp(s.sensitivity, [0, 1], [0.8, 0.3]))   # higher sensitivity → lower threshold
        trk = float(np.interp(s.sensitivity, [0, 1], [0.7, 0.3]))
        RM = vision.RunningMode.VIDEO
        errs = []
        try:
            self._hand_lm = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=self._base("hand"), running_mode=RM, num_hands=2,
                min_hand_detection_confidence=det, min_hand_presence_confidence=det,
                min_tracking_confidence=trk))
        except Exception as exc:
            errs.append(f"hands: {exc}")
        if errs:
            raise RuntimeError("; ".join(errs))
        self.error = ""
        # smoothing: higher setting → lower cutoff
        # min cutoff (Hz) when still; beta opens the filter up during fast motion (units: frame widths/s)
        mc = float(np.interp(self.settings.smoothing, [0, 1], [5.0, 1.0]))
        for f in [self._pose_f, self._face_f] + [sl["filter"] for sl in self._slots.values()]:
            f.min_cutoff = mc
        self._min_cutoff = mc

    # -- hand identity ------------------------------------------------------
    def _assign_hands(self, raw: list, t: float) -> list[Hand]:
        out = []
        used = set()
        for pts, label, score in raw:
            wrist = pts[0, :2]
            best, best_d = None, 0.25
            for hid, sl in self._slots.items():
                if hid in used:
                    continue
                d = float(np.linalg.norm(sl["wrist"] - wrist))
                if d < best_d:
                    best, best_d = hid, d
            if best is None:
                best = self._next_id
                self._next_id += 1
                self._slots[best] = {"filter": OneEuro(min_cutoff=getattr(self, "_min_cutoff", 2.6), beta=15.0)}
            used.add(best)
            sl = self._slots[best]
            sl["wrist"] = wrist
            sl["seen"] = t
            sm = sl["filter"](pts.astype(np.float64), t).astype(np.float32)
            out.append(Hand(best, sm, label, score))
        for hid in [h for h, sl in self._slots.items() if t - sl.get("seen", t) > 0.5]:
            del self._slots[hid]
        return out

    # -- main loop ----------------------------------------------------------
    def run(self):
        try:
            self._build()
            self.status = "ready"
        except Exception as exc:
            self.status, self.error = "error", str(exc)
            return
        last_id = -1
        n, t_fps = 0, time.perf_counter()
        frame_no = 0
        while not self._halt.is_set():
            if self._rebuild.is_set():
                self._rebuild.clear()
                try:
                    self._build()
                    self.status = "ready"
                except Exception as exc:
                    self.status, self.error = "error", str(exc)
                    time.sleep(0.5)
                    continue
            fid, frame = self.camera.latest()
            if frame is None or fid == last_id:
                time.sleep(0.002)
                continue
            last_id = fid
            frame_no += 1
            t0 = time.perf_counter()
            h, w = frame.shape[:2]
            iw = 448 if getattr(self.settings, 'performance', False) else int(self.settings.inference_width)
            small = cv2.resize(frame, (iw, int(h * iw / w)), interpolation=cv2.INTER_AREA) if w > iw else frame
            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            self._ts = max(self._ts + 1, int(t0 * 1000))
            tf = TrackFrame(frame=frame, frame_id=fid, t=t0)
            g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            lit = g[g > 12]   # ignore black letterbox / pillarbox bars (e.g. phone cameras)
            tf.brightness = float(lit.mean()) if lit.size > g.size * 0.15 else float(g.mean())

            try:
                if self._hand_lm:
                    r = self._hand_lm.detect_for_video(img, self._ts)
                    raw = []
                    for lms, hd in zip(r.hand_landmarks, r.handedness):
                        pts = np.array([[p.x, p.y, p.z] for p in lms], dtype=np.float32)
                        cat = hd[0] if hd else None
                        raw.append((pts, cat.category_name if cat else "?", cat.score if cat else 0.0))
                    tf.hands = self._assign_hands(raw, t0)
            except Exception as exc:
                self.error = f"Inference error: {exc}"

            self.gestures.update(tf, w, h, self.settings.sensitivity)
            tf.infer_ms = (time.perf_counter() - t0) * 1000
            self.infer_ms = 0.9 * self.infer_ms + 0.1 * tf.infer_ms if self.infer_ms else tf.infer_ms
            with self._lock:
                self._latest = tf
            self.new_result.set()
            n += 1
            now = time.perf_counter()
            if now - t_fps >= 1.0:
                self.fps = n / (now - t_fps)
                n, t_fps = 0, now
        self._close_models()
