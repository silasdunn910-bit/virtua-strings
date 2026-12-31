"""Headless self-test: runs the full pipeline (camera → tracking → effects) for a few seconds.

Usage:
    python tools/selftest.py                 # uses webcam 0
    python tools/selftest.py --source clip.mp4 --seconds 10 --preset "Full Spectrum"

Saves a contact sheet of rendered frames to captures/ and prints timing/tracking stats.
"""
import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aether.config import CAPTURES_DIR, Settings, apply_preset  # noqa: E402
from aether.engine import Engine  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None, help="video file (testing) instead of webcam index")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=8)
    ap.add_argument("--preset", default="Strings")
    ap.add_argument("--no-mirror", action="store_true")
    a = ap.parse_args()

    s = Settings()
    apply_preset(s, a.preset)
    s.camera_index = a.camera
    s.mirror = not a.no_mirror
    eng = Engine(s)
    eng.start(a.source)
    CAPTURES_DIR.mkdir(exist_ok=True)
    shots, gestures, events = [], {}, {}
    t0 = time.time()
    next_shot = t0 + 1.0
    while time.time() - t0 < a.seconds:
        st = eng.status()
        if st["camera_status"] == "error":
            print("CAMERA ERROR:", st["camera_error"])
            break
        for _, g in st["hands"]:
            gestures[g] = gestures.get(g, 0) + 1
        for e in eng.pop_events():
            events[e] = events.get(e, 0) + 1
        if time.time() >= next_shot:
            _, out = eng.latest()
            if out is not None:
                shots.append(cv2.resize(out, (480, int(480 * out.shape[0] / out.shape[1]))))
            next_shot += a.seconds / 10
        time.sleep(0.03)
    st = eng.status()
    eng.stop()
    print(f"camera:   {st['camera_status']} {st['camera_size']} {st['camera_fps']:.1f} fps")
    print(f"tracker:  {st['tracker_status']} {st['tracker_fps']:.1f} fps, {st['infer_ms']:.1f} ms/frame "
          f"{st['tracker_error']}")
    print(f"renderer: {st['render_fps']:.1f} fps, {st['render_ms']:.1f} ms/frame")
    print("gesture samples:", gestures)
    print("events:", events)
    if shots:
        while len(shots) % 3:
            shots.append(np.zeros_like(shots[0]))
        rows = [np.hstack(shots[i:i + 3]) for i in range(0, len(shots), 3)]
        p = CAPTURES_DIR / "selftest_sheet.jpg"
        cv2.imwrite(str(p), np.vstack(rows))
        print("contact sheet:", p)


if __name__ == "__main__":
    main()
