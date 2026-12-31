"""Camera capture thread. Always keeps only the newest frame (no queue build-up)."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

IS_WIN = sys.platform == "win32"
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass


def _backends():
    if IS_WIN:
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]
    return [cv2.CAP_ANY]


def list_cameras(max_index: int = 6) -> list[tuple[int, str]]:
    """Probe camera indices. Returns [(index, label)]."""
    found = []
    for i in range(max_index):
        cap = None
        try:
            cap = cv2.VideoCapture(i, _backends()[0])
            if cap is not None and cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None:
                    h, w = frame.shape[:2]
                    found.append((i, f"Camera {i}  ({w}x{h})"))
        except Exception:
            pass
        finally:
            if cap is not None:
                cap.release()
    return found


class CameraWorker(threading.Thread):
    """Reads frames from a webcam index (or a video file, for testing only)."""

    def __init__(self, source: int | str, width: int, height: int, mirror: bool = True):
        super().__init__(daemon=True, name="camera")
        self.source = source
        self.req_w, self.req_h = width, height
        self.mirror = mirror
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._frame_id = 0
        self._halt = threading.Event()
        self.status = "starting"   # starting|live|error|stopped
        self.error = ""
        self.fps = 0.0
        self.actual_size = (0, 0)
        self.black = False      # True while the camera delivers only black frames
        self.reopens = 0

    # -- public ------------------------------------------------------------
    def latest(self) -> tuple[int, np.ndarray | None]:
        with self._lock:
            return self._frame_id, self._frame

    def stop(self):
        self._halt.set()

    # -- internals ---------------------------------------------------------
    def _open(self):
        if isinstance(self.source, str):
            if not Path(self.source).exists():
                return None, f"Video source not found: {self.source}"
            cap = cv2.VideoCapture(self.source)
            return (cap, "") if cap.isOpened() else (None, "Could not open video file")
        last_err = f"No camera found at index {self.source}."
        for be in _backends():
            cap = cv2.VideoCapture(int(self.source), be)
            if not cap.isOpened():
                cap.release()
                continue
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.req_w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.req_h)
            cap.set(cv2.CAP_PROP_FPS, 60)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok = False
            for _ in range(20):  # some cameras need a few reads to warm up
                ok, frame = cap.read()
                if ok and frame is not None:
                    break
                time.sleep(0.05)
            if ok:
                return cap, ""
            cap.release()
            last_err = ("The camera opened but delivered no frames. It may be in use by another "
                        "app, or blocked in Windows Settings > Privacy & security > Camera.")
        return None, last_err

    def run(self):
        cap, err = self._open()
        if cap is None:
            self.status, self.error = "error", err
            return
        is_file = isinstance(self.source, str)
        file_dt = 1.0 / (cap.get(cv2.CAP_PROP_FPS) or 30.0) if is_file else 0.0
        self.status = "live"
        fails = 0
        t_last = time.perf_counter()
        n = 0
        next_t = time.perf_counter()
        black_since = None
        while not self._halt.is_set():
            ok, frame = cap.read()
            if is_file and not ok:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            if not ok or frame is None:
                fails += 1
                if fails > 60:
                    self.status = "error"
                    self.error = "Camera stopped delivering frames (disconnected or taken by another app)."
                    break
                time.sleep(0.01)
                continue
            fails = 0
            # Virtual cameras (Camo, OBS) send pure black until their source is live, and some keep
            # sending black to a client that connected too early. Detect that and reconnect.
            if not is_file:
                if int(frame[::24, ::24].max()) < 12:
                    black_since = black_since or time.perf_counter()
                    self.black = time.perf_counter() - black_since > 1.0
                    if time.perf_counter() - black_since > 3.0:
                        cap.release()
                        time.sleep(0.5)
                        cap, err = self._open()
                        self.reopens += 1
                        black_since = time.perf_counter()
                        if cap is None:
                            self.status, self.error = "error", err
                            return
                        continue
                else:
                    black_since = None
                    self.black = False
            if is_file:
                frame = cv2.resize(frame, (self.req_w, self.req_h), interpolation=cv2.INTER_LINEAR)
            if self.mirror:
                frame = cv2.flip(frame, 1)
            with self._lock:
                self._frame = frame
                self._frame_id += 1
            self.actual_size = (frame.shape[1], frame.shape[0])
            n += 1
            now = time.perf_counter()
            if now - t_last >= 1.0:
                self.fps = n / (now - t_last)
                n, t_last = 0, now
            if is_file:  # pace file playback like a real camera
                next_t += file_dt
                delay = next_t - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
                else:
                    next_t = time.perf_counter()
        cap.release()
        if self.status != "error":
            self.status = "stopped"
