"""ZeroSpace: disk space map, cleaner and uninstaller for Windows."""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from zerospace import APP_NAME
from zerospace.paths import IS_WIN, demo_mode
from zerospace.ui import theme
from zerospace.ui.main_window import MainWindow


def main():
    if IS_WIN:      # own taskbar group and icon instead of python.exe's
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Ashkelad.ZeroSpace")
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    theme.apply(app)
    win = MainWindow()
    win.show()
    smoke, full = os.environ.get("ZEROSPACE_SMOKE"), os.environ.get("ZEROSPACE_SELFTEST")
    if smoke:
        from zerospace.selftest import smoke_test
        smoke_test(win, app, smoke)
    elif full and demo_mode():      # it clicks Uninstall: only ever with the fake demo data
        from zerospace.selftest import selftest
        selftest(win, app, full)
    code = app.exec()
    # The window is closed, settings are saved, and closeEvent refuses to close while
    # anything is being removed. Threads that only read (measuring, scanning) may still
    # run: end the process here, because taking Qt apart around them crashes.
    for stream in (sys.stdout, sys.stderr):
        if stream:                  # None in the windowed exe
            stream.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
