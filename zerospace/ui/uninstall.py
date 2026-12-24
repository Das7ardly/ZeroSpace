from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QWidget, QCheckBox, QPushButton, QPlainTextEdit,
                               QProgressBar, QFrame)

from .. import fmt, winapps, quarantine
from ..settings import SETTINGS
from .theme import C, CONF
from .widgets import label, hbox, ElidedLabel
from .leftover_view import LeftoverTree, confirm_remove
from .workers import FuncWorker, UninstallWorker

STEPS = ["Safety", "Run uninstaller", "Leftovers"]


class StepBar(QWidget):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        self.labels = []
        for s in STEPS:
            lb = label("")
            lb.setTextFormat(Qt.RichText)
            self.labels.append(lb)
            lay.addWidget(lb, 1)
        self.set(0)

    def set(self, cur):
        for i, (lb, s) in enumerate(zip(self.labels, STEPS)):
            if i < cur:
                txt = f"<span style='color:{C['accent_hi']}'>✓</span> <span style='color:{C['muted']}'>{s}</span>"
            elif i == cur:
                txt = f"<span style='color:{C['accent_hi']}'>●</span> <b>{s}</b>"
            else:
                txt = f"<span style='color:{C['dim']}'>{i + 1}. {s}</span>"
            lb.setText(txt)


