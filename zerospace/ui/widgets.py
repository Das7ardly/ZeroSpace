import html

from PySide6.QtCore import Qt, QRectF, Signal, QSize, QRect, QPoint
from PySide6.QtGui import QColor, QPainter, QFontMetrics, QPen
from PySide6.QtWidgets import (QFrame, QLabel, QVBoxLayout, QHBoxLayout, QWidget, QStyledItemDelegate,
                               QStyleOptionViewItem, QStyle, QApplication, QToolTip, QPushButton, QButtonGroup,
                               QSizePolicy, QLayout)

from .. import fmt, winapps
from ..paths import IS_WIN
from ..treemap import squarify
from .theme import C


HALF_YEAR = 183 * 86400          # "not used in 6+ months"


def usage_color(share):
    """Colour of a drive's usage bar."""
    return C["bad"] if share > 0.9 else C["warn"] if share > 0.8 else C["blue"]


def label(text="", obj=None, wrap=False):
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    if wrap:
        lb.setWordWrap(True)
    return lb


def admin_banner(main, text):
    bar = QFrame()
    bar.setObjectName("Banner")
    ab = QHBoxLayout(bar)
    ab.setContentsMargins(12, 8, 10, 8)
    ab.addWidget(label(text, wrap=True), 1)
    rb = QPushButton("Restart as administrator")
    rb.clicked.connect(main.restart_admin)
    ab.addWidget(rb)
    bar.setVisible(IS_WIN and not winapps.is_admin())
    return bar


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps to the next line when the row
    is full (filter chips on narrow windows)."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, r, test):
        x, y, line = r.x(), r.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            nx = x + hint.width() + self._sp
            if nx - self._sp > r.right() + 1 and line > 0:
                x = r.x()
                y += line + self._sp
                nx = x + hint.width() + self._sp
                line = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x = nx
            line = max(line, hint.height())
        return y + line - r.y()


