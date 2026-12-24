"""Home dashboard + bubble map on demo data: screenshots at two window sizes, exits.
Run: set ZEROSPACE_DEMO=1 & py tools\\ui_test_home.py <out folder>"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ZEROSPACE_DEMO"] = "1"
import _failfast                                                             # noqa: E402
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from zerospace.ui import theme
from zerospace.ui.main_window import MainWindow

out = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out, exist_ok=True)
_failfast.install()
app = QApplication(sys.argv)
theme.apply(app)
win = MainWindow()
win.resize(1360, 860)
win.show()
problems = []


def shot(name):
    app.processEvents()
    win.grab().save(os.path.join(out, name + ".png"))


def wait_until(cond, then, tries=300):
    if cond() or tries <= 0:
        if tries <= 0:
            problems.append(f"timed out before {then.__name__}")
        then()
    else:
        QTimer.singleShot(100, lambda: wait_until(cond, then, tries - 1))


def s_ready():
    h = win.home_page
    if not h.b_clean.isEnabled():
        problems.append("Clean button disabled although wins were measured")
    shot("1-home-before-scan")
    win.scan_path(win.space.target.itemData(0))
    wait_until(lambda: win.space.result is not None, s_scanned)


def s_scanned():
    win.space.map.set_style("bubbles", save=False)
    QTimer.singleShot(600, s_space)


def s_space():
    if not win.space.map.bubbles.badges:
        problems.append("no badges on the drive root")
    shot("2-space-bubbles-root")
    users = win.space.result.root.find(os.path.join(win.space.result.root.path(), "Users", "Kikka"))
    win.space.select(users, expand=True)
    QTimer.singleShot(600, s_users)


def s_users():
    shot("3-space-bubbles-user")
    win.space.map.set_style("tiles", save=False)
    shot("4-space-tiles")
    win.space.map.set_style("bubbles", save=False)
    win.go("dash")
    QTimer.singleShot(700, s_home)


def s_home():
    if win.home_page.map_stack.currentWidget() is not win.home_page.mini:
        problems.append("mini map not shown after scan")
    shot("5-home-after-scan")
    win.resize(1024, 720)
    QTimer.singleShot(700, s_small)


def s_small():
    shot("6-home-1024x720")
    win.go("home")
    shot("7-clean-up-page")
    print("problems:", problems or "none", flush=True)
    os._exit(1 if problems else 0)


wait_until(lambda: bool(win.apps) and bool(win.overview.wins), s_ready)
app.exec()