class UninstallDialog(QDialog):
    """apps: list of App. scan_only=True opens straight on the leftover list."""

    def __init__(self, apps, all_apps, scan_only=False, parent=None):
        super().__init__(parent)
        self.apps = apps
        self.all_apps = all_apps
        self.scan_only = scan_only
        self.worker = self.rm = None
        self.results = []
        self.removed = []
        self.changed = False
        self.setWindowTitle("Uninstall" if not scan_only else "Leftovers")
        scr = self.screen().availableGeometry() if self.screen() else None
        self.resize(min(980, int(scr.width() * 0.92)) if scr else 980, min(660, int(scr.height() * 0.88)) if scr else 660)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 14)
        lay.setSpacing(10)

        size = sum(max(a.best_size, 0) for a in apps)
        title = (f"Leftovers of {apps[0].name}" if scan_only and len(apps) == 1 else
                 f"Uninstall {apps[0].name}" if len(apps) == 1 else f"Uninstall {len(apps)} apps")
        lay.addWidget(label(title, "H2", wrap=True))
        lay.addWidget(label(", ".join(a.name for a in apps) if len(apps) > 1 else
                            f"{apps[0].publisher or 'Unknown publisher'} · {fmt.size(size)} on disk", "Muted", wrap=True))
        self.steps = StepBar()
        if not scan_only:
            lay.addWidget(self.steps)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{C['border']}")
        lay.addWidget(line)

        # --- step 1: safety
        self.p_safe = QWidget()
        sl = QVBoxLayout(self.p_safe)
        sl.setContentsMargins(0, 6, 0, 0)
        sl.setSpacing(4)
        gone = [a for a in apps if a.orphan]
        if gone and not scan_only:
            note = label("<b>" + ", ".join(a.name for a in gone) + "</b> " + ("is" if len(gone) == 1 else "are") +
                         " not installed any more. " + gone[0].orphan + " No uninstaller will be started (it "
                         "would do nothing, or only open Steam). ZeroSpace shows what is left, including the list "
                         "entry, and backs everything up before removing it.", wrap=True)
            note.setTextFormat(Qt.RichText)
            note.setStyleSheet(f"color:{C['warn']}")
            sl.addWidget(note)
            sl.addSpacing(6)
        sl.addWidget(label("Before anything changes:", "Muted"))
        admin = winapps.is_admin()
        self.cb_restore = QCheckBox("Create a Windows restore point")
        self.cb_restore.setChecked(admin and SETTINGS.restore_point_before_uninstall)
        self.cb_restore.setEnabled(admin)
        sl.addWidget(self.cb_restore)
        sl.addWidget(self._note("Takes 10-30 s. You can roll the whole system back from the Restore points tab."
                                if admin else "Needs administrator rights. Restart ZeroSpace as administrator to use it."))
        quiet_ok = any(winapps.can_be_silent(a) for a in apps)
        self.cb_quiet = QCheckBox("Silent mode when the uninstaller supports it")
        self.cb_quiet.setChecked(quiet_ok and (len(apps) > 1 or SETTINGS.quiet_uninstall))
        self.cb_quiet.setEnabled(quiet_ok)
        sl.addWidget(self.cb_quiet)
        sl.addWidget(self._note("No Next, Next, Finish clicking. Apps without a silent mode show their normal window."
                                if quiet_ok else "This uninstaller has no silent mode, its own window will open."))
        self.cb_deep = QCheckBox("Deep registry search")
        self.cb_deep.setChecked(SETTINGS.deep_registry)
        sl.addWidget(self.cb_deep)
        sl.addWidget(self._note("Also searches the whole registry for keys named after the app and values that point "
                                "into its folder: services, COM components, firewall rules, MSI records, usage "
                                "records. Adds up to 2 minutes."))
        sl.addSpacing(8)
        sl.addWidget(self._note("Each app's own uninstaller runs first. Then ZeroSpace looks for what it left behind "
                                "and shows every item before anything is removed. Close the app before you start."))
        sl.addStretch(1)
        lay.addWidget(self.p_safe, 1)

        # --- step 2: run
        self.p_run = QWidget()
        rl = QVBoxLayout(self.p_run)
        rl.setContentsMargins(0, 6, 0, 0)
        self.run_label = label("Starting…")
        self.run_label.setStyleSheet("font-weight:600")
        rl.addWidget(self.run_label)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setFixedHeight(8)
        rl.addWidget(self.bar)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        rl.addWidget(self.log, 1)
        lay.addWidget(self.p_run, 1)

        # --- step 3: leftovers
        self.p_left = QWidget()
        ll = QVBoxLayout(self.p_left)
        ll.setContentsMargins(0, 6, 0, 0)
        ll.setSpacing(8)
        self.left_head = label("", wrap=True)
        self.left_head.setTextFormat(Qt.RichText)
        ll.addWidget(self.left_head)
        ll.addWidget(label(
            f"<span style='color:{CONF['safe'][1]}'>Safe</span> only this app uses it &nbsp;·&nbsp; "
            f"<span style='color:{CONF['likely'][1]}'>Likely</span> no other installed app uses it &nbsp;·&nbsp; "
            f"<span style='color:{CONF['review'][1]}'>Review</span> your files or shared, not ticked", "Muted", wrap=True))
        self.tree = LeftoverTree()
        self.tree.changed.connect(self._update_total)
        ll.addWidget(self.tree, 1)
        lay.addWidget(self.p_left, 1)

        # --- footer
        self.foot_note = ElidedLabel("", "Muted", mode=Qt.ElideMiddle, cap=600)
        self.total = label("")
        self.total.setStyleSheet("font-weight:600")
        self.b_cancel = QPushButton("Cancel")
        self.b_cancel.clicked.connect(self.reject)
        self.b_copy = QPushButton("Copy list")
        self.b_copy.clicked.connect(lambda: (self.tree.copy_text(), self.foot_note.setText("Copied to clipboard.")))
        self.b_go = QPushButton("Start")
        self.b_go.setObjectName("Primary")
        self.b_go.clicked.connect(self._go)
        self.b_retry = QPushButton("Run uninstaller again")
        self.b_retry.clicked.connect(self._retry)
        self.b_retry.setVisible(False)
        lay.addWidget(hbox(self.foot_note, None, self.total, 10, self.b_retry, self.b_cancel, self.b_copy, self.b_go))
        self._show(0)
        if scan_only:
            self._start(run_uninstaller=False)

    def reject(self):
        """Esc and the window's X. Waiting for an uninstaller can be left; a removal can't."""
        if self.rm and self.rm.isRunning():
            self.foot_note.setText("Still removing items. This window can be closed when that is done.")
            return
        super().reject()

    def _note(self, t):
        lb = label(t, "Muted", wrap=True)
        lb.setContentsMargins(26, 0, 0, 6)
        return lb

    def _show(self, step):
        self.step = step
        self.steps.set(step)
        self.p_safe.setVisible(step == 0)
        self.p_run.setVisible(step == 1)
        self.p_left.setVisible(step == 2)
        self.b_copy.setVisible(step == 2)
        self.total.setVisible(step == 2)
        if step == 0:
            self.foot_note.setText("Nothing has changed yet.")
            self.b_go.setText("Start")
        elif step == 1:
            self.foot_note.setText("")
            self.b_go.setEnabled(False)
            self.b_cancel.setEnabled(False)
        else:
            self.b_cancel.setText("Close")
            self.b_cancel.setEnabled(True)
            self.b_go.setText("Remove selected")
            self.foot_note.setText("You choose: quarantine (undo for 30 days) or delete for good.")
            self._update_total()

    # ---------------------------------------------------------------- run
    def _go(self):
        if self.step == 0:
            if self.cb_restore.isEnabled():
                SETTINGS.restore_point_before_uninstall = self.cb_restore.isChecked()
            if self.cb_quiet.isEnabled() and len(self.apps) == 1:
                SETTINGS.quiet_uninstall = self.cb_quiet.isChecked()
            SETTINGS.deep_registry = self.cb_deep.isChecked()
            SETTINGS.save()
            self._start(run_uninstaller=True)
        elif self.step == 2:
            self._remove()

    def _start(self, run_uninstaller):
        self._show(1)
        if not run_uninstaller:
            self.run_label.setText("Looking for leftovers…")
        self.worker = UninstallWorker(self.apps, self.all_apps, self.cb_quiet.isChecked(),
                                      self.cb_restore.isChecked(), run_uninstaller, self.cb_deep.isChecked(),
                                      parent=self)
        self.worker.log.connect(self.log.appendPlainText)
        self.worker.stage.connect(self.run_label.setText)
        self.worker.done.connect(self._done)
        self.worker.start()

    def _done(self, results):
        self.results = results
        self.removed = [a for a, still, _ in results if not still and not self.scan_only]
        parts = []
        for app, still, items in results:
            if self.scan_only:
                parts.append(f"<b>{app.name}</b> is still installed. This is what would likely stay behind after "
                             f"its uninstaller: <b>{len(items)}</b> items. You can remove them now or after uninstalling.")
            else:
                state = (f"<span style='color:{C['warn']}'>still installed</span> (uninstall cancelled or failed)"
                         if still else f"<span style='color:{C['accent_hi']}'>removed</span>")
                parts.append(f"<b>{app.name}</b> {state} · {len(items)} leftovers found")
        still_apps = [a for a, still, _ in results if still]
        if still_apps and not self.scan_only:
            parts.append(f"<span style='color:{C['warn']}'>The uninstaller did not finish, so the app's own files "
                         "and its Apps &amp; features entry are still there and are not listed as leftovers. "
                         "Run the uninstaller again and answer its questions, or close the app first if it "
                         "runs in the tray.</span>")
        self.b_retry.setVisible(bool(still_apps) and not self.scan_only)
        self.left_head.setText("<br>".join(parts))
        self.tree.set_groups([(a.name if len(results) > 1 else None, items) for a, _, items in results])
        self._show(2)

    def _retry(self):
        self.apps = [a for a, still, _ in self.results if still] or self.apps
        self.b_retry.setVisible(False)
        self.b_go.setEnabled(False)
        self.log.clear()
        self._start(run_uninstaller=True)

    # ---------------------------------------------------------------- remove
    def _update_total(self):
        sel = self.tree.selected()
        self.total.setText(f"{len(sel)} selected · {fmt.size(sum(x.size for x in sel))}")
        if self.step == 2:
            self.b_go.setEnabled(bool(sel))

    def _remove(self):
        items = self.tree.selected()
        how = confirm_remove(self, items) if items else None
        if not how:
            return
        title = ("Leftovers of " + ", ".join(a.name for a in self.apps))[:140]
        self.b_go.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.foot_note.setText("Deleting…" if how == "delete" else "Moving to quarantine…")
        self.rm = FuncWorker(lambda: quarantine.remove(items, title, permanent=how == "delete",
                                                       restore_point=SETTINGS.restore_point_before_uninstall),
                             parent=self)
        self.rm.done.connect(self._removed)
        self.rm.critical = True
        self.rm.start()

    def _removed(self, batch):
        self.b_cancel.setEnabled(True)
        self.changed = True
        if isinstance(batch, Exception):
            self.foot_note.setText(f"Error: {batch}")
            self._update_total()
            return
        self.tree.show_results()
        failed = [r for r in batch["items"] if not r["done"]]
        perm = batch.get("permanent")
        msg = f"{'Deleted' if perm else 'Moved to quarantine:'} {batch['count']} item(s), {fmt.size(batch['size'])}."
        if failed:
            msg += f" {len(failed)} could not be removed (see Result)."
        self.foot_note.setText(msg + ("" if perm else " Undo in History."))
        self._update_total()
