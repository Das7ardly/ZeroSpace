import os
import re
from html import escape as html_escape
import time

from PySide6.QtCore import QEvent, QSize, Qt, QAbstractTableModel, QModelIndex, Signal, QFileInfo, QSortFilterProxyModel
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QComboBox, QPushButton, QTableView,
                               QHeaderView, QAbstractItemView, QFileIconProvider, QMenu, QApplication, QFrame,
                               QButtonGroup, QScrollArea)

from .. import fmt, winapps
from ..paths import IS_WIN
from .brand import avatar
from .theme import C
from .widgets import Card, label, hbox, breakable, FlowLayout

AV_COLORS = ["#5b8def", "#a874e0", "#e3a33b", "#3fa7a0", "#d9669b", "#49B265", "#e07b3b", "#7a838c", "#45b3be"]
FILTERS = [("all", "All"), ("unused", "Not used 6+ months"), ("large", "Larger than 1 GB"),
           ("startup", "Runs at startup"), ("store", "Store apps"), ("user", "Installed for you only"),
           ("broken", "Not installed any more")]
COLS = ["", "App", "Size", "Installed", "Last used", "Startup", "Type"]
HALF_YEAR = 183 * 86400


def initials(name):
    words = [w for w in name.replace("-", " ").split() if w[:1].isalnum()]
    if not words:
        return "?"
    if len(words) == 1 or not words[1][:1].isalpha():
        return words[0][:2].capitalize() if len(words[0]) > 1 and words[0][1].isupper() else words[0][:1].upper()
    return (words[0][0] + words[1][0]).upper()


class AppsModel(QAbstractTableModel):
    checked_changed = Signal()

    def __init__(self):
        super().__init__()
        self.apps = []
        self.icons = {}
        self.provider = QFileIconProvider() if IS_WIN else None
        self.max_size = 1

    def set_apps(self, apps):
        self.beginResetModel()
        self.apps = apps
        self.max_size = max([a.best_size for a in apps] + [1])
        self.endResetModel()

    def app_updated(self, app):
        if app in self.apps:
            r = self.apps.index(app)
            self.max_size = max(self.max_size, app.best_size)
            self.dataChanged.emit(self.index(r, 0), self.index(r, len(COLS) - 1))

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.apps)

    def columnCount(self, p=QModelIndex()):
        return len(COLS)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role == Qt.DisplayRole:
            return COLS[s]

    def flags(self, idx):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if idx.column() == 0:
            f |= Qt.ItemIsUserCheckable
        return f

    def _icon(self, a):
        if a.key in self.icons:
            return self.icons[a.key]
        ic = None
        if self.provider and a.icon and os.path.exists(a.icon):
            ic = self.provider.icon(QFileInfo(a.icon))
            if ic.isNull():
                ic = None
        if ic is None:
            ic = avatar(initials(a.name), AV_COLORS[sum(map(ord, a.name)) % len(AV_COLORS)], 26)
        self.icons[a.key] = ic
        return ic

    def data(self, idx, role=Qt.DisplayRole):
        a = self.apps[idx.row()]
        c = idx.column()
        if role == Qt.CheckStateRole and c == 0:
            return Qt.Checked if a.checked else Qt.Unchecked
        if role == Qt.DisplayRole:
            if c == 1:
                if getattr(a, "orphan", ""):
                    return f"{a.name}\nNot installed any more · only the list entry is left"
                return f"{a.name}\n{a.publisher or 'Unknown publisher'}{' · ' + a.version if a.version else ''}"
            if c == 2:
                if getattr(a, "orphan", "") and a.size <= 0:
                    return "entry only"
                if a.size < 0 and a.folder:
                    return "measuring…"
                if a.size < 0:
                    return f"~{fmt.size(a.est_size)}" if a.est_size else "?"
                return fmt.size(a.size)
            if c == 3:
                return fmt.date(a.installed)
            if c == 4:
                return fmt.ago(a.last_used) if a.last_used else "?"
            if c == 5:
                return "yes" if a.startup else ""
            if c == 6:
                return a.bits
        if role == Qt.DecorationRole and c == 1:
            return self._icon(a)
        if role == Qt.ForegroundRole:
            if c == 4 and a.last_used and time.time() - a.last_used > HALF_YEAR:
                return QColor(C["warn"])
            if c == 1 and getattr(a, "orphan", ""):
                return QColor(C["warn"])
            if c in (3, 4, 5, 6) or (c == 2 and a.size < 0):
                return QColor(C["muted"])
        if role == Qt.ToolTipRole:
            if c == 2 and a.size < 0 and not a.folder:
                return "No install folder known. Size from the registry, often wrong."
            if c == 3 and a.date_guessed:
                return "The app didn't record an install date: this is when its uninstall entry was last written."
            if c == 4 and not a.last_used:
                return ("Not in Windows' Prefetch list (it keeps the last ~1 000 programs started), or the app was "
                        "never started." if winapps.is_admin() else
                        "Unknown. Windows records program runs in Prefetch, which needs administrator rights to read.")
            if c == 5 and a.startup:
                return "\n".join(f"{w}: {n}" for w, n, *_ in a.startup)
            if c == 1:
                return getattr(a, "orphan", "") or a.folder or "Install folder unknown"
        if role == Qt.TextAlignmentRole and c == 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.UserRole:          # sort keys
            return [a.checked, a.name.lower(), a.best_size, a.installed, a.last_used or 0, len(a.startup), a.bits][c]
        return None

    def setData(self, idx, value, role=Qt.EditRole):
        if role == Qt.CheckStateRole and idx.column() == 0:
            a = self.apps[idx.row()]
            a.checked = (Qt.CheckState(value) == Qt.Checked) if not isinstance(value, bool) else value
            self.dataChanged.emit(idx, idx)
            self.checked_changed.emit()
            return True
        return False


class Proxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.mode = "all"
        self.text = ""
        self.setSortRole(Qt.UserRole)

    def set(self, mode=None, text=None):
        if mode is not None:
            self.mode = mode
        if text is not None:
            self.text = text.lower()
        self.invalidateFilter()

    def match(self, a, mode):
        now = time.time()
        if mode == "unused":
            return bool(a.last_used) and now - a.last_used > HALF_YEAR
        if mode == "large":
            return a.best_size >= 1000 ** 3
        if mode == "startup":
            return bool(a.startup)
        if mode == "store":
            return a.store
        if mode == "user":
            return a.scope == "Current user" and not a.store
        if mode == "broken":
            return bool(getattr(a, "orphan", ""))
        return True

    def filterAcceptsRow(self, row, parent):
        a = self.sourceModel().apps[row]
        if self.text and self.text not in (a.name + " " + a.publisher).lower():
            return False
        return self.match(a, self.mode)


class AppsPage(QWidget):
    uninstall = Signal(list)          # [App]
    scan_leftovers = Signal(list)

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.apps = []
        self.cur = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)

        self.sub = label("Reading installed apps…", "Muted", wrap=True)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search apps or publishers…")
        self.search.setMinimumWidth(150)
        self.search.setMaximumWidth(260)
        self.search.textChanged.connect(lambda t: (self.proxy.set(text=t), self._counts()))
        self.sort = QComboBox()
        for k, t in (("2d", "Sort: size"), ("4a", "Sort: least used first"), ("3d", "Sort: newest"), ("1a", "Sort: name")):
            self.sort.addItem(t, k)
        self.sort.currentIndexChanged.connect(self._sort)
        title = QWidget()
        tl = QVBoxLayout(title)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(2)
        tl.addWidget(label("Uninstall apps", "H1"))
        tl.addWidget(self.sub)
        lay.addWidget(hbox(title, None, self.search, self.sort))

        self.admin_bar = QFrame()
        self.admin_bar.setObjectName("Banner")
        ab = QHBoxLayout(self.admin_bar)
        ab.setContentsMargins(12, 8, 10, 8)
        ab.addWidget(label("Not running as administrator: “last used” stays empty and some leftovers in "
                           "all-users places can't be checked.", wrap=True), 1)
        rb = QPushButton("Restart as administrator")
        rb.clicked.connect(self.main.restart_admin)
        ab.addWidget(rb)
        self.admin_bar.setVisible(not winapps.is_admin() and IS_WIN)
        lay.addWidget(self.admin_bar)

        chips = QWidget()
        cl = FlowLayout(chips, spacing=6)
        self.chip_btns = {}
        grp = QButtonGroup(self)
        for k, t in FILTERS:
            b = QPushButton(t)
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.setChecked(k == "all")
            b.clicked.connect(lambda _=False, k=k: self.set_filter(k))
            grp.addButton(b)
            cl.addWidget(b)
            self.chip_btns[k] = b
        lay.addWidget(chips)

        body = QHBoxLayout()
        body.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(10)
        tcard = Card(margins=(0, 0, 0, 0))
        self.model = AppsModel()
        self.model.checked_changed.connect(self._batch)
        self.proxy = Proxy()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(26, 26))
        self.table.setWordWrap(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i, w in ((0, 34), (2, 84), (3, 92), (4, 108), (5, 70), (6, 70)):
            hh.resizeSection(i, w)
        hh.setSectionsClickable(True)
        hh.setMinimumSectionSize(30)
        self.table.setMinimumWidth(380)
        self.table.viewport().installEventFilter(self)
        self.table.setSortingEnabled(True)
        self.table.selectionModel().currentRowChanged.connect(self._current)
        self.table.doubleClicked.connect(lambda i: self._uninstall_cur())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        tcard.lay.addWidget(self.table)
        left.addWidget(tcard, 1)

        self.batch = QFrame()
        self.batch.setObjectName("BatchBar")
        bl = QHBoxLayout(self.batch)
        bl.setContentsMargins(14, 8, 10, 8)
        self.b_count = label("")
        self.b_count.setStyleSheet("font-weight:600")
        self.b_size = label("", "Muted")
        bl.addWidget(self.b_count)
        bl.addWidget(self.b_size)
        bl.addWidget(label("One restore point, then each uninstaller runs in turn", "Muted"), 1)
        clr = QPushButton("Clear")
        clr.clicked.connect(self._clear_checks)
        bl.addWidget(clr)
        bu = QPushButton("Uninstall selected")
        bu.setObjectName("Primary")
        bu.clicked.connect(lambda: self.uninstall.emit([a for a in self.apps if a.checked]))
        bl.addWidget(bu)
        self.batch.setVisible(False)
        left.addWidget(self.batch)
        body.addLayout(left, 1)

        self.panel = Card(margins=(16, 16, 16, 16))
        self.panel.setFixedWidth(300)
        self._build_panel()
        body.addWidget(self.panel)
        lay.addLayout(body, 1)

    # ---------------------------------------------------------------- data
    def set_apps(self, apps):
        self.apps = apps
        self.model.set_apps(apps)
        self._sort()
        self._counts()
        if apps:
            self.table.selectRow(0)

    def app_sized(self, app):
        self.model.app_updated(app)
        if app is self.cur:
            self._fill_panel()

    def sizes_done(self):
        self.model.max_size = max([a.best_size for a in self.apps] + [1])
        self._counts()
        self._sort()

    def _counts(self):
        total = sum(max(a.best_size, 0) for a in self.apps)
        known = sum(1 for a in self.apps if a.last_used)
        self.sub.setText(f"{len(self.apps)} apps · {fmt.size(total)} measured on disk"
                         + ("" if known else " · run as administrator to see when apps were last used"))
        for k, t in FILTERS:
            n = sum(1 for a in self.apps if self.proxy.match(a, k))
            self.chip_btns[k].setText(f"{t}  {n}")

    def eventFilter(self, obj, ev):
        # narrow window: hide the least important columns (their values stay in the side panel)
        if obj is self.table.viewport() and ev.type() == QEvent.Resize:
            w = ev.size().width()
            self.table.setColumnHidden(3, w < 600)      # Installed
            self.table.setColumnHidden(5, w < 500)      # Startup
            self.table.setColumnHidden(6, w < 680)      # Type
        return super().eventFilter(obj, ev)

    def set_filter(self, k):
        self.chip_btns[k].setChecked(True)
        self.proxy.set(mode=k)

    def _sort(self):
        k = self.sort.currentData()
        col, order = int(k[0]), Qt.DescendingOrder if k[1] == "d" else Qt.AscendingOrder
        self.table.sortByColumn(col, order)

    def _batch(self):
        sel = [a for a in self.apps if a.checked]
        self.batch.setVisible(bool(sel))
        self.b_count.setText(f"{len(sel)} selected")
        self.b_size.setText(fmt.size(sum(max(a.best_size, 0) for a in sel)))

    def _clear_checks(self):
        for a in self.apps:
            a.checked = False
        self.model.dataChanged.emit(self.model.index(0, 0), self.model.index(len(self.apps) - 1, 0))
        self._batch()

    def select_app(self, app):
        if app not in self.apps:
            return
        self.set_filter("all")
        self.search.clear()
        src = self.model.index(self.apps.index(app), 1)
        idx = self.proxy.mapFromSource(src)
        self.table.selectRow(idx.row())
        self.table.scrollTo(idx)

    def _current(self, cur, prev):
        if not cur.isValid():
            return
        self.cur = self.model.apps[self.proxy.mapToSource(cur).row()]
        self._fill_panel()

    def _uninstall_cur(self):
        if self.cur:
            self.uninstall.emit([self.cur])

    def _menu(self, pos):
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        a = self.model.apps[self.proxy.mapToSource(idx).row()]
        m = QMenu(self)
        m.addAction("Uninstall…", lambda: self.uninstall.emit([a]))
        m.addAction("Show leftovers (without uninstalling)", lambda: self.scan_leftovers.emit([a]))
        if a.folder:
            m.addAction("Open install folder", lambda: winapps.open_in_explorer(a.folder, select=False))
        m.addAction("Copy uninstall command", lambda: QApplication.clipboard().setText(a.uninstall))
        m.exec(self.table.viewport().mapToGlobal(pos))

    # ---------------------------------------------------------------- side panel
    def _build_panel(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet('QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }')
        inner = QWidget()
        self.pl = QVBoxLayout(inner)
        self.pl.setContentsMargins(0, 0, 0, 0)
        self.pl.setSpacing(6)
        scroll.setWidget(inner)
        self.panel.lay.addWidget(scroll, 1)
        self.p_icon = label("")
        self.p_name = label("", "H2", wrap=True)
        self.p_pub = label("", "Muted", wrap=True)
        hdr = QWidget()
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.p_icon, 0, Qt.AlignTop)
        tv = QVBoxLayout()
        tv.setSpacing(1)
        tv.addWidget(self.p_name)
        tv.addWidget(self.p_pub)
        hl.addLayout(tv, 1)
        self.pl.addWidget(hdr)
        self.p_rows = label("", wrap=True)
        self.p_rows.setTextFormat(Qt.RichText)
        self.p_rows.setOpenExternalLinks(True)
        self.pl.addWidget(self.p_rows)
        self.pl.addStretch(1)
        self.b_un = QPushButton("Uninstall")
        self.b_un.setObjectName("Primary")
        self.b_un.clicked.connect(self._uninstall_cur)
        self.b_lo = QPushButton("Show leftovers first")
        self.b_lo.setToolTip("See what would stay behind, without uninstalling anything")
        self.b_lo.clicked.connect(lambda: self.cur and self.scan_leftovers.emit([self.cur]))
        self.b_open = QPushButton("Open install folder")
        self.b_open.clicked.connect(lambda: self.cur and winapps.open_in_explorer(self.cur.folder, select=False))
        for b in (self.b_un, self.b_lo, self.b_open):
            self.panel.lay.addWidget(b)

    def _fill_panel(self):
        a = self.cur
        if not a:
            return
        self.p_icon.setPixmap(self.model._icon(a).pixmap(40, 40))
        self.p_name.setText(a.name)
        self.p_pub.setText(f"{a.publisher or 'Unknown publisher'}" + (f" · v{a.version}" if a.version else ""))
        mute = C["muted"]

        def row(k, v, color=None):
            return (f"<tr><td style='color:{mute};padding:2px 14px 2px 0'>{k}</td>"
                    f"<td style='padding:2px 0;{('color:' + color) if color else ''}'>{v}</td></tr>")

        def head(t):
            return (f"<tr><td colspan=2 style='padding:12px 0 4px 0;color:{mute};font-size:8.5pt;"
                    f"letter-spacing:1px'>{t.upper()}</td></tr>")

        size = ("measuring…" if a.size < 0 and a.folder else fmt.size(a.size) if a.size >= 0 else "unknown")
        reg = fmt.size(a.est_size) if a.est_size else "not set"
        if a.size > 0 and a.est_size:
            ratio = a.est_size / a.size
            if ratio < 0.7 or ratio > 1.4:
                reg += " (wrong)"
        used = fmt.ago(a.last_used) if a.last_used else "unknown"
        old = a.last_used and time.time() - a.last_used > HALF_YEAR
        st = "<br>".join(f"{w}: {n}" for w, n, *_ in a.startup) or "no"
        if a.store:
            kind = "Microsoft Store app, silent"
        else:
            itype = winapps.installer_type(a)
            kind = {"msi": "Windows Installer (MSI)", "inno": "Inno Setup", "nsis": "NSIS",
                    "steam": "Steam (uninstalls inside Steam)"}.get(itype, "own uninstaller") + \
                (", silent mode available" if winapps.can_be_silent(a) else "")
        html = "<table width='100%' cellspacing=0>"
        if getattr(a, "orphan", ""):
            html += row("Status", html_escape(a.orphan), C["warn"])
        html += head("Space") + row("On disk", size) + row("Registry says", reg)
        inst = fmt.date(a.installed) or "unknown"
        if a.installed and a.date_guessed:
            inst += f" <span style='color:{C['dim']}'>(entry written)</span>"
        html += head("Usage") + row("Installed", inst) + \
            row("Last used", used, C["warn"] if old else None) + row("Starts with Windows", st)
        if a.location:
            folder = breakable(html_escape(a.location))
        elif a.found_folder:
            folder = breakable(html_escape(a.found_folder)) + f" <span style='color:{C['dim']}'>(found by name)</span>"
        else:
            folder = f"<span style='color:{C['dim']}'>unknown</span>"
        html += head("Details") + row("Version", html_escape(a.version) or "–") + \
            row("Type", a.bits or "–") + row("For", a.scope) + row("Uninstaller", kind) + row("Folder", folder)
        if a.website:
            url = a.website if re.match(r"(?i)^https?://", a.website) else ""
            shown = breakable(html_escape(a.website[:80]))
            html += row("Website", f"<a style='color:{C['accent_hi']}' href='{html_escape(url)}'>{shown}</a>" if url else shown)
        if a.comment:
            html += row("Comment", html_escape(a.comment[:200]))
        html += "</table>"
        self.p_rows.setText(html)
        self.b_open.setEnabled(bool(a.folder))
        self.b_un.setText("Remove leftover entry" if getattr(a, "orphan", "") else "Uninstall")
