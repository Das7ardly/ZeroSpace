"""Fake data for running the UI off Windows (development and screenshots).
Builds a small fake drive with sparse files, so sizes look real but use no disk."""
import os
import sys
import time

from .leftovers import Leftover, SAFE, LIKELY
from .paths import data_dir
from .quickwins import Win

GB = 1000 ** 3
MB = 1000 ** 2
_removed = set()

APPS = [
    # name, publisher, version, size, installed days ago, last used days ago, startup
    ("Adobe Premiere Pro 2025", "Adobe Inc.", "25.5.0", 9.8 * GB, 580, 2, True),
    ("Docker Desktop", "Docker Inc.", "4.38.0", 4.6 * GB, 760, 220, True),
    ("Steam", "Valve Corporation", "2.10.91", 18.4 * GB, 1380, 12, True),
    ("DaVinci Resolve 19", "Blackmagic Design", "19.1.2", 6.8 * GB, 480, 27, False),
    ("Microsoft 365 - en-us", "Microsoft Corporation", "16.0.18129", 4.2 * GB, 980, 0, False),
    ("NVIDIA App", "NVIDIA Corporation", "11.0.1", 2.1 * GB, 12, 0, True),
    ("Avast Free Antivirus", "Avast Software", "25.1", 1.3 * GB, 268, 0, True),
    ("Spotify", "Spotify AB", "1.2.48", 0.96 * GB, 1280, 0, True),
    ("Discord", "Discord Inc.", "1.0.9168", 0.61 * GB, 1200, 0, True),
    ("Zoom Workplace (64-bit)", "Zoom Communications, Inc.", "6.2.5", 0.42 * GB, 1670, 330, True),
    ("CCleaner", "Piriform Software Ltd", "6.29", 0.32 * GB, 1170, 400, True),
    ("MKVToolNix 88.0 (64-bit)", "Moritz Bunkus", "88.0", 0.11 * GB, 42, 1, False),
    ("VLC media player", "VideoLAN", "3.0.21", 0.18 * GB, 1430, 4, False),
    ("WinRAR 7.01 (64-bit)", "win.rar GmbH", "7.01", 8 * MB, 1610, 21, False),
    ("7-Zip 24.08 (x64)", "Igor Pavlov", "24.08", 5 * MB, 300, 3, False),
    ("Python 3.12.7 (64-bit)", "Python Software Foundation", "3.12.7", 0.21 * GB, 340, 0, False),
]


def root():
    return str(data_dir() / "demo-drive")


def env():
    r = root()
    return {
        "APPDATA": os.path.join(r, "Users", "Kikka", "AppData", "Roaming"),
        "LOCALAPPDATA": os.path.join(r, "Users", "Kikka", "AppData", "Local"),
        "PROGRAMDATA": os.path.join(r, "ProgramData"),
        "ProgramFiles": os.path.join(r, "Program Files"),
        "ProgramFiles(x86)": os.path.join(r, "Program Files (x86)"),
        "USERPROFILE": os.path.join(r, "Users", "Kikka"),
    }


