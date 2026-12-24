"""1.1.0: What grew on Disk space and Home, and a stopped fast scan keeping the old one."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ZEROSPACE_DEMO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _failfast                                                             # noqa: E402
from PySide6.QtTest import QTest                                             # noqa: E402
from PySide6.QtWidgets import QApplication                                   # noqa: E402
from zerospace import demo, fastscan, scanhistory                            # noqa: E402
from zerospace.scanner import Node, ScanResult                               # noqa: E402
from zerospace.ui import theme                                               # noqa: E402
from zerospace.ui.main_window import MainWindow                              # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out, exist_ok=True)
_failfast.install()
app = QApplication(sys.argv)
theme.apply(app)
win = MainWindow()
win.resize(1360, 860)
win.show()
sp, view = win.space, win.space.map.changes
sp.cb_exact.setChecked(False)                # on Windows the demo files really are empty on disk


def scan():
    before = sp.result
    win.scan_path(sp.target.itemData(0))
    for _ in range(600):
        QTest.qWait(20)
        if sp.result is not before and not sp.worker.isRunning():
            return
    raise AssertionError("scan timed out")


def shot(name):
    QTest.qWait(500)
    win.grab().save(os.path.join(out, name + ".png"))


assert view.stack.currentWidget() is view.empty
scan()
assert "first scan" in view.empty.text(), view.empty.text()
scan()
assert "Nothing changed" in view.empty.text(), view.empty.text()

videos = os.path.join(demo.env()["USERPROFILE"], "Videos")
demo._sparse(os.path.join(videos, "Captures", "new-capture.mp4"), 12e9)
demo._sparse(os.path.join(demo.root(), "Games", "New game", "data.pak"), 40e9)
os.remove(os.path.join(demo.env()["USERPROFILE"], "Pictures", "Phone", "photos.zip"))
scan()
sp.map.seg.group.buttons()[2].click()
root = view.list.invisibleRootItem()
rows = [(root.child(i).text(0), root.child(i).text(1)) for i in range(root.childCount())]
assert rows == [("Games", "+40.0 GB"), ("Users", "+1.0 GB")], rows
shot("what-grew")
card = win.home_page.c_space.sub.text()
assert "+41.0 GB since" in card and "most growth in data.pak" in card, card
win.go("dash")
shot("home-growth")

# a click finds the file in the tree
item = root.child(0)
while item.childCount():
    item = item.child(0)
view._pick(item, 0)
assert sp.sel.name == "data.pak", sp.sel.name

# stopping a fast scan leaves the finished one on screen
old = sp.result
fastscan.scan = lambda path, **k: ScanResult(Node(path, None), [], 0.1, True, 0, True, method="table")
win.scan_path(sp.target.itemData(0))
for _ in range(200):
    QTest.qWait(20)
    if sp.scan_btn.text() == "Scan":
        break
assert sp.result is old and sp.status.text() == "Stopped." and len(scanhistory.earlier(old)) == 3
print("UI 1.1.0 OK")
sys.stdout.flush()
os._exit(0)
