"""Home: one-look dashboard. How much can go now (one Clean button that runs
the Quick wins clean of the Clean up page), a small bubble map of the last
scan, and four cards that lead to the other pages. It never deletes anything
itself."""
import math
import os
import shutil
import string
import time

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer
from PySide6.QtGui import QColor, QPainter, QLinearGradient, QRadialGradient, QPainterPath, QPen
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel,
                               QStackedLayout, QSizePolicy)

from .. import fmt
from ..paths import IS_WIN, demo_mode
from .brand import icon
from .theme import C, contrast
from .widgets import label, hbox, StackBar, ElidedLabel
from .bubblemap import BubbleMap

HALF_YEAR = 183 * 86400

# card gradients (top, bottom); white text must stay readable on the light end
GRADS = {
    "clean": ("#2f7d46", "#143521"),
    "space": ("#3a64c8", "#18295c"),
    "apps": ("#6d4bc2", "#2c1b55"),
    "find": ("#9a5e1f", "#4a2a0c"),
}
for _top, _bottom in GRADS.values():
    assert contrast("#ffffff", _top) >= 4.5, "card text contrast"


def drive_list():
    """[(name, path, used, total)] like the Clean up page shows them."""
    items = []
    if demo_mode():
        from .. import demo
        items.append(("Demo drive (X:)", demo.root(), int(289e9), int(476e9)))
    if IS_WIN:
        for d in string.ascii_uppercase:
            p = f"{d}:\\"
            if os.path.exists(p):
                try:
                    u = shutil.disk_usage(p)
                except OSError:
                    continue
                items.append((f"{d}:", p, u.used, u.total))
    elif not demo_mode():
        u = shutil.disk_usage("/")
        items.append(("/", "/", u.used, u.total))
    return items


def split_size(n):
    """'28.4 GB' -> ('28.4', 'GB')"""
    s = fmt.size(n)
    num, _, unit = s.partition(" ")
    return num, unit


class _Drift:
    """One slow clock shared by the glowing cards; ticks only while Home is visible."""

    def __init__(self, owner):
        self.t = 0.0
        self.cards = []
        self.timer = QTimer(owner)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)

    def _tick(self):
        self.t += 0.05
        for c in self.cards:
            c.update()


class GlowCard(QFrame):
    """Rounded card painted with a gradient and two soft drifting blobs."""

    def __init__(self, top, bottom, drift, seed=0.0, glass=False, parent=None):
        super().__init__(parent)
        self.top, self.bottom = QColor(top), QColor(bottom)
        self.drift = drift
        self.seed = seed
        self.glass = glass
        drift.cards.append(self)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 18, 20, 16)
        self.lay.setSpacing(6)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 16, 16)
        p.setClipPath(clip)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, self.top)
        g.setColorAt(1, self.bottom)
        p.fillRect(r, g)
        t = self.drift.t + self.seed
        for k, (fx, fy, fr, col, a) in enumerate(self._blobs()):
            cx = r.width() * (fx + 0.06 * math.sin(t * 0.7 + k * 2.1))
            cy = r.height() * (fy + 0.08 * math.cos(t * 0.5 + k * 1.3))
            rad = max(r.width(), r.height()) * fr
            rg = QRadialGradient(QPointF(cx, cy), rad)
            c0 = QColor(col)
            c0.setAlpha(a)
            c1 = QColor(col)
            c1.setAlpha(0)
            rg.setColorAt(0, c0)
            rg.setColorAt(1, c1)
            p.fillRect(r, rg)
        p.setClipping(False)
        edge = QColor("#ffffff")
        edge.setAlpha(26 if not self.glass else 18)
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 16, 16)

    def _blobs(self):
        if self.glass:
            return [(0.78, 0.15, 0.55, C["accent"], 46), (0.25, 1.0, 0.6, C["teal"], 30),
                    (0.55, 0.6, 0.35, "#a874e0", 22)]
        return [(0.85, 0.1, 0.65, self.top.lighter(170).name(), 70), (0.15, 0.95, 0.5, "#ffffff", 22)]


def _ghost(text):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet("QPushButton{background:rgba(255,255,255,0.13);border:1px solid rgba(255,255,255,0.28);"
                    "border-radius:15px;padding:5px 16px;color:#ffffff;font-weight:600;}"
                    "QPushButton:hover{background:rgba(255,255,255,0.24);}")
    return b


def _white(text, pt=None, bold=False, alpha=1.0):
    lb = QLabel(text)
    css = f"color:rgba(255,255,255,{alpha});background:transparent;"
    if pt:
        css += f"font-size:{pt}pt;"
    if bold:
        css += "font-weight:700;"
    lb.setStyleSheet(css)
    return lb


