"""Layout stress test: long legends, long paths, many drives. Every page must fit
in a 1024 px wide window (the smallest common laptop width with scaling)."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ZEROSPACE_DEMO"] = "1"
os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp(prefix="zsw-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _failfast                                                             # noqa: E402
from PySide6.QtCore import QTimer                                   # noqa: E402
from PySide6.QtWidgets import QApplication                         # noqa: E402
from zerospace import fmt                                           # noqa: E402
from zerospace.ui import theme                                      # noqa: E402
from zerospace.ui.main_window import MainWindow                     # noqa: E402
from zerospace.ui.overview import DriveCard                         # noqa: E402

LIMIT = int(os.environ.get("ZS_WIDTH_LIMIT", "1024"))
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/zsw"
os.makedirs(out, exist_ok=True)
_failfast.install()
app = QApplication(sys.argv)
theme.apply(app)
win = MainWindow()
win.resize(LIMIT, 740)
win.show()
bad = []
LONG = "C:\\Users\\Kikka\\AppData\\Local\\Packages\\Microsoft.SomeVeryLongPackageName_8wekyb3d8bbwe\\LocalCache\\" \
       "Roaming\\VeryLongFolderNameWithoutAnySpacesAtAll\\AnotherQuiteLongFolderName\\file_with_a_long_name.bin"


def widest(w, depth=0):
    """Which child asks for the most width (printed when a page is too wide)."""
    kids = [c for c in w.children() if hasattr(c, "minimumSizeHint") and not c.isHidden()]
    if kids and depth < 7:
        k = max(kids, key=lambda c: max(c.minimumSizeHint().width(), c.minimumWidth()))
        text = k.text()[:60] if hasattr(k, "text") and callable(k.text) else ""
        print(f"    {'  ' * depth}{type(k).__name__} {k.minimumSizeHint().width()} {text!r}")
        widest(k, depth + 1)


def check(name):
    app.processEvents()
    w = win.minimumSizeHint().width()
    page = win.stack.currentWidget() if hasattr(win, "stack") else None
    pw = page.minimumSizeHint().width() if page else 0
    win.grab().save(os.path.join(out, name + ".png"))
    print(f"{name:18s} window min {w:5d}  page min {pw:5d}  window now {win.width()}")
    if w > LIMIT or win.width() > LIMIT:
        bad.append(f"{name}: needs {w}px")
        widest(page)


def wait(cond, then, tries=300):
    if cond() or tries <= 0:
        then()
    else:
        QTimer.singleShot(100, lambda: wait(cond, then, tries - 1))


def s1():
    fm = win.fontMetrics()
    print(f"font {win.font().family()} {win.font().pointSizeF()}pt, {win.logicalDpiX()} dpi, "
          f"'ZeroSpace' is {fm.horizontalAdvance('ZeroSpace')}px")
    ov = win.overview
    # three big drives, every category present (the reported case)
    for i, d in enumerate("CDG"):
        c = DriveCard(f"Drive {d}:", f"{d}:\\", int(9e11), int(1.02e12), lambda p: None)
        c.set_breakdown({k: int(1e9 * (20 + j)) for j, k in enumerate(fmt.CATEGORIES)}, int(9e11))
        ov.drives.addWidget(c, 0, i + 1)
    ov.qw_status.setText("Freed 8.6 GB. " + LONG)
    win.set_status("X: " + LONG + " · 1 234 567 files · 98 765 folders · 1.2 TB · 123.4 s")
    check("1-overview")
    win.go("space")
    win.scan_path(win.space.target.itemData(0))
    wait(lambda: win.space.result is not None, s2)


def s2():
    sp = win.space
    # deepest node, with a very long name
    n = sp.result.root
    while n.children and any(c.is_dir for c in n.children):
        n = next(c for c in n.children if c.is_dir)
    n.name = "AVeryLongFolderNameWithoutSpaces_" * 4
    n._path = None
    sp.select(n, expand=True)
    sp.status.setText("Moved to quarantine (undo in History): " + LONG)
    check("2-space")
    for key in ("find", "apps", "left", "restore", "hist"):
        win.go(key)
        check("3-" + key)
    print("TOO WIDE: " + "; ".join(bad) if bad else f"all pages fit in {LIMIT}px")
    os._exit(1 if bad else 0)


wait(lambda: bool(win.overview.wins), s1)
app.exec()
