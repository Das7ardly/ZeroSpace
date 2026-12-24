import os
import sys

from PySide6.QtCore import QByteArray, QThread, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QStackedWidget,
                               QButtonGroup, QFrame, QLabel, QMessageBox)

from .. import APP_NAME, VERSION, SUBTITLE, winapps
from ..owners import OwnerIndex
from ..leftovers import default_roots
from ..paths import demo_mode
from ..settings import SETTINGS
from .brand import logo_pixmap, icon, app_icon
from .theme import C
from .widgets import label, ElidedLabel
from .overview import OverviewPage
from .space import SpacePage
from .apps import AppsPage
from .uninstall import UninstallDialog
from .pages_extra import LeftoversPage, RestorePage, HistoryPage
from .finder_page import FinderPage
from .home import HomePage, DrivesMini
from .workers import AppsWorker, WinsWorker


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {VERSION}" + ("  (demo data)" if demo_mode() else ""))
        self.setWindowIcon(app_icon())
        self._place()
        self.apps = []
        self.owners = None
        self.apps_worker = self.wins_worker = None

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)

        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(210)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 14, 10, 10)
        sl.setSpacing(2)
        brand = QWidget()
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(6, 0, 0, 14)
        lg = QLabel()
        lg.setPixmap(logo_pixmap(68))
        lg.setScaledContents(True)
        lg.setFixedSize(34, 34)
        bl.addWidget(lg)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        t1 = label(APP_NAME)
        t1.setStyleSheet("font-size:13pt;font-weight:700")
        t2 = label(SUBTITLE.upper(), "Muted")
        t2.setStyleSheet("font-size:7.5pt;letter-spacing:1px")
        tv.addWidget(t1)
        tv.addWidget(t2)
        bl.addLayout(tv, 1)
        sl.addWidget(brand)

        self.stack = QStackedWidget()
        self.pages = {}
        self.nav = {}
        grp = QButtonGroup(self)
        self.overview = OverviewPage(self)
        self.space = SpacePage(self)
        self.apps_page = AppsPage(self)
        self.left_page = LeftoversPage(self)
        self.finder_page = FinderPage(self)
        self.restore_page = RestorePage(self)
        self.history_page = HistoryPage(self)
        self.home_page = HomePage(self)
        for key, text, ic, page in (("dash", "Home", "spark", self.home_page),
                                    ("home", "Clean up", "broom", self.overview),
                                    ("space", "Disk space", "space", self.space),
                                    ("find", "Find files", "search", self.finder_page),
                                    ("apps", "Uninstall apps", "apps", self.apps_page),
                                    ("left", "Leftovers", "trash", self.left_page),
                                    (None, None, None, None),
                                    ("restore", "Restore points", "restore", self.restore_page),
                                    ("hist", "History && undo", "clock", self.history_page)):
            if key is None:
                sep = QFrame()
                sep.setFixedHeight(1)
                sep.setStyleSheet(f"background:{C['border']};margin:8px 6px")
                sl.addSpacing(6)
                sl.addWidget(sep)
                sl.addSpacing(6)
                continue
            b = QPushButton(f"  {text}")
            b.setObjectName("NavBtn")
            b.setIcon(icon(ic))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            grp.addButton(b)
            sl.addWidget(b)
            self.nav[key] = b
            self.pages[key] = page
            self.stack.addWidget(page)
        sl.addStretch(1)
        self.drives_mini = DrivesMini()
        sl.addWidget(self.drives_mini)
        self.admin_lbl = label("", "Dim", wrap=True)
        self.admin_lbl.setStyleSheet(f"color:{C['dim']};font-size:8.5pt;padding:6px")
        sl.addWidget(self.admin_lbl)
        root.addWidget(side)
        root.addWidget(self.stack, 1)

        self.status_lbl = ElidedLabel("", mode=Qt.ElideMiddle, cap=900)
        self.statusBar().addWidget(self.status_lbl, 1)
        self.statusBar().addPermanentWidget(label("Quarantined items can be put back for 30 days  "))

        self.space.uninstall_requested.connect(lambda a: a and self.open_uninstall([a]))
        self.space.scanned.connect(self.overview.scanned)
        self.space.scanned.connect(self.home_page.scanned)
        self.overview.scan_requested.connect(self.scan_path)
        self.overview.selection_changed.connect(self._selection_changed)
        self.overview.open_node.connect(lambda n: (self.go("space"), self.space.select(n, expand=True)))
        self.overview.show_unused.connect(lambda: (self.go("apps"), self.apps_page.set_filter("unused")))
        self.apps_page.uninstall.connect(self.open_uninstall)
        self.apps_page.scan_leftovers.connect(lambda lst: self.open_uninstall(lst, scan_only=True))
        self.left_page.history_changed.connect(self.history_page.load)

        admin = winapps.is_admin()
        self.admin_lbl.setText(f"v{VERSION}\n" + ("Running as administrator" if admin else "Standard user"))
        self.go("dash")
        QTimer.singleShot(50, self.load_apps)
        QTimer.singleShot(80, self.measure_wins)

    def go(self, key):
        self.nav[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])

    def set_status(self, t):
        self.status_lbl.setText(t)

    def scan_path(self, path):
        self.go("space")
        idx = self.space.target.findData(path)
        if idx >= 0:
            self.space.target.setCurrentIndex(idx)
        self.space.start_scan(path)

    # ---------------------------------------------------------------- apps
    def load_apps(self):
        if self.apps_worker:                        # an older list must not overwrite the new one
            self.apps_worker.stop()
            self.apps_worker.disconnect(self)
            self.apps_worker.sized.disconnect()
        self.apps_worker = AppsWorker(self)
        self.apps_worker.listed.connect(self._apps_listed)
        self.apps_worker.sized.connect(self.apps_page.app_sized)
        self.apps_worker.finished_sizes.connect(self._apps_sized)
        self.apps_worker.start()

    def _apps_listed(self, apps):
        self.apps = apps
        roots = [r for r, _ in default_roots(self._env())]
        self.owners = OwnerIndex(apps, roots)
        self.apps_page.set_apps(apps)
        self.left_page.set_apps(apps)
        self.overview.apps_ready(apps)
        self.home_page.apps_ready(apps)
        self.space.tree.viewport().update()

    def _apps_sized(self):
        self.apps_page.sizes_done()
        self.overview.apps_ready(self.apps)
        self.home_page.apps_ready(self.apps)

    def _env(self):
        if demo_mode():
            from .. import demo
            return demo.env()
        return None

    def measure_wins(self):
        if self.wins_worker and self.wins_worker.isRunning():
            return
        self.wins_worker = WinsWorker(self)
        self.wins_worker.step.connect(lambda t: self.overview.sub.setText(f"Measuring {t}…"))
        self.wins_worker.step.connect(self.home_page.measuring)
        self.wins_worker.done.connect(self._wins_measured)
        self.wins_worker.start()

    def _wins_measured(self, wins):
        if isinstance(wins, Exception):
            self.overview.sub.setText(f"Could not measure: {wins}")
            self.home_page.measuring("failed, see Clean up")
            return
        self.overview.set_wins(wins)
        self.home_page.set_wins(wins)               # after Clean up has its rows
        self.drives_mini.refresh()
        self.space.map.refresh()

    def _selection_changed(self):
        self.drives_mini.set_freeable(sum(w.size for w in self.overview.selected_wins()))
        self.home_page.selection_changed()

    def open_uninstall(self, apps, scan_only=False):
        if not apps:
            return
        dlg = UninstallDialog(apps, self.apps, scan_only, self)
        dlg.exec()
        if dlg.removed:
            self.load_apps()
        elif dlg.worker and dlg.worker.isRunning():  # closed while waiting: refresh when it ends
            dlg.worker.finished.connect(self.load_apps)
        if dlg.changed:
            self.history_page.load()

    def restart_admin(self):
        args = [os.path.abspath(sys.argv[0])] + sys.argv[1:]
        if winapps.restart_as_admin(args):
            self.close()
        else:
            QMessageBox.information(self, APP_NAME, "Could not restart as administrator.")

    def _place(self):
        """Fit the window on the screen it opens on; restore the last size and
        position when they still fit (another monitor may be gone)."""
        scr = QGuiApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else None
        if SETTINGS.window_geometry:
            try:
                if self.restoreGeometry(QByteArray.fromBase64(SETTINGS.window_geometry.encode())):
                    g = self.frameGeometry()
                    if any(s.availableGeometry().intersects(g) for s in QGuiApplication.screens()):
                        return
            except Exception:
                pass
        if avail is None:
            self.resize(1360, 860)
            return
        w = min(1360, int(avail.width() * 0.92))
        h = min(860, int(avail.height() * 0.9))
        self.resize(w, h)
        self.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)

    def closeEvent(self, e):
        busy = [t for t in self.findChildren(QThread) if t.isRunning() and getattr(t, "critical", False)]
        if busy:
            QMessageBox.information(self, APP_NAME, "ZeroSpace is still removing or restoring items. "
                                                    "Close it when that has finished, so nothing is left half-moved.")
            e.ignore()
            return
        SETTINGS.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        try:
            SETTINGS.save()
        except OSError:
            pass                    # full or read-only disk: only the window position is lost
        # only read-only work can still be running here; main.py ends the process
        # without waiting for it
        for w in self.findChildren(QThread):
            if w.isRunning() and hasattr(w, "stop"):
                w.stop()
        super().closeEvent(e)
