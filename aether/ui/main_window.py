"""Main application window — VIRTUA STRINGS."""
from __future__ import annotations

import sys
import threading
from datetime import datetime

import cv2
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QLinearGradient, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSlider,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import models
from ..camera import list_cameras
from ..config import (APP_NAME, APP_VERSION, CAPTURES_DIR, EFFECT_KEYS, INSTRUMENTS, MODELS_DIR, PRESETS, ROOTS,
                      SCALES, Settings, apply_preset)
from ..engine import Engine
from . import icons
from .view import AMBER, CYAN, DIM, GREEN, RED, VideoView
from .widgets import Card, Segmented, Toggle

RESOLUTIONS = ["640x480", "960x540", "1280x720", "1920x1080"]


def logo_pixmap(size=64) -> QPixmap:
    """Guitar-pick mark crossed by three glowing strings."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 64
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor("#8b5cf6"))
    g.setColorAt(1, QColor("#22d3ee"))
    from PySide6.QtGui import QPainterPath
    pick = QPainterPath()
    pick.moveTo(32 * s, 60 * s)
    pick.cubicTo(14 * s, 44 * s, 4 * s, 26 * s, 8 * s, 14 * s)
    pick.cubicTo(12 * s, 2 * s, 52 * s, 2 * s, 56 * s, 14 * s)
    pick.cubicTo(60 * s, 26 * s, 50 * s, 44 * s, 32 * s, 60 * s)
    p.fillPath(pick, g)
    for i, a in enumerate((0.95, 0.75, 0.55)):
        y = (22 + i * 9) * s
        p.setPen(QPen(QColor(255, 255, 255, int(255 * a)), max(1.0, 2.2 * s), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(4 * s, y + 4 * s), QPointF(60 * s, y - 4 * s))
    p.end()
    return pm


def make_icon() -> QIcon:
    ic = QIcon()
    for sz in (16, 32, 48, 64, 128, 256):
        ic.addPixmap(logo_pixmap(sz))
    return ic


def dark_title_bar(widget):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        on = ctypes.c_int(1)
        for attr in (20, 19):   # DWMWA_USE_IMMERSIVE_DARK_MODE (new / old builds)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), 4) == 0:
                break
        color = ctypes.c_int(0x000D0908)   # COLORREF 0x00BBGGRR → #08090d caption (Windows 11)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), 4)
    except Exception:
        pass


class _Bridge(QObject):
    frame = Signal()
    cameras = Signal(list)
    progress = Signal(str, float)
    downloaded = Signal(list)


class DownloadDialog(QDialog):
    def __init__(self, parent, bridge: _Bridge):
        super().__init__(parent)
        self.setWindowTitle("Downloading hand-tracking model")
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        t = QLabel("First run: downloading the MediaPipe hand model (~8 MB)…", objectName="Hint")
        lay.addWidget(t)
        self.label = QLabel("")
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        lay.addWidget(self.label)
        lay.addWidget(self.bar)
        self.resize(460, 120)
        bridge.progress.connect(self._on)

    def _on(self, name, frac):
        self.label.setText(name)
        self.bar.setValue(int(frac * 100))


def icon_btn(name, tip, slot, checkable=False):
    b = QPushButton(objectName="IconBtn")
    b.setIcon(icons.icon(name, "#aab1c4", 18))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setCheckable(checkable)
    b.clicked.connect(slot)
    return b


class MainWindow(QMainWindow):
    def __init__(self, video_source: str | None = None):
        super().__init__()
        self.settings = Settings.load()
        self.engine = Engine(self.settings)
        self.video_source = video_source
        self.bridge = _Bridge()
        self.bridge.cameras.connect(self._on_cameras)
        self.bridge.downloaded.connect(self._on_downloaded)
        self.bridge.frame.connect(self._pull_frame, Qt.QueuedConnection)
        self._frame_pending = False
        self.engine.on_frame = self._notify_frame          # push frames to the UI as soon as they exist
        self._last_frame_id = -1
        self._fullscreen = False
        self._sliders = {}
        self._fx_toggles = {}

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon())
        self.resize(1500, 900)
        self._build()
        self._sync_controls()
        dark_title_bar(self)

        self._save_timer = QTimer(self, singleShot=True, interval=600, timeout=self.settings.save)
        self._rebuild_timer = QTimer(self, singleShot=True, interval=400, timeout=self.engine.rebuild_tracker)
        self._restart_timer = QTimer(self, singleShot=True, interval=300, timeout=self._restart)
        self.frame_timer = QTimer(self, interval=100, timeout=self.view.update)   # keeps toasts animating
        self.frame_timer.start()
        self.status_timer = QTimer(self, interval=150, timeout=self._update_status)
        self.status_timer.start()
        self._shortcuts()
        QTimer.singleShot(50, self._startup)

    # ================================================================== layout
    def _build(self):
        root = QWidget(objectName="Root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # ---- top bar
        self.top = QFrame(objectName="TopBar")
        self.top.setFixedHeight(60)
        tl = QHBoxLayout(self.top)
        tl.setContentsMargins(18, 8, 14, 8)
        tl.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(logo_pixmap(30))
        tl.addWidget(mark)
        tl.addSpacing(4)
        tl.addWidget(QLabel("VIRTUA", objectName="Brand"))
        tl.addWidget(QLabel("STRINGS", objectName="BrandSub"))
        tl.addSpacing(20)
        self.pill = QLabel("Offline", objectName="Pill")
        tl.addWidget(self.pill)
        tl.addSpacing(6)
        self.stats = QLabel("", objectName="Stats")
        tl.addWidget(self.stats)
        tl.addStretch(1)
        tl.addWidget(icon_btn("undo", "Undo last string  (Z)", self.undo_string))
        tl.addWidget(icon_btn("trash", "Clear all strings  (C)", self.clear_fx))
        tl.addWidget(icon_btn("camera", "Snapshot  (S)", self.snapshot))
        tl.addWidget(icon_btn("expand", "Fullscreen  (F11)", self.toggle_fullscreen))
        self.b_panel = icon_btn("settings", "Settings  (Tab)", self.toggle_panel, checkable=True)
        tl.addWidget(self.b_panel)
        tl.addSpacing(8)
        self.btn_start = QPushButton(objectName="StartBtn")
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.setToolTip("Start / stop camera  (Space)")
        self.btn_start.clicked.connect(self.toggle_camera)
        tl.addWidget(self.btn_start)
        v.addWidget(self.top)

        # ---- body
        body = QHBoxLayout()
        body.setContentsMargins(14, 0, 0, 14)
        body.setSpacing(14)
        self.view = VideoView()
        self.view.resized.connect(lambda w, h, c: setattr(self.engine, "display", (w, h, c)))
        body.addWidget(self.view, 1)
        self.side = self._build_side()
        body.addWidget(self.side)
        self.side.setVisible(self.settings.panel_open)
        self.b_panel.setChecked(self.settings.panel_open)
        body.setContentsMargins(14, 0, 14 if not self.settings.panel_open else 0, 14)
        v.addLayout(body, 1)

    # ------------------------------------------------------------------ helpers
    def _page(self):
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget(objectName="TabPage")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 10, 10, 10)
        lay.setSpacing(12)
        sc.setWidget(inner)
        return sc, lay

    def _slider(self, card, label, attr, lo, hi, fmt="{:.0%}", tip="", on_change=None):
        row = QHBoxLayout()
        lab = QLabel(label, objectName="FieldLabel")
        lab.setToolTip(tip)
        val = QLabel("", objectName="Value")
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(lab)
        row.addStretch(1)
        row.addWidget(val)
        card.add_layout(row)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, 1000)
        sl.setToolTip(tip)
        sl.setCursor(Qt.PointingHandCursor)
        card.add(sl)

        def changed(i):
            x = lo + (hi - lo) * i / 1000.0
            setattr(self.settings, attr, x)
            val.setText(fmt.format(x))
            self._dirty()
            if on_change:
                on_change()

        sl.valueChanged.connect(changed)
        self._sliders[attr] = (sl, val, lo, hi, fmt)

    def _toggle(self, card, text, attr):
        t = Toggle(text)
        t.toggled.connect(lambda on: (setattr(self.settings, attr, on), self._dirty(), self._after_toggle(attr)))
        card.add(t)
        setattr(self, f"tg_{attr}", t)
        return t

    def _after_toggle(self, attr):
        if attr == "show_hud":
            self.stats.setVisible(self.settings.show_hud)
        elif attr == "mirror" and self.engine.camera:
            self.engine.camera.mirror = self.settings.mirror

    # ------------------------------------------------------------------ side panel
    def _build_side(self):
        side = QFrame(objectName="Side")
        side.setFixedWidth(356)
        outer = QVBoxLayout(side)
        outer.setContentsMargins(0, 0, 4, 0)
        tabs = QTabWidget()
        tabs.tabBar().setDrawBase(False)
        outer.addWidget(tabs)

        # ================= PLAY
        page, lay = self._page()
        tabs.addTab(page, icons.icon("music", "#c4b5fd", 16), "Play")
        c = Card("Instrument")
        self.seg_instrument = Segmented(INSTRUMENTS, columns=2)
        self.seg_instrument.changed.connect(lambda v: self._music_chosen("instrument", v))
        c.add(self.seg_instrument)
        lay.addWidget(c)

        c = Card("Key & scale")
        self.seg_root = Segmented(ROOTS, columns=6, small=True)
        self.seg_root.changed.connect(lambda v: self._music_chosen("root", v))
        c.add(self.seg_root)
        self.scale_combo = QComboBox()
        self.scale_combo.addItems(list(SCALES))
        self.scale_combo.activated.connect(lambda _i: self._music_chosen("scale", self.scale_combo.currentText()))
        c.add(self.scale_combo)
        lay.addWidget(c)

        c = Card("Sound")
        self._toggle(c, "Sound", "sound")
        self._slider(c, "Volume", "volume", 0, 1)
        self._slider(c, "String lifetime", "string_lifetime", 5, 180, "{:.0f} s",
                     tip="How long an untouched string stays. Playing a string keeps it alive.")
        lay.addWidget(c)

        lay.addStretch(1)

        # ================= LOOK
        page, lay = self._page()
        tabs.addTab(page, icons.icon("sparkles", "#c4b5fd", 16), "Look")
        c = Card("Preset")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.preset_btns = {}
        for i, name in enumerate(PRESETS):
            b = QPushButton(name, objectName="Chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=name: self._preset_chosen(n))
            grid.addWidget(b, i // 2, i % 2)
            self.preset_btns[name] = b
        c.add_layout(grid)
        lay.addWidget(c)

        c = Card("Effects")
        essentials = {"skeleton_hands", "plasma_beam", "note_labels", "particles", "pinch_core", "bloom"}
        extras = []
        for k, label in EFFECT_KEYS:
            t = Toggle(label.replace("&&", "&"))
            t.toggled.connect(lambda on, key=k: self._fx_toggled(key, on))
            c.add(t)
            self._fx_toggles[k] = t
            if k not in essentials:
                t.hide()
                extras.append(t)
        more = QPushButton("More effects", objectName="Chip")
        more.setCheckable(True)
        more.setCursor(Qt.PointingHandCursor)
        more.toggled.connect(lambda on: ([t.setVisible(on) for t in extras],
                                         more.setText("Fewer effects" if on else "More effects")))
        c.add(more)
        lay.addWidget(c)

        c = Card("Appearance")
        self._slider(c, "Glow", "glow", 0, 2)
        self._slider(c, "Sparks", "particle_intensity", 0, 2)
        self._slider(c, "Trail length", "trail_persistence", 0.1, 5, "{:.1f} s")
        self._slider(c, "Dim camera", "camera_dim", 0, 0.9)
        lab = QLabel("Hand skeleton", objectName="FieldLabel")
        c.add(lab)
        self.seg_skel = Segmented(["Classic", "Neon"])
        self.seg_skel.changed.connect(lambda v: (setattr(self.settings, "skeleton_style", v), self._dirty()))
        c.add(self.seg_skel)
        self._toggle(c, "Animate colours", "hue_cycle")
        self._toggle(c, "Show FPS", "show_hud")
        row = QHBoxLayout()
        self._swatches = {}
        for attr, label in (("primary", "Primary"), ("secondary", "Secondary"), ("accent", "Accent")):
            col = QVBoxLayout()
            col.setSpacing(4)
            b = QPushButton(objectName="Swatch")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=attr: self._pick_color(a))
            col.addWidget(b, 0, Qt.AlignHCenter)
            l2 = QLabel(label, objectName="Hint")
            l2.setAlignment(Qt.AlignHCenter)
            col.addWidget(l2)
            row.addLayout(col)
            self._swatches[attr] = b
        c.add_layout(row)
        lay.addWidget(c)
        lay.addStretch(1)

        # ================= SETUP
        page, lay = self._page()
        tabs.addTab(page, icons.icon("settings", "#c4b5fd", 16), "Setup")
        c = Card("Camera")
        row = QHBoxLayout()
        self.cam_combo = QComboBox()
        self.cam_combo.addItem("Scanning…", -1)
        self.cam_combo.activated.connect(self._camera_chosen)
        rb = QPushButton()
        rb.setIcon(icons.icon("refresh", "#aab1c4", 16))
        rb.setToolTip("Rescan cameras")
        rb.setFixedWidth(40)
        rb.clicked.connect(self._scan_cameras)
        row.addWidget(self.cam_combo, 1)
        row.addWidget(rb)
        c.add_layout(row)
        self.res_combo = QComboBox()
        self.res_combo.addItems(RESOLUTIONS)
        self.res_combo.activated.connect(self._res_chosen)
        c.add(self.res_combo)
        self._toggle(c, "Mirror image", "mirror")
        lay.addWidget(c)

        c = Card("Hand tracking")
        self._slider(c, "Sensitivity", "sensitivity", 0, 1,
                     tip="Higher = finds hands more easily and gestures trigger sooner",
                     on_change=lambda: self._rebuild_timer.start())
        self._slider(c, "Smoothing", "smoothing", 0, 1,
                     tip="Higher = steadier when your hands are still. Fast moves stay responsive.",
                     on_change=lambda: self._rebuild_timer.start())
        self._toggle(c, "Performance mode (slower PCs)", "performance")
        lay.addWidget(c)

        c = Card("Gestures")
        how = QLabel("<p style='line-height:155%'>"
                     "<b>Pinch both hands</b> &amp; pull apart — make a string<br>"
                     "<b>Swipe a fingertip</b> across it — play (faster = louder)<br>"
                     "<b>Pinch a string's end</b> — drag to re-tune, drop on the other end to delete<br>"
                     "Longer string = lower note</p>", objectName="Hint")
        how.setWordWrap(True)
        c.add(how)
        lay.addWidget(c)

        c = Card("Keyboard")
        keys = QLabel("<p style='line-height:160%'>Space — start / stop<br>Z — undo string &nbsp;·&nbsp; "
                      "C — clear<br>F11 — fullscreen &nbsp;·&nbsp; Tab — panel<br>S — snapshot &nbsp;·&nbsp; "
                      "H — on-screen info</p>", objectName="Hint")
        c.add(keys)
        reset = QPushButton("Reset all settings")
        reset.clicked.connect(self._reset)
        c.add(reset)
        c.add(QLabel(f"{APP_NAME} {APP_VERSION}", objectName="Hint"))
        lay.addWidget(c)
        lay.addStretch(1)
        return side

    def _shortcuts(self):
        for keys, fn in (("F11", self.toggle_fullscreen), ("F", self.toggle_fullscreen),
                         ("Escape", self.exit_fullscreen), ("Tab", self.toggle_panel),
                         ("Space", self.toggle_camera), ("C", self.clear_fx),
                         ("Z", self.undo_string), ("Backspace", self.undo_string), ("S", self.snapshot),
                         ("H", lambda: self.tg_show_hud.setChecked(not self.tg_show_hud.isChecked()))):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setContext(Qt.ApplicationShortcut)
            sc.activated.connect(fn)

    # ================================================================== sync
    def _sync_controls(self):
        s = self.settings
        for attr, (sl, val, lo, hi, fmt) in self._sliders.items():
            x = float(getattr(s, attr))
            sl.blockSignals(True)
            sl.setValue(int(round((x - lo) / (hi - lo) * 1000)))
            sl.blockSignals(False)
            val.setText(fmt.format(x))
        for k, t in self._fx_toggles.items():
            t.blockSignals(True)
            t.setChecked(s.fx(k))
            t.blockSignals(False)
        for attr in ("sound", "hue_cycle", "show_hud", "mirror", "performance"):
            t = getattr(self, f"tg_{attr}")
            t.blockSignals(True)
            t.setChecked(bool(getattr(s, attr)))
            t.blockSignals(False)
        self.stats.setVisible(s.show_hud)
        self.seg_instrument.set(s.instrument)
        self.seg_root.set(s.root)
        self.seg_skel.set(s.skeleton_style)
        for combo, val in ((self.res_combo, s.resolution), (self.scale_combo, s.scale)):
            i = combo.findText(val)
            if i >= 0:
                combo.setCurrentIndex(i)
        for name, b in self.preset_btns.items():
            b.setChecked(name == s.preset)
        for attr, b in self._swatches.items():
            c = getattr(s, attr)
            b.setStyleSheet(f"background: {c}; border: 2px solid #20243a;")
            b.setToolTip(c)

    def _dirty(self):
        self._save_timer.start()

    # ================================================================== handlers
    def _fx_toggled(self, key, on):
        self.settings.effects[key] = on
        self._dirty()

    def _preset_chosen(self, name):
        apply_preset(self.settings, name)
        self._sync_controls()
        self._dirty()
        self.view.toast(f"Preset · {name}")

    def _music_chosen(self, attr, value):
        setattr(self.settings, attr, value)
        self._dirty()
        if attr != "instrument":   # re-tune hung strings to the new scale / key
            from ..audio import note_for_length
            r = self.engine.renderer
            w = max(1, r.size[0])
            for st in r.strings:
                st.midi = note_for_length(float(((st.p1 - st.p0) ** 2).sum() ** 0.5) / w,
                                          self.settings.scale, self.settings.root, self.settings.instrument)
        label = {"instrument": value, "root": f"Key of {value}", "scale": value}[attr]
        self.view.toast(label)

    def _pick_color(self, attr):
        c = QColorDialog.getColor(QColor(getattr(self.settings, attr)), self, f"{attr.title()} colour")
        if c.isValid():
            setattr(self.settings, attr, c.name())
            self._sync_controls()
            self._dirty()

    def _camera_chosen(self, _i):
        idx = self.cam_combo.currentData()
        if idx is None or idx < 0:
            return
        self.settings.camera_index = int(idx)
        self._dirty()
        self._restart_timer.start()

    def _res_chosen(self, _i):
        self.settings.resolution = self.res_combo.currentText()
        self._dirty()
        self._restart_timer.start()

    def _reset(self):
        if QMessageBox.question(self, "Reset", "Reset every setting to its default?") == QMessageBox.Yes:
            cam = self.settings.camera_index
            fresh = Settings()
            fresh.camera_index = cam
            self.settings.__dict__.update(fresh.__dict__)
            self._sync_controls()
            self._dirty()
            self._restart()

    # ================================================================== actions
    def toggle_camera(self):
        if self.engine.running:
            self.engine.stop()
            self.view.set_frame(None)
        else:
            self._start_engine()
        self._update_status()

    def _start_engine(self):
        self.engine.start(self.video_source)
        self._last_frame_id = -1

    def _restart(self):
        if self.engine.running:
            self.engine.stop()
            self._start_engine()

    def undo_string(self):
        if self.engine.renderer.strings:
            self.engine.renderer.undo()
            self.view.toast("String removed")

    def clear_fx(self):
        self.engine.renderer.clear()
        self.view.toast("Cleared")

    def snapshot(self):
        out = self.engine.latest_full()
        if out is None:
            return
        CAPTURES_DIR.mkdir(exist_ok=True)
        path = CAPTURES_DIR / f"virtua_{datetime.now():%Y%m%d_%H%M%S}.png"
        cv2.imwrite(str(path), out)
        self.view.toast("Snapshot saved to captures")

    def toggle_fullscreen(self):
        if self._fullscreen:
            self.exit_fullscreen()
        else:
            self._fullscreen = True
            self._panel_before = self.side.isVisible()
            self.top.hide()
            self.side.hide()
            self.centralWidget().layout().itemAt(1).layout().setContentsMargins(0, 0, 0, 0)
            self.view.set_fullscreen(True)
            self.showFullScreen()

    def exit_fullscreen(self):
        if not self._fullscreen:
            return
        self._fullscreen = False
        self.top.show()
        self.side.setVisible(getattr(self, "_panel_before", True))
        self.centralWidget().layout().itemAt(1).layout().setContentsMargins(
            14, 0, 0 if self.side.isVisible() else 14, 14)
        self.view.set_fullscreen(False)
        self.showNormal()

    def toggle_panel(self):
        if self._fullscreen:
            return
        self.side.setVisible(not self.side.isVisible())
        self.settings.panel_open = self.side.isVisible()
        self.b_panel.setChecked(self.settings.panel_open)
        self._dirty()
        m = self.centralWidget().layout().itemAt(1).layout()
        m.setContentsMargins(14, 0, 0 if self.side.isVisible() else 14, 14)

    # ================================================================== startup
    def _startup(self):
        self._start_after_scan = not models.missing_models()
        if not self._start_after_scan:
            self._download_models()
        self._scan_cameras()

    def _download_models(self):
        self._dlg = DownloadDialog(self, self.bridge)
        self._dlg.show()
        need = models.missing_models()

        def work():
            errs = models.download(need, lambda n, f: self.bridge.progress.emit(n, f))
            self.bridge.downloaded.emit(errs)

        threading.Thread(target=work, daemon=True).start()

    def _on_downloaded(self, errs):
        self._dlg.close()
        if errs:
            QMessageBox.warning(
                self, "Model download failed",
                "Could not download the hand-tracking model:\n\n" + "\n".join(errs) +
                f"\n\nCheck your internet connection and restart, or run Install.bat again. "
                f"You can also place hand_landmarker.task manually in:\n{MODELS_DIR}")
        if not self.engine.running:
            self._start_engine()

    def _scan_cameras(self):
        if self.video_source:
            self.bridge.cameras.emit([(-2, "Video file (test source)")])
            return
        if self.engine.running:   # some drivers refuse a second open while streaming
            self.engine.stop()
            self._scan_running_before = True
        else:
            self._scan_running_before = False
        self.cam_combo.clear()
        self.cam_combo.addItem("Scanning…", -1)

        def work():
            self.bridge.cameras.emit(list_cameras())

        threading.Thread(target=work, daemon=True).start()

    def _on_cameras(self, cams):
        self.cam_combo.clear()
        if not cams:
            self.cam_combo.addItem("No cameras found", -1)
        for idx, name in cams:
            self.cam_combo.addItem(name, idx)
        i = self.cam_combo.findData(self.settings.camera_index)
        if i >= 0:
            self.cam_combo.setCurrentIndex(i)
        elif cams and cams[0][0] >= 0:
            self.settings.camera_index = cams[0][0]
            self.cam_combo.setCurrentIndex(0)
        start = getattr(self, "_scan_running_before", False) or getattr(self, "_start_after_scan", False)
        self._start_after_scan = False
        if start and not self.engine.running:
            self._start_engine()

    # ================================================================== timers
    def _notify_frame(self):
        # called from the render thread: queue at most one pending UI update (never a backlog)
        if not self._frame_pending:
            self._frame_pending = True
            self.bridge.frame.emit()

    def _pull_frame(self):
        self._frame_pending = False
        fid, out = self.engine.latest()
        if out is not None and fid != self._last_frame_id:
            self._last_frame_id = fid
            self.view.set_frame(out)
        self.engine.pop_events()

    def _set_pill(self, text, color: QColor):
        self.pill.setText(f"●  {text}")
        bg = QColor(color)
        bg.setAlpha(28)
        self.pill.setStyleSheet(f"color: {color.name()}; background: rgba({bg.red()},{bg.green()},{bg.blue()},28);")

    def _update_status(self):
        st = self.engine.status()
        self.view.status = st
        running = st["running"]
        self.btn_start.setText("  Stop" if running else "  Start")
        self.btn_start.setIcon(icons.icon("stop" if running else "play", "#fda4af" if running else "#ffffff", 14))
        if self.btn_start.property("running") != running:
            self.btn_start.setProperty("running", running)
            self.btn_start.style().unpolish(self.btn_start)
            self.btn_start.style().polish(self.btn_start)

        msg, sub = "", ""
        if not running:
            self._set_pill("Offline", DIM)
            msg, sub = "Camera off", "Press Start or Space to begin."
        elif st["camera_status"] == "error":
            self._set_pill("No camera", RED)
            msg = "Camera unavailable"
            sub = (st["camera_error"] + "\n\nPick another camera under Setup, press ↻ to rescan, "
                   "or close other apps using it.")
        elif st["camera_status"] == "starting":
            self._set_pill("Starting", AMBER)
            msg = "Opening camera…"
        elif st.get("camera_black"):
            self._set_pill("Waiting for picture", AMBER)
            msg = "Camera is sending a black picture"
            sub = ("Reconnecting automatically… If you use Camo, make sure the phone is connected and "
                   "showing video in Camo Studio. If OBS Virtual Camera is selected, start it in OBS or "
                   "pick another camera under Setup.")
        elif st["tracker_status"] == "error":
            self._set_pill("Tracking off", RED)
            self.stats.setText(st["tracker_error"][:90])
        elif st["tracker_status"] == "loading":
            self._set_pill("Loading", AMBER)
        else:
            n = len(st["hands"])
            if n:
                self._set_pill(f"Tracking {n} hand{'s' if n > 1 else ''}", GREEN)
            else:
                self._set_pill("Show your hands", AMBER)
        self.view.message, self.view.sub_message = msg, sub
        ready = running and st["tracker_status"] == "ready" and not msg
        self.view.hint = ("Pinch with both hands and pull apart to make a string"
                          if ready and st["strings"] == 0 else "")
        if running and st["tracker_status"] == "ready":
            snd = "sound on" if st["audio_ok"] and self.settings.sound else (
                "muted" if st["audio_ok"] else "no audio device")
            self.stats.setText(f"{st['render_fps']:.0f} fps  ·  {st['infer_ms']:.0f} ms" +
                               ("" if snd == "sound on" else f"  ·  {snd}"))
        elif not running:
            self.stats.setText("")

    # ================================================================== close
    def closeEvent(self, e):
        self.settings.save()
        self.frame_timer.stop()
        self.status_timer.stop()
        self.engine.shutdown()
        super().closeEvent(e)
