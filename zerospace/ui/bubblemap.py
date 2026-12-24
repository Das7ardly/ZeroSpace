"""Bubble map: a Node's children as packed circles, area = size.

Folders that hold measured quick wins get a badge with the space that can be
freed there. MapView puts the bubbles and the old tile Treemap behind one
switch, with the same interface as Treemap (set_base, clicked, activated).
"""
import math
import os

from PySide6.QtCore import Qt, QPointF, QRectF, Signal, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient, QFontMetrics, QPainterPath
from PySide6.QtWidgets import QWidget, QVBoxLayout, QStackedLayout, QToolTip

from .. import fmt
from ..paths import demo_mode
from ..settings import SETTINGS
from .changes_view import ChangesView
from .theme import C
from .widgets import segmented, hbox, label, Treemap

MAX_BUBBLES = 22


# ---------------------------------------------------------------- packing (Qt-free)
def pack(radii):
    """Centres for circles of the given radii (largest first works best), packed
    tightly around (0, 0): each circle goes tangent to two placed ones, at the
    free spot closest to the middle. Returns [(x, y)]."""
    out = []
    for r in radii:
        if not out:
            out.append((0.0, 0.0))
            continue
        if len(out) == 1:
            out.append((radii[0] + r, 0.0))
            continue
        best = None
        for i in range(len(out)):
            xi, yi = out[i]
            ri = radii[i]
            for j in range(i + 1, len(out)):
                xj, yj = out[j]
                rj = radii[j]
                for p in _tangent(xi, yi, ri + r, xj, yj, rj + r):
                    d = p[0] * p[0] + p[1] * p[1]
                    if best is not None and d >= best[0]:
                        continue
                    if all((p[0] - out[k][0]) ** 2 + (p[1] - out[k][1]) ** 2 >= (radii[k] + r) ** 2 - 1e-6
                           for k in range(len(out))):
                        best = (d, p)
        if best is None:               # can't happen for circles, but never lose one
            ext = max(math.hypot(x, y) + radii[k] for k, (x, y) in enumerate(out))
            best = (0, (ext + r, 0.0))
        out.append(best[1])
    return out


def _tangent(x1, y1, d1, x2, y2, d2):
    """Points at distance d1 from (x1, y1) and d2 from (x2, y2)."""
    dx, dy = x2 - x1, y2 - y1
    d = math.hypot(dx, dy)
    if d == 0 or d > d1 + d2 or d < abs(d1 - d2):
        return []
    a = (d1 * d1 - d2 * d2 + d * d) / (2 * d)
    h = math.sqrt(max(d1 * d1 - a * a, 0.0))
    mx, my = x1 + a * dx / d, y1 + a * dy / d
    return [(mx + h * dy / d, my - h * dx / d), (mx - h * dy / d, my + h * dx / d)]


def win_roots(win, env=None):
    """Folders (or files) a quick win frees space in. Uses the measured paths and
    falls back to the usual place for each kind (the demo wins carry no paths)."""
    if win.paths:
        return [p for p in win.paths if p]
    env = env or os.environ
    home = env.get("USERPROFILE") or os.path.expanduser("~")
    local = env.get("LOCALAPPDATA", "")
    sysdrive = (env.get("SystemDrive") or "C:") + "\\"
    known = {
        "installers": [os.path.join(home, "Downloads")],
        "temp": [os.path.join(local, "Temp")] if local else [],
        "dumps": [os.path.join(local, "CrashDumps")] if local else [],
        "browser": [local] if local else [],
        "windows": [env.get("SystemRoot") or os.path.join(sysdrive, "Windows")],
        "hiber": [os.path.join(sysdrive, "hiberfil.sys")],
        "recycle": [os.path.join(sysdrive, "$Recycle.Bin")],
    }
    return known.get(win.key, [])


def _demo_env():
    from .. import demo
    r = demo.root()
    e = dict(demo.env())
    e["SystemRoot"] = os.path.join(r, "Windows")
    e["SystemDrive"] = r.rstrip("\\/")
    return e


def reclaimable(node, wins):
    """{child: (bytes, [win titles])} for the children of node that hold quick wins."""
    if not node or not node.children or not wins:
        return {}
    env = _demo_env() if demo_mode() else None
    norm = lambda p: os.path.normcase(os.path.normpath(p))
    kids = [(norm(c.path()), c) for c in node.children if c.kind != "group"]
    out = {}
    for w in wins:
        if w.size <= 0:
            continue
        for root in win_roots(w, env)[:1]:          # a win is counted in one place only
            r = norm(root)
            for kp, c in kids:
                if r == kp or (c.is_dir and r.startswith(kp.rstrip("\\/") + os.sep)):
                    size, names = out.get(c, (0, []))
                    out[c] = (size + w.size, names + [w.title])
                    break
    return out


# ---------------------------------------------------------------- widget
class _More:
    """The '+N more' bubble that stands for the small children."""
    kind = "more"
    is_dir = False
    children = None
    parent = None

    def __init__(self, nodes):
        self.nodes = nodes
        self.size = sum(n.size for n in nodes)
        self.name = f"+{len(nodes)} more"

    def path(self):
        return ""


