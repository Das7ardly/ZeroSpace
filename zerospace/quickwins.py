"""Quick wins: measure and clean safe-to-clean places. Qt-free.

ZeroSpace cleans only inside these exact folders (winsafe.clean_refusal checks
every file again):
  recycle     Recycle Bin, emptied with Windows' own SHEmptyRecycleBin
  temp        your %TEMP%, files older than 2 days
  dumps       %LOCALAPPDATA%\\CrashDumps (crash dumps of apps)
  browser     cache folders of Chrome, Edge, Brave, Vivaldi, Firefox (skipped while that browser runs)
  installers  .exe/.msi/.msix/.appx older than 30 days in Downloads: quarantine or delete, you choose
Windows' own files (Windows Update downloads, Windows\\Temp, system crash dumps) are
never deleted by ZeroSpace: that row opens Windows' Disk Cleanup.
Hibernation is a Windows setting: powercfg /h off, undo in History.
"""
import glob
import os
import shutil
import stat
import subprocess
import time
from dataclasses import dataclass, field

from .paths import IS_WIN, demo_mode
from . import winsafe

DAY = 86400
NO_WINDOW = 0x08000000
INSTALLER_EXTS = (".exe", ".msi", ".msix", ".appx", ".msixbundle", ".appxbundle")
BROWSERS = {   # cache vendor folder -> process names
    r"Google\Chrome": ("chrome.exe",), r"Microsoft\Edge": ("msedge.exe",),
    r"BraveSoftware\Brave-Browser": ("brave.exe",), "Vivaldi": ("vivaldi.exe",), "Firefox": ("firefox.exe",),
}


@dataclass
class Win:
    key: str
    title: str
    desc: str
    size: int = 0
    count: int = 0
    paths: list = field(default_factory=list)   # folders to open for review
    default: bool = True
    color: str = "#6c757d"
    action: str = "clean"     # clean (ticked + Clean selected) | windows (Disk Cleanup) | hiber (powercfg)


# ---------------------------------------------------------------- listing
def _iter(root, older_than=0.0, exts=None, depth=None, now=None):
    """(path, size) of regular files under root. Never follows links/junctions."""
    now = now or time.time()
    base_depth = root.rstrip("\\/").count(os.sep)
    for dirpath, dirs, files in os.walk(root, onerror=lambda e: None, followlinks=False):
        keep = []
        for d in dirs:
            try:
                st = os.lstat(os.path.join(dirpath, d))
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                continue
            keep.append(d)
        dirs[:] = keep
        if depth is not None and dirpath.count(os.sep) - base_depth >= depth:
            dirs[:] = []
        for f in files:
            if exts and not f.lower().endswith(exts):
                continue
            fp = os.path.join(dirpath, f)
            try:
                st = os.lstat(fp)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                continue
            if older_than and now - st.st_mtime < older_than:
                continue
            yield fp, st.st_size


def temp_root():
    t = os.environ.get("TEMP") or os.environ.get("TMP") or ""
    return t if t and os.path.isdir(t) else ""


def crashdump_root():
    d = os.path.join(os.environ.get("LOCALAPPDATA", ""), "CrashDumps")
    return d if os.environ.get("LOCALAPPDATA") and os.path.isdir(d) else ""


def browser_roots():
    """{browser vendor: [cache folders]}"""
    local = os.environ.get("LOCALAPPDATA", "")
    out = {}
    if not local:
        return out
    for vendor in (r"Google\Chrome", r"Microsoft\Edge", r"BraveSoftware\Brave-Browser", "Vivaldi"):
        ud = os.path.join(local, *vendor.split("\\"), "User Data")
        for prof in sorted(glob.glob(os.path.join(ud, "*"))):
            for sub in ("Cache", "Code Cache", "GPUCache", os.path.join("Service Worker", "CacheStorage")):
                cp = os.path.join(prof, sub)
                if os.path.isdir(cp):
                    out.setdefault(vendor, []).append(cp)
    for cp in sorted(glob.glob(os.path.join(local, "Mozilla", "Firefox", "Profiles", "*", "cache2"))):
        out.setdefault("Firefox", []).append(cp)
    return out


def downloads_root():
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    d = os.path.join(home, "Downloads")
    return d if os.path.isdir(d) else ""


def files_for(key):
    """[(root, path, size)] that cleaning `key` would remove."""
    out = []
    if key == "temp" and temp_root():
        r = temp_root()
        out = [(r, p, s) for p, s in _iter(r, older_than=2 * DAY)]
    elif key == "dumps" and crashdump_root():
        r = crashdump_root()
        out = [(r, p, s) for p, s in _iter(r)]
    elif key == "browser":
        for roots in browser_roots().values():
            for r in roots:
                out += [(r, p, s) for p, s in _iter(r)]
    elif key == "installers" and downloads_root():
        r = downloads_root()
        out = [(r, p, s) for p, s in _iter(r, older_than=30 * DAY, exts=INSTALLER_EXTS, depth=2)]
    return out


