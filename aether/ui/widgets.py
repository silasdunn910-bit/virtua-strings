"""Modern controls: animated toggle switch, segmented button group, section card."""
from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGridLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

ACCENT = QColor("#8b5cf6")
ACCENT2 = QColor("#22d3ee")


class Toggle(QAbstractButton):
    """iOS / Windows 11 style switch with a label on the left."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)
        f = QFont(self.font())
        f.setPixelSize(13)
        self.setFont(f)

    def _get(self):
        return self._pos

    def _set(self, v):
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def setChecked(self, on: bool):  # noqa: N802  (keep Qt naming)
        super().setChecked(on)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def sizeHint(self):
        return QSize(220, 28)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        tw, th = 36, 20
        x0, y0 = w - tw - 2, (h - th) / 2
        track = QPainterPath()
        track.addRoundedRect(QRectF(x0, y0, tw, th), th / 2, th / 2)
        off, on = QColor("#262a36"), ACCENT
        c = QColor(int(off.red() + (on.red() - off.red()) * self._pos),
                   int(off.green() + (on.green() - off.green()) * self._pos),
                   int(off.blue() + (on.blue() - off.blue()) * self._pos))
        p.fillPath(track, c)
        if self.underMouse():
            p.setPen(QPen(QColor(255, 255, 255, 50), 1))
            p.drawPath(track)
        k = th - 6
        kx = x0 + 3 + (tw - k - 6) * self._pos
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(kx, y0 + 3, k, k))
        p.setPen(QColor("#e6ecf5") if self.isEnabled() else QColor("#596173"))
        p.setFont(self.font())
        p.drawText(QRectF(0, 0, x0 - 8, h), Qt.AlignVCenter | Qt.AlignLeft, self.text())

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class Segmented(QWidget):
    """Row/grid of mutually exclusive pill buttons."""
    changed = Signal(str)

    def __init__(self, items, columns: int | None = None, parent=None, small=False):
        super().__init__(parent)
        self.setObjectName("Segmented")
        lay = QGridLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        cols = columns or len(items)
        for i, it in enumerate(items):
            b = QPushButton(it)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setObjectName("SegSmall" if small else "Seg")
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.group.addButton(b)
            lay.addWidget(b, i // cols, i % cols)
            self.buttons[it] = b
            b.clicked.connect(lambda _=False, v=it: self.changed.emit(v))

    def set(self, value: str):
        b = self.buttons.get(value)
        if b:
            b.setChecked(True)


class Card(QFrame):
    """Rounded glass section with a small caps title."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 14)
        self.lay.setSpacing(8)
        if title:
            t = QLabel(title.upper())
            t.setObjectName("CardTitle")
            self.lay.addWidget(t)

    def add(self, w):
        self.lay.addWidget(w)
        return w

    def add_layout(self, l):
        self.lay.addLayout(l)
        return l
