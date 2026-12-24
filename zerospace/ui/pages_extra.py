"""Leftovers, Restore points and History pages."""
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit, QComboBox,
                               QButtonGroup, QTreeWidget, QTreeWidgetItem, QMessageBox, QCheckBox, QProgressBar,
                               QInputDialog)

from .. import fmt, winapps, quarantine, restorepoints, orphans
from ..settings import SETTINGS
from .theme import C, CONF
from .widgets import Card, admin_banner, label, hbox, ElidedLabel
from .leftover_view import LeftoverTree, confirm_remove
from .workers import FuncWorker


def page_header(title, sub_label, *right):
    w = QWidget()
    tl = QVBoxLayout(w)
    tl.setContentsMargins(0, 0, 0, 0)
    tl.setSpacing(2)
    tl.addWidget(label(title, "H1"))
    sub_label.setWordWrap(True)
    tl.addWidget(sub_label)
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    lay.addWidget(w, 1)
    for r in right:
        lay.addWidget(r, 0, Qt.AlignBottom)
    return row


def chips(options, on_change):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    grp = QButtonGroup(w)
    btns = {}
    for k, t in options:
        b = QPushButton(t)
        b.setObjectName("Chip")
        b.setCheckable(True)
        b.setChecked(k == options[0][0])
        b.clicked.connect(lambda _=False, k=k: on_change(k))
        grp.addButton(b)
        lay.addWidget(b)
        btns[k] = b
    lay.addStretch(1)
    w.btns = btns
    return w