class BubbleMap(QWidget):
    clicked = Signal(object)
    activated = Signal(object)

    def __init__(self, color_fn, wins_fn=None, compact=False, parent=None):
        super().__init__(parent)
        self.color_fn = color_fn
        self.wins_fn = wins_fn or (lambda: [])
        self.compact = compact
        self.base = None
        self.sel = None
        self.hover = None
        self.items = []          # (node, x, y, r) in widget pixels
        self.badges = {}
        self._packed = (None, [])
        self._t = 1.0
        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=320,
                                      easingCurve=QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._tick)
        self.setMouseTracking(True)
        self.setMinimumHeight(160 if compact else 220)

    # ----------------------------------------------------------- data
    def set_base(self, base, sel=None):
        changed = base is not self.base
        self.base = base
        self.sel = sel
        self._layout()
        if changed and self.items and self.isVisible():
            self.anim.stop()
            self.anim.start()
        self.update()

    def refresh(self):
        """Wins were measured again: redo the badges."""
        self._layout()
        self.update()

    def _tick(self, v):
        self._t = v
        self.update()

    def resizeEvent(self, e):
        self._layout()
        super().resizeEvent(e)

    def _layout(self):
        self.items = []
        self.badges = {}
        if not self.base or not self.base.children:
            return
        kids = sorted((c for c in self.base.children if c.size > 0), key=lambda c: -c.size)
        n = 9 if self.compact else MAX_BUBBLES
        shown = kids[:n]
        if len(kids) > n:
            shown.append(_More(kids[n:]))
        if not shown:
            return
        top = max(c.size for c in shown)
        # area follows size, but tiny folders stay big enough to read
        radii = [max(math.sqrt(c.size / top), 0.16) for c in shown]
        order = sorted(range(len(shown)), key=lambda i: -radii[i])
        rs = [radii[i] for i in order]
        if self._packed[0] != rs:                    # resizing keeps the same arrangement
            self._packed = (rs, pack(rs))
        cs = self._packed[1]
        x0 = min(x - r for (x, _), r in zip(cs, rs))
        x1 = max(x + r for (x, _), r in zip(cs, rs))
        y0 = min(y - r for (_, y), r in zip(cs, rs))
        y1 = max(y + r for (_, y), r in zip(cs, rs))
        pad = 14 if self.compact else 22
        bottom = 0 if self.compact else 22          # room for the hint line
        W, H = self.width() - 2 * pad, self.height() - 2 * pad - bottom
        if W <= 10 or H <= 10:
            return
        k = min(W / (x1 - x0), H / (y1 - y0))
        ox = pad + (W - (x1 - x0) * k) / 2 - x0 * k
        oy = pad + (H - (y1 - y0) * k) / 2 - y0 * k
        for (x, y), r, i in zip(cs, rs, order):
            self.items.append((shown[i], ox + x * k, oy + y * k, r * k - 2))
        self.badges = reclaimable(self.base, self.wins_fn())

    # ----------------------------------------------------------- paint
    def paintEvent(self, e):
        with QPainter(self) as p:          # ended even if painting fails, or Qt crashes on exit
            self._paint(p)

    def _paint(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        if not self.items:
            p.setPen(QColor(C["dim"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Scan a drive or folder to see the map")
            return
        t = self._t
        cx, cy = self.width() / 2, self.height() / 2
        font = self.font()
        small = self.font()
        small.setPointSizeF(max(font.pointSizeF() - 1.5, 7))
        bold = self.font()
        bold.setBold(True)
        fm_b, fm_s = QFontMetrics(bold), QFontMetrics(small)
        for idx, (n, x, y, r) in enumerate(self.items):
            # pop in from the middle, a little staggered
            ti = min(max((t - idx * 0.025) / 0.75, 0.0), 1.0)
            if ti <= 0:
                continue
            x = cx + (x - cx) * (0.82 + 0.18 * ti)
            y = cy + (y - cy) * (0.82 + 0.18 * ti)
            r = r * (0.6 + 0.4 * ti)
            p.setOpacity(ti)
            col = QColor(C["surface3"]) if n.kind == "more" else QColor(self.color_fn(n))
            hot = n is self.hover
            g = QRadialGradient(QPointF(x - r * 0.35, y - r * 0.45), r * 1.35)
            c0, c1, c2 = QColor(col), QColor(col), QColor(col)
            c0.setAlpha(150 if hot else 115)
            c1.setAlpha(70 if hot else 48)
            c2.setAlpha(34)
            g.setColorAt(0, c0.lighter(135))
            g.setColorAt(0.65, c1)
            g.setColorAt(1, c2)
            p.setBrush(g)
            edge = QColor(col).lighter(150)
            edge.setAlpha(230 if hot else 160)
            p.setPen(QPen(QColor("#ffffff") if n is self.sel else edge, 2.2 if n is self.sel else 1.3))
            p.drawEllipse(QPointF(x, y), r, r)
            # name + size in the middle when it fits
            if r > 24:
                name = fm_b.elidedText(n.name if n.parent or n.kind == "more" else n.path(), Qt.ElideMiddle, int(r * 1.7))
                p.setFont(bold)
                p.setPen(QColor(C["text"]))
                p.drawText(QRectF(x - r, y - fm_b.height() + 2, 2 * r, fm_b.height()), Qt.AlignCenter, name)
                p.setFont(small)
                p.setPen(QColor(C["muted"]))
                p.drawText(QRectF(x - r, y + 3, 2 * r, fm_s.height()), Qt.AlignCenter, fmt.size(n.size))
            # badge: space you can free in there
            b = self.badges.get(n)
            if b and r > 12:
                txt = f"-{fmt.size(b[0])}"
                p.setFont(small)
                bw, bh = fm_s.horizontalAdvance(txt) + 14, fm_s.height() + 4
                bx, by = x + r * 0.62 - bw / 2, y - r * 0.80 - bh / 2
                bx = min(max(bx, 2), self.width() - bw - 2)
                by = max(by, 2)
                path = QPainterPath()
                path.addRoundedRect(QRectF(bx, by, bw, bh), bh / 2, bh / 2)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(C["warn"]))
                p.drawPath(path)
                p.setPen(QColor("#1d1405"))
                p.drawText(QRectF(bx, by, bw, bh), Qt.AlignCenter, txt)
        p.setOpacity(1.0)
        if not self.compact:
            p.setFont(small)
            p.setPen(QColor(C["dim"]))
            dot = QRectF(14, self.height() - 19, 9, 9)
            p.setBrush(QColor(C["warn"]))
            p.setPen(Qt.NoPen)
            p.drawEllipse(dot)
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(28, self.height() - 24, self.width() - 40, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       "Badge: space you can free there on Clean up · double-click to go inside")

    # ----------------------------------------------------------- mouse
    def _hit(self, pos):
        for n, x, y, r in reversed(self.items):
            if (pos.x() - x) ** 2 + (pos.y() - y) ** 2 <= r * r:
                return n
        return None

    def mouseMoveEvent(self, e):
        n = self._hit(e.position())
        if n is not self.hover:
            self.hover = n
            self.update()
        if not n:
            QToolTip.hideText()
            return
        if n.kind == "more":
            names = ", ".join(c.name for c in n.nodes[:8]) + ("…" if len(n.nodes) > 8 else "")
            tip = f"<b>{n.name}</b>, {fmt.size(n.size)}<br><span style='color:{C['muted']}'>{names}</span>"
        else:
            tip = (f"<b>{n.name}</b><br>{fmt.size(n.size)} · {fmt.count(n.files)} files"
                   f"<br><span style='color:{C['muted']}'>{n.path()}</span>")
            b = self.badges.get(n)
            if b:
                tip += f"<br><span style='color:{C['warn']}'>{fmt.size(b[0])} can be freed: {', '.join(b[1])}</span>"
        QToolTip.showText(e.globalPosition().toPoint(), tip, self)

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        n = self._hit(e.position())
        if n and n.kind != "more" and e.button() == Qt.LeftButton:
            self.clicked.emit(n)

    def mouseDoubleClickEvent(self, e):
        n = self._hit(e.position())
        if n and n.kind != "more":
            self.activated.emit(n)


class MapView(QWidget):
    """Bubbles, tiles or what grew behind one switch, on the Disk space page."""
    clicked = Signal(object)
    activated = Signal(object)

    def __init__(self, color_fn, wins_fn=None, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bubbles = BubbleMap(color_fn, wins_fn)
        self.tiles = Treemap(color_fn)
        style = SETTINGS.map_style
        self.seg = segmented([("bubbles", "Bubbles"), ("tiles", "Tiles"), ("grew", "What grew")], style, self.set_style)
        self.hint = label("", "Dim")
        lay.addWidget(hbox(self.hint, None, self.seg, margins=(10, 8, 10, 0)))
        self.stack = QStackedLayout()
        self.stack.addWidget(self.bubbles)
        self.stack.addWidget(self.tiles)
        self.changes = ChangesView()
        self.stack.addWidget(self.changes)
        lay.addLayout(self.stack, 1)
        for m in (self.bubbles, self.tiles):
            m.clicked.connect(self.clicked)
            m.activated.connect(self.activated)
        self.set_style(style, save=False)

    def set_style(self, key, save=True):
        page, hint = {"tiles": (self.tiles, "Tile area = size"),
                      "grew": (self.changes, "Click to find it on the left")}.get(
                          key, (self.bubbles, "Bigger bubble, more space"))
        self.stack.setCurrentWidget(page)
        self.hint.setText(hint)
        if save and key != "grew":             # the next start opens a map again
            SETTINGS.map_style = key
            SETTINGS.save()

    def set_base(self, base, sel):
        self.bubbles.set_base(base, sel)
        self.tiles.set_base(base, sel)

    def refresh(self):
        self.bubbles.refresh()

    def update(self):
        self.bubbles.update()
        self.tiles.update()
        super().update()
