import os

from PySide6.QtCore import Qt, QAbstractItemModel, QModelIndex, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton, QTreeView, QSplitter,
                               QFileDialog, QDialog, QTableWidget, QTableWidgetItem, QHeaderView,
                               QAbstractItemView, QMenu, QApplication, QGridLayout, QMessageBox)

from .. import fmt, winapps, winsafe, quarantine
from ..leftovers import Leftover
from ..settings import SETTINGS
from ..drives import list_drives
from ..paths import demo_mode
from .brand import swatch
from .theme import C
from .widgets import Card, label, BarDelegate, segmented, hbox, ElidedLabel, Breadcrumb, LegendRow
from .bubblemap import MapView
from .leftover_view import confirm_remove
from .workers import FuncWorker, ScanWorker

COLS = ["Name", "Size", "On disk", "% of parent", "Files", "Modified", "Belongs to"]


class TreeModel(QAbstractItemModel):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.root = None
        self.bold = QApplication.font()
        self.bold.setBold(True)

    def set_root(self, root):
        self.beginResetModel()
        self.root = root
        self.endResetModel()

    def _node(self, idx):
        return idx.internalPointer() if idx.isValid() else None

    def index(self, row, col, parent=QModelIndex()):
        if not self.root:
            return QModelIndex()
        if not parent.isValid():
            return self.createIndex(row, col, self.root) if row == 0 else QModelIndex()
        p = self._node(parent)
        if p.children and 0 <= row < len(p.children):
            return self.createIndex(row, col, p.children[row])
        return QModelIndex()

    def parent(self, idx):
        n = self._node(idx)
        if n is None or n.parent is None:
            return QModelIndex()
        p = n.parent
        if p.parent is None:
            return self.createIndex(0, 0, p)
        return self.createIndex(p.row, 0, p)

    def index_for(self, node):
        if node.parent is None:
            return self.createIndex(0, 0, node)
        return self.createIndex(node.row, 0, node)

    def rowCount(self, parent=QModelIndex()):
        if not self.root:
            return 0
        if not parent.isValid():
            return 1
        n = self._node(parent)
        return len(n.children) if n.children else 0

    def columnCount(self, parent=QModelIndex()):
        return len(COLS)

    def hasChildren(self, parent=QModelIndex()):
        if not parent.isValid():
            return self.root is not None
        n = self._node(parent)
        return bool(n.children)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role == Qt.DisplayRole:
            return COLS[s]

    def data(self, idx, role=Qt.DisplayRole):
        n = self._node(idx)
        if n is None:
            return None
        c = idx.column()
        if role == Qt.DisplayRole:
            if c == 0:
                return n.name
            if c == 1:
                return fmt.size(n.size)
            if c == 2:
                return fmt.size(n.alloc) if self.page.exact else ""
            if c == 3:
                return f"{(n.size / n.parent.size * 100) if n.parent and n.parent.size else 100:.1f}%"
            if c == 4:
                return fmt.count(n.files)
            if c == 5:
                return fmt.date(n.mtime)
            if c == 6:
                a = self.page.owner_of(n)
                return a.name if a else ""
        elif role == Qt.DecorationRole and c == 0:
            return swatch(self.page.color(n))
        elif role == Qt.UserRole and c == 3:
            frac = n.size / n.parent.size if n.parent and n.parent.size else 1.0
            return (frac, self.page.color(n))
        elif role == Qt.ForegroundRole:
            if c == 6:
                return QColor(C["teal"])
            if c in (2, 4, 5) or n.kind == "group":
                return QColor(C["muted"])
        elif role == Qt.FontRole and c == 1:
            return self.bold
        elif role == Qt.TextAlignmentRole and c in (1, 2, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        elif role == Qt.ToolTipRole and c == 0:
            return n.path()
        elif role == Qt.ToolTipRole and c == 2:
            return "Size on disk: clusters actually used, after NTFS compression. Hard links counted once."
        return None


class TopFilesDialog(QDialog):
    def __init__(self, files, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Largest files")
        scr = self.screen().availableGeometry() if self.screen() else None
        self.resize(min(1000, int(scr.width() * 0.92)) if scr else 1000, min(620, int(scr.height() * 0.88)) if scr else 620)
        lay = QVBoxLayout(self)
        lay.addWidget(label(f"The {len(files)} largest files in this scan. Double-click to show in Explorer.", "Muted"))
        t = QTableWidget(len(files), 3)
        t.setHorizontalHeaderLabels(["Size", "Modified", "Path"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        for i, (sz, path, mt) in enumerate(files):
            a = QTableWidgetItem(fmt.size(sz))
            a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(i, 0, a)
            t.setItem(i, 1, QTableWidgetItem(fmt.date(mt)))
            t.setItem(i, 2, QTableWidgetItem(path))
        t.cellDoubleClicked.connect(lambda r, c: winapps.open_in_explorer(files[r][1]))
        lay.addWidget(t)


class SpacePage(QWidget):
    uninstall_requested = Signal(object)    # App
    scanned = Signal(object)                # ScanResult

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.result = None
        self.exact = False
        self.sel = None
        self.color_by = "type"
        self.worker = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)

        self.target = QComboBox()
        self.target.setMinimumWidth(140)
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.target.setMinimumContentsLength(12)
        self._fill_targets()
        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setObjectName("Primary")
        self.scan_btn.clicked.connect(self.toggle_scan)
        folder_btn = QPushButton("Choose folder…")
        folder_btn.clicked.connect(self.choose_folder)
        self.seg = segmented([("type", "Colour: type"), ("age", "age")], "type", self.set_color_by)
        self.cb_exact = QCheckBox("Exact sizes")
        self.cb_exact.setChecked(SETTINGS.exact_sizes)
        self.cb_exact.setToolTip("Like WizTree: hard-linked Windows files (WinSxS) are counted once and the real size "
                                 "on disk is measured (compression, cluster size). Whole NTFS drives are read from "
                                 "their file table and take seconds either way.")
        self.cb_exact.toggled.connect(lambda on: (setattr(SETTINGS, "exact_sizes", on), SETTINGS.save()))
        self.top_btn = QPushButton("Largest files")
        self.top_btn.setEnabled(False)
        self.top_btn.clicked.connect(lambda: TopFilesDialog(self.result.top_files, self).exec())
        lay.addWidget(hbox(label("Disk space", "H1"), 14, self.target, folder_btn, self.scan_btn, 10, self.cb_exact,
                           None, self.top_btn))

        self.crumb = Breadcrumb()
        self.crumb.linkActivated.connect(lambda h: self.select(self.result.root.find(h), expand=True))
        self.status = ElidedLabel("", "Muted", mode=Qt.ElideMiddle, cap=520)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(12)
        rl.addWidget(self.crumb, 3)
        rl.addWidget(self.status, 2)
        lay.addWidget(row)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        tcard = Card(margins=(0, 0, 0, 0))
        self.model = TreeModel(self)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setUniformRowHeights(True)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.setItemDelegateForColumn(3, BarDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        h = self.tree.header()
        h.setStretchLastSection(True)
        for i, w in enumerate((210, 76, 76, 124, 60, 96, 140)):
            h.resizeSection(i, w)
        self.tree.selectionModel().currentChanged.connect(self._tree_current)
        tcard.lay.addWidget(self.tree)
        split.addWidget(tcard)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        mcard = Card(margins=(1, 1, 1, 1))
        self.map = MapView(self.color, lambda: self.main.overview.wins)
        self.map.clicked.connect(lambda n: self.select(n, expand=True))
        self.map.activated.connect(self._activate)
        self.map.changes.picked.connect(self._pick_change)
        mcard.lay.addWidget(self.map)
        rl.addWidget(mcard, 1)
        self.detail = Card()
        self._build_detail()
        rl.addWidget(self.detail)
        split.addWidget(right)
        split.setSizes([740, 440])
        lay.addWidget(split, 1)

        self.legend = LegendRow()
        lay.addWidget(hbox(self.seg, 12, self.legend))
        self._legend()

    # ---------------------------------------------------------------- targets
    def _fill_targets(self):
        self.target.clear()
        for d in list_drives(network=True):
            self.target.addItem(f"{d.name}  network drive" if d.network else d.name if d.name.startswith("Demo")
                                else f"{d.name}  {fmt.size(d.used)} used of {fmt.size(d.total)}", d.path)
        self.target.addItem(os.path.expanduser("~"), os.path.expanduser("~"))

    def choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder to scan")
        if d:
            self.target.insertItem(0, d, d)
            self.target.setCurrentIndex(0)
            self.start_scan(d)

    # ---------------------------------------------------------------- scanning
    def toggle_scan(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            return
        self.start_scan(self.target.currentData())

    def start_scan(self, path):
        if self.worker and self.worker.isRunning():
            return
        self.scan_btn.setText("Stop")
        self.scan_btn.setObjectName("Danger")
        self.scan_btn.setStyle(self.scan_btn.style())
        self.status.setText(f"Scanning {path}…")
        self.worker = ScanWorker(path, self, exact=self.cb_exact.isChecked())
        self.worker.progress.connect(self._progress)
        self.worker.table_progress.connect(self._table_progress)
        self.worker.done.connect(self._done)
        self.worker.start()

    def _progress(self, files, dirs, b, path):
        short = path if len(path) < 70 else "…" + path[-68:]
        self.status.setText(f"{fmt.count(files)} files · {fmt.size(b)} · {short}")
        self.main.set_status(f"Scanning: {fmt.count(files)} files, {fmt.size(b)}")

    def _table_progress(self, done, total):
        self.status.setText(f"Reading the drive's file table: {done / total * 100:.0f}%" if total else "Reading…")
        self.main.set_status(self.status.text())

    def _pick_change(self, path):
        n = self.result.root.find(path)
        if n is None:                          # deleted since: show the folder it was in
            n = self.result.root.find(os.path.dirname(path))
        self.select(n, expand=True)

    def _done(self, res):
        self.scan_btn.setText("Scan")
        self.scan_btn.setObjectName("Primary")
        self.scan_btn.setStyle(self.scan_btn.style())
        if res.cancelled and res.method == "table":     # nothing to show: keep the scan that was there
            self.status.setText("Stopped.")
            self.main.set_status("Scan stopped")
            return
        self.result = res
        self.exact = res.exact
        self.tree.setColumnHidden(2, not self.exact)
        self.model.set_root(res.root)
        self.top_btn.setEnabled(bool(res.top_files))
        note = " (stopped early)" if res.cancelled else ""
        msg = (f"{fmt.count(res.root.files)} files · {fmt.count(res.root.dirs)} folders · "
               f"{fmt.size(res.root.size)} · {res.seconds:.1f} s{note}")
        if self.exact:
            msg += f" · {fmt.size(res.root.alloc)} on disk"
            if res.hardlink_bytes:
                msg += f" · {fmt.size(res.hardlink_bytes)} of hard links counted once"
        if res.errors:
            msg += f" · {fmt.count(res.errors)} not readable"
        self.status.setText(msg)
        self.main.set_status(f"{res.root.path()}: {msg}")
        first = res.root.children[0] if res.root.children and res.root.children[0].is_dir else res.root
        self.select(res.root)
        self.tree.expand(self.model.index_for(res.root))
        if first is not res.root:
            self.tree.expand(self.model.index_for(first))
        self.map.changes.set_result(res)
        self.scanned.emit(res)

    # ---------------------------------------------------------------- colours / owners
    def color(self, n):
        if self.color_by == "age":
            return fmt.AGE_COLOR[fmt.age_bucket(n.mtime)]
        return fmt.CAT_COLOR.get(n.main_cat(), fmt.CAT_COLOR["other"])

    def set_color_by(self, key):
        self.color_by = key
        self._legend()
        self.tree.viewport().update()
        self.map.update()
        self._fill_detail()

    def _legend(self):
        if self.color_by == "age":
            items = list(zip(fmt.AGE_COLOR, fmt.AGE_LABEL))
            prefix = "Last changed: "
        else:
            items = [(fmt.CAT_COLOR[k], v[0]) for k, v in fmt.CATEGORIES.items()]
            prefix = ""
        self.legend.set_items(items, prefix.strip())

    def owner_of(self, n):
        idx = self.main.owners
        if idx is None or n.kind == "group":
            return None
        return idx.owner(n.path())

    # ---------------------------------------------------------------- selection
    def _tree_current(self, cur, prev):
        n = cur.internalPointer() if cur.isValid() else None
        if n is not None and n is not self.sel:
            self.sel = n
            self._refresh_side()

    def select(self, n, expand=False):
        if n is None:
            return
        self.sel = n
        idx = self.model.index_for(n)
        if expand:
            p = n.parent
            chain = []
            while p:
                chain.append(p)
                p = p.parent
            for x in reversed(chain):
                self.tree.expand(self.model.index_for(x))
        self.tree.selectionModel().blockSignals(True)
        self.tree.setCurrentIndex(idx)
        self.tree.selectionModel().blockSignals(False)
        self.tree.scrollTo(idx)
        self._refresh_side()

    def _activate(self, n):
        if n.is_dir:
            self.select(n, expand=True)
            self.tree.expand(self.model.index_for(n))
        else:
            winapps.open_in_explorer(n.path())

    def _refresh_side(self):
        n = self.sel
        base = n if (n.is_dir and n.children) else (n.parent or n)
        self.map.set_base(base, n)
        chain = []
        x = base
        while x:
            chain.append(x)
            x = x.parent
        self.crumb.set_parts([(x.name if x.parent else x.path(), x.path()) for x in reversed(chain)])
        self._fill_detail()

    def _build_detail(self):
        d = self.detail.lay
        self.d_title = ElidedLabel("", "H2", mode=Qt.ElideMiddle)
        self.d_size = label("", "Muted")
        d.addWidget(hbox(self.d_title, None, self.d_size))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(3)
        self.d_vals = {}
        for i, k in enumerate(("Path", "Share", "Files", "Mostly", "Last changed", "Belongs to")):
            grid.addWidget(label(k, "Muted"), i, 0)
            if k in ("Path", "Share"):      # one line, shortened in the middle; full text in the tooltip
                v = ElidedLabel("", mode=Qt.ElideMiddle)
            else:
                v = label("")
                v.setTextInteractionFlags(Qt.TextSelectableByMouse)
                v.setWordWrap(True)
            grid.addWidget(v, i, 1)
            self.d_vals[k] = v
        grid.setColumnStretch(1, 1)
        d.addLayout(grid)
        self.b_show = QPushButton("Show in Explorer")
        self.b_show.clicked.connect(lambda: winapps.open_in_explorer(self.sel.path()))
        self.b_owner = QPushButton("Uninstall app")
        self.b_owner.clicked.connect(lambda: self.uninstall_requested.emit(self.owner_of(self.sel)))
        self.b_del = QPushButton("Delete…")
        self.b_del.setObjectName("Danger")
        self.b_del.setEnabled(False)
        self.b_del.clicked.connect(lambda: self.delete_node(self.sel))
        self.deleter = None
        d.addWidget(hbox(self.b_show, self.b_owner, None, self.b_del))
        self.detail.setVisible(False)

    def _fill_detail(self):
        n = self.sel
        if n is None:
            return
        self.detail.setVisible(True)
        self.d_title.setText(n.name if n.parent else n.path())
        self.d_size.setText(fmt.size(n.size))
        share = ""
        if n.parent and n.parent.size:
            share = f"{n.size / n.parent.size * 100:.1f}% of {n.parent.name if n.parent.parent else n.parent.path()}"
        root = self.result.root if self.result else None
        if root and root.size and n is not root:
            share += f" · {n.size / root.size * 100:.1f}% of the scan"
        cat = n.main_cat()
        self.d_vals["Path"].setText(n.path())
        self.d_vals["Share"].setText(share or "100%")
        self.d_vals["Files"].setText(fmt.count(n.files) + (f" in {fmt.count(n.dirs)} folders" if n.dirs else ""))
        self.d_vals["Mostly"].setText(fmt.CATEGORIES[cat][0])
        self.d_vals["Last changed"].setText(f"{fmt.date(n.mtime)} ({fmt.ago(n.mtime)})" if n.mtime else "")
        a = self.owner_of(n)
        self.d_vals["Belongs to"].setText(f"<span style='color:{C['teal']}'>{a.name}</span>" if a else
                                          f"<span style='color:{C['dim']}'>no installed app</span>")
        self.b_owner.setVisible(a is not None)
        why = self.delete_refusal(n)
        self.b_del.setEnabled(not why)
        self.b_del.setToolTip(why or "Move to quarantine (undo 30 days) or delete for good")
        if a:
            self.b_owner.setText(f"Uninstall {a.name if len(a.name) < 28 else a.name[:26] + '…'}")

    def _menu(self, pos):
        idx = self.tree.indexAt(pos)
        if not idx.isValid():
            return
        n = idx.internalPointer()
        m = QMenu(self)
        m.addAction("Show in Explorer", lambda: winapps.open_in_explorer(n.path()))
        m.addAction("Copy path", lambda: QApplication.clipboard().setText(n.path()))
        if n.is_dir:
            m.addAction("Scan only this folder", lambda: self.start_scan(n.path()))
        a = self.owner_of(n)
        if a:
            m.addSeparator()
            m.addAction(f"Uninstall {a.name}…", lambda: self.uninstall_requested.emit(a))
        if not self.delete_refusal(n):
            m.addSeparator()
            m.addAction("Delete…", lambda: self.delete_node(n))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ---------------------------------------------------------------- delete
    def delete_refusal(self, n):
        """Why this node can't be deleted from the map, or ''."""
        if n is None or self.result is None:
            return "Nothing selected"
        if self.worker and self.worker.isRunning():
            return "Wait for the scan to finish"
        if self.deleter and self.deleter.isRunning():
            return "Deleting…"
        if n.kind == "group" or n.name.startswith("["):
            return "This row groups many small files or system areas; open the folder to pick files"
        if n.parent is None:
            return "This is the scanned folder itself; scan the folder above it to delete it"
        path = n.path()
        why = quarantine.protected_reason(path) if demo_mode() else winsafe.user_file_refusal(path)
        if why:
            hint = ". Use Uninstall apps or Leftovers for program folders" if "program file" in why else ""
            return f"ZeroSpace won't delete this: {why}{hint}"
        why = winsafe.installed_refusal(path, [a.folder for a in (self.main.apps or []) if a.folder])
        if why:
            return f"ZeroSpace won't delete this: it {why}. Use Uninstall instead"
        return ""

    def delete_node(self, n):
        why = self.delete_refusal(n)
        if why:
            QMessageBox.information(self, "Delete", why)
            return
        a = self.owner_of(n)
        if a and QMessageBox.warning(
                self, "Delete", f"{n.path()}\n\nbelongs to {a.name}. Deleting it can break the app or make it "
                "download it again. Uninstall removes an app cleanly.\n\nDelete it anyway?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        item = Leftover("userfile", n.path(), "Deleted from Disk space", "review" if a else "likely", n.size, True,
                        owner=a.name if a else "")
        how = confirm_remove(self, [item], "folder" if n.is_dir else "file")
        if not how:
            return
        self.b_del.setEnabled(False)
        self.status.setText(f"{'Deleting' if how == 'delete' else 'Moving to quarantine'}: {n.path()}…")
        self.deleter = FuncWorker(lambda: quarantine.remove([item], n.name, permanent=how == "delete"), parent=self)
        self.deleter.done.connect(lambda batch: self._deleted(batch, n, item))
        self.deleter.critical = True
        self.deleter.start()

    def _deleted(self, batch, n, item):
        if isinstance(batch, Exception):
            self.status.setText(f"Error: {batch}")
            self._fill_detail()
            return
        res = item.result
        gone = res in ("In quarantine", "Deleted", "Already gone.") or not os.path.exists(n.path())
        if gone:
            if self._in_scan(n):            # another scan may have finished meanwhile
                self._drop_node(n)
            verb = "Deleted" if batch.get("permanent") else "Moved to quarantine (undo in History):"
            self.status.setText(f"{verb} {n.name}, {fmt.size(n.size)}.")
        elif res.endswith("were kept."):
            self.status.setText(f"{n.name}: {res} Scan again to refresh the sizes.")
            self._fill_detail()
        else:
            self.status.setText(f"{n.name}: {res}")
            self._fill_detail()
        self.main.history_page.load()

    def _in_scan(self, n):
        while n.parent is not None:
            if n not in n.parent.children:
                return False
            n = n.parent
        return n is self.model.root

    def _drop_node(self, n):
        p = n.parent
        row = n.row
        self.model.beginRemoveRows(self.model.index_for(p), row, row)
        p.children.pop(row)
        for i, c in enumerate(p.children):
            c.row = i
        self.model.endRemoveRows()
        x = p
        while x is not None:
            x.size = max(x.size - n.size, 0)
            x.alloc = max(x.alloc - n.alloc, 0)
            x.files = max(x.files - n.files, 0)
            if n.is_dir:
                x.dirs = max(x.dirs - 1 - n.dirs, 0)
            if isinstance(x.cats, dict):
                sub = n.cats.items() if isinstance(n.cats, dict) else [(n.cats, n.size)]
                for k, v in sub:
                    if k in x.cats:
                        x.cats[k] = max(x.cats[k] - v, 0)
            x = x.parent
        base = os.path.normcase(n.path())
        self.result.top_files = [t for t in self.result.top_files
                                 if os.path.normcase(t[1]) != base and not os.path.normcase(t[1]).startswith(base + os.sep)]
        self.tree.viewport().update()
        self.select(p)
