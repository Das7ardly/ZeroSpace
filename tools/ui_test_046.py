"""Demo GUI test 0.4.6: a Steam game whose files are gone is marked, its Uninstall
button says "Remove leftover entry", and the flow never starts an uninstaller."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ZEROSPACE_DEMO"] = "1"
os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp(prefix="zs046-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _failfast                                                             # noqa: E402
from PySide6.QtCore import QTimer                          # noqa: E402
from PySide6.QtWidgets import QApplication                  # noqa: E402
from zerospace.ui import theme                              # noqa: E402
from zerospace.ui.main_window import MainWindow             # noqa: E402
from zerospace.ui.uninstall import UninstallDialog         # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/zs046"
os.makedirs(out, exist_ok=True)
_failfast.install()
app = QApplication(sys.argv)
theme.apply(app)
win = MainWindow()
win.resize(1360, 860)
win.show()


def fail(m):
    print("FAIL:", m)
    os._exit(1)


def wait(cond, then, tries=300):
    if cond() or tries <= 0:
        then()
    else:
        QTimer.singleShot(100, lambda: wait(cond, then, tries - 1))


def s1():
    win.go("apps")
    ap = win.apps_page
    ap.set_filter("broken")
    app.processEvents()
    if ap.proxy.rowCount() != 1:
        fail(f"broken filter shows {ap.proxy.rowCount()} apps")
    ap.table.selectRow(0)
    app.processEvents()
    gta = next(a for a in win.apps if a.name.startswith("Grand Theft"))
    ap.cur = gta
    ap._fill_panel()
    if ap.b_un.text() != "Remove leftover entry":
        fail("button text: " + ap.b_un.text())
    win.grab().save(os.path.join(out, "1-apps-broken.png"))
    dlg = UninstallDialog([gta], win.apps, False, win)
    dlg.show()
    app.processEvents()
    dlg.grab().save(os.path.join(out, "2-dialog.png"))
    dlg._go()
    wait(lambda: dlg.step == 2, lambda: s2(dlg))


def s2(dlg):
    log = dlg.log.toPlainText()
    if "not installed any more" not in log or "Uninstaller window opened" in log:
        fail("log: " + log)
    dlg.grab().save(os.path.join(out, "3-leftovers.png"))
    print(log)
    print("UI 0.4.6 OK")
    os._exit(0)


wait(lambda: bool(win.apps), s1)
app.exec()
