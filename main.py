"""VIRTUA STRINGS — play glowing virtual strings in the air with your hands (webcam + MediaPipe).

    python main.py                       # normal launch (webcam)
    python main.py --source clip.mp4     # testing only: use a video file as the camera
"""
import argparse
import os
import sys
import traceback

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")


def check(report):
    """Load everything the app needs without a camera. Used to test packaged builds."""
    try:
        import numpy as np
        import sounddevice
        from PySide6.QtWidgets import QApplication
        from aether import models
        from aether.config import Settings
        from aether.tracking import Tracker, mp
        from aether.ui import icons
        from aether.ui.main_window import MainWindow  # noqa: F401
        app = QApplication(sys.argv[:1])  # noqa: F841
        if icons.pixmap("play").isNull():
            raise RuntimeError("icons did not render")
        errs = models.download() if models.missing_models() else []
        if errs:
            raise RuntimeError("; ".join(errs))
        t = Tracker(None, Settings())
        t._build()
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((360, 640, 3), np.uint8))
        t._hand_lm.detect_for_video(img, 1)
        t._close_models()
        text, code = f"OK (PortAudio: {sounddevice.get_portaudio_version()[1]})", 0
    except Exception:
        text, code = traceback.format_exc(), 1
    with open(report, "w", encoding="utf-8") as f:
        f.write(text)
    return code


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None, help="video file to use instead of a webcam (testing)")
    ap.add_argument("--check", metavar="REPORT", default=None,
                    help="build testing: load the UI, tracker and audio library, write a report, then exit")
    a = ap.parse_args()
    if a.check:
        sys.exit(check(a.check))

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Virtua Strings")
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VirtuaStrings.App")
        except Exception:
            pass
    from pathlib import Path
    from PySide6.QtGui import QIcon
    ico = Path(__file__).resolve().parent / "assets" / "virtua.ico"
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))
    from aether.ui.style import QSS
    app.setStyleSheet(QSS)

    def excepthook(t, v, tb):
        msg = "".join(traceback.format_exception(t, v, tb))
        print(msg, file=sys.stderr)
        try:
            QMessageBox.critical(None, "Virtua Strings error", msg[-2000:])
        except Exception:
            pass

    sys.excepthook = excepthook
    from aether.ui.main_window import MainWindow
    w = MainWindow(video_source=a.source)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
