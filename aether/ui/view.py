"""Video stage: minimal, fast.

Frames arrive already scaled to this widget's size (the render thread does it), so painting is a
straight 1:1 blit. Rounded corners are drawn as a cached mask instead of clipping every frame.
"""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import icons

CYAN = QColor("#22d3ee")
GREEN = QColor("#4ade80")
AMBER = QColor("#fbbf24")
RED = QColor("#fb7185")
DIM = QColor("#7b8296")
VIOLET = QColor("#a78bfa")
BG = QColor("#08090d")


class VideoView(QWidget):
    resized = Signal(int, int, bool)     # device-pixel size + cover mode → engine scales frames to it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 300)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._img: QImage | None = None
        self._arr = None
        self.status: dict = {}
        self.message = ""
        self.sub_message = ""
        self.hint = ""
        self.toasts: list[tuple[str, float]] = []
        self.fullscreen = False
        self._mask = None
        self.ui = QFont()
        self.ui.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter"])
        self.ui.setPixelSize(13)

    # ------------------------------------------------------------------ data
    def set_frame(self, arr: np.ndarray | None):
        if arr is None:
            self._img, self._arr = None, None
        else:
            arr = np.ascontiguousarray(arr)
            h, w = arr.shape[:2]
            self._arr = arr
            img = QImage(arr.data, w, h, arr.strides[0], QImage.Format_BGR888)
            img.setDevicePixelRatio(self.devicePixelRatioF())
            self._img = img
        self.update()

    def toast(self, text: str):
        now = time.time()
        self.toasts = [(t, ts) for t, ts in self.toasts if now - ts < 1.4 and t != text][-1:]
        self.toasts.append((text, now))
        self.update()

    def set_fullscreen(self, on: bool):
        self.fullscreen = on
        self._mask = None
        self._emit_size()

    def _emit_size(self):
        d = self.devicePixelRatioF()
        self.resized.emit(int(self.width() * d), int(self.height() * d), self.fullscreen)

    def resizeEvent(self, e):
        self._mask = None
        self._emit_size()
        super().resizeEvent(e)

    def showEvent(self, e):
        self._emit_size()
        super().showEvent(e)

    # ------------------------------------------------------------------ paint
    def _corner_mask(self):
        if self._mask is None:
            full = QPainterPath()
            full.addRect(QRectF(self.rect()))
            rounded = QPainterPath()
            r = 0 if self.fullscreen else 18
            rounded.addRoundedRect(QRectF(self.rect()), r, r)
            self._mask = (full.subtracted(rounded), rounded)
        return self._mask

    def paintEvent(self, _):
        p = QPainter(self)
        full = QRectF(self.rect())
        p.fillRect(full, QColor("#0c0d13"))
        if self._img is not None:
            dpr = self._img.devicePixelRatio()
            iw, ih = self._img.width() / dpr, self._img.height() / dpr
            if abs(iw - full.width()) <= 2 or abs(ih - full.height()) <= 2:
                # already sized by the render thread → fast unscaled blit
                p.drawImage(int((full.width() - iw) / 2), int((full.height() - ih) / 2), self._img)
            else:   # window bigger than the camera image (or mid-resize): let Qt scale it smoothly
                s = (max if self.fullscreen else min)(full.width() / iw, full.height() / ih)
                p.setRenderHint(QPainter.SmoothPixmapTransform, True)
                p.drawImage(QRectF((full.width() - iw * s) / 2, (full.height() - ih * s) / 2, iw * s, ih * s),
                            self._img)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self.message:
            self._center_msg(p, full)
        self._overlays(p, full)
        self._toasts(p, full)
        corners, rounded = self._corner_mask()
        if not self.fullscreen:
            p.fillPath(corners, BG)
            p.setPen(QPen(QColor("#171a24"), 1))
            p.drawPath(rounded)
        p.end()

    def _center_msg(self, p, r):
        f = QFont(self.ui)
        f.setPixelSize(20)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor("#f1f4fa"))
        p.drawText(r.adjusted(40, 0, -40, -10), Qt.AlignCenter, self.message)
        if self.sub_message:
            f.setPixelSize(13)
            f.setWeight(QFont.Normal)
            p.setFont(f)
            p.setPen(DIM)
            p.drawText(r.adjusted(80, 70, -80, 0), Qt.AlignHCenter | Qt.AlignVCenter | Qt.TextWordWrap,
                       self.sub_message)

    def _glass(self, p, rect: QRectF, border=None):
        path = QPainterPath()
        path.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.fillPath(path, QColor(8, 9, 13, 190))
        p.setPen(QPen(border or QColor(255, 255, 255, 26), 1))
        p.drawPath(path)

    def _overlays(self, p, r):
        st = self.status
        if not st or not st.get("running"):
            return
        now = time.time()
        notes = [n for n in st.get("notes", []) if now - n[2] < 6.0][-8:]
        f = QFont(self.ui)
        if notes:   # ---- now-playing strip
            f.setPixelSize(15)
            f.setWeight(QFont.Bold)
            p.setFont(f)
            fm = p.fontMetrics()
            ws = [fm.horizontalAdvance(n[0]) + 26 for n in notes]
            total = sum(ws) + 8 * (len(ws) - 1) + 44
            x = r.center().x() - total / 2
            y = r.bottom() - 62
            self._glass(p, QRectF(x - 8, y - 8, total + 16, 48))
            p.drawPixmap(int(x + 4), int(y + 7), icons.pixmap("music", 18, "#a78bfa"))
            x += 36
            for (name, col, ts, vel), w in zip(notes, ws):
                age = now - ts
                a = max(0.25, 1.0 - age / 6.0)
                c = QColor(col)
                rect = QRectF(x, y, w, 32)
                path = QPainterPath()
                path.addRoundedRect(rect, 10, 10)
                bg = QColor(c)
                bg.setAlphaF(min(1.0, 0.2 * a + (0.35 if age < 0.25 else 0)))
                p.fillPath(path, bg)
                c.setAlphaF(a)
                p.setPen(QPen(c, 1.2))
                p.drawPath(path)
                txt = QColor("#ffffff")
                txt.setAlphaF(a)
                p.setPen(txt)
                p.drawText(rect, Qt.AlignCenter, name)
                x += w + 8
        elif self.hint:   # ---- first-step hint
            f.setPixelSize(13)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            fm = p.fontMetrics()
            w = fm.horizontalAdvance(self.hint) + 56
            rect = QRectF(r.center().x() - w / 2, r.bottom() - 58, w, 36)
            self._glass(p, rect)
            p.drawPixmap(int(rect.left() + 14), int(rect.top() + 9), icons.pixmap("hand", 18, "#a78bfa"))
            p.setPen(QColor("#d6dbe6"))
            p.drawText(rect.adjusted(40, 0, -12, 0), Qt.AlignVCenter, self.hint)
        if st.get("camera_status") == "live" and st.get("brightness", 128) < 45 and not st.get("camera_black"):
            f.setPixelSize(12)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            text = "Low light — tracking may suffer"
            w = p.fontMetrics().horizontalAdvance(text) + 24
            rect = QRectF(r.right() - w - 16, r.top() + 16, w, 28)
            self._glass(p, rect, border=AMBER)
            p.setPen(AMBER)
            p.drawText(rect, Qt.AlignCenter, text)

    def _toasts(self, p, r):
        now = time.time()
        self.toasts = [(t, ts) for t, ts in self.toasts if now - ts < 1.4]
        if not self.toasts:
            return
        f = QFont(self.ui)
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        fm = p.fontMetrics()
        t, ts = self.toasts[-1]
        a = max(0.0, 1 - (now - ts) / 1.4)
        w = fm.horizontalAdvance(t) + 32
        rect = QRectF(r.center().x() - w / 2, r.top() + 18, w, 30)
        path = QPainterPath()
        path.addRoundedRect(rect, 15, 15)
        p.fillPath(path, QColor(20, 18, 34, int(220 * a)))
        c = QColor("#a78bfa")
        c.setAlphaF(a)
        p.setPen(QPen(c, 1))
        p.drawPath(path)
        tc = QColor("#ffffff")
        tc.setAlphaF(a)
        p.setPen(tc)
        p.drawText(rect, Qt.AlignCenter, t)
