"""Find files: large files and duplicate files."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QComboBox, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QFileDialog, QProgressBar, QMenu, QApplication, QMessageBox, QSizePolicy)

from .. import fmt, finder, quarantine, winapps
from ..leftovers import Leftover
from ..drives import list_drives
from ..paths import IS_WIN, demo_mode
from .theme import C
from .widgets import Card, label, hbox, segmented, ElidedLabel
from .leftover_view import confirm_remove
from .workers import FuncWorker

LARGE_SIZES = [("50 MB", 50), ("100 MB", 100), ("500 MB", 500), ("1 GB", 1000), ("5 GB", 5000)]
DUP_SIZES = [("100 KB", 0.1), ("1 MB", 1), ("10 MB", 10), ("100 MB", 100)]
MB = 1000 ** 2


class FinderPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.mode = "large"
        self.worker = None
        self.stop_flag = [False]
        self.groups = []
        self.large = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)
        title = QWidget()
        tl = QVBoxLayout(title)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(2)
        tl.addWidget(label("Find files", "H1"))
        tl.addWidget(label("Your biggest files and identical copies. Windows, program folders and AppData are never "
                           "scanned or touched.", "Muted", wrap=True))
        self.seg = segmented([("large", "Large files"), ("dups", "Duplicates")], "large", self.set_mode)
        lay.addWidget(hbox(title, None, self.seg))

        self.where = QComboBox()
        self.where.setMinimumWidth(180)
        self.where.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.where.setMaximumWidth(360)
        self.where.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.where.setMinimumContentsLength(14)
        self._fill_where()
        self.where.activated.connect(self._where_changed)
        self.min_size = QComboBox()
        self._fill_sizes()
        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setObjectName("Primary")
        self.scan_btn.clicked.connect(self.toggle)
        self.rule = QComboBox()
        for k, t in (("newest", "Keep the newest copy"), ("oldest", "Keep the oldest copy"),
                     ("shortest", "Keep the copy with the shortest path")):
            self.rule.addItem(t, k)
        self.b_auto = QPushButton("Tick the other copies")
        self.b_auto.clicked.connect(self._auto)
        self.b_none = QPushButton("Untick all")
        self.b_none.clicked.connect(lambda: self._tick_all(False))
        lay.addWidget(hbox(label("Look in"), self.where, 12, label("Bigger than"), self.min_size, self.scan_btn, None))
        self.dup_row = hbox(self.rule, self.b_auto, self.b_none, None)
        lay.addWidget(self.dup_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(6)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        card = Card(margins=(0, 0, 0, 0))
        self.tree = QTreeWidget()
        self.tree.setUniformRowHeights(True)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemDoubleClicked.connect(self._open)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        card.lay.addWidget(self.tree)
        lay.addWidget(card, 1)

        self.status = ElidedLabel("Pick a place and press Scan. Scanning changes nothing.", "Muted",
                                  mode=Qt.ElideMiddle, cap=700)
        self.total = label("")
        self.total.setStyleSheet("font-weight:600")
        self.rm_btn = QPushButton("Remove selected")
        self.rm_btn.setObjectName("Primary")
        self.rm_btn.setEnabled(False)
        self.rm_btn.clicked.connect(self._remove)
        lay.addWidget(hbox(self.status, None, self.total, 10, self.rm_btn))
        self.set_mode("large")

    # ---------------------------------------------------------------- setup
    def _fill_where(self):
        self.where.clear()
        home = os.path.expanduser("~")
        if demo_mode():
            from .. import demo
            demo.build()
            self.where.addItem("Demo user folder", demo.env()["USERPROFILE"])
        self.where.addItem(f"Your user folder ({home})", home)
        for d in list_drives(network=True):
            if not d.name.startswith("Demo"):
                self.where.addItem(f"Network drive {d.name}" if d.network else
                                   f"Drive {d.name} (skips Windows and programs)", d.path)
        self.where.addItem("Choose folder…", None)

    def _where_changed(self, i):
        if self.where.itemData(i) is None:
            d = QFileDialog.getExistingDirectory(self, "Choose a folder")
            if d:
                self.where.insertItem(0, d, d)
                self.where.setCurrentIndex(0)
            else:
                self.where.setCurrentIndex(0)

    def _fill_sizes(self):
        self.min_size.clear()
        for t, v in (LARGE_SIZES if self.mode == "large" else DUP_SIZES):
            self.min_size.addItem(t, v)
        self.min_size.setCurrentIndex(1)

    def set_mode(self, mode):
        self.mode = mode
        self._fill_sizes()
        self.dup_row.setVisible(mode == "dups")
        if mode == "large":
            labels, widths = ["Name", "Size", "Modified", "Type", "Folder"], (330, 90, 95, 140)
        else:
            labels, widths = ["Name", "Size", "Modified", "Folder"], (330, 90, 95)
        self.tree.clear()
        self.tree.setColumnCount(len(labels))
        self.tree.setHeaderLabels(labels)
        for i, w in enumerate(widths):
            self.tree.header().resizeSection(i, w)
        self.tree.setRootIsDecorated(mode == "dups")
        self._show()

    # ---------------------------------------------------------------- scan
    def toggle(self):
        if self.worker and self.worker.isRunning():
            self.stop_flag[0] = True
            return
        root = self.where.currentData()
        if not root:
            return
        self.stop_flag = [False]
        flag = self.stop_flag
        skip = finder.default_skips()
        minimum = int(self.min_size.currentData() * MB)
        mode = self.mode
        if mode == "large":
            job = lambda progress: finder.large_files([root], minimum, skip=skip, progress=progress,
                                                      cancel=lambda: flag[0])
        else:
            job = lambda progress: finder.duplicates([root], minimum, skip=skip, progress=progress,
                                                     cancel=lambda: flag[0])
        self.scan_btn.setText("Stop")
        self.progress.setVisible(True)
        self.worker = FuncWorker(job, with_progress=True, parent=self)
        self.worker.progress.connect(lambda t: self.status.setText(t if len(t) < 110 else t[:50] + "…" + t[-55:]))
        self.worker.done.connect(lambda res, m=mode: self._done(res, m))
        self.worker.start()

    def _done(self, res, mode):
        self.scan_btn.setText("Scan")
        self.progress.setVisible(False)
        if isinstance(res, Exception):
            self.status.setText(f"Scan failed: {res}")
            return
        stopped = " (stopped early)" if self.stop_flag[0] else ""
        if mode == "large":
            self.large = res
            self.status.setText(f"{len(res)} files · {fmt.size(sum(f.size for f in res))}{stopped}")
        else:
            self.groups = res
            wasted = sum(g.wasted for g in res)
            self.status.setText(f"{len(res)} sets of identical files · {fmt.size(wasted)} could be freed{stopped}")
        if mode == self.mode:
            self._show()

    def _show(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        bold = QFont()
        bold.setBold(True)
        if self.mode == "large":
            for f in self.large[:2000]:
                it = QTreeWidgetItem([f.name, fmt.size(f.size), fmt.date(f.mtime), fmt.CATEGORIES[f.cat][0], f.folder])
                self._file_item(it, f)
                self.tree.addTopLevelItem(it)
        else:
            for g in self.groups[:1500]:
                top = QTreeWidgetItem([f"{len(g.files)} copies · {fmt.size(g.size)} each", "",
                                       f"{fmt.size(g.wasted)} extra", ""])
                top.setFont(0, bold)
                top.setForeground(2, QColor(C["warn"]))
                top.setData(0, Qt.UserRole + 1, g)
                self.tree.addTopLevelItem(top)
                for f in g.files:
                    it = QTreeWidgetItem([f.name, fmt.size(f.size), fmt.date(f.mtime), f.folder])
                    self._file_item(it, f)
                    top.addChild(it)
                top.setExpanded(True)
        self.tree.blockSignals(False)
        self._update()

    def _file_item(self, it, f):
        it.setData(0, Qt.UserRole, f)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(0, Qt.Checked if f.checked else Qt.Unchecked)
        it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        it.setToolTip(0, f.path)
        it.setForeground(it.columnCount() - 1, QColor(C["muted"]))

    # ---------------------------------------------------------------- selection
    def _items(self):
        out = []

        def walk(item):
            for i in range(item.childCount()):
                c = item.child(i)
                if c.data(0, Qt.UserRole) is not None:
                    out.append(c)
                walk(c)
        walk(self.tree.invisibleRootItem())
        return out

    def _changed(self, item, col):
        f = item.data(0, Qt.UserRole)
        if f is None or col != 0:
            return
        f.checked = item.checkState(0) == Qt.Checked
        parent = item.parent()
        if f.checked and parent is not None:
            g = parent.data(0, Qt.UserRole + 1)
            if g and all(x.checked for x in g.files):
                # never every copy: untick this one again
                self.tree.blockSignals(True)
                f.checked = False
                item.setCheckState(0, Qt.Unchecked)
                self.tree.blockSignals(False)
                self.status.setText("At least one copy of each file always stays.")
        self._update()

    def _auto(self):
        finder.auto_select(self.groups, self.rule.currentData())
        self._show()

    def _tick_all(self, on):
        for f in self.large:
            f.checked = on
        for g in self.groups:
            for f in g.files:
                f.checked = on
        self._show()

    def _selected(self):
        if self.mode == "large":
            return [f for f in self.large if f.checked]
        return [f for g in self.groups for f in g.files if f.checked]

    def _update(self):
        sel = self._selected()
        self.total.setText(f"{len(sel)} selected · {fmt.size(sum(f.size for f in sel))}" if sel else "")
        self.rm_btn.setEnabled(bool(sel))

    # ---------------------------------------------------------------- actions
    def _open(self, item, col):
        f = item.data(0, Qt.UserRole)
        if f:
            winapps.open_in_explorer(f.path)

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        f = it.data(0, Qt.UserRole) if it else None
        if not f:
            return
        m = QMenu(self)
        m.addAction("Show in Explorer", lambda: winapps.open_in_explorer(f.path))
        m.addAction("Open", lambda: os.startfile(f.path) if IS_WIN else None)
        m.addAction("Copy path", lambda: QApplication.clipboard().setText(f.path))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _remove(self):
        sel = self._selected()
        if not sel:
            return
        if self.mode == "dups" and not finder.keeps_one(self.groups):
            QMessageBox.warning(self, "Remove", "Every copy of a file is ticked. Keep at least one copy of each.")
            return
        if self.mode == "dups" and not finder.kept_copies_ok(self.groups):
            QMessageBox.warning(self, "Remove", "A copy that should stay was moved, changed or deleted since the "
                                                "scan. Scan again before removing anything.")
            return
        items = [Leftover("userfile", f.path, "Duplicate copy" if self.mode == "dups" else "Large file",
                          "likely", f.size, True) for f in sel]
        how = confirm_remove(self, items, "files")
        if not how:
            return
        self.rm_btn.setEnabled(False)
        title = (f"{len(items)} duplicate copies" if self.mode == "dups" else f"{len(items)} large files")
        self.rm = FuncWorker(lambda: quarantine.remove(items, title, permanent=how == "delete"), parent=self)
        self.rm.done.connect(lambda batch: self._removed(batch, items))
        self.rm.critical = True
        self.rm.start()

    def _removed(self, batch, items):
        if isinstance(batch, Exception):
            self.status.setText(f"Error: {batch}")
            self._update()
            return
        gone = {lo.path for lo in items if lo.result in ("In quarantine", "Deleted", "Already gone.")}
        refused = [lo for lo in items if lo.path not in gone]
        self.large = [f for f in self.large if f.path not in gone]
        for g in self.groups:
            g.files = [f for f in g.files if f.path not in gone]
        self.groups = [g for g in self.groups if len(g.files) > 1]
        verb = "Deleted" if batch.get("permanent") else "Moved to quarantine:"
        msg = f"{verb} {len(gone)} file(s), {fmt.size(sum(lo.size for lo in items if lo.path in gone))}."
        if refused:
            msg += f" {len(refused)} kept: {refused[0].result}"
        self.status.setText(msg)
        self._show()
        self.main.history_page.load()
