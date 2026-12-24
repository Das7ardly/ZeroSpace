"""Background threads. Core modules are Qt-free; these only wrap them."""
from PySide6.QtCore import QThread, Signal

from .. import fastscan, scanhistory, scanner, winapps, quickwins, leftovers


class ScanWorker(QThread):
    progress = Signal(int, int, object, str)   # files, dirs, bytes, path
    table_progress = Signal(int, int)          # file table records read, in all
    done = Signal(object)                      # ScanResult

    def __init__(self, path, parent=None, exact=False):
        super().__init__(parent)
        self.path = path
        self.exact = exact
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        res = fastscan.scan(self.path, progress=self.table_progress.emit, cancel=lambda: self._stop, exact=self.exact)
        if res is None:                        # one folder, not NTFS, or no administrator rights
            res = scanner.scan(self.path, progress=self.progress.emit, cancel=lambda: self._stop, exact=self.exact)
        if not res.cancelled:
            try:
                res.earlier = scanhistory.earlier(res)
                scanhistory.save(res)
            except OSError:
                pass                           # disk full: the scan itself is fine
        self.done.emit(res)


class AppsWorker(QThread):
    listed = Signal(list)
    sized = Signal(object)       # App
    finished_sizes = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        apps = winapps.list_apps()
        try:
            apps += winapps.list_store_apps()
        except Exception:
            pass
        apps.sort(key=lambda a: a.name.lower())
        self.listed.emit(apps)
        order = sorted(apps, key=lambda a: -a.est_size)
        for a in order:
            if self._stop:
                return
            if a.folder:
                a.size = winapps.folder_size(a.folder, cancel=lambda: self._stop) or (-1 if a.store else 0)
            else:
                a.size = -1
            self.sized.emit(a)
        self.finished_sizes.emit()


class WinsWorker(QThread):
    step = Signal(str)
    done = Signal(object)        # [Win], or the exception that stopped it

    def run(self):
        try:
            self.done.emit(quickwins.measure(progress=self.step.emit))
        except Exception as ex:          # one unreadable folder must not leave "Measuring…" up forever
            self.done.emit(ex)


class UninstallWorker(QThread):
    log = Signal(str)
    stage = Signal(str)
    done = Signal(list)    # list of (app, still_installed, [Leftover])

    def __init__(self, apps, all_apps, quiet, restore, run_uninstaller=True, deep=True, parent=None):
        super().__init__(parent)
        self.apps = apps
        self.all_apps = all_apps
        self.quiet = quiet
        self.restore = restore
        self.run_un = run_uninstaller
        self.deep = deep

    def run(self):
        results = []
        from .. import regdeep
        for a in self.apps:                    # remember program files before they are gone
            if not a.exes and not a.store:
                a.exes = winapps.exe_names(a.location)
        if self.run_un and self.restore:
            from ..settings import SETTINGS
            self.stage.emit("Creating restore point…")
            names = ", ".join(a.name for a in self.apps)
            names = names if len(names) < 120 else names[:117] + "…"
            winapps.create_restore_point(log=self.log.emit, description=f"ZeroSpace: before uninstalling {names}",
                                         allow_multiple=SETTINGS.allow_many_restore_points)
        for a in self.apps:
            if self.run_un and getattr(a, "orphan", ""):
                self.log.emit(f"{a.name} is not installed any more. {a.orphan} No uninstaller is started "
                              "(it would do nothing); ZeroSpace shows what is left instead.")
                still = False
            elif self.run_un:
                self.stage.emit(f"Running the {a.name} uninstaller…")
                code = winapps.run_uninstaller(a, self.quiet, log=self.log.emit)
                if code is not None:
                    self.log.emit(f"Uninstaller closed, exit code {code}.")
                # some uninstallers hand over to a copy in %TEMP% and exit at once:
                # wait up to 2 minutes for the registry entry to go away
                still = winapps.key_exists(a)
                if still and code is not None:
                    self.stage.emit(f"Waiting for {a.name} to finish removing…")
                    for _ in range(120):
                        self.msleep(1000)
                        if not winapps.key_exists(a):
                            break
                    still = winapps.key_exists(a)
                if still and winapps.steam_app_id(a) and code == 0:
                    # Steam removed the game; its list entry may linger a moment longer
                    still = winapps.steam_game_installed(winapps.steam_app_id(a), a.location) is True
                self.log.emit(f"{a.name}: " + ("still installed (cancelled or failed)." if still else "removed."))
            else:
                still = winapps.key_exists(a)
            if a.store:
                self.log.emit("Store apps are removed completely by Windows, including their data.")
                results.append((a, still, []))
                continue
            self.stage.emit(f"Looking for leftovers of {a.name}…")
            others = [o for o in self.all_apps if o is not a and o not in self.apps]
            found = leftovers.scan(a, others, winapps.startup_entries(), still,
                                   size_fn=lambda p: winapps.folder_size(p, limit_s=8))
            self.stage.emit(f"Searching the registry for {a.name}…")
            try:
                deep = regdeep.scan(a, others, still, progress=self.stage.emit, deep=self.deep)
            except Exception as ex:
                deep = []
                self.log.emit(f"Registry search error: {ex}")
            found = merge(found, deep)
            self.log.emit(f"Found {len(found)} leftovers.")
            results.append((a, still, found))
        self.stage.emit("Done")
        self.done.emit(results)


def merge(found, extra):
    """Add registry hits that are not already covered by a found key
    (HKLM32\\... and HKLM\\SOFTWARE\\WOW6432Node\\... are the same key)."""
    from ..winsafe import norm_key
    keys = [norm_key(x.path) for x in found if x.kind in ("registry", "uninstall")]
    out = list(found)
    for x in extra:
        p = norm_key(x.data.get("key") if x.kind == "regvalue" else x.path)
        if any(p == k or p.startswith(k + "\\") for k in keys):
            continue
        if x.kind == "registry":
            # a deeper find_registry key inside this one is now redundant
            out = [y for y in out if not (y.kind == "registry" and norm_key(y.path).startswith(p + "\\"))]
            keys.append(p)
        out.append(x)
    return out


class FuncWorker(QThread):
    """Run fn(*args, progress=callback) in a thread. progress is passed only
    when with_progress=True."""
    progress = Signal(str)
    done = Signal(object)

    def __init__(self, fn, *args, with_progress=False, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.args = args
        self.with_progress = with_progress
        self.critical = False      # True: removing files / registry, the app must not quit midway

    def run(self):
        try:
            if self.with_progress:
                res = self.fn(*self.args, progress=self.progress.emit)
            else:
                res = self.fn(*self.args)
        except Exception as ex:          # show errors instead of losing them in a thread
            res = ex
        self.done.emit(res)