class StatCard(GlowCard):
    def __init__(self, key, title, ic, button, on_click, drift, seed):
        top, bottom = GRADS[key]
        super().__init__(top, bottom, drift, seed)
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # four equal columns
        head = QHBoxLayout()
        head.setSpacing(8)
        ib = QLabel()
        ib.setPixmap(icon(ic, "#ffffff", 16).pixmap(16, 16))
        ib.setFixedSize(30, 30)
        ib.setAlignment(Qt.AlignCenter)
        ib.setStyleSheet("background:rgba(255,255,255,0.16);border-radius:15px;")
        head.addWidget(ib)
        head.addWidget(_white(title, 11, True))
        head.addStretch(1)
        self.lay.addLayout(head)
        self.lay.addSpacing(8)
        num = QHBoxLayout()
        num.setSpacing(6)
        self.big = _white("–", 30, True)
        self.unit = _white("", 13, True, 0.8)
        num.addWidget(self.big, 0, Qt.AlignBottom)
        num.addWidget(self.unit, 0, Qt.AlignBottom)
        num.addStretch(1)
        self.lay.addLayout(num)
        self.sub = _white("", 9, False, 0.78)
        self.sub.setWordWrap(True)
        self.lay.addWidget(self.sub)
        self.lay.addStretch(1)
        self.btn = _ghost(f"{button}  →")
        self.btn.clicked.connect(on_click)
        self.lay.addWidget(self.btn, 0, Qt.AlignLeft)

    def set(self, big, unit="", sub=""):
        self.big.setText(big)
        self.unit.setText(unit)
        self.sub.setText(sub)