def recycle_bin():
    if not IS_WIN:
        return 0, 0
    import ctypes
    from ctypes import wintypes

    class SHQUERYRBINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]
    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
        return info.i64Size, info.i64NumItems
    return 0, 0


def hiberfil_size():
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    try:
        with os.scandir(drive) as it:
            for e in it:
                if e.name.lower() == "hiberfil.sys":
                    return e.stat(follow_symlinks=False).st_size
    except OSError:
        pass
    return 0


# ---------------------------------------------------------------- measure
def measure(progress=None):
    if demo_mode() and not os.environ.get("ZEROSPACE_REAL_WINS"):
        from . import demo
        return demo.quick_wins()
    env = os.environ
    win = env.get("SystemRoot", r"C:\Windows")
    out = []

    def step(t):
        if progress:
            progress(t)

    def total(key):
        fs = files_for(key)
        return sum(s for _, _, s in fs), len(fs)

    step("Old installers")
    s, n = total("installers")
    out.append(Win("installers", "Old installers in Downloads", ".exe and .msi files older than 30 days", s, n,
                   [downloads_root()] if downloads_root() else [], True, "#e3a33b"))

    step("Recycle Bin")
    s, n = recycle_bin()
    out.append(Win("recycle", "Recycle Bin", f"{n:,} items".replace(",", " "), s, n, [], True, "#6c757d"))

    step("Temp files")
    s, n = total("temp")
    out.append(Win("temp", "Temp files", "Your temp folder, files older than 2 days", s, n,
                   [temp_root()] if temp_root() else [], True, "#b0885a"))

    step("Crash dumps")
    s, n = total("dumps")
    out.append(Win("dumps", "App crash dumps", "Memory dumps left by crashed apps", s, n,
                   [crashdump_root()] if crashdump_root() else [], True, "#e5534b"))

    step("Browser caches")
    s, n = total("browser")
    roots = [r for rs in browser_roots().values() for r in rs]
    out.append(Win("browser", "Browser caches", "Chrome, Edge, Brave, Vivaldi, Firefox. Skipped while the browser runs",
                   s, n, roots[:1], False, "#45b3be"))

    step("Windows' own files")
    s = n = 0
    folders = []
    for p, older in ((os.path.join(win, "SoftwareDistribution", "Download"), 0),
                     (os.path.join(win, "Temp"), 7 * DAY), (os.path.join(win, "Minidump"), 0)):
        if os.path.isdir(p):
            for _, sz in _iter(p, older_than=older):
                s += sz
                n += 1
            folders.append(p)
    md = os.path.join(win, "MEMORY.DMP")
    try:
        s += os.path.getsize(md)
        n += 1
    except OSError:
        pass
    out.append(Win("windows", "Windows' own temporary files",
                   "Update downloads, Windows temp, system crash dumps. Windows' own Disk Cleanup handles these", s, n, folders, False, "#5b8def", "windows"))

    step("Hibernation file")
    hs = hiberfil_size()
    if hs:
        out.append(Win("hiber", "Hibernation file", "Turning off Hibernate and Fast Startup frees it (powercfg /h off)",
                       hs, 1, [], False, "#a874e0", "hiber"))
    return out


# ---------------------------------------------------------------- clean
def running_processes():
    if not IS_WIN:
        return set()
    from .winapps import _process_table
    try:
        return {name.lower() for _, (_, name) in _process_table().items()}
    except Exception:
        return set()


def _delete_files(entries, cancel=None):
    """entries: [(root, path, size)]. Every file passes winsafe.clean_refusal.
    Returns (freed bytes, deleted count, kept count, first refusal)."""
    freed = done = kept = 0
    refused = ""
    for root, p, s in entries:
        if cancel and cancel():
            break
        why = winsafe.clean_refusal(p, root)
        if why:
            kept += 1
            refused = refused or f"{p}: {why}"
            continue
        try:
            try:
                os.remove(p)
            except PermissionError:
                os.chmod(p, stat.S_IWRITE)
                os.remove(p)
            freed += s
            done += 1
        except OSError:
            kept += 1          # in use: stays
    return freed, done, kept, refused


