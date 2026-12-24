"""Shared leftover list (used by the uninstall dialog and the Leftovers page)."""
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QTreeWidget, QTreeWidgetItem, QMenu, QApplication, QMessageBox, QWidget)

from .. import fmt, winapps
from .theme import C, CONF

KIND_LABEL = {"folder": "Folders", "file": "Files", "registry": "Registry keys", "regvalue": "Registry values",
              "startup": "Starts with Windows", "task": "Scheduled tasks", "service": "Windows services",
              "uninstall": "Broken Apps & features entries"}
KIND_ORDER = ["folder", "file", "startup", "task", "service", "uninstall", "registry", "regvalue"]


class LeftoverTree(QTreeWidget):
    changed = Signal()

    def __init__(self, show_age=False, parent=None):
        super().__init__(parent)
        self.show_age = show_age
        cols = ["Item", "Confidence", "Size"] + (["Last changed"] if show_age else []) + ["Why", "Result"]
        self.setHeaderLabels(cols)
        self.c_why = cols.index("Why")
        self.c_res = cols.index("Result")
        self.setUniformRowHeights(True)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setAlternatingRowColors(False)
        h = self.header()
        h.resizeSection(0, 400)
        h.resizeSection(1, 80)
        h.resizeSection(2, 70)
        if show_age:
            h.resizeSection(3, 95)
        h.resizeSection(self.c_why, 300)
        h.setStretchLastSection(True)
        self.setColumnHidden(self.c_res, True)
        self.itemChanged.connect(self._tick)
        self.itemDoubleClicked.connect(self._open)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.filter_conf = None
        self.filter_text = ""

    # ---------------------------------------------------------------- fill
    def set_groups(self, groups):
        """groups: list of (title or None, [Leftover]). None = no app level."""
        self.blockSignals(True)
        self.clear()
        self.setColumnHidden(self.c_res, True)
        bold = QFont()
        bold.setBold(True)
        for title, items in groups:
            top = self.invisibleRootItem()
            if title is not None:
                top = QTreeWidgetItem(self, [title])
                top.setFont(0, bold)
                top.setFirstColumnSpanned(True)
                top.setExpanded(True)
            by_kind = {}
            for lo in items:
                by_kind.setdefault(lo.kind, []).append(lo)
            for kind in sorted(by_kind, key=lambda k: KIND_ORDER.index(k) if k in KIND_ORDER else 99):
                los = by_kind[kind]
                g = QTreeWidgetItem(top, [f"{KIND_LABEL.get(kind, kind)}  ({len(los)})"])
                g.setForeground(0, QColor(C["muted"]))
                g.setFirstColumnSpanned(True)
                g.setExpanded(True)
                for lo in los:
                    self._add(g, lo)
            if not items:
                it = QTreeWidgetItem(top, ["Nothing left behind."])
                it.setForeground(0, QColor(C["accent_hi"]))
        self.blockSignals(False)
        self.apply_filter()
        self.changed.emit()

    def _add(self, parent, lo):
        name, col = CONF[lo.confidence]
        vals = [lo.path, name, fmt.size(lo.size) if lo.size else ""]
        if self.show_age:
            vals.append(fmt.date(lo.mtime) if lo.mtime else "")
        vals += [lo.reason, ""]
        it = QTreeWidgetItem(parent, vals)
        it.setData(0, Qt.UserRole, lo)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(0, Qt.Checked if lo.checked else Qt.Unchecked)
        it.setForeground(1, QColor(col))
        it.setForeground(self.c_why, QColor(C["muted"]))
        it.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
        it.setToolTip(0, lo.path)
        it.setToolTip(self.c_why, lo.reason)
        if not lo.checked:
            it.setForeground(0, QColor(C["dim"]))

    # ---------------------------------------------------------------- query
    def items(self, visible_only=False):
        out = []

        def walk(item):
            for i in range(item.childCount()):
                c = item.child(i)
                if c.data(0, Qt.UserRole) is not None and not (visible_only and c.isHidden()):
                    out.append(c)
                walk(c)
        walk(self.invisibleRootItem())
        return out

    def leftovers(self):
        return [i.data(0, Qt.UserRole) for i in self.items()]

    def selected(self):
        return [i.data(0, Qt.UserRole) for i in self.items(visible_only=True) if i.data(0, Qt.UserRole).checked]

    def set_all(self, checked, confidence=None):
        self.blockSignals(True)
        for it in self.items(visible_only=True):
            lo = it.data(0, Qt.UserRole)
            if confidence and lo.confidence != confidence:
                continue
            lo.checked = checked
            it.setCheckState(0, Qt.Checked if checked else Qt.Unchecked)
            it.setForeground(0, QColor(C["text"] if checked else C["dim"]))
        self.blockSignals(False)
        self.changed.emit()

    def apply_filter(self, conf=..., text=None):
        if conf is not ...:
            self.filter_conf = conf
        if text is not None:
            self.filter_text = text.lower()
        for it in self.items():
            lo = it.data(0, Qt.UserRole)
            hide = (self.filter_conf and lo.confidence != self.filter_conf) or \
                   (self.filter_text and self.filter_text not in (lo.path + " " + lo.reason).lower())
            it.setHidden(bool(hide))
        # hide empty groups
        def walk(item):
            visible = False
            for i in range(item.childCount()):
                c = item.child(i)
                if c.data(0, Qt.UserRole) is not None:
                    visible |= not c.isHidden()
                elif c.childCount():
                    v = walk(c)
                    c.setHidden(not v)
                    visible |= v
                else:
                    visible = True
            return visible
        walk(self.invisibleRootItem())

    def show_results(self):
        """After removal: show the result column, untick and grey what is done."""
        self.setColumnHidden(self.c_res, False)
        self.header().resizeSection(self.c_why, 230)
        self.header().resizeSection(self.c_res, 150)
        self.blockSignals(True)
        for it in self.items():
            lo = it.data(0, Qt.UserRole)
            if not lo.result:
                continue
            ok = lo.result in ("In quarantine", "Deleted", "Already gone.") or lo.result.endswith("were kept.")
            it.setText(self.c_res, ("✓ " if ok else "✗ ") + lo.result)
            it.setForeground(self.c_res, QColor(C["accent_hi"] if ok and "kept" not in lo.result else
                                                C["warn"] if ok else C["bad"]))
            it.setToolTip(self.c_res, lo.result)
            if ok:
                lo.checked = False
                it.setCheckState(0, Qt.Unchecked)
                it.setFlags(it.flags() & ~Qt.ItemIsUserCheckable)
                f = it.font(0)
                f.setStrikeOut(True)
                it.setFont(0, f)
                it.setForeground(0, QColor(C["dim"]))
        self.blockSignals(False)
        self.changed.emit()

    # ---------------------------------------------------------------- events
    def _tick(self, item, col):
        lo = item.data(0, Qt.UserRole)
        if lo is None or col != 0:
            return
        lo.checked = item.checkState(0) == Qt.Checked
        self.blockSignals(True)
        item.setForeground(0, QColor(C["text"] if lo.checked else C["dim"]))
        self.blockSignals(False)
        self.changed.emit()

    def _open(self, item, col):
        lo = item.data(0, Qt.UserRole)
        if lo and lo.kind in ("folder", "file") and os.path.exists(lo.path):
            winapps.open_in_explorer(lo.path)

    def _menu(self, pos):
        it = self.itemAt(pos)
        lo = it.data(0, Qt.UserRole) if it else None
        m = QMenu(self)
        if lo:
            if lo.kind in ("folder", "file"):
                m.addAction("Show in Explorer", lambda: winapps.open_in_explorer(lo.path))
            m.addAction("Copy path", lambda: QApplication.clipboard().setText(lo.path))
            m.addSeparator()
        m.addAction("Tick all visible", lambda: self.set_all(True))
        m.addAction("Tick all Safe", lambda: self.set_all(True, "safe"))
        m.addAction("Untick all", lambda: self.set_all(False))
        m.exec(self.viewport().mapToGlobal(pos))

    def copy_text(self):
        lines = []
        for lo in self.leftovers():
            lines.append(f"[{'x' if lo.checked else ' '}] {CONF[lo.confidence][0]:7} {fmt.size(lo.size):>8}  "
                         f"{lo.path}  ({lo.reason}){'  -> ' + lo.result if lo.result else ''}")
        QApplication.clipboard().setText("\n".join(lines))