def _set_sparse(f):
    """Windows: mark the file sparse BEFORE growing it, otherwise NTFS really
    reserves the space (the demo drive would take ~290 GB)."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    handle = msvcrt.get_osfhandle(f.fileno())
    ret = wintypes.DWORD()
    ok = ctypes.windll.kernel32.DeviceIoControl(wintypes.HANDLE(handle), 0x000900C4, None, 0, None, 0,
                                                ctypes.byref(ret), None)   # FSCTL_SET_SPARSE
    return bool(ok)


def _sparse(path, size, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, "wb") as f:
            if sys.platform == "win32" and not _set_sparse(f):
                size = min(size, 64 * 1024)          # can't be sparse: keep it tiny
            # not truncate(): on Windows the C runtime fills the gap with real zeros,
            # so a "sparse" file takes its full size (the demo drive ate ~290 GB)
            if size > 0:
                f.seek(int(size) - 1)
                f.write(b"\0")
    if mtime:
        os.utime(path, (mtime, mtime))


def build():
    """Create the fake drive once."""
    r = root()
    marker = os.path.join(r, ".built-v3")
    if os.path.exists(marker):
        return r
    now = time.time()
    e = env()
    for name, pub, ver, size, inst, used, _ in APPS:
        loc = _loc(name, pub)
        _sparse(os.path.join(loc, "app.exe"), size * 0.6, now - inst * 86400)
        _sparse(os.path.join(loc, "data", "resources.pak"), size * 0.4, now - used * 86400)
    _sparse(os.path.join(e["LOCALAPPDATA"], "Adobe", "Premiere Pro", "Media Cache", "cache.cfa"), 2.9 * GB, now - 3 * 86400)
    _sparse(os.path.join(e["APPDATA"], "Adobe", "Premiere Pro", "25.0", "prefs.xml"), 1.4 * GB, now - 3 * 86400)
    _sparse(os.path.join(e["USERPROFILE"], "Documents", "Adobe", "Premiere Pro", "25.0", "My project.prproj"), 3.1 * GB)
    _sparse(os.path.join(e["LOCALAPPDATA"], "Docker", "wsl", "disk", "docker_data.vhdx"), 12.2 * GB, now - 220 * 86400)
    _sparse(os.path.join(e["APPDATA"], "Docker", "settings.json"), 40 * MB, now - 220 * 86400)
    _sparse(os.path.join(e["APPDATA"], "Docker Desktop", "logs.txt"), 90 * MB, now - 220 * 86400)
    _sparse(os.path.join(e["PROGRAMDATA"], "DockerDesktop", "service.txt"), 12 * MB, now - 220 * 86400)
    _sparse(os.path.join(e["APPDATA"], "Spotify", "Data", "cache.bin"), 3.1 * GB)
    _sparse(os.path.join(e["APPDATA"], "discord", "Cache", "data_1"), 2.2 * GB)
    _sparse(os.path.join(e["APPDATA"], "Zoom", "data", "zoom.db"), 180 * MB, now - 330 * 86400)
    _sparse(os.path.join(e["PROGRAMDATA"], "Origin", "LocalContent", "x.dat"), 2.1 * GB, now - 900 * 86400)
    dl = os.path.join(e["USERPROFILE"], "Downloads")
    for i, (n, s) in enumerate([("Torrents/Show.S01.1080p.mkv", 21.9 * GB), ("old-installers/setup1.exe", 6.6 * GB),
                                ("old-installers/office.iso", 12 * GB), ("archives/backup.zip", 13.4 * GB),
                                ("misc/file.bin", 8.5 * GB)]):
        _sparse(os.path.join(dl, *n.split("/")), s, now - (10 + i * 40) * 86400)
    vid = os.path.join(e["USERPROFILE"], "Videos")
    for i, (n, s) in enumerate([("Captures/capture-01.mp4", 12.7 * GB), ("Captures/capture-02.mp4", 10 * GB),
                                ("ZeroCut exports/movie.cut.mkv", 17.3 * GB), ("Old projects/2023/render.mov", 8.2 * GB)]):
        _sparse(os.path.join(vid, *n.split("/")), s, now - (1 + i * 200) * 86400)
    _sparse(os.path.join(e["USERPROFILE"], "Pictures", "Phone", "photos.zip"), 11 * GB, now - 6 * 86400)
    for i in range(40):
        _sparse(os.path.join(e["USERPROFILE"], "Pictures", "Phone", f"IMG_{1000 + i}.jpg"), 4.2 * MB, now - i * 86400)
    _sparse(os.path.join(r, "Games", "Cyberpunk 2077", "archive", "pc", "content", "basegame_1.archive"), 38.6 * GB, now - 335 * 86400)
    _sparse(os.path.join(r, "Windows", "WinSxS", "pkg.cab"), 9.2 * GB, now - 4 * 86400)
    _sparse(os.path.join(r, "Windows", "Installer", "msi1.msi"), 7.4 * GB, now - 4 * 86400)
    _sparse(os.path.join(r, "Windows", "System32", "kernel.dll"), 6.1 * GB, now - 4 * 86400)
    _sparse(os.path.join(r, "pagefile.sys"), 16 * GB, now)
    _sparse(os.path.join(r, "hiberfil.sys"), 12.7 * GB, now)
    open(marker, "w").close()
    return r


def _loc(name, pub):
    e = env()
    folder = {"Adobe Premiere Pro 2025": os.path.join("Adobe", "Adobe Premiere Pro 2025"),
              "Steam": "Steam", "Microsoft 365 - en-us": "Microsoft Office"}.get(name, name.split(" (")[0])
    base = e["ProgramFiles(x86)"] if name == "Steam" else e["ProgramFiles"]
    return os.path.join(base, folder)


def apps():
    from .winapps import App
    build()
    now = time.time()
    out = []
    for name, pub, ver, size, inst, used, st in APPS:
        if name in _removed:
            continue
        loc = _loc(name, pub)
        a = App(key=f"HKLM\\SOFTWARE\\...\\Uninstall\\{name}", name=name, publisher=pub, version=ver,
                installed=now - inst * 86400, location=loc, uninstall=f'"{os.path.join(loc, "uninstall.exe")}"',
                quiet_uninstall=f'"{os.path.join(loc, "uninstall.exe")}" /S' if "Adobe" not in name else "",
                est_size=int(size * 0.3), last_used=now - used * 86400 if used < 999 else 0,
                bits="32-bit" if "(x86)" in loc else "64-bit",
                website=f"https://www.{pub.split()[0].lower().strip(',.')}.com/" if pub else "")
        if st:
            cmd = f'"{os.path.join(loc, "app.exe")}" --minimized'
            a.startup.append(("Run (you)", name.split()[0], cmd,
                              {"hive": "HKCU", "key": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
                               "name": name.split()[0], "value": cmd}))
        out.append(a)
    if "Grand Theft Auto IV" not in _removed:     # a Steam game whose files are gone: only its list entry is left
        out.append(App(key=r"HKLM32\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 12210",
                       name="Grand Theft Auto IV", publisher="Rockstar Games", version="",
                       installed=now - 900 * 86400, uninstall='"C:\\Program Files (x86)\\Steam\\steam.exe" steam://uninstall/12210',
                       est_size=0, bits="32-bit",
                       orphan="Steam no longer has this game installed. Only its entry in Windows' app list is left."))
    return out


def key_exists(app):
    return app.name not in _removed


def run_uninstaller(app, log):
    for msg in ("Uninstaller window opened", "Removing program files…", "Removing shortcuts…"):
        time.sleep(0.4)
        log(msg)
    _removed.add(app.name)
    # the fake uninstaller removes the exe but leaves the data folder, like real ones often do
    try:
        os.remove(os.path.join(app.location, "app.exe"))
    except OSError:
        pass
    return 0


def startup_entries():
    out = []
    for a in apps():
        out += a.startup
    return out


def scheduled_tasks():
    return [(r"\CCleaner Update", r"C:\Program Files\CCleaner\CCUpdate.exe", ""),
            (r"\OriginUpdate", r"C:\Program Files (x86)\Origin\OriginClientService.exe", "")]


def extra_orphans():
    """Fake registry/startup traces of removed apps (demo only)."""
    from .leftovers import REVIEW
    return [
        Leftover("startup", "Run (you): EADM", "Starts with Windows but runs a missing file: "
                 r"C:\Program Files\Electronic Arts\EA Desktop\EADesktop.exe", SAFE, 0, True,
                 data={"hive": "HKCU", "key": "x", "name": "EADM", "value": "x"}),
        Leftover("uninstall", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\AvidMC",
                 "“Avid Media Composer” is listed in Apps & features but its files and uninstaller are gone.",
                 SAFE, 0, True, owner="Avid Media Composer"),
        Leftover("registry", r"HKCU\Software\Avid", "Settings key, no installed app or publisher matches it.", REVIEW),
        Leftover("registry", r"HKCU\Software\Origin", "Settings key, no installed app or publisher matches it.", REVIEW),
    ]


def registry_leftovers(app):
    from .leftovers import SHARED_PUBLISHERS, REVIEW
    pub = app.publisher.split()[0]
    short = app.name.split(" (")[0]
    out = [Leftover("registry", f"HKCU\\Software\\{pub}\\{short}", "Settings key named after this app.", SAFE, 0, True)]
    if pub.lower() in SHARED_PUBLISHERS:
        out.append(Leftover("registry", f"HKLM\\SOFTWARE\\{pub}\\Common", f"Shared by other {pub} apps. Kept.", REVIEW, 0, False))
    else:
        out.append(Leftover("registry", f"HKLM\\SOFTWARE\\{pub}", f"Publisher key, no other {pub} app is installed.", LIKELY, 0, True))
    return out


def quick_wins():
    return [
        Win("installers", "Old installers in Downloads", ".exe and .msi files older than 30 days", int(18.6 * GB), 214, [], True, "#e3a33b"),
        Win("recycle", "Recycle Bin", "1 902 items", int(6.2 * GB), 1902, [], True, "#6c757d"),
        Win("temp", "Temp files", "Your temp folder, files older than 2 days", int(3.8 * GB), 48211, [], True, "#b0885a"),
        Win("dumps", "App crash dumps", "Memory dumps left by crashed apps", int(1.2 * GB), 14, [], True, "#e5534b"),
        Win("browser", "Browser caches", "Chrome, Edge, Brave, Vivaldi, Firefox. Skipped while the browser runs", int(4.4 * GB), 61022, [], False, "#45b3be"),
        Win("windows", "Windows' own temporary files", "Update downloads, Windows temp, system crash dumps. Windows' own Disk Cleanup handles these", int(5.1 * GB), 3120, [], False, "#5b8def", "windows"),
        Win("hiber", "Hibernation file", "Turning off Hibernate and Fast Startup frees it (powercfg /h off)", int(12.7 * GB), 1, [], False, "#a874e0", "hiber"),
    ]


def deep_registry(app):
    """Fake deep-search hits (demo only)."""
    from .leftovers import LIKELY
    short = app.name.split(" (")[0].replace(" ", "")
    exe = (app.exes[0] if app.exes else "app.exe")
    return [
        Leftover("service", f"Service: {short}Service", f"Windows service of this app (\"C:\\Program Files\\{short}\\{exe}\"). "
                 "Its program file is gone.", SAFE, 0, True, data={"service": f"{short}Service", "key": "x"}),
        Leftover("registry", f"HKLM\\SOFTWARE\\Microsoft\\Tracing\\{short}_RASAPI32",
                 "Network tracing key Windows made for this app's program.", SAFE, 0, True),
        Leftover("regvalue", f"HKCU\\Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\Shell\\MuiCache  ::  "
                 f"C:\\Program Files\\{short}\\{exe}.FriendlyAppName", "Program name cache (MuiCache).", SAFE, 0, True,
                 data={"key": "HKCU\\x", "name": "y"}),
        Leftover("regvalue", "HKLM\\SYSTEM\\CurrentControlSet\\Services\\SharedAccess\\Parameters\\FirewallPolicy\\FirewallRules  ::  "
                 "TCP Query User{1234}", f"Firewall rule for this app: {app.name}.", LIKELY, 0, True,
                 data={"key": "HKLM\\x", "name": "z"}),
    ]


def store_apps():
    from .winapps import App
    now = time.time()
    out = []
    for name, pub, size, days in (("Spotify Music", "SpotifyAB", 0.31 * GB, 400), ("Candy Crush Saga", "king.com", 0.29 * GB, 900),
                                  ("WhatsApp", "WhatsApp Inc.", 0.42 * GB, 60)):
        if name in _removed:
            continue
        out.append(App(key="store:" + name, name=name, publisher=pub, version="1.0", installed=now - days * 86400,
                       uninstall="Remove-AppxPackage", scope="Current user", store=True, package=name.replace(" ", ""),
                       est_size=int(size)))
    return out
