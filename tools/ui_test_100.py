"""1.0.0: undo and delete on the History page, reloading the app list, one figure
for what can be cleaned, and dialogs that can't be closed while removing."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ZEROSPACE_DEMO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _failfast                                                             # noqa: E402
from PySide6.QtTest import QTest                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QMessageBox           # noqa: E402
from zerospace import demo, fmt, quarantine                                  # noqa: E402
from zerospace.leftovers import Leftover                                     # noqa: E402
from zerospace.ui import theme                                               # noqa: E402
from zerospace.ui.main_window import MainWindow                              # noqa: E402
from zerospace.ui.uninstall import UninstallDialog                           # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out, exist_ok=True)
_failfast.install()
app = QApplication(sys.argv)
theme.apply(app)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
win = MainWindow()
win.resize(1360, 860)
win.show()


def until(cond, what):
    for _ in range(600):
        if cond():
            return
        QTest.qWait(50)
    raise AssertionError(f"timed out: {what}")


until(lambda: win.apps and win.overview.wins, "start")

# one figure on Clean up, Home and in the sidebar, and it follows the ticks
ov = win.overview


def figures():
    total = fmt.size(sum(w.size for w in ov.selected_wins()))
    assert ov.qw_total.text() == total and total in ov.sub.text()
    assert f"{win.home_page.h_num.text()} {win.home_page.h_unit.text()}" == total
    assert total in win.drives_mini.note.text(), win.drives_mini.note.text()
    return total


before = figures()
box = next(b for b in ov.findChildren(QCheckBox) if b.isChecked())
key = box.win.key
box.setChecked(False)
assert figures() != before
ov.set_wins(demo.quick_wins())                       # Measure again keeps the ticks
assert key not in [w.key for w in ov.selected_wins()]
figures()

# loading the apps again while the first list is still being measured
first = win.apps
win.load_apps()
win.load_apps()
until(lambda: win.apps is not first and win.apps_worker.isFinished(), "second app list")

# History: put back, delete for good, empty
down = os.path.join(demo.env()["USERPROFILE"], "Downloads")
paths = [os.path.join(down, f"undo{i}", "file.bin") for i in range(3)]
for p in paths:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"1" * 9000)


def quarantine_folder(p, **kw):
    folder = os.path.dirname(p)
    return quarantine.remove([Leftover("userfile", folder, "t", "likely", 9000, True)], os.path.basename(folder), **kw)


hist = win.history_page
idle = lambda: not hist.worker.isRunning()           # noqa: E731
quarantine_folder(paths[0])
win.go("hist")
assert hist.b_restore.isEnabled() and "1 removal can" in hist.sub.text(), hist.sub.text()
hist._restore()
assert not hist.b_restore.isEnabled(), "no second undo while one runs"
until(lambda: idle() and hist.status.text().startswith("Put back"), "put back")
assert os.path.exists(paths[0]) and hist.status.text() == "Put back.", hist.status.text()
quarantine_folder(paths[1], permanent=True)
hist.load()
assert not hist.b_restore.isEnabled() and "No removal" in hist.sub.text(), hist.sub.text()
batch = quarantine_folder(paths[2])
hist.load()
win.grab().save(os.path.join(out, "history.png"))
QTest.qWait(50)
hist._empty()
until(lambda: idle() and hist.status.text() == "Deleted.", "empty")
assert quarantine.load_index() == [] and not os.path.exists(batch["dir"])

# the uninstall window stays open while it removes
dlg = UninstallDialog(win.apps[:1], win.apps, True, win)
dlg.show()
until(lambda: dlg.step == 2, "leftover list")


class Busy:
    def isRunning(self):
        return True


dlg.rm = Busy()
dlg.reject()
assert dlg.isVisible()
dlg.rm = None
dlg.reject()
assert not dlg.isVisible()
print("UI 1.0.0 OK")
sys.stdout.flush()
os._exit(0)