# ===================================================================== Leftovers
class LeftoversPage(QWidget):
    history_changed = Signal()

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.worker = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)
        self.sub = label("Traces of apps that are already gone: folders, startup entries, scheduled tasks, "
                         "broken Apps & features entries and registry keys.", "Muted", wrap=True)
        self.app_pick = QComboBox()
        self.app_pick.setMinimumWidth(200)
        self.app_pick.addItem("Check one installed app…", None)
        self.app_pick.activated.connect(self._pick_app)
        self.scan_btn = QPushButton("Scan for leftovers")
        self.scan_btn.setObjectName("Primary")
        self.scan_btn.clicked.connect(self.scan)
        lay.addWidget(page_header("Leftovers", self.sub, self.app_pick, self.scan_btn))
        lay.addWidget(admin_banner(main, "Without administrator rights, folders in Program Files and ProgramData, "
                                         "all-users registry keys and scheduled tasks can be found but not removed."))

        self.by_name = QLineEdit()
        self.by_name.setPlaceholderText("Name of a removed app, e.g. Kingston SSD Manager")
        self.by_name.setMinimumWidth(200)
        self.by_name.returnPressed.connect(self.find_by_name)
        by_btn = QPushButton("Find its traces")
        by_btn.clicked.connect(self.find_by_name)
        lay.addWidget(hbox(label("Already uninstalled something?", "Muted"), self.by_name, by_btn, None))

        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter…")
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(lambda t: self.tree.apply_filter(text=t))
        self.chips = chips([("all", "All"), ("safe", "Safe"), ("likely", "Likely"), ("review", "Review")],
                           lambda k: self.tree.apply_filter(conf=None if k == "all" else k))
        lay.addWidget(hbox(self.chips, None, self.search))

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(6)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        card = Card(margins=(0, 0, 0, 0))
        self.tree = LeftoverTree(show_age=True)
        self.tree.changed.connect(self._update)
        card.lay.addWidget(self.tree)
        lay.addWidget(card, 1)
        self.empty = label("Click “Scan for leftovers”. Nothing is changed by scanning.", "Muted")
        self.empty.setAlignment(Qt.AlignCenter)

        self.status = ElidedLabel("", "Muted", mode=Qt.ElideMiddle, cap=600)
        self.total = label("")
        self.total.setStyleSheet("font-weight:600")
        copy = QPushButton("Copy list")
        copy.clicked.connect(self.tree.copy_text)
        self.rm_btn = QPushButton("Remove selected")
        self.rm_btn.setObjectName("Primary")
        self.rm_btn.setEnabled(False)
        self.rm_btn.clicked.connect(self._remove)
        lay.addWidget(hbox(self.status, None, self.total, 10, copy, self.rm_btn))

    def set_apps(self, apps):
        self.app_pick.blockSignals(True)
        self.app_pick.clear()
        self.app_pick.addItem("Check one installed app…", None)
        for a in sorted(apps, key=lambda a: a.name.lower()):
            self.app_pick.addItem(a.name, a)
        self.app_pick.blockSignals(False)

    def _pick_app(self, i):
        a = self.app_pick.itemData(i)
        self.app_pick.setCurrentIndex(0)
        if a:
            self.main.open_uninstall([a], scan_only=True)

    def scan(self):
        if self.worker and self.worker.isRunning():
            return
        self.scan_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.status.setText("Scanning…")
        self.worker = FuncWorker(orphans.scan, with_progress=True, parent=self)
        self.worker.progress.connect(self.status.setText)
        self.worker.done.connect(self._scanned)
        self.worker.start()

    def find_by_name(self):
        name = self.by_name.text().strip()
        if len(name) < 3 or (self.worker and self.worker.isRunning()):
            return
        from .. import leftovers, regdeep
        installed = self.main.apps

        def job(progress):
            app = leftovers.removed_app(name, installed)
            progress(f"Looking for {name} files…" + (f" (old folder: {app.location})" if app.location else ""))
            found = leftovers.scan(app, installed, winapps.startup_entries(), False,
                                   size_fn=lambda p: winapps.folder_size(p, limit_s=8))
            from .workers import merge
            found = merge(found, regdeep.scan(app, installed, False, progress=progress, deep=True))
            return found
        self.scan_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.status.setText(f"Searching for traces of {name}…")
        self.worker = FuncWorker(job, with_progress=True, parent=self)
        self.worker.progress.connect(self.status.setText)
        self.worker.done.connect(lambda res: self._scanned(res, f"Traces of {name}"))
        self.worker.start()

    def _scanned(self, res, what=None):
        self.scan_btn.setEnabled(True)
        self.progress.setVisible(False)
        if isinstance(res, Exception):
            self.status.setText(f"Scan failed: {res}")
            return
        self.tree.set_groups([(None, res)])
        by = {k: sum(1 for x in res if x.confidence == k) for k in CONF}
        for k, b in self.chips.btns.items():
            n = len(res) if k == "all" else by.get(k, 0)
            b.setText(f"{'All' if k == 'all' else CONF[k][0]}  {n}")
        self.status.setText(f"{what + ': ' if what else ''}found {len(res)} leftovers · {time.strftime('%H:%M')}")
        self.main.set_status(f"Leftovers: {len(res)} found, {fmt.size(sum(x.size for x in res))}")

    def _update(self):
        sel = self.tree.selected()
        self.total.setText(f"{len(sel)} selected · {fmt.size(sum(x.size for x in sel))}" if self.tree.leftovers() else "")
        self.rm_btn.setEnabled(bool(sel))

    def _remove(self):
        items = self.tree.selected()
        how = confirm_remove(self, items) if items else None
        if not how:
            return
        self.rm_btn.setEnabled(False)
        self.status.setText("Deleting…" if how == "delete" else "Moving to quarantine…")
        self.rm = FuncWorker(lambda: quarantine.remove(items, f"Leftovers scan ({len(items)} items)",
                                                       permanent=how == "delete",
                                                       restore_point=SETTINGS.restore_point_before_uninstall),
                             parent=self)
        self.rm.done.connect(self._removed)
        self.rm.critical = True
        self.rm.start()

    def _removed(self, batch):
        if isinstance(batch, Exception):
            self.status.setText(f"Error: {batch}")
            self._update()
            return
        self.tree.show_results()
        failed = sum(1 for r in batch["items"] if not r["done"])
        verb = "Deleted" if batch.get("permanent") else "Moved to quarantine:"
        self.status.setText(f"{verb} {batch['count']} item(s), {fmt.size(batch['size'])}."
                            + (f" {failed} failed, see Result." if failed else "")
                            + ("" if batch.get("permanent") else " Undo in History."))
        self.history_changed.emit()


