"""Logo and line icons drawn in code (colours from theme.C)."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QFont

from .theme import C


def logo_pixmap(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(C["accent"]))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.25, size * 0.25)
    pen = QPen(QColor(C["on_accent"]), size * 0.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    s = size / 32
    path = QPainterPath(QPointF(9 * s, 10 * s))
    path.lineTo(23 * s, 10 * s)
    path.lineTo(9 * s, 22 * s)
    path.lineTo(23 * s, 22 * s)
    p.drawPath(path)
    p.end()
    return pm


def app_icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(logo_pixmap(s))
    return ic


def icon(name, color=None, size=18):
    """Small line icons for the sidebar and buttons."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color or C["muted"]), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    k = size / 24
    p.scale(k, k)
    if name == "home":
        path = QPainterPath(QPointF(3, 11))
        for x, y in ((12, 4), (21, 11), (21, 20), (15, 20), (15, 14), (9, 14), (9, 20), (3, 20), (3, 11)):
            path.lineTo(x, y)
        p.drawPath(path)
    elif name == "space":
        p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
        p.drawLine(12, 3, 12, 21)
        p.drawLine(12, 12, 21, 12)
        p.drawLine(3, 15, 12, 15)
    elif name == "apps":
        for x, y in ((3, 3), (14, 3), (3, 14)):
            p.drawRoundedRect(QRectF(x, y, 7, 7), 1.5, 1.5)
        p.drawLine(14, 17.5, 21, 17.5)
    elif name == "trash":
        p.drawLine(4, 7, 20, 7)
        p.drawPolyline([QPointF(9, 7), QPointF(9, 4), QPointF(15, 4), QPointF(15, 7)])
        p.drawPolyline([QPointF(6, 7), QPointF(7, 20), QPointF(17, 20), QPointF(18, 7)])
    elif name == "info":
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.drawLine(12, 11, 12, 16.5)
        p.drawPoint(QPointF(12, 7.8))
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 6.5, 6.5)
        p.drawLine(15.5, 15.5, 20.5, 20.5)
    elif name == "clock":
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.drawPolyline([QPointF(12, 7.5), QPointF(12, 12), QPointF(15, 14)])
    elif name == "restore":
        p.drawArc(QRectF(4, 4, 16, 16), 100 * 16, 290 * 16)
        p.drawPolyline([QPointF(3.5, 5), QPointF(4.5, 10), QPointF(9.5, 9)])
        p.drawPolyline([QPointF(12, 8), QPointF(12, 12), QPointF(14.5, 13.5)])
    elif name == "spark":
        path = QPainterPath(QPointF(12, 3))
        for x, y in ((14, 10), (21, 12), (14, 14), (12, 21), (10, 14), (3, 12), (10, 10), (12, 3)):
            path.lineTo(x, y)
        p.drawPath(path)
    elif name == "broom":
        p.drawLine(QPointF(17, 3), QPointF(12.5, 11))
        path = QPainterPath(QPointF(10, 10))
        for x, y in ((16.5, 13.5), (13, 21), (4, 16), (10, 10)):
            path.lineTo(x, y)
        p.drawPath(path)
        p.drawLine(QPointF(8, 18.2), QPointF(10.5, 14.5))
    elif name == "shield":
        path = QPainterPath(QPointF(12, 3))
        for x, y in ((20, 6), (20, 12), (12, 21), (4, 12), (4, 6), (12, 3)):
            path.lineTo(x, y)
        p.drawPath(path)
    p.end()
    return QIcon(pm)


_avatar_cache = {}


def avatar(text, color, size=28):
    key = (text, color, size)
    if key in _avatar_cache:
        return _avatar_cache[key]
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.25, size * 0.25)
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * 0.42))
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, text)
    p.end()
    ic = QIcon(pm)
    _avatar_cache[key] = ic
    return ic


def swatch(color, size=10):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size, size), 2, 2)
    p.end()
    return QIcon(pm)
