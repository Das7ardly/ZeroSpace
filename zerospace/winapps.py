"""Installed apps, startup entries, last-used times and uninstaller launching.

Everything here is read-only except launch_uninstaller(), which starts the
app's own uninstaller (same thing Windows Settings does). On non-Windows the
demo module provides fake data so the UI can be developed and tested.
"""
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field

from .paths import IS_WIN, demo_mode, system_tool

if IS_WIN:
    import ctypes
    import winreg
    from ctypes import wintypes

UNINST = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
RUN_KEYS = [r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"]


@dataclass(eq=False)         # an app is itself, not "any entry with the same fields"
class App:
    key: str                    # registry path of the uninstall key
    name: str
    publisher: str = ""
    version: str = ""
    installed: float = 0.0      # timestamp
    location: str = ""
    uninstall: str = ""
    quiet_uninstall: str = ""
    est_size: int = 0           # bytes, from the registry (often wrong)
    icon: str = ""
    msi: bool = False
    scope: str = "All users"    # or "Current user"
    size: int = -1              # measured on disk, -1 = not measured yet
    last_used: float = 0.0
    startup: list = field(default_factory=list)   # list of (where, name, command)
    checked: bool = False
    exes: list = field(default_factory=list)      # program file names, saved before uninstalling
    store: bool = False                           # Microsoft Store (AppX/MSIX) app
    package: str = ""                             # PackageFullName for Store apps
    bits: str = ""                                # "64-bit" / "32-bit" / "ARM64" / ""
    website: str = ""
    comment: str = ""
    date_guessed: bool = False                    # installed = registry write time (no InstallDate)
    orphan: str = ""                              # why the app is gone and only its list entry is left
    found_folder: str = ""                        # install folder found by exact name match. Display,
    #                                               size and protection only; never offered for removal.

    @property
    def folder(self):
        return self.location or self.found_folder

    @property
    def best_size(self):
        return self.size if self.size >= 0 else self.est_size


# ---------------------------------------------------------------- helpers

def _val(k, name, default=""):
    try:
        v, _ = winreg.QueryValueEx(k, name)
        return v
    except OSError:
        return default


def _install_date(raw):
    raw = str(raw or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        try:
            return time.mktime(time.strptime(raw, "%Y%m%d"))
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", raw)      # some installers write 9/17/2026
    if m:
        try:
            return time.mktime(time.strptime(f"{m.group(3)}{int(m.group(1)):02d}{int(m.group(2)):02d}", "%Y%m%d"))
        except ValueError:
            pass
    return 0.0


def _key_time(k):
    """Last write time of a registry key (what Revo shows when InstallDate is missing)."""
    try:
        ft = winreg.QueryInfoKey(k)[2]          # 100 ns since 1601
        return ft / 1e7 - 11644473600 if ft else 0.0
    except OSError:
        return 0.0


def _packed_guid(code):
    """{8B40374A-6A89-451A-B709-63159CC09808} -> MSI's packed form used under Installer\\Products."""
    g = code.strip("{}").replace("-", "")
    if len(g) != 32 or not re.fullmatch(r"[0-9A-Fa-f]{32}", g):
        return ""
    parts = [g[0:8][::-1], g[8:12][::-1], g[12:16][::-1]]
    rest = g[16:]
    parts += [rest[i:i + 2][::-1] for i in range(0, 16, 2)]
    return "".join(parts).upper()


def _msi_icon(code):
    packed = _packed_guid(code)
    if not packed:
        return ""
    for hive, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Classes\Installer\Products"),
                      (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Installer\Products")):
        try:
            with winreg.OpenKey(hive, f"{sub}\\{packed}") as k:
                ic = _clean_path(str(_val(k, "ProductIcon")))
                if ic and os.path.isfile(ic):
                    return ic
        except OSError:
            pass
    return ""


def pe_bits(path):
    """Machine type from an exe/dll header, '' if unknown."""
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"MZ":
                return ""
            f.seek(0x3C)
            off = int.from_bytes(f.read(4), "little")
            f.seek(off)
            if f.read(4) != b"PE\0\0":
                return ""
            m = int.from_bytes(f.read(2), "little")
    except OSError:
        return ""
    return {0x8664: "64-bit", 0x14C: "32-bit", 0xAA64: "ARM64"}.get(m, "")


_root_cache = {}


def _listdir_norm(root):
    if root not in _root_cache:
        from .leftovers import norm
        try:
            _root_cache[root] = {norm(e.name): e.path for e in os.scandir(root) if e.is_dir(follow_symlinks=False)}
        except OSError:
            _root_cache[root] = {}
    return _root_cache[root]


def find_folder(app):
    """Install folder of an app whose registry entry has none (MSI apps often):
    a folder under Program Files / Local\\Programs whose name is exactly the app's
    name (or Publisher\\Name), and that holds program files. Display and size only."""
    from .leftovers import base_name, norm, COMMON_WORDS
    target = norm(base_name(app.name))
    if len(target) < 4 or target in COMMON_WORDS:
        return ""
    pub = norm(re.sub(r"(?i)\b(inc|llc|ltd|gmbh|corp(oration)?|co|s\.?r\.?o|limited|software)\b\.?", "", app.publisher or ""))
    env = os.environ
    roots = [env.get("ProgramW6432") or env.get("ProgramFiles", ""), env.get("ProgramFiles(x86)", ""),
             os.path.join(env.get("LOCALAPPDATA", ""), "Programs") if env.get("LOCALAPPDATA") else ""]
    for root in [r for r in roots if r and os.path.isdir(r)]:
        hit = _listdir_norm(root).get(target)
        if not hit and pub and len(pub) >= 3:
            pdir = _listdir_norm(root).get(pub)
            if pdir:
                hit = _listdir_norm(pdir).get(target)
        if hit and _has_program_files(hit):
            return hit
    return ""


def _has_program_files(folder):
    for dirpath, dirs, files in os.walk(folder):
        if any(f.lower().endswith((".exe", ".dll")) for f in files):
            return True
        if dirpath.count(os.sep) - folder.count(os.sep) >= 2:
            dirs[:] = []
    return False


def _clean_path(p: str) -> str:
    p = (p or "").strip().strip('"')
    p = re.sub(r",\s*-?\d+$", "", p).strip('"')
    return os.path.expandvars(p)


def split_command(cmd: str):
    """Split an UninstallString into (exe, args). Handles quoted and
    unquoted paths with spaces like C:\\Program Files\\X\\uninst.exe /S."""
    cmd = os.path.expandvars((cmd or "").strip())
    if not cmd:
        return "", ""
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        if end > 0:
            return cmd[1:end], cmd[end + 1:].strip()
    m = re.match(r"(?i)^(.+?\.exe)(\s.*)?$", cmd)
    if m:
        return m.group(1), (m.group(2) or "").strip()
    parts = cmd.split(" ", 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def msi_fix(exe: str, args: str) -> str:
    """Many MSI entries say MsiExec /I{GUID} (modify). Uninstall is /X{GUID}."""
    if os.path.basename(exe).lower() == "msiexec.exe" or exe.lower() == "msiexec":
        args = re.sub(r"(?i)/I\s*(\{)", r"/X\1", args)
    return args


GENERIC_DIRS = {"windows", "system32", "syswow64", "program files", "program files (x86)",
                "programdata", "package cache", "installer", "common files", "temp", "appdata",
                "local", "roaming", "users"}


def guess_location(app: App) -> str:
    for cand in (app.location, app.icon, split_command(app.uninstall)[0]):
        p = _clean_path(cand)
        if not p:
            continue
        if os.path.splitext(p)[1].lower() in (".exe", ".ico", ".dll"):
            p = os.path.dirname(p)
        if not p or not os.path.isdir(p):
            continue
        base = os.path.basename(p.rstrip("\\/")).lower()
        if base in ("uninstall", "uninst", "_uninstall", "uninstaller"):
            p = os.path.dirname(p.rstrip("\\/"))
            base = os.path.basename(p).lower()
        if base in GENERIC_DIRS or re.fullmatch(r"\{[0-9a-f\-]{36}\}", base):
            continue
        if len(p.rstrip("\\/")) <= 3:
            continue
        return p
    return ""


# ---------------------------------------------------------------- listing

def _is_self(sub, app) -> bool:
    if sub.lower() == "zerospace" and app.publisher == "ASHKELAD":
        return True
    if getattr(sys, "frozen", False) and app.location:
        here = os.path.normcase(os.path.dirname(os.path.abspath(sys.executable)))
        return os.path.normcase(os.path.normpath(app.location)) == here
    return False


# ---------------------------------------------------------------- broken entries (BCU calls them orphaned)
STEAM_URI = re.compile(r"(?i)steam://uninstall/(\d+)")


def steam_app_id(app) -> str:
    m = STEAM_URI.search(app.uninstall or "")
    if m:
        return m.group(1)
    m = re.fullmatch(r"(?i)steam app (\d+)", (app.key or "").rsplit("\\", 1)[-1])
    return m.group(1) if m else ""


def _steam_roots():
    out = []
    for hive, sub, val in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(hive, sub) as k:
                p = str(winreg.QueryValueEx(k, val)[0]).replace("/", "\\").strip()
        except OSError:
            continue
        if p and p.lower() not in [x.lower() for x in out]:
            out.append(p)
    return out


def steam_libraries():
    """(reachable library folders, unreachable ones) from Steam's libraryfolders.vdf."""
    if not IS_WIN:
        return [], []
    found, gone = [], []
    for root in _steam_roots():
        cands = [root]
        for vdf in (os.path.join(root, "steamapps", "libraryfolders.vdf"), os.path.join(root, "config", "libraryfolders.vdf")):
            try:
                txt = open(vdf, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for m in re.finditer(r'"(?:path|\d+)"\s+"([^"]+)"', txt):
                p = m.group(1).replace("\\\\", "\\")
                if re.match(r"(?i)^[a-z]:\\", p):
                    cands.append(p)
        for c in cands:
            key = os.path.normcase(os.path.normpath(c))
            if key in [os.path.normcase(os.path.normpath(x)) for x in found + gone]:
                continue
            (found if os.path.isdir(c) else gone).append(c)
    return found, gone


def steam_game_installed(appid, location=""):
    """True / False, or None when it can't be known (Steam missing, or a library
    drive that isn't connected could hold the game)."""
    found, gone = steam_libraries()
    if not found and not gone:
        return None
    for lib in found:
        if os.path.isfile(os.path.join(lib, "steamapps", f"appmanifest_{appid}.acf")):
            return True
    loc = _clean_path(location)
    if loc:
        drive = os.path.splitdrive(loc)[0]
        if drive and not os.path.isdir(drive + "\\"):
            return None                     # its drive is not connected right now
        if os.path.isdir(loc) and any(os.scandir(loc)):
            return None                     # files are still there: let the normal flow handle it
    if gone and not loc:
        return None
    return False


def _msi_known(code) -> bool:
    if not IS_WIN:
        return True
    packed = _packed_guid(code)
    if not packed:
        return True
    for hive, sub in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Classes\Installer\Products\{packed}"),
                      (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Installer\Products\{packed}")):
        try:
            winreg.OpenKey(hive, sub).Close()
            return True
        except OSError:
            pass
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\UserData",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as ud:
            i = 0
            while True:
                try:
                    sid = winreg.EnumKey(ud, i)
                except OSError:
                    break
                i += 1
                try:
                    winreg.OpenKey(ud, rf"{sid}\Products\{packed}").Close()
                    return True
                except OSError:
                    pass
    except OSError:
        return True                         # can't check: assume it is known
    return False


def entry_status(app) -> str:
    """Why this app is not really installed any more, or '' when it is (or we can't tell)."""
    if app.store or demo_mode():
        return getattr(app, "orphan", "") if demo_mode() else ""
    sid = steam_app_id(app)
    if sid:
        state = steam_game_installed(sid, app.location)
        if state is False:
            return "Steam no longer has this game installed. Only its entry in Windows' app list is left."
        return ""
    exe, args = split_command(app.uninstall)
    base = os.path.basename(exe).lower()
    if base in ("msiexec.exe", "msiexec"):
        m = re.search(r"\{[0-9A-Fa-f\-]{36}\}", args) or re.fullmatch(r"\{[0-9A-Fa-f\-]{36}\}", (app.key or "").rsplit("\\", 1)[-1])
        if m and not _msi_known(m.group(0)) and not (app.folder and os.path.isdir(app.folder)):
            return "Windows Installer no longer has this program. Only its entry in Windows' app list is left."
        return ""
    if base in ("rundll32.exe", "rundll32") or not re.match(r"(?i)^[a-z]:\\", exe or ""):
        return ""
    drive = os.path.splitdrive(exe)[0]
    if drive and not os.path.isdir(drive + "\\"):
        return ""                           # its drive is not connected right now: can't tell
    if not os.path.exists(exe) and not (app.folder and os.path.isdir(app.folder)):
        return f"Its uninstaller ({os.path.basename(exe)}) and program folder are gone. Only its entry in Windows' app list is left."
    return ""


def _is_64bit_windows():
    return os.environ.get("PROCESSOR_ARCHITECTURE", "").upper() in ("AMD64", "ARM64") or \
        bool(os.environ.get("PROCESSOR_ARCHITEW6432"))


def _bits_from_files(app):
    for cand in (app.icon, os.path.join(app.folder, os.path.basename(app.icon)) if app.icon and app.folder else ""):
        if cand and cand.lower().endswith(".exe") and os.path.isfile(cand):
            b = pe_bits(cand)
            if b:
                return b
    return ""


def _fallback_icon(app):
    """No DisplayIcon: use the program's own exe, else the uninstaller (not msiexec/rundll32)."""
    folder = app.folder
    if folder and os.path.isdir(folder):
        from .leftovers import norm
        target = norm(app.name)[:6]
        try:
            exes = [e.path for e in os.scandir(folder) if e.name.lower().endswith(".exe") and
                    not e.name.lower().startswith(("unins", "uninst", "update", "crash"))]
        except OSError:
            exes = []
        exes.sort(key=lambda p: (not norm(os.path.basename(p)).startswith(target), len(p)))
        if exes:
            return exes[0]
    exe, _ = split_command(app.uninstall)
    if exe and os.path.basename(exe).lower() not in ("msiexec.exe", "msiexec", "rundll32.exe") and os.path.isfile(exe):
        return exe
    return ""


def list_apps(include_system=False):
    """Installed apps. include_system=True also returns hidden system components
    and updates (used only to decide what is NOT a leftover)."""
    if demo_mode():
        from . import demo
        return demo.apps()
    _root_cache.clear()
    apps = []
    seen = set()
    views = [
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "All users", "HKLM"),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "All users", "HKLM32"),
        (winreg.HKEY_CURRENT_USER, 0, "Current user", "HKCU"),
    ]
    for hive, view, scope, tag in views:
        try:
            root = winreg.OpenKey(hive, UNINST, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    k = winreg.OpenKey(root, sub)
                except OSError:
                    continue
                with k:
                    name = str(_val(k, "DisplayName")).strip()
                    if not name and not include_system:
                        continue
                    hidden = _val(k, "SystemComponent", 0) == 1 or bool(_val(k, "ParentKeyName")) or \
                        str(_val(k, "ReleaseType")).lower() in ("update", "hotfix", "security update", "service pack")
                    if hidden and not include_system:
                        continue
                    un = str(_val(k, "UninstallString"))
                    if not un and not include_system:
                        continue
                    name = name or sub
                    ver = str(_val(k, "DisplayVersion"))
                    dedupe = (name.lower(), ver)
                    if dedupe in seen:
                        continue
                    seen.add(dedupe)
                    est = _val(k, "EstimatedSize", 0)
                    inst = _install_date(_val(k, "InstallDate"))
                    app = App(
                        key=f"{tag}\\{UNINST}\\{sub}", name=name,
                        publisher=str(_val(k, "Publisher")).strip(), version=ver,
                        installed=inst or _key_time(k), date_guessed=not inst,
                        website=str(_val(k, "URLInfoAbout") or _val(k, "HelpLink") or _val(k, "URLUpdateInfo")).strip(),
                        comment=str(_val(k, "Comments")).strip(),
                        location=_clean_path(str(_val(k, "InstallLocation"))),
                        uninstall=un, quiet_uninstall=str(_val(k, "QuietUninstallString")),
                        est_size=int(est) * 1024 if isinstance(est, int) else 0,
                        icon=_clean_path(str(_val(k, "DisplayIcon"))),
                        msi=_val(k, "WindowsInstaller", 0) == 1, scope=scope)
                    app.location = guess_location(app)
                    if not include_system and _is_self(sub, app):
                        continue        # ZeroSpace itself: uninstall it from Windows Settings
                    if app.msi and not (app.icon and os.path.isfile(app.icon)):
                        app.icon = _msi_icon(sub) or app.icon
                    if not app.location:
                        app.found_folder = find_folder(app)
                    app.bits = {"HKLM": "64-bit", "HKLM32": "32-bit"}.get(tag, "")
                    if tag == "HKCU" or not _is_64bit_windows():
                        app.bits = _bits_from_files(app) or ("32-bit" if not _is_64bit_windows() else "")
                    if not (app.icon and os.path.isfile(app.icon)):
                        app.icon = _fallback_icon(app) or app.icon
                    if not include_system:
                        try:
                            app.orphan = entry_status(app)
                        except Exception:
                            app.orphan = ""
                    apps.append(app)
    if include_system:
        return apps
    attach_startup(apps)
    attach_last_used(apps)
    apps.sort(key=lambda a: a.name.lower())
    return apps


def key_exists(app: App) -> bool:
    if demo_mode():
        from . import demo
        return demo.key_exists(app)
    if app.store:
        return store_app_exists(app)
    tag, _, path = app.key.partition("\\")
    hive = winreg.HKEY_CURRENT_USER if tag == "HKCU" else winreg.HKEY_LOCAL_MACHINE
    view = winreg.KEY_WOW64_32KEY if tag == "HKLM32" else (winreg.KEY_WOW64_64KEY if tag == "HKLM" else 0)
    try:
        winreg.CloseKey(winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view))
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- startup

def startup_entries():
    """List of (where, name, command, meta). meta says how to remove/restore it."""
    out = []
    if demo_mode():
        from . import demo
        return demo.startup_entries()
    for hive, label, hname in ((winreg.HKEY_CURRENT_USER, "Run (you)", "HKCU"),
                               (winreg.HKEY_LOCAL_MACHINE, "Run (all users)", "HKLM")):
        for path in RUN_KEYS:
            try:
                k = winreg.OpenKey(hive, path)
            except OSError:
                continue
            with k:
                i = 0
                while True:
                    try:
                        n, v, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    out.append((label, n, str(v), {"hive": hname, "key": path, "name": n, "value": str(v)}))
    for folder in (os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup"),
                   os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")):
        try:
            for f in os.listdir(folder):
                if f.lower().endswith((".lnk", ".exe", ".bat", ".cmd")):
                    fp = os.path.join(folder, f)
                    out.append(("Startup folder", os.path.splitext(f)[0], fp, {"file": fp}))
        except OSError:
            pass
    return out


def attach_startup(apps):
    entries = startup_entries()
    for a in apps:
        loc = os.path.normcase(a.location) if a.location else ""
        words = [w for w in re.split(r"\W+", a.name.lower()) if len(w) > 3]
        for e in entries:
            where, n, cmd = e[0], e[1], e[2]
            c = os.path.normcase(os.path.expandvars(cmd))
            if loc and loc in c:
                a.startup.append(e)
            elif where == "Startup folder" and words and all(w in n.lower() for w in words[:2]):
                a.startup.append(e)


# ---------------------------------------------------------------- last used

def prefetch_times():
    """{EXE_NAME_UPPER: last run timestamp} from C:\\Windows\\Prefetch.
    Needs admin rights; returns {} otherwise."""
    if demo_mode():
        return {}
    out = {}
    folder = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Prefetch")
    try:
        with os.scandir(folder) as it:
            for e in it:
                if not e.name.lower().endswith(".pf"):
                    continue
                exe = e.name.rsplit("-", 1)[0].upper()
                try:
                    mt = e.stat().st_mtime
                except OSError:
                    continue
                if mt > out.get(exe, 0):
                    out[exe] = mt
    except OSError:
        return {}
    return out


SKIP_EXE = re.compile(r"(?i)^(unins\d*|uninstall.*|uninst.*|setup|update|updater|crashpad_handler|"
                      r"crashreporter|vc_redist.*|dxsetup|helper|elevate.*)\.exe$")


def userassist_times():
    """{EXE_NAME_UPPER: last run} from Explorer's UserAssist (programs you started from
    the Start menu, taskbar or Explorer). Per user, readable without admin."""
    if demo_mode() or not IS_WIN:
        return {}
    import codecs
    out = {}
    base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, base)
    except OSError:
        return {}
    with root:
        i = 0
        while True:
            try:
                guid = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                k = winreg.OpenKey(root, guid + r"\Count")
            except OSError:
                continue
            with k:
                j = 0
                while True:
                    try:
                        name, data, _ = winreg.EnumValue(k, j)
                    except OSError:
                        break
                    j += 1
                    if not isinstance(data, bytes) or len(data) < 68:
                        continue
                    path = codecs.decode(name, "rot13")
                    if not path.lower().endswith(".exe"):
                        continue
                    ft = int.from_bytes(data[60:68], "little")
                    if ft:
                        t = ft / 1e7 - 11644473600
                        exe = path.replace("/", "\\").rsplit("\\", 1)[-1].upper()
                        if 946684800 < t < time.time() + 86400 and t > out.get(exe, 0):
                            out[exe] = t
    return out


def bam_times():
    """{EXE_NAME_UPPER: last run} from the Background Activity Moderator (Windows 10/11,
    every program run in the last ~week, per user). Needs admin; returns {} otherwise."""
    if demo_mode() or not IS_WIN:
        return {}
    out = {}
    for svc in ("bam", "bam\\State"):
        base = rf"SYSTEM\CurrentControlSet\Services\{svc}\UserSettings"
        try:
            root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sid = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    k = winreg.OpenKey(root, sid)
                except OSError:
                    continue
                with k:
                    j = 0
                    while True:
                        try:
                            name, data, _ = winreg.EnumValue(k, j)
                        except OSError:
                            break
                        j += 1
                        if not isinstance(data, bytes) or len(data) < 8 or not name.lower().endswith(".exe"):
                            continue
                        ft = int.from_bytes(data[:8], "little")
                        if ft:
                            t = ft / 1e7 - 11644473600
                            exe = name.rsplit("\\", 1)[-1].upper()
                            if 946684800 < t < time.time() + 86400 and t > out.get(exe, 0):
                                out[exe] = t
    return out


def run_times():
    """Newest run time per program file name from Prefetch, UserAssist and BAM."""
    out = {}
    for src in (prefetch_times, userassist_times, bam_times):
        try:
            d = src()
        except Exception:
            d = {}
        for k, v in d.items():
            if v > out.get(k, 0):
                out[k] = v
    return out


def attach_last_used(apps):
    pf = run_times()
    if not pf:
        return
    for a in apps:
        best = 0.0
        folder = a.folder
        if folder and os.path.isdir(folder):
            seen = 0
            for dirpath, dirs, files in os.walk(folder):
                depth = dirpath[len(folder):].count(os.sep)
                if depth >= 2:
                    dirs[:] = []
                for f in files:
                    if f.lower().endswith(".exe") and not SKIP_EXE.match(f):
                        best = max(best, pf.get(f.upper(), 0))
                        seen += 1
                if seen > 80:
                    break
        ic = _clean_path(a.icon) if a.icon else ""
        if ic.lower().endswith(".exe") and not SKIP_EXE.match(os.path.basename(ic)):
            best = max(best, pf.get(os.path.basename(ic).upper(), 0))
        a.last_used = best


def exe_names(location, limit=300):
    """Program files (.exe/.dll/.sys) in an install folder, so their registry
    traces can still be found after the uninstaller deleted them."""
    out = []
    if not location or not os.path.isdir(location):
        return out
    for dirpath, dirs, files in os.walk(location):
        for f in files:
            if f.lower().endswith((".exe", ".sys")) or (f.lower().endswith(".dll") and len(out) < limit // 2):
                out.append(f)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- Microsoft Store apps
def _prettify(name):
    part = name.split(".", 1)[-1] if "." in name else name
    part = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", part).replace(".", " ").strip()
    return part or name


def list_store_apps(all_packages=False):
    """Store (AppX/MSIX) apps you can remove. System and framework packages are
    left out here and refused again by winsafe at removal time.
    all_packages=True returns every package (only to know what owns a folder)."""
    if demo_mode():
        from . import demo
        return demo.store_apps()
    if not IS_WIN:
        return []
    flt = ("$true" if all_packages else
           "-not $_.IsFramework -and -not $_.NonRemovable -and $_.SignatureKind -eq 'Store' -and -not $_.IsResourcePackage")
    ps = ("$ErrorActionPreference='SilentlyContinue'; @(Get-AppxPackage | Where-Object { " + flt + " } | ForEach-Object { "
          "$t = 0; try { $t = ([DateTimeOffset](Get-Item -LiteralPath $_.InstallLocation).CreationTime).ToUnixTimeSeconds() } catch {}; "
          "[pscustomobject]@{n=$_.Name; f=$_.PackageFullName; p=$_.Publisher; v=[string]$_.Version; l=$_.InstallLocation; t=$t} }) "
          "| ConvertTo-Json -Compress")
    try:
        r = subprocess.run([system_tool("powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, timeout=60, creationflags=0x08000000, encoding="utf-8", errors="replace")
        data = json.loads(r.stdout or "[]")
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    from . import winsafe
    out = []
    for d in data:
        if not all_packages and winsafe.store_refusal(d.get("n", "")):
            continue
        pub = re.search(r"CN=([^,]+)", d.get("p") or "")
        pub = pub.group(1).strip('"') if pub else ""
        if not pub or re.fullmatch(r"[0-9A-Fa-f\-]{30,}", pub):     # "CN=50BDFD77-…": use "OpenAI" from "OpenAI.Codex"
            pub = d["n"].split(".", 1)[0] if "." in d["n"] else ""
        out.append(App(key="store:" + d["f"], name=_prettify(d["n"]), publisher=pub,
                       version=d.get("v", ""), installed=float(d.get("t") or 0), location=d.get("l") or "",
                       uninstall=f"Remove-AppxPackage {d['f']}", scope="Current user", store=True, package=d["f"]))
    return out


def valid_package(name) -> bool:
    """Package names go into a PowerShell command: only the characters Windows allows."""
    return bool(re.fullmatch(r"[A-Za-z0-9._~\-]+", name or ""))


def store_app_exists(app):
    if not valid_package(app.package):
        return True
    try:
        r = subprocess.run([system_tool("powershell.exe"), "-NoProfile", "-NonInteractive", "-Command",
                            f"if (Get-AppxPackage | Where-Object {{ $_.PackageFullName -eq '{app.package}' }}) {{ 'yes' }}"],
                           capture_output=True, text=True, timeout=60, creationflags=0x08000000)
        return "yes" in (r.stdout or "")
    except Exception:
        return True


def remove_store_app(app, log=print):
    from . import winsafe
    why = winsafe.store_refusal(app.package) or ("" if valid_package(app.package) else "unexpected package name")
    if why:
        log(f"Refused: {why}.")
        return None
    if demo_mode():
        from . import demo
        return demo.run_uninstaller(app, log)
    log(f"Running: Remove-AppxPackage {app.package}")
    r = subprocess.run([system_tool("powershell.exe"), "-NoProfile", "-NonInteractive", "-Command",
                        f"Remove-AppxPackage -Package '{app.package}' -ErrorAction Stop"],
                       capture_output=True, text=True, timeout=600, creationflags=0x08000000,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        log(((r.stderr or r.stdout).strip() or "Remove-AppxPackage failed").splitlines()[0])
    return r.returncode


# ---------------------------------------------------------------- sizes

def folder_size(path, cancel=None, limit_s=20.0):
    total = 0
    t0 = time.monotonic()
    stack = [path]
    while stack:
        p = stack.pop()
        try:
            with os.scandir(p) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not e.is_symlink():
                                stack.append(e.path)
                        elif not e.is_symlink():
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
        if cancel and cancel():
            break
        if time.monotonic() - t0 > limit_s:
            break
    return total


# ---------------------------------------------------------------- admin / uninstall

def is_admin() -> bool:
    if not IS_WIN:
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def restart_as_admin(argv) -> bool:
    if not IS_WIN:
        return False
    exe = sys.executable
    if getattr(sys, "frozen", False):        # ZeroSpace.exe: argv[0] is the exe itself
        argv = list(argv[1:])
    elif exe.lower().endswith("python.exe"):
        pyw = exe[:-10] + "pythonw.exe"
        if os.path.exists(pyw):
            exe = pyw
    params = " ".join(f'"{a}"' for a in argv)
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return r > 32


if IS_WIN:
    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def _shell_execute(exe, args, verb="open", show=1):
    """Start a program through the shell, so Windows can show its UAC prompt.
    Returns (process handle or None, Windows error code or 0)."""
    try:      # worker threads: ShellExecuteEx wants COM
        ctypes.windll.ole32.CoInitializeEx(None, 0x2 | 0x4)   # apartment threaded, no OLE1 DDE
    except OSError:
        pass
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = verb
    sei.lpFile = exe
    sei.lpParameters = args
    sei.nShow = show
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return None, ctypes.GetLastError() or 1
    return sei.hProcess, 0


def _exit_code(handle):
    k32 = ctypes.windll.kernel32
    code = wintypes.DWORD()
    k32.GetExitCodeProcess(handle, ctypes.byref(code))
    k32.CloseHandle(handle)
    return code.value


def installer_type(app: App) -> str:
    """inno | nsis | msi | steam | other. Same idea as Bulk Crap Uninstaller: know the
    installer, so silent mode works even when the app doesn't say how."""
    if steam_app_id(app):
        return "steam"
    exe, args = split_command(app.uninstall)
    base = os.path.basename(exe).lower()
    if base in ("msiexec.exe", "msiexec") or app.msi:
        return "msi"
    if app.key.lower().endswith("_is1") or re.fullmatch(r"unins\d{3}\.exe", base):
        return "inno"
    try:
        with open(exe, "rb") as f:
            head = f.read(2_000_000)
        if b"Nullsoft" in head or b"NSIS" in head:
            return "nsis"
        if b"Inno Setup" in head:
            return "inno"
    except OSError:
        pass
    return "other"


SILENT_ARGS = {"inno": "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART", "nsis": "/S", "msi": "/qb /norestart"}


def can_be_silent(app: App) -> bool:
    return bool(app.quiet_uninstall) or installer_type(app) in SILENT_ARGS


def uninstall_command(app: App, quiet: bool):
    cmd = app.quiet_uninstall if (quiet and app.quiet_uninstall) else app.uninstall
    exe, args = split_command(cmd)
    args = msi_fix(exe, args)
    if quiet and not app.quiet_uninstall:
        kind = installer_type(app)
        low = args.lower()
        if kind == "msi" and "/q" not in low:
            args += " " + SILENT_ARGS["msi"]      # progress bar only, no questions
        elif kind == "inno" and "silent" not in low:
            args = (args + " " + SILENT_ARGS["inno"]).strip()
        elif kind == "nsis" and "/s" not in low.split():
            args = (args + " /S").strip()
    return exe, args


def _steam_uninstall(app, sid, log):
    """Steam games uninstall inside Steam: ask Steam, then wait until Steam really
    removed the game (its appmanifest goes away) instead of trusting steam.exe,
    which hands the request to the running Steam and exits at once."""
    if steam_game_installed(sid, app.location) is False:
        log("Steam no longer has this game installed, nothing to uninstall.")
        return 0
    log("Asking Steam to uninstall the game. Confirm it in Steam's window (Steam may need a moment to start).")
    try:
        os.startfile(f"steam://uninstall/{sid}")
    except OSError as ex:
        log(f"Could not reach Steam: {ex}")
        return None
    t0 = time.monotonic()
    told = 0
    while time.monotonic() - t0 < 900:
        time.sleep(2)
        if steam_game_installed(sid, app.location) is False:
            log("Steam removed the game.")
            return 0
        if time.monotonic() - t0 > told + 60:
            told += 60
            log(f"Still waiting for Steam ({told // 60} min). Confirm the uninstall in Steam, or close this to stop waiting.")
    log("Steam did not remove the game within 15 minutes (cancelled?).")
    return 1


def run_uninstaller(app: App, quiet: bool, log=print):
    """Start the app's own uninstaller and wait for it. Returns exit code
    (None if it could not be started). Elevation prompts (UAC) are handled
    by Windows because ShellExecuteEx is used."""
    if app.store:
        return remove_store_app(app, log)
    exe, args = uninstall_command(app, quiet)
    log(f'Running: "{exe}" {args}')
    if demo_mode():
        from . import demo
        return demo.run_uninstaller(app, log)
    sid = steam_app_id(app)
    if sid:
        return _steam_uninstall(app, sid, log)
    handle, err = _shell_execute(exe, args)
    if err:
        log(f"Could not start the uninstaller (Windows error {err}).")
        return None
    if not handle:
        log("Uninstaller started (no process handle, cannot wait).")
        return 0
    k32 = ctypes.windll.kernel32
    k32.GetProcessId.argtypes = [wintypes.HANDLE]
    root = k32.GetProcessId(handle)
    # Inno Setup, NSIS and others copy themselves to %TEMP% and run that copy
    # (_iu14D2N.tmp, Au_.exe…) while the first process exits at once.
    # Follow the whole process tree until every part has finished.
    known = {root}
    names = {}
    told = set()
    t0 = time.monotonic()
    root_done = False
    while time.monotonic() - t0 < 3600:
        if not root_done and k32.WaitForSingleObject(handle, 500) == 0:
            root_done = True
        table = _process_table()
        for pid, (ppid, name) in table.items():
            if ppid in known and pid not in known:
                known.add(pid)
                names[pid] = name
        alive = [p for p in known if p != root and p in table]
        for p in alive:
            if p not in told:
                told.add(p)
                log(f"Uninstaller continues in {names.get(p, '?')} (waiting for it to finish)")
        if root_done and not alive:
            break
        if root_done:
            time.sleep(0.5)
    return _exit_code(handle)


def run_elevated(exe: str, args: str = "", timeout=600):
    """Run one Windows tool with a UAC prompt, hidden, and wait. Returns the
    exit code, or None when the prompt was cancelled or it could not start."""
    if demo_mode():
        return 0
    handle, _ = _shell_execute(exe, args, verb="runas", show=0)
    if not handle:
        return None
    ctypes.windll.kernel32.WaitForSingleObject(handle, int(timeout * 1000))
    return _exit_code(handle)


if IS_WIN:
    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]


def _process_table():
    """{pid: (parent pid, exe name)} for every running process."""
    out = {}
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == wintypes.HANDLE(-1).value:
        return out
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    ok = k32.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile)
        ok = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def open_in_explorer(path: str, select=True):
    if not IS_WIN:
        return
    if select and os.path.exists(path):
        subprocess.Popen([system_tool("explorer.exe"), "/select,", os.path.normpath(path)])
    elif os.path.isdir(path):
        os.startfile(path)


def create_restore_point(log=print, description="ZeroSpace: before uninstall", kind="APPLICATION_UNINSTALL",
                         allow_multiple=True) -> bool:
    from . import restorepoints
    return restorepoints.create(description, kind, allow_multiple, log)


