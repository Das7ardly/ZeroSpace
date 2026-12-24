"""Opens every page without clicking anything (no scans, no uninstalls), saves screenshots, exits.
Run: py tools\\smoke_ui.py <out folder>"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from zerospace.ui import theme
from zerospace.ui.main_window import MainWindow

out = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(out, exist_ok=True)
app = QApplication(sys.argv)
theme.apply(app)
win = MainWindow()
win.resize(1360, 860)
win.show()
keys = list(win.pages)


def step(i=0, waited=0):
    if i == 0 and not win.apps and waited < 120:
        return QTimer.singleShot(500, lambda: step(0, waited + 1))
    if i >= len(keys):
        print("pages ok:", ", ".join(keys), "| apps:", len(win.apps), flush=True)
        os._exit(0)
    win.go(keys[i])
    app.processEvents()
    win.grab().save(os.path.join(out, f"{i}-{keys[i]}.png"))
    QTimer.singleShot(1500, lambda: step(i + 1))


QTimer.singleShot(500, step)
app.exec()