class HomePage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.wins = []
        self.apps = []
        self.result = None
        self.drift = _Drift(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(14)

        # ---- hero: what can go now
        self.hero = GlowCard(C["surface"], C["bg"], self.drift, glass=True)
        h = self.hero.lay
        h.setContentsMargins(26, 22, 26, 20)
        self.chip = label("● MEASURING…", "Muted")
        self.chip.setStyleSheet(f"color:{C['muted']};font-size:8pt;letter-spacing:1.5px;background:transparent")
        h.addWidget(self.chip)
        h.addSpacing(6)
        t = label("Ready to free")
        t.setStyleSheet("font-size:17pt;font-weight:600;background:transparent")
        h.addWidget(t)
        num = QHBoxLayout()
        num.setSpacing(10)
        self.h_num = label("–")
        self.h_num.setStyleSheet(f"font-size:52pt;font-weight:800;color:{C['text']};background:transparent")
        self.h_unit = label("")
        self.h_unit.setStyleSheet(f"font-size:22pt;font-weight:700;color:{C['accent_hi']};background:transparent")
        num.addWidget(self.h_num, 0, Qt.AlignBottom)
        num.addWidget(self.h_unit, 0, Qt.AlignBottom)
        num.addStretch(1)
        h.addLayout(num)
        self.h_desc = label("Temp files, crash dumps and the Recycle Bin are deleted for good. Old installers go to "
                            "quarantine, so you can put them back for 30 days.", "Muted", wrap=True)
        self.h_desc.setStyleSheet(f"color:{C['muted']};background:transparent")
        self.h_desc.setMaximumWidth(520)
        h.addWidget(self.h_desc)
        h.addStretch(1)
        self.b_clean = QPushButton("Clean")
        self.b_clean.setObjectName("Primary")
        self.b_clean.setCursor(Qt.PointingHandCursor)
        self.b_clean.setMinimumHeight(40)
        self.b_clean.setStyleSheet("QPushButton#Primary{border-radius:20px;padding:8px 26px;font-size:11pt;}")
        self.b_clean.setEnabled(False)
        self.b_clean.clicked.connect(self._clean)
        review = QPushButton("Review what gets removed  →")
        review.setCursor(Qt.PointingHandCursor)
        review.setStyleSheet(f"QPushButton{{border:none;background:transparent;color:{C['blue']};font-weight:600;}}"
                             f"QPushButton:hover{{color:{C['text']};}}")
        review.clicked.connect(lambda: self.main.go("home"))
        self.h_meta = label("", "Dim")
        self.h_meta.setStyleSheet(f"color:{C['dim']};background:transparent")
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(review, 0, Qt.AlignLeft)
        right.addWidget(self.h_meta)
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(self.b_clean)
        row.addLayout(right)
        row.addStretch(1)
        h.addLayout(row)
        self.h_status = label("", "Muted", wrap=True)
        self.h_status.setStyleSheet(f"color:{C['accent_hi']};background:transparent")
        self.h_status.setVisible(False)
        h.addWidget(self.h_status)
        top.addWidget(self.hero, 3)

        # ---- small space map
        self.mapcard = QFrame()
        self.mapcard.setObjectName("Card")
        ml = QVBoxLayout(self.mapcard)
        ml.setContentsMargins(16, 12, 16, 10)
        ml.setSpacing(4)
        open_b = QPushButton("Open  ›")
        open_b.setCursor(Qt.PointingHandCursor)
        open_b.setStyleSheet(f"QPushButton{{border:none;background:transparent;color:{C['blue']};font-weight:600;}}")
        open_b.clicked.connect(lambda: self.main.go("space"))
        ml.addWidget(hbox(label("Space map", "H2"), None, open_b))
        self.map_hint = ElidedLabel("", "Dim", mode=Qt.ElideMiddle)
        ml.addWidget(self.map_hint)
        self.map_stack = QStackedLayout()
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.addStretch(1)
        el.addWidget(label("Scan a drive to see what fills it.", "Muted"), 0, Qt.AlignCenter)
        self.b_scan = QPushButton("Scan")
        self.b_scan.setObjectName("Primary")
        self.b_scan.clicked.connect(self._scan_system)
        el.addWidget(self.b_scan, 0, Qt.AlignCenter)
        el.addStretch(1)
        self.map_stack.addWidget(empty)
        self.mini = BubbleMap(lambda n: self.main.space.color(n), lambda: self.wins, compact=True)
        self.mini.clicked.connect(self._open_node)
        self.mini.activated.connect(self._open_node)
        self.map_stack.addWidget(self.mini)
        ml.addLayout(self.map_stack, 1)
        top.addWidget(self.mapcard, 2)
        lay.addLayout(top, 5)

        # ---- four cards
        grid = QGridLayout()
        grid.setSpacing(14)
        self.c_clean = StatCard("clean", "Clean up", "broom", "Review", lambda: self.main.go("home"), self.drift, 0.0)
        self.c_space = StatCard("space", "Disk space", "space", "Map it", self._scan_system, self.drift, 1.7)
        self.c_apps = StatCard("apps", "Apps", "apps", "Review", self._apps, self.drift, 3.1)
        self.c_find = StatCard("find", "Big files", "search", "Find", lambda: self.main.go("find"), self.drift, 4.4)
        for i, c in enumerate((self.c_clean, self.c_space, self.c_apps, self.c_find)):
            grid.addWidget(c, 0, i)
            grid.setColumnStretch(i, 1)
        lay.addLayout(grid, 4)

        drives = drive_list()
        self.system = drives[0] if drives else None
        if self.system:
            self.b_scan.setText(f"Scan {self.system[0]}")
        self._fill_space()
        self.c_apps.set("–", "", "Reading installed apps…")
        self.c_find.set("–", "", "Scan a drive to find the biggest files")
        self.c_clean.set("–", "", "Measuring…")

    # ----------------------------------------------------------- visibility
    def showEvent(self, e):
        self._refresh_hero()
        self.drift.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.drift.timer.stop()
        super().hideEvent(e)

    # ----------------------------------------------------------- data in
    def measuring(self, text):
        self.chip.setText(f"● MEASURING {text.upper()}…")

    def set_wins(self, wins):
        self.wins = wins
        self.chip.setText(f"<span style='color:{C['accent_hi']}'>●</span>  MEASURED · {time.strftime('%H:%M')}")
        self.chip.setTextFormat(Qt.RichText)
        tot = sum(w.size for w in wins if w.action == "clean")
        n, u = split_size(tot)
        other = sum(w.size for w in wins if w.action != "clean")
        self.c_clean.set(n, u, "Temp files, crash dumps, caches, Recycle Bin, old installers"
                         + (f" · {fmt.size(other)} more with Windows' own tools" if other else ""))
        self._refresh_hero()
        self.mini.refresh()

    def scanned(self, res):
        self.result = res
        root = res.root
        self.mini.set_base(root)
        self.map_stack.setCurrentWidget(self.mini)
        self.map_hint.setText(f"{root.path()} · {fmt.size(root.size)}")
        big = [t for t in res.top_files if t[0] >= 1e9]
        top10 = sum(t[0] for t in res.top_files[:10])
        if res.top_files:
            n, u = split_size(top10)
            self.c_find.set(n, u, f"in the 10 biggest files · {len(big)} files over 1 GB")
        else:
            self.c_find.set("0", "", "No big files in this scan")

    def apps_ready(self, apps):
        self.apps = apps
        now = time.time()
        known = [a for a in apps if a.last_used]
        unused = [a for a in known if now - a.last_used > HALF_YEAR]
        if not known:
            sub = "Restart as administrator to see which ones you never open"
        else:
            sub = (f"{len(unused)} not opened in 6+ months · {fmt.size(sum(max(a.best_size, 0) for a in unused))}"
                   if unused else "You opened all of them in the last 6 months")
        self.c_apps.set(str(len(apps)), "apps", sub)

    # ----------------------------------------------------------- hero
    def _selected(self):
        """What Clean up would clean right now (its ticked rows)."""
        try:
            return self.main.overview._selected_wins()
        except Exception:
            return [w for w in self.wins if w.action == "clean" and w.default and w.size > 0]

    def _refresh_hero(self):
        sel = self._selected()
        tot = sum(w.size for w in sel)
        if not self.wins:
            return
        n, u = split_size(tot)
        self.h_num.setText(n)
        self.h_unit.setText(u)
        busy = bool(getattr(self.main.overview, "cleaner", None) and self.main.overview.cleaner.isRunning())
        self.b_clean.setEnabled(tot > 0 and not busy)
        self.b_clean.setText("Cleaning…" if busy else f"Clean  {fmt.size(tot)}")
        files = sum(w.count for w in sel)
        self.h_meta.setText(f"{fmt.count(files)} items · {len(sel)} groups ticked on Clean up" if sel
                            else "Nothing ticked. Pick what to clean on Clean up")

    def _clean(self):
        ov = self.main.overview
        before = getattr(ov, "cleaner", None)
        ov._clean()                              # same confirmation, same rules
        w = getattr(ov, "cleaner", None)
        if w is not None and w is not before and w.isRunning():
            self.h_status.setVisible(True)
            self.h_status.setText("Cleaning…")
            w.progress.connect(self.h_status.setText)
            w.done.connect(self._cleaned)
            self._refresh_hero()

    def _cleaned(self, res):
        if isinstance(res, Exception):
            self.h_status.setText(f"Error: {res}")
        else:
            self.h_status.setText(f"Freed {fmt.size(sum(r['freed'] for r in res.values()))}. Measuring again…")
        self._refresh_hero()

    # ----------------------------------------------------------- cards
    def _fill_space(self):
        if not self.system:
            self.c_space.set("–", "", "No drive found")
            return
        name, path, used, total = self.system
        n, u = split_size(total - used)
        self.c_space.set(n, u, f"free of {fmt.size(total)} on {name} · {used / total * 100:.0f}% used"
                         if total else "")

    def _scan_system(self):
        if self.system:
            self.main.scan_path(self.system[1])
        else:
            self.main.go("space")

    def _apps(self):
        self.main.go("apps")
        now = time.time()
        if any(a.last_used and now - a.last_used > HALF_YEAR for a in self.apps):
            self.main.apps_page.set_filter("unused")

    def _open_node(self, n):
        self.main.go("space")
        self.main.space.select(n, expand=True)


class DrivesMini(QFrame):
    """Sidebar box: every drive with a thin bar, plus what can be freed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(4)
        for name, path, used, total in drive_list()[:4]:
            short = name.replace("Demo drive ", "").strip("()") if name.startswith("Demo") else name
            top = QHBoxLayout()
            nm = label(short)
            nm.setStyleSheet("font-weight:600;font-size:9pt")
            sz = label(f"{fmt.size(used)} / {fmt.size(total)}", "Dim")
            sz.setStyleSheet(f"color:{C['dim']};font-size:8pt")
            top.addWidget(nm)
            top.addStretch(1)
            top.addWidget(sz)
            lay.addLayout(top)
            bar = StackBar(5)
            frac = used / total if total else 0
            col = C["bad"] if frac > 0.9 else C["warn"] if frac > 0.8 else C["blue"]
            bar.set_parts([(used, col, f"{frac * 100:.0f}% used")], total)
            lay.addWidget(bar)
            lay.addSpacing(3)
        self.note = label("", "Dim", wrap=True)
        self.note.setStyleSheet(f"color:{C['muted']};font-size:8pt")
        lay.addWidget(self.note)
        self.note.setVisible(False)

    def set_wins(self, wins):
        tot = sum(w.size for w in wins if w.action == "clean")
        self.note.setText(f"{fmt.size(tot)} can be freed now" if tot else "")
        self.note.setVisible(bool(tot))