def confirm_remove(parent: QWidget, items, what="leftovers"):
    """Ask how to remove. Returns None (cancel), "quarantine" or "delete"."""
    review = [x for x in items if x.confidence == "review"]
    size = sum(x.size for x in items)
    files = [x for x in items if x.kind in ("folder", "file", "userfile")]
    reg = [x for x in items if x.kind not in ("folder", "file", "userfile")]
    text = f"Remove {len(items)} item(s), {fmt.size(size)}?\n\n"
    text += ("Move to quarantine: files are moved aside and everything can be put back from "
             "History & undo for 30 days. Takes disk space until then.\n\n"
             "Delete for good: files are deleted now and free the space at once. They can't be put back.")
    if reg:
        text += ("\n\nRegistry items, services and tasks are always backed up first (a few KB), "
                 "so they can be put back either way.")
    if review:
        text += (f"\n\n{len(review)} of them are marked Review (your files or possibly shared). "
                 "Make sure you don't need them.")
    if not winapps.is_admin() and any(x.kind in ("registry", "uninstall", "task", "service") and "HKCU" not in x.path
                                      or "ProgramData" in x.path or "Program Files" in x.path for x in items):
        text += "\n\nSome items need administrator rights; without them they will be skipped."
    box = QMessageBox(QMessageBox.Warning if review else QMessageBox.Question, f"Remove {what}", text,
                      QMessageBox.Cancel, parent)
    q = box.addButton("Move to quarantine", QMessageBox.AcceptRole)
    d = box.addButton("Delete for good", QMessageBox.DestructiveRole) if files else None
    box.setDefaultButton(q if not review else QMessageBox.Cancel)
    box.exec()
    clicked = box.clickedButton()
    if clicked is q:
        return "quarantine"
    if d is not None and clicked is d:
        sure = QMessageBox.question(parent, "Delete for good",
                                    f"Delete {len(files)} file/folder item(s), {fmt.size(sum(x.size for x in files))}, "
                                    "permanently? This can't be undone.")
        return "delete" if sure == QMessageBox.Yes else None
    return None