def _remove_empty_dirs(root, older_than=0.0):
    """Empty sub-folders only, never the root, never through a link."""
    now = time.time()
    for dirpath, dirs, files in os.walk(root, topdown=False, followlinks=False):
        if os.path.normcase(dirpath) == os.path.normcase(root):
            continue
        if winsafe.clean_refusal(dirpath, root):
            continue
        try:
            if older_than and now - os.lstat(dirpath).st_mtime < older_than:
                continue
            os.rmdir(dirpath)          # fails unless empty
        except OSError:
            pass


def empty_recycle_bin():
    if not IS_WIN:
        return False
    import ctypes
    # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
    return ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7) in (0, -2147418113)  # S_OK / already empty


def clean(keys, sizes=None, progress=None, cancel=None):
    """Clean the `clean`-type quick wins in `keys` (installers are handled by
    the caller through quarantine). Returns {key: dict(freed, count, kept, note)}."""
    sizes = sizes or {}
    res = {}

    def step(t):
        if progress:
            progress(t)

    if demo_mode() and not os.environ.get("ZEROSPACE_REAL_WINS"):
        for k in keys:
            step(f"Cleaning {k}…")
            time.sleep(0.2)
            res[k] = {"freed": sizes.get(k, 0), "count": 1, "kept": 0, "note": "demo: nothing was deleted"}
        return res
    procs = running_processes()
    for k in keys:
        if cancel and cancel():
            break
        if k == "recycle":
            step("Emptying the Recycle Bin…")
            before, n = recycle_bin()
            ok = empty_recycle_bin()
            after, n2 = recycle_bin()
            res[k] = {"freed": max(before - after, 0), "count": max(n - n2, 0), "kept": n2,
                      "note": "" if ok else "Windows could not empty it completely"}
        elif k in ("temp", "dumps"):
            step("Deleting temp files…" if k == "temp" else "Deleting app crash dumps…")
            entries = files_for(k)
            freed, done, kept, refused = _delete_files(entries, cancel)
            if k == "temp" and temp_root():
                _remove_empty_dirs(temp_root(), older_than=2 * DAY)
            note = f"{kept} in use and kept" if kept else ""
            if refused:
                note += (" · " if note else "") + "refused: " + refused
            res[k] = {"freed": freed, "count": done, "kept": kept, "note": note}
        elif k == "browser":
            freed = done = kept = 0
            skipped = []
            for vendor, roots in browser_roots().items():
                exes = BROWSERS.get(vendor, ())
                if any(e in procs for e in exes):
                    skipped.append(vendor.split("\\")[-1].replace("-Browser", ""))
                    continue
                step(f"Deleting {vendor.split(chr(92))[-1]} cache…")
                for r in roots:
                    f, d, kp, _ = _delete_files([(r, p, s) for p, s in _iter(r)], cancel)
                    freed += f
                    done += d
                    kept += kp
            note = ""
            if skipped:
                note = f"skipped, still running: {', '.join(skipped)}"
                if "Edge" in skipped:
                    note += " (Edge keeps running in the background with Startup boost)"
            res[k] = {"freed": freed, "count": done, "kept": kept, "note": note}
    return res


# ---------------------------------------------------------------- Windows' own tools
def open_disk_cleanup():
    """Windows' own Disk Cleanup for the system drive, started as administrator
    so it includes Windows Update and system files. Falls back to Settings >
    Storage. Returns '' when opened, else a short reason."""
    if not IS_WIN:
        return "Disk Cleanup is only available on Windows."
    import ctypes
    drive = os.environ.get("SystemDrive", "C:")
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cleanmgr.exe")
    if os.path.exists(exe):
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, f"/d {drive}", None, 1)
        if r > 32:
            return ""
        if r == 5:          # UAC prompt cancelled
            return "Cancelled. Disk Cleanup needs administrator rights for Windows' own files."
    try:
        os.startfile("ms-settings:storagesense")
        return ""
    except OSError as ex:
        return f"Could not open Disk Cleanup: {ex}"


def set_hibernation(on: bool):
    """powercfg /h on|off, elevated. Returns (ok, message)."""
    if demo_mode():
        return True, "demo: nothing was changed"
    from . import winapps
    args = "/h on" if on else "/h off"
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "powercfg.exe")
    if winapps.is_admin():
        r = subprocess.run([exe] + args.split(), capture_output=True, text=True, creationflags=NO_WINDOW,
                           encoding="utf-8", errors="replace")
        code = r.returncode
        msg = (r.stderr or r.stdout or "").strip()
    else:
        code = winapps.run_elevated(exe, args)
        msg = "" if code == 0 else ("cancelled" if code is None else f"powercfg exit code {code}")
    if code == 0:
        return True, ""
    return False, msg or "powercfg failed"


def disk_free(path):
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return 0
