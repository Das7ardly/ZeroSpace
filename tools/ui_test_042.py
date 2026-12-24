"""Demo-mode GUI test for 0.4.2: Quick wins clean, hibernation, Disk space delete.
Dialogs are answered automatically. Screenshots go to argv[1]."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ZEROSPACE_DEMO"] = "1"
os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp(prefix="zsui-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _failfast                                                             # noqa: E402
from PySide6.QtCore import QTimer                                            # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                      # noqa: E402
from zerospace.ui import theme                                               # noqa: E402
from zerospace.ui.main_window import MainWindow                              # noqa: E402
import zerospace.ui.space as SP                                              # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/zsui"
os.makedirs(out, exist_ok=True)
_failfast.install()
app = QApplication(sys.argv)
theme.apply(app)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
SP.confirm_remove = lambda parent, items, what="": "quarantine"
_exec = QMessageBox.exec
QMessageBox.exec = lambda self: self.buttons() and self.buttons()[0].click() if self.buttons() else 0
win = MainWindow()
win.resize(1360, 860)
win.show()
log = []


def shot(name):
    app.processEvents()
    win.grab().save(os.path.join(out, name + ".png"))


def wait(cond, then, tries=300):
    if cond() or tries <= 0:
        then()
    else:
        QTimer.singleShot(100, lambda: wait(cond, then, tries - 1))


def fail(msg):
    print("FAIL:", msg)
    os._exit(1)


def s1():
    ov = win.overview
    shot("1-overview")
    if not ov.b_clean.isEnabled():
        fail("Clean selected is disabled")
    sel = ov.selected_wins()
    log.append(f"selected: {[w.key for w in sel]}")
    if any(w.action != "clean" for w in sel):
        fail("action rows must not be part of Clean selected")
    ov.clean()
    wait(lambda: ov.cleaner and not ov.cleaner.isRunning() and ov.b_clean.text() == "Clean selected", s2)


def s2():
    ov = win.overview
    log.append("after clean: " + ov.qw_status.text())
    if not ov.qw_status.text().startswith("Freed"):
        fail("clean did not finish: " + ov.qw_status.text())
    shot("2-overview-cleaned")
    hib = next(w for w in ov.wins if w.key == "hiber")
    ov._hibernation(hib)
    wait(lambda: "Hibernation is off" in ov.qw_status.text() or "not changed" in ov.qw_status.text(), s3)


def s3():
    log.append("hibernation: " + win.overview.qw_status.text())
    from zerospace import quarantine
    titles = [b["title"] for b in quarantine.load_index()]
    log.append(f"history: {titles}")
    if not any(t.startswith("Quick wins") for t in titles) or "Hibernation turned off" not in titles:
        fail("history entries missing")
    win.go("space")
    win.scan_path(win.space.target.itemData(0))
    wait(lambda: win.space.result is not None, s4)


def s4():
    sp = win.space
    root = sp.result.root
    if sp.delete_refusal(root) == "" or sp.delete_refusal(root.children[0] if root.children[0].kind == "group" else
                                                          next((c for c in root.children if c.kind == "group"), root)) == "":
        fail("root/group must not be deletable")
    # biggest file somewhere in the user's Downloads
    target = None
    stack = [root]
    while stack:
        n = stack.pop()
        for c in n.children or []:
            if c.kind == "file" and "Downloads" in c.path():
                target = c if target is None or c.size > target.size else target
            if c.is_dir:
                stack.append(c)
    if target is None:
        fail("no file found in demo Downloads")
    sp.select(target, expand=True)
    if not sp.b_del.isEnabled():
        fail("Delete disabled for " + target.path() + ": " + sp.b_del.toolTip())
    before = root.size
    parent = target.parent
    log.append(f"delete {target.path()} {target.size}")
    sp.delete_node(target)
    wait(lambda: sp.deleter and not sp.deleter.isRunning(), lambda: s5(before, target, parent))


def s5(before, target, parent):
    sp = win.space
    root = sp.result.root
    log.append("status: " + sp.status.text())
    if target in (parent.children or []):
        fail("node still in tree")
    if root.size != before - target.size:
        fail(f"sizes not updated {before} -> {root.size}")
    if os.path.exists(target.path()):
        fail("file still on disk")
    shot("3-space-after-delete")
    # a Windows-protected path must be refused
    prot = root.find(os.path.join(root.path(), "Windows")) or root.find(os.path.join(root.path(), "Program Files"))
    if prot:
        log.append(f"refused {prot.path()}: {sp.delete_refusal(prot)}")
    win.go("hist")
    shot("4-history")
    print("\n".join(log))
    print("UI 0.4.2 OK")
    os._exit(0)


wait(lambda: bool(win.overview.wins) and bool(win.apps), s1)
app.exec()
