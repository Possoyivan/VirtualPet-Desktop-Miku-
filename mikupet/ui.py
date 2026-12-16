"""Ventanas Qt: mascota, globo de texto y puerro."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFontDatabase, QFontMetrics, QPainter, QPen,
                           QPixmap, QPolygon, QRegion)
from PySide6.QtWidgets import QWidget

_BASE_FLAGS = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus


class PetWindow(QWidget):
    """Ventana sin bordes, transparente y siempre encima, con la forma del sprite."""
    grabbed = Signal(QPointF)
    dragged = Signal(QPointF)
    released = Signal()
    poked = Signal()
    menu_requested = Signal(QPoint)

    def __init__(self, canvas: QSize):
        super().__init__(None, _BASE_FLAGS)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(canvas)
        self._pix: QPixmap | None = None
        self._origin = QPoint()
        self._press: QPointF | None = None
        self._dragging = False

    def set_canvas(self, canvas: QSize) -> None:
        self.setFixedSize(canvas)

    def set_frame(self, pix: QPixmap, origin: QPoint, region: QRegion) -> None:
        self._pix, self._origin = pix, origin
        self.setMask(region.translated(origin))   # solo el sprite recibe clics
        self.update()

    def paintEvent(self, _):
        if self._pix is not None:
            p = QPainter(self)
            p.drawPixmap(self._origin, self._pix)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press, self._dragging = e.globalPosition(), False
        elif e.button() == Qt.RightButton:
            self.menu_requested.emit(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        g = e.globalPosition()
        if not self._dragging:
            if (g - self._press).manhattanLength() < 6:
                return
            self._dragging = True
            self.grabbed.emit(self._press)
        self.dragged.emit(g)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self._press is not None:
            (self.released if self._dragging else self.poked).emit()
            self._press, self._dragging = None, False


class BubbleWindow(QWidget):
    """Globo de texto que sigue a la mascota (no recibe clics)."""
    PAD, TAIL, MAXW = 8, 8, 220

    def __init__(self):
        super().__init__(None, _BASE_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self._font.setPointSize(10)
        self._font.setBold(True)
        self._text = ""
        self._tail_x = 20

    def set_text(self, text: str) -> None:
        if text == self._text:
            return
        self._text = text
        r = QFontMetrics(self._font).boundingRect(
            QRect(0, 0, self.MAXW, 1000), int(Qt.TextWordWrap) | int(Qt.AlignCenter), text)
        self.setFixedSize(r.width() + 2 * self.PAD + 4, r.height() + 2 * self.PAD + self.TAIL + 4)
        self.update()

    def place(self, anchor_x: float, bottom_y: float, avail: QRect) -> None:
        x = int(anchor_x - self.width() / 2)
        x = max(avail.left(), min(x, avail.right() - self.width()))
        y = max(avail.top(), int(bottom_y - self.height()))
        self._tail_x = int(max(14, min(anchor_x - x, self.width() - 14)))
        self.move(x, y)

    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width(), self.height() - self.TAIL
        p.setPen(QPen(QColor(35, 40, 60), 2))
        p.setBrush(QColor(250, 252, 255))
        p.drawRoundedRect(1, 1, w - 2, h - 2, 6, 6)
        tx = self._tail_x
        p.drawPolygon(QPolygon([QPoint(tx - 6, h - 2), QPoint(tx + 6, h - 2), QPoint(tx, h + self.TAIL - 2)]))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(250, 252, 255))
        p.drawRect(tx - 5, h - 4, 11, 3)      # tapa la unión globo/cola
        p.setPen(QColor(30, 35, 55))
        p.setFont(self._font)
        p.drawText(QRect(self.PAD, self.PAD, w - 2 * self.PAD, h - 2 * self.PAD),
                   int(Qt.TextWordWrap) | int(Qt.AlignCenter), self._text)


class LeekWindow(QWidget):
    """Puerro que cae al suelo (no recibe clics)."""

    def __init__(self, pix: QPixmap):
        super().__init__(None, _BASE_FLAGS | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._pix = pix
        self.setFixedSize(pix.size())

    def paintEvent(self, _):
        QPainter(self).drawPixmap(0, 0, self._pix)
