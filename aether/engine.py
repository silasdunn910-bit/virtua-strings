"""Engine: owns camera, tracker and renderer threads. UI-agnostic (also used by the self-test)."""
from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from .audio import StringSynth
from .camera import CameraWorker
from .fx.renderer import Renderer
from .tracking import Tracker


class Engine:
    TARGET_FPS = 60

    def __init__(self, settings):
        self.settings = settings
        self.camera: CameraWorker | None = None
        self.tracker: Tracker | None = None
        self.renderer = Renderer()
        self.synth = StringSynth()
        self.synth.start()
        self.renderer.synth = self.synth
        self._warm_key = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._out: np.ndarray | None = None
        self._out_id = 0
        self.render_fps = 0.0
        self.running = False
        self.last_track = None
        self.display = None        # (w, h, cover) in device pixels; frames are scaled here, off the UI thread
        self.on_frame = None       # callback fired (from the render thread) when a new frame is ready
        self._full = None

    # ------------------------------------------------------------------ control
    def start(self, source=None):
        self.stop()
        s = self.settings
        w, h = s.size()
        src = s.camera_index if source is None else source
        self.camera = CameraWorker(src, w, h, mirror=s.mirror)
        self.camera.start()
        self.tracker = Tracker(self.camera, s)
        self.tracker.start()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="render")
        self._thread.start()
        self.running = True

    def shutdown(self):
        self.stop()
        self.synth.stop()

    def stop(self):
        self._stop.set()
        for th in (self._thread,):
            if th and th.is_alive():
                th.join(timeout=1.0)
        for w in (self.tracker, self.camera):
            if w:
                w.stop()
        for w in (self.tracker, self.camera):
            if w and w.is_alive():
                w.join(timeout=2.0)
        self._thread = None
        self.tracker = self.camera = None
        self.running = False
        self.last_track = None
        self.render_fps = 0.0
        with self._lock:
            self._out = None

    def rebuild_tracker(self):
        if self.tracker:
            self.tracker.request_rebuild()

    def latest(self):
        with self._lock:
            return self._out_id, self._out

    def latest_full(self):
        with self._lock:
            return self._full

    def _fit(self, out):
        d = self.display
        if not d:
            return out
        dw, dh, cover = d
        h, w = out.shape[:2]
        if dw < 16 or dh < 16:
            return out
        sc = max(dw / w, dh / h) if cover else min(dw / w, dh / h)
        if sc >= 1.0 and not cover:
            return out                      # window is bigger than the camera image: let Qt scale it
        sc = min(sc, 1.0)
        nw, nh = max(1, int(round(w * sc))), max(1, int(round(h * sc)))
        if (nw, nh) != (w, h):
            out = cv2.resize(out, (nw, nh), interpolation=cv2.INTER_AREA if sc < 0.5 else cv2.INTER_LINEAR)
        if cover and (nw > dw or nh > dh):
            x0, y0 = (nw - dw) // 2, (nh - dh) // 2
            out = out[y0:y0 + dh, x0:x0 + dw]
        return out

    def status(self) -> dict:
        cam, trk = self.camera, self.tracker
        tf = self.last_track
        return {
            "running": self.running,
            "camera_status": cam.status if cam else "stopped",
            "camera_error": cam.error if cam else "",
            "camera_fps": cam.fps if cam else 0.0,
            "camera_size": cam.actual_size if cam else (0, 0),
            "camera_black": bool(cam and cam.black),
            "tracker_status": trk.status if trk else "stopped",
            "tracker_error": trk.error if trk else "",
            "tracker_fps": trk.fps if trk else 0.0,
            "infer_ms": trk.infer_ms if trk else 0.0,
            "render_fps": self.render_fps,
            "render_ms": self.renderer.render_ms,
            "hands": [(h.id, h.gesture.name if h.gesture else "") for h in tf.hands] if tf else [],
            "two_hand": tf.two_hand.get("state", "") if tf else "",
            "brightness": tf.brightness if tf else 128.0,
            "particles": self.renderer.particles.alive,
            "strings": len(self.renderer.strings),
            "audio_ok": self.synth.ok,
            "notes": list(self.renderer.note_history),
            "audio_error": self.synth.error,
        }

    def pop_events(self) -> list[str]:
        out = []
        ev = self.renderer.events
        while ev:
            out.append(ev.popleft())
        return out

    # ------------------------------------------------------------------ loop
    def _loop(self):
        period = 1.0 / self.TARGET_FPS
        last = time.perf_counter()
        n, t_fps = 0, last
        last_fid = -1
        while not self._stop.is_set():
            now = time.perf_counter()
            tf = self.tracker.latest() if self.tracker else None
            if tf is None:
                # tracker not ready yet (or failed): still show the raw camera feed
                cam = self.camera
                fid, frame = cam.latest() if cam else (0, None)
                if frame is not None and fid != last_fid:
                    last_fid = fid
                    from .tracking import TrackFrame
                    tf = TrackFrame(frame=frame, frame_id=-fid, t=now)
                else:
                    time.sleep(0.005)
                    continue
            self.last_track = tf
            syn = self.synth
            ss = self.settings
            syn.enabled, syn.volume, syn.instrument = ss.sound, ss.volume, ss.instrument
            key = (ss.scale, ss.root, ss.instrument)
            if key != self._warm_key:
                self._warm_key = key
                syn.prewarm(*key)
            dt = min(0.1, max(1e-3, now - last))
            last = now
            try:
                out = self.renderer.render(tf, self.settings, now, dt)
            except Exception as exc:  # never kill the loop over one bad frame
                print("[render] error:", exc)
                import traceback
                traceback.print_exc()
                time.sleep(0.05)
                continue
            shown = self._fit(out)
            with self._lock:
                self._full = out
                self._out = shown
                self._out_id += 1
            cb = self.on_frame
            if cb:
                cb()
            n += 1
            if now - t_fps >= 1.0:
                self.render_fps = n / (now - t_fps)
                n, t_fps = 0, now
            # Render once per fresh tracking result (lowest latency). If no result arrives within one
            # frame period, render anyway so animations stay smooth. Never more than ~TARGET_FPS.
            ev = self.tracker.new_result if self.tracker else None
            if ev is not None:
                ev.wait(period)
                ev.clear()
                spare = (1.0 / 90) - (time.perf_counter() - now)   # hard cap ≈ 90 renders/s
                if spare > 0:
                    time.sleep(spare)
            else:
                wait = period - (time.perf_counter() - now)
                if wait > 0:
                    time.sleep(wait)
