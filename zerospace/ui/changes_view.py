"""Disk space > What grew: this scan next to an earlier one."""
import os
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHeaderView, QStackedLayout, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from .. import fmt, scanhistory
from .theme import C
from .widgets import hbox, label


def signed(n):
    return ("+" if n >= 0 else "−") + fmt.size(abs(n))


class ChangesView(QWidget):
    picked = Signal(str)            # full path

    def __init__(self, parent=None):
        super().__init__(parent)
        self.res = None
        self.now = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 10)
        lay.setSpacing(6)
        self.since = QComboBox()
        self.since.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.since.activated.connect(lambda _: self._compare())
        self.total = label("", "Muted")
        self.bar = hbox(label("Since", "Muted"), self.since, None, self.total)
        lay.addWidget(self.bar)
        self.list = QTreeWidget()
        self.list.setHeaderLabels(["Folder or file", "Change", "Now"])
        self.list.setUniformRowHeights(True)
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        h = self.list.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.resizeSection(1, 86)
        h.resizeSection(2, 78)
        self.list.itemClicked.connect(self._pick)
        self.empty = label("", "Muted", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.stack = QStackedLayout()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.list)
        lay.addLayout(self.stack, 1)
        self.set_result(None)

    def set_result(self, res):
        """res.earlier: times of the scans before this one."""
        self.res = res
        self.since.clear()
        if res is None:
            return self._say("Scan a drive or folder. The next time you scan it, this shows what grew in between.")
        self.now = scanhistory.sizes(res)
        for when in res.earlier:
            self.since.addItem(time.strftime("%d.%m.%Y  %H:%M", time.localtime(when)), when)
        if not res.earlier:
            return self._say("This is the first scan of this place"
                             + (" with these settings" if res.exact else "") + ", so there is nothing to compare it with yet. "
                             "ZeroSpace has kept its sizes: the next scan shows what grew.")
        self.since.setCurrentIndex(self.since.findData(scanhistory.best(res.earlier)))
        self._compare()

    def _say(self, text):
        self.empty.setText(text)
        self.stack.setCurrentWidget(self.empty)
        self.bar.setVisible(bool(self.since.count()))
        self.total.setText("")

    def _compare(self):
        old = scanhistory.load(self.res, self.since.currentData())
        if old is None:
            return self._say("That earlier scan can't be read. Pick another one.")
        changes = scanhistory.compare(old.sizes, self.now)
        if not changes:
            return self._say(f"Nothing changed by {fmt.size(scanhistory.MIN_CHANGE)} or more since then.")
        self.list.clear()
        for c in changes:
            self._add(self.list.invisibleRootItem(), c)
        self.bar.setVisible(True)
        net = sum(c.delta for c in changes)
        self.total.setText(f"{signed(net)} in all")
        self.stack.setCurrentWidget(self.list)

    def _add(self, parent, c, up=()):
        shown = c.path[len(up):]
        it = QTreeWidgetItem(parent, [os.sep.join(shown), signed(c.delta), fmt.size(c.after) if c.after else "gone"])
        it.setData(0, Qt.UserRole, c.path)
        small = fmt.size(scanhistory.MIN_SIZE)
        it.setToolTip(0, f"{os.path.join(self.res.root.path(), *c.path)}\n"
                         f"Before: {fmt.size(c.before) if c.before else 'not there, or under ' + small}\n"
                         f"Now: {fmt.size(c.after) if c.after else 'gone, or under ' + small}")
        it.setForeground(1, QColor(C["warn"] if c.delta > 0 else C["accent_hi"]))
        it.setForeground(2, QColor(C["muted"]))
        for col in (1, 2):
            it.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
        for child in c.children:
            self._add(it, child, c.path)
        if c.children and scanhistory.deepest(c) is not c:
            it.setExpanded(True)

    def _pick(self, item, _col):
        self.picked.emit(os.path.join(self.res.root.path(), *item.data(0, Qt.UserRole)))