# ===================================================================== Restore points
class RestorePage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.points = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)
        self.sub = label("Snapshots of Windows system files, drivers, registry and installed programs. "
                         "Your personal files are not touched by a restore.", "Muted", wrap=True)
        self.b_new = QPushButton("Create restore point")
        self.b_new.setObjectName("Primary")
        self.b_new.clicked.connect(self._create)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.load)
        lay.addWidget(page_header("Restore points", self.sub, refresh, self.b_new))
        lay.addWidget(admin_banner(main, "Restore points can only be listed, created, deleted or restored "
                                         "with administrator rights."))

        opts = Card(margins=(14, 10, 14, 10))
        self.cb_many = QCheckBox("Allow more than one restore point per day")
        self.cb_many.setChecked(SETTINGS.allow_many_restore_points)
        self.cb_many.toggled.connect(self._many)
        self.cb_before = QCheckBox("Create one before every uninstall")
        self.cb_before.setChecked(SETTINGS.restore_point_before_uninstall)
        self.cb_before.toggled.connect(self._before)
        b_prot = QPushButton("Turn on System Protection for C:")
        b_prot.clicked.connect(self._protect)
        b_win = QPushButton("Open Windows System Restore")
        b_win.clicked.connect(restorepoints.open_windows_ui)
        opts.lay.addWidget(hbox(self.cb_many, 18, self.cb_before, None))
        opts.lay.addWidget(hbox(b_prot, b_win, None))
        opts.lay.addWidget(label("Windows normally skips a new restore point if one exists from the last 24 hours. "
                                 "The first option turns that limit off (SystemRestorePointCreationFrequency = 0).",
                                 "Muted", wrap=True))
        lay.addWidget(opts)

        card = Card(margins=(0, 0, 0, 0))
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(["Created", "Description", "Type", "Made by", "#"])
        h = self.list.header()
        for i, w in enumerate((150, 440, 140, 130, 50)):
            h.resizeSection(i, w)
        self.list.currentItemChanged.connect(lambda *_: self._sel())
        card.lay.addWidget(self.list)
        lay.addWidget(card, 1)

        self.status = ElidedLabel("", "Muted", mode=Qt.ElideMiddle, cap=600)
        self.b_del = QPushButton("Delete")
        self.b_del.setObjectName("Danger")
        self.b_del.clicked.connect(self._delete)
        self.b_restore = QPushButton("Restore to this point…")
        self.b_restore.setObjectName("Primary")
        self.b_restore.clicked.connect(self._restore)
        lay.addWidget(hbox(self.status, None, self.b_del, self.b_restore))
        self._sel()
        self.loaded = False

    def showEvent(self, e):
        if not self.loaded:
            self.loaded = True
            self.load()
        super().showEvent(e)

    def load(self):
        self.status.setText("Reading restore points…")
        self.w = FuncWorker(restorepoints.list_points, parent=self)
        self.w.done.connect(self._loaded)
        self.w.start()

    def _loaded(self, res):
        if isinstance(res, Exception):
            self.status.setText(str(res))
            return
        pts, err = res
        self.points = pts
        self.list.clear()
        for p in pts:
            it = QTreeWidgetItem([time.strftime("%d.%m.%Y  %H:%M", time.localtime(p.created)), p.description,
                                  p.kind_label, "ZeroSpace" if p.by_zerospace else "Windows / other", str(p.seq)])
            it.setData(0, Qt.UserRole, p)
            if p.by_zerospace:
                it.setForeground(3, QColor(C["accent_hi"]))
            for c in (0, 2, 4):
                it.setForeground(c, QColor(C["muted"]))
            self.list.addTopLevelItem(it)
        if pts:
            self.list.setCurrentItem(self.list.topLevelItem(0))
        if err:
            self.status.setText(err)
        elif not pts:
            self.status.setText("No restore points. If System Protection is off for C:, turn it on above.")
        else:
            oldest = time.strftime("%d.%m.%Y", time.localtime(pts[-1].created))
            self.status.setText(f"{len(pts)} restore points, oldest from {oldest}. "
                                "Windows deletes old ones when their space runs out.")
        self._sel()

    def _cur(self):
        it = self.list.currentItem()
        return it.data(0, Qt.UserRole) if it else None

    def _sel(self):
        p = self._cur()
        self.b_del.setEnabled(p is not None)
        self.b_restore.setEnabled(p is not None)

    def _many(self, on):
        SETTINGS.allow_many_restore_points = on
        SETTINGS.save()
        if not restorepoints.allow_many_per_day(on):
            self.status.setText("Could not change the setting (needs administrator rights).")

    def _before(self, on):
        SETTINGS.restore_point_before_uninstall = on
        SETTINGS.save()

    def _create(self):
        text, ok = QInputDialog.getText(self, "Create restore point", "Description:",
                                        text=f"ZeroSpace: manual {time.strftime('%d.%m.%Y %H:%M')}")
        if not ok:
            return
        self.b_new.setEnabled(False)
        self.status.setText("Creating restore point, this takes 10-60 s…")
        logs = []
        self.cw = FuncWorker(lambda: restorepoints.create(text.strip() or "ZeroSpace: manual", "MODIFY_SETTINGS",
                                                          SETTINGS.allow_many_restore_points, logs.append),
                             parent=self)
        self.cw.done.connect(lambda ok: (self.b_new.setEnabled(True), self.load(),
                                         self.status.setText(logs[-1] if logs else "")))
        self.cw.critical = True
        self.cw.start()

    def _delete(self):
        p = self._cur()
        if not p:
            return
        if QMessageBox.question(self, "Delete restore point",
                                f"Delete the restore point from "
                                f"{time.strftime('%d.%m.%Y %H:%M', time.localtime(p.created))}?\n\n{p.description}"
                                "\n\nThis cannot be undone.") != QMessageBox.Yes:
            return
        err = restorepoints.delete(p.seq)
        self.status.setText(err or "Deleted.")
        self.load()

    def _restore(self):
        p = self._cur()
        if not p:
            return
        when = time.strftime('%d.%m.%Y %H:%M', time.localtime(p.created))
        box = QMessageBox(QMessageBox.Warning, "Restore your PC",
                          f"Roll Windows back to {when}?\n\n{p.description}\n\n"
                          "Windows will RESTART RIGHT AWAY and the restore takes 10-30 minutes. Save your work "
                          "and close other apps first.\n\nPrograms and drivers installed after this point will be "
                          "removed. Your documents, photos and other personal files stay as they are. "
                          "A restore can itself be undone afterwards from Windows System Restore.",
                          QMessageBox.Cancel, self)
        go = box.addButton("Restart and restore", QMessageBox.AcceptRole)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is not go:
            return
        self.status.setText("Starting system restore…")
        err = restorepoints.restore(p.seq)
        if err:
            QMessageBox.information(self, "Restore", err)
            self.status.setText(err)

    def _protect(self):
        err = restorepoints.enable_protection()
        self.status.setText(err or "System Protection is on for C:. You can create restore points now.")


