import os
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from zerospace import APP_NAME
from zerospace.ui import theme
from zerospace.ui.main_window import MainWindow


def selftest(win, app, out):
    """ZEROSPACE_SELFTEST=<dir>: visit every page, run a scan, open the
    uninstall flow on a demo app, save screenshots, exit."""
    os.makedirs(out, exist_ok=True)

    def shot(name, w=None):
        app.processEvents()
        (w or win).grab().save(os.path.join(out, name + ".png"))

    def wait_until(cond, then, tries=200):
        if cond() or tries <= 0:
            then()
        else:
            QTimer.singleShot(100, lambda: wait_until(cond, then, tries - 1))

    def s_home():
        shot("1-overview-before-scan")
        win.scan_path(win.space.target.itemData(0))
        wait_until(lambda: win.space.result is not None, s_space)

    def s_space():
        users = win.space.result.root.find(os.path.join(win.space.result.root.path(), "Users", "Kikka"))
        if users:
            win.space.select(users, expand=True)
        shot("2-disk-space")
        win.space.set_color_by("age")
        shot("3-disk-space-age")
        win.space.set_color_by("type")
        win.go("home")
        wait_until(lambda: bool(win.apps) and win.overview.wins, s_home2)

    def s_home2():
        shot("4-overview")
        win.go("dash")
        shot("4b-home")
        win.go("apps")
        wait_until(lambda: all(a.size >= 0 or not a.location for a in win.apps), s_apps)

    def s_apps():
        win.apps_page.sizes_done()
        win.apps[1].checked = True
        win.apps[3].checked = True
        win.apps_page._batch()
        shot("5-apps")
        from zerospace.ui.uninstall import UninstallDialog
        target = [a for a in win.apps if a.name.startswith("Docker")] or win.apps[:1]
        dlg = UninstallDialog(target, win.apps, False, win)
        dlg.show()
        shot("6-uninstall-safety", dlg)
        dlg._go()
        wait_until(lambda: dlg.step == 2, lambda: (shot("7-uninstall-leftovers", dlg), s_remove(dlg)), 300)

    def s_remove(dlg):
        from zerospace import quarantine
        batch = quarantine.remove(dlg.tree.selected(), "Leftovers of Docker Desktop")
        dlg._removed(batch)
        shot("7b-uninstall-removed", dlg)
        s_scanonly(dlg)

    def s_scanonly(prev):
        prev.close()
        from zerospace.ui.uninstall import UninstallDialog
        target = [a for a in win.apps if a.name.startswith("Adobe")] or win.apps[:1]
        dlg = UninstallDialog(target, win.apps, True, win)
        dlg.show()
        wait_until(lambda: dlg.step == 2, lambda: (shot("8-leftovers-preview", dlg), dlg.close(), s_left()), 300)

    def s_left():
        win.go("left")
        win.left_page.scan()
        wait_until(lambda: not win.left_page.worker.isRunning(), lambda: (shot("9-leftovers-tab"), s_restore()))

    def s_restore():
        win.go("restore")
        wait_until(lambda: bool(win.restore_page.points), lambda: (shot("10-restore-points"), s_hist()))

    def s_hist():
        win.go("hist")
        win.history_page.list.expandAll()
        shot("11-history")
        s_find()

    def s_find():
        win.go("find")
        fp = win.finder_page
        fp.set_mode("dups")
        fp.seg._group.buttons()[1].setChecked(True)
        fp.min_size.setCurrentIndex(1)
        fp.toggle()
        wait_until(lambda: fp.scan_btn.text() == "Scan", lambda: (fp._auto(), shot("12-duplicates"), s_large()), 600)

    def s_large():
        fp = win.finder_page
        fp.set_mode("large")
        fp.seg._group.buttons()[0].setChecked(True)
        fp.min_size.setCurrentIndex(0)
        fp.toggle()
        wait_until(lambda: fp.scan_btn.text() == "Scan", lambda: (shot("13-large-files"), os._exit(0)), 600)

    QTimer.singleShot(400, s_home)


def smoke_test(win, app, out):
    """ZEROSPACE_SMOKE=<dir>: open every page (no scans, no uninstalls), save
    screenshots, exit. Safe on a real PC and in the packaged exe."""
    os.makedirs(out, exist_ok=True)
    keys = list(win.pages)

    def step(i=0, waited=0):
        if i == 0 and not win.apps and waited < 120:
            return QTimer.singleShot(500, lambda: step(0, waited + 1))
        if i >= len(keys):
            with open(os.path.join(out, "smoke.txt"), "w", encoding="utf-8") as f:
                f.write(f"pages ok: {', '.join(keys)} | apps: {len(win.apps)}\n")
            os._exit(0)
        win.go(keys[i])
        app.processEvents()
        win.grab().save(os.path.join(out, f"{i}-{keys[i]}.png"))
        QTimer.singleShot(1200, lambda: step(i + 1))
    QTimer.singleShot(500, step)


def main():
    if sys.platform == "win32":
        try:      # own taskbar group and icon instead of python.exe's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Ashkelad.ZeroSpace")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    theme.apply(app)
    win = MainWindow()
    win.show()
    smoke = os.environ.get("ZEROSPACE_SMOKE")
    if smoke:
        smoke_test(win, app, smoke)
    out = os.environ.get("ZEROSPACE_SELFTEST")
    # the full self-test clicks Uninstall: only ever with the fake demo data
    from zerospace.paths import demo_mode
    if out and demo_mode():
        selftest(win, app, out)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