class ElidedLabel(QLabel):
    """One-line label that shortens itself with … instead of widening the
    window. The full text is in the tooltip. text() returns the full text."""

    def __init__(self, text="", obj=None, mode=Qt.ElideRight, cap=420):
        super().__init__()
        if obj:
            self.setObjectName(obj)
        self._full = ""
        self._mode = mode
        self._cap = cap
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, t):
        self._full = t or ""
        self._apply()
        self.updateGeometry()

    def text(self):
        return self._full

    def _apply(self):
        w = self.contentsRect().width()
        shown = self.fontMetrics().elidedText(self._full, self._mode, w) if w > 0 else self._full
        QLabel.setText(self, shown)
        self.setToolTip(self._full if shown != self._full else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def minimumSizeHint(self):
        return QSize(min(super().minimumSizeHint().width(), 24), super().minimumSizeHint().height())

    def sizeHint(self):
        w = self.fontMetrics().horizontalAdvance(self._full) + 6
        return QSize(min(w, self._cap), super().sizeHint().height())


class Breadcrumb(QLabel):
    """Clickable path parts (root › … › parent › current). Drops middle parts
    to fit the width instead of widening the window."""

    def __init__(self, obj="Muted"):
        super().__init__()
        self.setObjectName(obj)
        self.setTextFormat(Qt.RichText)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.parts = []      # (name, href)

    def set_parts(self, parts):
        self.parts = list(parts)
        self._apply()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def minimumSizeHint(self):
        return QSize(24, super().minimumSizeHint().height())

    def sizeHint(self):
        return QSize(300, super().sizeHint().height())

    def _apply(self):
        fm = self.fontMetrics()
        w = max(self.contentsRect().width(), 40)
        sep = " › "
        n = len(self.parts)
        pick = list(range(n))
        names = [p[0] for p in self.parts]

        def width(idx, gap):
            t = [names[i] for i in idx]
            if gap:
                t.insert(1, "…")
            return fm.horizontalAdvance(sep.join(t))

        gap = False
        while len(pick) > 2 and width(pick, gap) > w:
            pick.pop(1)
            gap = True
        out = []
        for j, i in enumerate(pick):
            name, href = self.parts[i]
            room = w // max(len(pick), 1)
            if fm.horizontalAdvance(name) > room and width(pick, gap) > w:
                name = fm.elidedText(name, Qt.ElideMiddle, max(room, 30))
            out.append(f"<a style='color:{C['text']};text-decoration:none' href='{html.escape(href, quote=True)}'>"
                       f"{html.escape(name)}</a>")
            if j == 0 and gap:
                out.append(f"<span style='color:{C['dim']}'>…</span>")
        QLabel.setText(self, f" <span style='color:{C['dim']}'>›</span> ".join(out))
        self.setToolTip(sep.join(names) if gap else "")


def breakable(path: str) -> str:
    """Let a wrapping label break long paths after \\ / _ (zero-width spaces,
    display only: copy paths with the Copy path menu item)."""
    out = []
    for ch in path or "":
        out.append(ch)
        if ch in "\\/_-.":
            out.append("\u200b")
    return "".join(out)


class LegendRow(QWidget):
    """Coloured legend items in one line; shows as many as fit, the rest are
    in the tooltip. Never makes its parent wider."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []          # (colour, text)
        self.note = ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_items(self, items, note=""):
        self.items = list(items)
        self.note = note
        self.setToolTip("\n".join(t for _, t in self.items))
        self.update()

    def set_text(self, text):
        self.set_items([], text)

    def sizeHint(self):
        return QSize(200, self.fontMetrics().height() + 4)

    def minimumSizeHint(self):
        return QSize(24, self.fontMetrics().height() + 4)

    def paintEvent(self, e):
        with QPainter(self) as p:          # ended even if painting fails, or Qt crashes on exit
            self._paint(p)

    def _paint(self, p):
        fm = self.fontMetrics()
        x, w, h = 0, self.width(), self.height()
        base = (h + fm.ascent() - fm.descent()) // 2
        if not self.items:
            p.setPen(QColor(C["muted"]))
            p.drawText(0, base, fm.elidedText(self.note, Qt.ElideRight, w))
            return
        sq = max(fm.ascent() - 3, 6)
        gap = 12
        n = len(self.items)
        if self.note:        # prefix, e.g. "Last changed:"
            p.setPen(QColor(C["muted"]))
            p.drawText(0, base, self.note)
            x = fm.horizontalAdvance(self.note) + 8
        for i, (col, text) in enumerate(self.items):
            need = sq + 5 + fm.horizontalAdvance(text)
            reserve = 0 if i == n - 1 else gap + fm.horizontalAdvance(f"+{n - i - 1}")
            if x + need + reserve > w:
                if x + fm.horizontalAdvance(f"+{n - i}") <= w:
                    p.setPen(QColor(C["dim"]))
                    p.drawText(x, base, f"+{n - i}")
                break
            p.fillRect(x, (h - sq) // 2, sq, sq, QColor(col))
            x += sq + 5
            p.setPen(QColor(C["muted"]))
            p.drawText(x, base, text)
            x += fm.horizontalAdvance(text) + gap


class Card(QFrame):
    def __init__(self, parent=None, margins=(14, 12, 14, 12), spacing=8):
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*margins)
        self.lay.setSpacing(spacing)


def hbox(*widgets, spacing=8, margins=(0, 0, 0, 0)):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        elif isinstance(x, int):
            lay.addSpacing(x)
        else:
            lay.addWidget(x)
    return w


def segmented(options, current, on_change):
    """options: list of (key, label). Returns a widget."""
    w = QFrame()
    w.setStyleSheet(f"QFrame{{background:{C['surface2']};border:1px solid {C['border']};border-radius:7px;}}"
                    "QPushButton{border:none;border-radius:5px;margin:2px;}")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    grp = QButtonGroup(w)
    grp.setExclusive(True)
    for key, text in options:
        b = QPushButton(text)
        b.setObjectName("Seg")
        b.setCheckable(True)
        b.setChecked(key == current)
        b.clicked.connect(lambda _=False, k=key: on_change(k))
        grp.addButton(b)
        lay.addWidget(b)
    w._group = grp
    return w


class StackBar(QWidget):
    """Horizontal bar made of coloured parts: [(value, color, tooltip)]."""

    def __init__(self, height=10, parent=None):
        super().__init__(parent)
        self.parts = []
        self.total = 1
        self.setFixedHeight(height)
        self.setMouseTracking(True)

    def set_parts(self, parts, total):
        self.parts = parts
        self.total = max(total, 1)
        self.update()

    def paintEvent(self, e):
        with QPainter(self) as p:          # ended even if painting fails, or Qt crashes on exit
            self._paint(p)

    def _paint(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["surface3"]))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setClipRect(r)
        x = 0.0
        for v, col, _ in self.parts:
            w = r.width() * v / self.total
            p.setBrush(QColor(col))
            p.drawRect(QRectF(x, 0, w + 0.5, r.height()))
            x += w

    def mouseMoveEvent(self, e):
        x = 0.0
        for v, col, tip in self.parts:
            w = self.width() * v / self.total
            if x <= e.position().x() < x + w:
                QToolTip.showText(e.globalPosition().toPoint(), tip, self)
                return
            x += w
        QToolTip.hideText()


class BarDelegate(QStyledItemDelegate):
    """Draws the normal cell, then a percentage bar. Value: (fraction, color) in UserRole."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        data = index.data(Qt.UserRole)
        if not data:
            return
        frac, col = data
        r = option.rect.adjusted(6, 0, -6, 0)
        bw = min(80, r.width() - 46)
        bar = QRectF(r.x(), r.center().y() - 4, bw, 8)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(C["surface3"]))
        painter.drawRoundedRect(bar, 4, 4)
        painter.setBrush(QColor(col))
        painter.drawRoundedRect(QRectF(bar.x(), bar.y(), max(2.0, bw * max(0.0, min(frac, 1.0))), 8), 4, 4)
        painter.setPen(QColor(C["muted"]))
        painter.drawText(QRectF(bar.right() + 6, r.y(), 46, r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(max(s.width(), 140), s.height())


class Treemap(QWidget):
    """Two-level squarified treemap of a Node's children."""
    clicked = Signal(object)
    activated = Signal(object)

    def __init__(self, color_fn, parent=None):
        super().__init__(parent)
        self.color_fn = color_fn
        self.base = None
        self.sel = None
        self.rects = []      # (QRectF, node, depth)
        self.setMouseTracking(True)
        self.setMinimumHeight(220)

    def set_base(self, base, sel):
        self.base = base
        self.sel = sel
        self._layout()
        self.update()

    def resizeEvent(self, e):
        self._layout()
        super().resizeEvent(e)

    def _layout(self):
        self.rects = []
        if not self.base or not self.base.children:
            return
        W, H = self.width() - 2, self.height() - 2
        kids = [c for c in self.base.children if c.size > 0][:300]
        for i, x, y, w, h in squarify([c.size for c in kids], 1, 1, W, H):
            n = kids[i]
            r = QRectF(x, y, w, h)
            self.rects.append((r, n, 0))
            if n.children and w > 70 and h > 46:
                sub = [c for c in n.children if c.size > 0][:120]
                inner = r.adjusted(3, 18, -3, -3)
                for j, sx, sy, sw, sh in squarify([c.size for c in sub], inner.x(), inner.y(), inner.width(), inner.height()):
                    self.rects.append((QRectF(sx, sy, sw, sh), sub[j], 1))

    def paintEvent(self, e):
        with QPainter(self) as p:          # ended even if painting fails, or Qt crashes on exit
            self._paint(p)

    def _paint(self, p):
        p.fillRect(self.rect(), QColor(C["surface"]))
        if not self.rects:
            p.setPen(QColor(C["dim"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Scan a drive or folder to see the map")
            return
        fm = QFontMetrics(self.font())
        bold = self.font()
        bold.setBold(True)
        border = QPen(QColor(0, 0, 0, 150), 1)
        for r, n, depth in self.rects:
            col = QColor(self.color_fn(n))
            if depth == 0:
                col = col.darker(230) if n.children else col.darker(115)
            else:
                col = col.darker(115 if n.kind != "group" else 150)
            p.fillRect(r, col)
            p.setPen(border)
            p.drawRect(r)
            if r.width() > 46 and r.height() > 15:
                p.setPen(QColor(255, 255, 255, 235 if depth == 0 else 210))
                p.setFont(bold if depth == 0 else self.font())
                t = fm.elidedText(f"{n.name}  {fmt.size(n.size)}", Qt.ElideRight, int(r.width() - 8))
                p.drawText(r.adjusted(5, 2, -3, 0), Qt.AlignLeft | Qt.AlignTop, t)
        for r, n, depth in self.rects:
            if n is self.sel:
                p.setPen(QPen(QColor("#ffffff"), 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r.adjusted(1, 1, -1, -1))

    def _hit(self, pos):
        hit = None
        for r, n, depth in self.rects:
            if r.contains(pos):
                hit = n            # depth-1 rects come after their parent
        return hit

    def mouseMoveEvent(self, e):
        n = self._hit(e.position())
        if n:
            QToolTip.showText(e.globalPosition().toPoint(),
                              f"<b>{n.name}</b><br>{fmt.size(n.size)} · {fmt.count(n.files)} files"
                              f"<br><span style='color:{C['muted']}'>{n.path()}</span>", self)
        else:
            QToolTip.hideText()

    def mousePressEvent(self, e):
        n = self._hit(e.position())
        if n and e.button() == Qt.LeftButton:
            self.clicked.emit(n)

    def mouseDoubleClickEvent(self, e):
        n = self._hit(e.position())
        if n:
            self.activated.emit(n)