# ===================================================================== History
class HistoryPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 14)
        lay.setSpacing(10)
        self.sub = label("", "Muted", wrap=True)
        empty = QPushButton("Empty quarantine")
        empty.setObjectName("Danger")
        empty.clicked.connect(self._empty)
        lay.addWidget(page_header("History & undo", self.sub, empty))
        card = Card(margins=(0, 0, 0, 0))
        self.list = QTreeWidget()
        self.list.setHeaderLabels(["When", "What", "Items", "Size", "Status"])
        h = self.list.header()
        for i, w in enumerate((150, 430, 70, 90, 160)):
            h.resizeSection(i, w)
        self.list.currentItemChanged.connect(lambda *_: self._sel())
        card.lay.addWidget(self.list)
        lay.addWidget(card, 1)
        self.status = ElidedLabel("", "Muted", mode=Qt.ElideMiddle, cap=600)
        self.b_purge = QPushButton("Delete for good")
        self.b_purge.setObjectName("Danger")
        self.b_purge.clicked.connect(self._purge)
        self.b_restore = QPushButton("Put back")
        self.b_restore.setObjectName("Primary")
        self.b_restore.clicked.connect(self._restore)
        self.b_empty = empty
        lay.addWidget(hbox(self.status, None, self.b_purge, self.b_restore))
        self.worker = self.size_worker = None
        self._run(quarantine.purge_old, lambda _: None)

    def showEvent(self, e):
        self.load()
        super().showEvent(e)

    def load(self):
        idx = quarantine.load_index()
        self.list.clear()
        for b in idx:
            days_left = max(0, quarantine.KEEP_DAYS - int((time.time() - b["time"]) / 86400))
            restorable = quarantine.can_undo(b)
            status = ("put back" if b.get("restored") else
                      f"undo possible {days_left} more days" if restorable else "deleted for good")
            top = QTreeWidgetItem([time.strftime("%d.%m.%Y  %H:%M", time.localtime(b["time"])), b["title"],
                                   str(b["count"]), fmt.size(b["size"]), status])
            top.setData(0, Qt.UserRole, b)
            top.setForeground(4, QColor(C["accent_hi"] if restorable else C["muted"]))
            for r in b["items"]:
                st = ("back" if r.get("back") else r["note"] if r.get("note") else
                      "deleted for good" if r.get("deleted") else
                      ("in quarantine" if r["done"] else "not removed: " + (r.get("error") or "")))
                ch = QTreeWidgetItem(["", r["path"], r["kind"],
                                      fmt.size(r.get("size") or 0) if r.get("size") else "", st])
                ch.setForeground(4, QColor(C["dim"] if r.get("back") else C["muted"] if r["done"] else C["bad"]))
                ch.setToolTip(1, r["path"])
                top.addChild(ch)
            self.list.addTopLevelItem(top)
        if self.list.topLevelItemCount():
            self.list.setCurrentItem(self.list.topLevelItem(0))
        self.undoable = sum(quarantine.can_undo(b) for b in idx)
        self._show_summary()
        if self.undoable and not (self.size_worker and self.size_worker.isRunning()):
            self.size_worker = FuncWorker(quarantine.total_size, parent=self)      # can be many GB of files
            self.size_worker.done.connect(self._show_summary)
            self.size_worker.start()
        self._sel()

    def _show_summary(self, size=None):
        n = self.undoable
        self.sub.setText(f"Quarantined items can be put back for {quarantine.KEEP_DAYS} days; items deleted for good "
                         f"can't. {n or 'No'} removal{'' if n == 1 else 's'} can be undone"
                         + (f", quarantine uses {fmt.size(size)}." if isinstance(size, int) else "."))

    def _run(self, fn, then):
        """Undo and delete move real files: never on the UI thread, never two at once."""
        if self.worker and self.worker.isRunning():
            return

        def done(res):
            if isinstance(res, Exception):
                self.status.setText(f"Error: {res}")
            else:
                then(res)
            self.load()
        self.worker = FuncWorker(fn, parent=self)
        self.worker.critical = True
        self.worker.done.connect(done)
        self.worker.finished.connect(self._sel)
        self.worker.start()
        self._sel()

    def _cur(self):
        it = self.list.currentItem()
        while it and it.parent():
            it = it.parent()
        return it.data(0, Qt.UserRole) if it else None

    def _sel(self):
        b = self._cur()
        free = not (self.worker and self.worker.isRunning())
        self.b_restore.setEnabled(free and bool(b) and quarantine.can_undo(b))
        self.b_purge.setEnabled(free and bool(b))
        self.b_purge.setText("Delete for good" if b and quarantine.can_undo(b) else "Remove from list")
        self.b_empty.setEnabled(free)

    def _restore(self):
        b = self._cur()
        if not b:
            return
        self.status.setText(f"Putting back “{b['title']}”…")
        self._run(lambda: quarantine.restore(b["id"]), lambda errs: self.status.setText(
            "Put back." if not errs else f"Put back with {len(errs)} problem(s): {errs[0]}"))

    def _purge(self):
        b = self._cur()
        if not b or (quarantine.can_undo(b) and QMessageBox.question(
                self, "Delete for good", f"Delete “{b['title']}” from the quarantine? It can't be put back after this."
                ) != QMessageBox.Yes):
            return
        self._run(lambda: quarantine.purge(b["id"]), self._purged)

    def _purged(self, stuck):
        self.status.setText(f"{stuck} removal(s) hold files in use and stay listed. Try again later." if stuck else "Deleted.")

    def _empty(self):
        if QMessageBox.question(self, "Empty quarantine",
                                "Delete everything in the quarantine for good? Nothing can be put back after this."
                                ) != QMessageBox.Yes:
            return
        self.status.setText("Emptying the quarantine…")
        self._run(quarantine.purge_all, self._purged)
