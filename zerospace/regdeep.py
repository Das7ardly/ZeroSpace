"""Deep registry search for one app's traces. Qt-free, read-only.

Two passes:
  1. Known places where Windows and installers keep per-app data
     (services, event log sources, COM classes, App Paths, MSI product records,
     RAS tracing keys, firewall rules, MuiCache, compatibility store, SharedDLLs,
     notification settings, Installer\\Folders…).
  2. A full walk of HKCU\\Software and HKLM\\SOFTWARE (both views) looking for
     keys named after the app and values that point into its folder.

A hit is a whole key when the key itself is the app's (named after it, or its
COM/service/App Paths entry), otherwise a single value (kind "regvalue").
"""
import os
import re
import time

from .leftovers import Leftover, SAFE, LIKELY, REVIEW, norm, name_variants, clean_publisher, SHARED_PUBLISHERS, COMMON_WORDS, GENERIC_NAMES
from . import winsafe
from .paths import IS_WIN, demo_mode

if IS_WIN:
    import winreg
    HIVES = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}
    V64 = winreg.KEY_WOW64_64KEY

# Never walk into these: huge and never app-owned in a way we should touch.
SKIP_WALK = [s.lower() for s in (
    r"HKLM\SOFTWARE\Classes", r"HKCU\Software\Classes", r"HKLM\SOFTWARE\WOW6432Node\Classes",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModel",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\AppModel",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WINEVT",
    r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Perflib",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\SideBySide",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\UserData",   # handled in pass 1
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",              # handled in pass 1
    r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall",
    r"HKLM\SOFTWARE\Microsoft\Tracing",                                       # handled in pass 1
)]


# Program files every other installer ships too: never evidence on their own.
GENERIC_EXE = re.compile(r"(?i)^(unins\d*|uninst(all)?\w*|setup|install(er)?|update(r)?|vc_?redist.*|vcredist.*|dxsetup|"
                         r"crashpad_handler|crashreporter|qtwebengineprocess|elevate|helper|launcher|7z|7za|"
                         r"ffmpeg|ffprobe|python|pythonw|node|java|javaw|cefsharp\.browsersubprocess|"
                         r"msedgewebview2|notification_helper|unitycrashhandler\d*)\.(exe|dll|sys)$")


class Needles:
    """What identifies an app in the registry."""

    def __init__(self, app, other_apps):
        self.name = app.name
        self.variants = [v for v in name_variants(app.name, app.publisher) if len(v) >= 4]
        pub = clean_publisher(app.publisher)
        self.pub = norm(pub)
        first = norm(pub.split()[0]) if pub.split() else ""
        self.pub_words = {x for x in (self.pub, first) if len(x) >= 4 and pub.lower() not in SHARED_PUBLISHERS
                          and x not in {norm(s) for s in SHARED_PUBLISHERS}}
        others_pub = set()
        for o in other_apps:
            op = clean_publisher(o.publisher)
            others_pub.add(norm(op))
            if op.split():
                others_pub.add(norm(op.split()[0]))
        self.pub_shared = bool(self.pub_words & others_pub)
        loc = (app.location or "").rstrip("\\/")
        self.locs = [os.path.normcase(loc)] if len(loc) > 8 else []
        # also the 8.3-free "Program Files (x86)" twin and the uninstaller folder
        self.exes = sorted({e.lower() for e in getattr(app, "exes", []) if len(e) > 6 and not GENERIC_EXE.match(e)})
        self.exe_stems = {s for s in (norm(os.path.splitext(e)[0]) for e in self.exes)
                          if len(s) >= 5 and s not in COMMON_WORDS and s not in GENERIC_NAMES}
        # the app's own folder name ("kingstonssdmanager" for ...\Kingston_SSD_Manager)
        self.dirnames = {norm(os.path.basename(loc))} if loc else set()
        self.dirnames |= {v for v in self.variants if len(v) >= 6}
        # folder names that identify the app inside any path, even after the folder is gone
        self.seg_names = {d for d in self.dirnames if len(d) >= 6 and d not in COMMON_WORDS and d not in GENERIC_NAMES}

    def key_name_hit(self, key_name):
        n = norm(key_name)
        if not n:
            return ""
        if n in self.variants:
            return "named after the app"
        for v in self.variants:
            # substring hits only for long, distinctive names: "sparkdesktop" may sit
            # inside "sparkdesktopupdater", but a short word sits inside everything
            if len(v) >= 8 and v not in COMMON_WORDS and v in n:
                return "named after the app"
        for s in self.exe_stems:
            if n == s or (n.startswith(s) and len(s) >= 6):
                return "named after the app's program file"
        return ""

    def name_hit_value(self, name):
        """Value NAMES in Windows' per-app lists: 'Spark Desktop', 'com.readdle.SparkDesktop',
        'SparkDesktop.mailto_mailto'."""
        n = norm(name)
        if not n:
            return ""
        if n in self.variants or norm(str(name).split(".")[0]) in self.variants:
            return "named after the app"
        if any(len(v) >= 8 and v not in COMMON_WORDS and v in n for v in self.variants):
            return "named after the app"
        return ""

    def class_name_hit(self, key_name):
        """ProgIDs / protocols: 'discord', 'SparkDesktop.mailto', 'PowerToys.ImageResizer'."""
        first = norm(key_name.split(".")[0])
        if norm(key_name) in self.variants or (len(first) >= 5 and first in self.variants):
            return "named after the app"
        if any(len(v) >= 8 and v not in COMMON_WORDS and norm(key_name).startswith(v) for v in self.variants):
            return "named after the app"
        return ""

    def path_segment_hit(self, t):
        """A folder named exactly after the app inside a path ('...\\Kingston_SSD_Manager\\KSM.exe'),
        or a program file whose name carries the app's full name ('PowerToys Installer.exe')."""
        if not self.seg_names or "\\" not in t:
            return ""
        for m in re.finditer(r"(?:[a-z]:|\\\\[^\\]+)\\[^\"*?<>|\r\n]+", t):
            parts = m.group(0).rstrip("\\ ").split("\\")
            for i, seg in enumerate(parts[1:], 1):
                last = i == len(parts) - 1
                stem, ext = os.path.splitext(seg)
                if not last or not ext:
                    if norm(seg) in self.seg_names:
                        return seg
                elif ext in (".exe", ".dll", ".lnk") and any(len(v) >= 8 and v in norm(stem) for v in self.seg_names):
                    return seg
        return ""

    def data_hit(self, text, segments=True):
        if not text or len(text) < 6:
            return ""
        t = os.path.normcase(_expand_known_folders(str(text)))
        for loc in self.locs:
            if loc in t:
                return loc
        for e in self.exes:
            i = t.find("\\" + e)
            while i >= 0:
                # only when the folder holding the file is the app's folder:
                # "...\\Kingston_SSD_Manager\\KSM.exe", not "...\\OtherApp\\KSM.exe"
                parent = t[:i].rsplit("\\", 1)[-1]
                if norm(parent) in self.dirnames:
                    return e
                i = t.find("\\" + e, i + 1)
        return self.path_segment_hit(t) if segments else ""


KNOWN_FOLDERS = {
    "{6d809377-6af0-444b-8957-a3773f02200e}": "ProgramW6432",      # Program Files
    "{7c5a40ef-a0fb-4bfc-874a-c0f2e0b9fa8e}": "ProgramFiles(x86)",
    "{905e63b6-c1bf-494e-b29c-65b732d3d21a}": "ProgramFiles",
    "{f1b32785-6fba-4fcf-9d55-7b8e7f157091}": "LOCALAPPDATA",
    "{3eb685db-65f9-4cf6-a03a-e3ef65729f3d}": "APPDATA",
    "{62ab5d82-fdc1-4dc3-a9dd-070d1d495d97}": "ProgramData",
    "{f38bf404-1d43-42f2-9305-67de0b28fc23}": "SystemRoot",
}


def _expand_known_folders(text):
    """Taskbar/usage records write '{6D809377-…}\\App\\app.exe' instead of the real path."""
    if "{" not in text:
        return text
    low = text.lower()
    for guid, env in KNOWN_FOLDERS.items():
        i = low.find(guid)
        if i >= 0:
            base = os.environ.get(env) or os.environ.get("ProgramFiles", "")
            text = text[:i] + base + text[i + len(guid):]
            low = text.lower()
    return text


def _open(full):
    tag, _, sub = full.partition("\\")
    try:
        return winreg.OpenKey(HIVES[tag], sub, 0, winreg.KEY_READ | V64)
    except (OSError, KeyError, ValueError):      # ValueError: key names with NUL characters
        return None


def _subkeys(k):
    i = 0
    while True:
        try:
            yield winreg.EnumKey(k, i)
        except OSError:
            return
        i += 1


def _values(k):
    i = 0
    while True:
        try:
            yield winreg.EnumValue(k, i)
        except OSError:
            return
        i += 1


def _default(full):
    k = _open(full)
    if not k:
        return ""
    with k:
        try:
            return str(winreg.QueryValueEx(k, "")[0])
        except OSError:
            return ""


def _missing(text):
    m = re.search(r"(?i)([a-z]:\\[^\"*?<>|]+?\.(exe|dll|sys|ax|ocx|cpl))", str(text))
    return bool(m) and not os.path.exists(os.path.expandvars(m.group(1)))


class Collector:
    def __init__(self, still_installed):
        self.out = []
        self.keys = set()
        self.vals = set()
        self.still = still_installed
        self.clsids = set()       # COM classes of this app (Explorer handlers point at them)
        self.msi_packed = set()   # MSI product codes (packed) of this app
        self.progids = set()      # its file types / protocols

    def covered(self, full):
        f = full.lower()
        return any(f == k or f.startswith(k + "\\") for k in self.keys)

    def key(self, full, why, conf=SAFE):
        """Adds the key unless winsafe refuses it. Returns True when added (or already covered)."""
        if self.covered(full):
            return True
        if winsafe.reg_key_refusal(full):
            return False
        self.keys.add(full.lower())
        if self.still and conf == SAFE:
            conf = LIKELY
        self.out.append(Leftover("registry", full, why, conf, 0, conf != REVIEW))
        return True

    def value(self, full, name, data, why, conf=SAFE):
        if self.covered(full) or (full.lower(), name) in self.vals or winsafe.reg_value_refusal(full, name):
            return
        self.vals.add((full.lower(), name))
        if self.still and conf == SAFE:
            conf = LIKELY
        shown = name if name else "(default)"
        self.out.append(Leftover("regvalue", f"{full}  ::  {shown}", why, conf, 0, conf != REVIEW,
                                 data={"key": full, "name": name, "preview": str(data)[:200]}))

    def service(self, name, why, conf=SAFE):
        full = rf"HKLM\SYSTEM\CurrentControlSet\Services\{name}"
        if self.covered(full) or winsafe.service_refusal(name):
            return
        self.keys.add(full.lower())
        if self.still and conf == SAFE:
            conf = LIKELY
        self.out.append(Leftover("service", f"Service: {name}", why, conf, 0, conf != REVIEW,
                                 data={"service": name, "key": full}))


# ---------------------------------------------------------------- pass 1
def _known_places(nd, col, progress):
    step = progress or (lambda t: None)

    step("Services and drivers…")
    root = r"HKLM\SYSTEM\CurrentControlSet\Services"
    k = _open(root)
    if k:
        with k:
            for sk in list(_subkeys(k)):
                full = f"{root}\\{sk}"
                img = ""
                kk = _open(full)
                if kk:
                    with kk:
                        try:
                            img = str(winreg.QueryValueEx(kk, "ImagePath")[0])
                        except OSError:
                            img = ""
                hit_path = nd.data_hit(img)
                hit_name = nd.key_name_hit(sk)
                if hit_path or (hit_name and img):
                    gone = _missing(img)
                    col.service(sk, f"Windows service of this app ({img[:90]})" +
                                (". Its program file is gone." if gone else "."), SAFE if (gone or hit_path) else LIKELY)
    for log in ("Application", "System"):
        base = rf"HKLM\SYSTEM\CurrentControlSet\Services\EventLog\{log}"
        k = _open(base)
        if k:
            with k:
                for sk in list(_subkeys(k)):
                    full = f"{base}\\{sk}"
                    msgfile = ""
                    kk = _open(full)
                    if kk:
                        with kk:
                            try:
                                msgfile = str(winreg.QueryValueEx(kk, "EventMessageFile")[0])
                            except OSError:
                                pass
                    if nd.key_name_hit(sk) or nd.data_hit(msgfile):
                        col.key(full, f"Event log source of this app ({log}).")

    step("Firewall rules…")
    fw = r"HKLM\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
    k = _open(fw)
    if k:
        with k:
            for name, data, typ in _values(k):
                if nd.data_hit(data):
                    m = re.search(r"Name=([^|]*)", str(data))
                    col.value(fw, name, data, f"Firewall rule for this app: {m.group(1) if m else name}.")

    step("Tracing keys…")
    for base in (r"HKLM\SOFTWARE\Microsoft\Tracing", r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Tracing"):
        k = _open(base)
        if k:
            with k:
                for sk in list(_subkeys(k)):
                    stem = re.sub(r"(?i)_(rasapi32|rasmancs|rastls|raschap)$", "", sk)
                    if stem != sk and nd.key_name_hit(stem):
                        col.key(f"{base}\\{sk}", "Network tracing key Windows made for this app's program.")

    step("App Paths…")
    for base in (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                 r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths",
                 r"HKCU\Software\Microsoft\Windows\CurrentVersion\App Paths"):
        k = _open(base)
        if k:
            with k:
                for sk in list(_subkeys(k)):
                    d = _default(f"{base}\\{sk}")
                    if nd.data_hit(d) or sk.lower() in nd.exes:
                        col.key(f"{base}\\{sk}", "Lets Windows start the app by name (App Paths).")

    step("COM classes…")
    for base in (r"HKLM\SOFTWARE\Classes\CLSID", r"HKLM\SOFTWARE\Classes\WOW6432Node\CLSID",
                 r"HKCU\Software\Classes\CLSID"):
        k = _open(base)
        if not k or not (nd.locs or nd.exes or nd.seg_names):
            continue
        with k:
            for sk in list(_subkeys(k)):
                for server in ("InprocServer32", "LocalServer32"):
                    d = _default(f"{base}\\{sk}\\{server}")
                    if d and nd.data_hit(d):
                        if col.key(f"{base}\\{sk}", f"COM component of this app ({os.path.basename(d.strip(chr(34)))})."):
                            col.clsids.add(sk.lower())
                        break

    step("File types and shell menus…")
    for base in (r"HKCU\Software\Classes", r"HKLM\SOFTWARE\Classes"):
        k = _open(base)
        if not k:
            continue
        with k:
            for sk in list(_subkeys(k)):
                if sk.startswith((".", "{")) or sk in ("CLSID", "WOW6432Node", "Installer", "Interface", "TypeLib"):
                    continue
                cmd = _default(f"{base}\\{sk}\\shell\\open\\command")
                if (cmd and nd.data_hit(cmd)) or nd.class_name_hit(sk):
                    if col.key(f"{base}\\{sk}", "File type / protocol registered by this app.",
                               SAFE if cmd and nd.data_hit(cmd) else LIKELY):
                        col.progids.add(sk.lower())
        app_base = f"{base}\\Applications"
        k = _open(app_base)
        if k:
            with k:
                for sk in list(_subkeys(k)):
                    if sk.lower() in nd.exes:
                        col.key(f"{app_base}\\{sk}", "“Open with” entry for this app's program.")

    step("Windows Installer records…")
    prod = r"HKLM\SOFTWARE\Classes\Installer\Products"
    k = _open(prod)
    if k:
        with k:
            for sk in list(_subkeys(k)):
                kk = _open(f"{prod}\\{sk}")
                if not kk:
                    continue
                with kk:
                    try:
                        pname = str(winreg.QueryValueEx(kk, "ProductName")[0])
                    except OSError:
                        continue
                if norm(pname) in nd.variants or norm(pname) == norm(nd.name):
                    if not col.still:
                        if col.key(f"{prod}\\{sk}", f"Windows Installer (MSI) record of “{pname}”."):
                            col.msi_packed.add(sk.upper())
    ud = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\UserData"
    k = _open(ud)
    if k:
        with k:
            for sid in list(_subkeys(k)):
                pbase = f"{ud}\\{sid}\\Products"
                pk = _open(pbase)
                if not pk:
                    continue
                with pk:
                    for sk in list(_subkeys(pk)):
                        ip = _open(f"{pbase}\\{sk}\\InstallProperties")
                        if not ip:
                            continue
                        with ip:
                            try:
                                dn = str(winreg.QueryValueEx(ip, "DisplayName")[0])
                            except OSError:
                                continue
                        if (norm(dn) in nd.variants or norm(dn) == norm(nd.name)) and not col.still:
                            col.key(f"{pbase}\\{sk}", f"Windows Installer (MSI) data of “{dn}”.")
    fld = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\Folders"
    k = _open(fld)
    if k:
        with k:
            for name, data, typ in _values(k):
                if nd.data_hit(name):
                    col.value(fld, name, "", "Windows Installer still lists this app's folder.")

    _msi_more(nd, col)
    _shell_integration(nd, col, step)

    step("Uninstall entries…")
    for base in (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                 r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
                 r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall"):
        k = _open(base)
        if not k:
            continue
        with k:
            for sk in list(_subkeys(k)):
                kk = _open(f"{base}\\{sk}")
                if not kk:
                    continue
                with kk:
                    vals = {}
                    for vn in ("DisplayName", "InstallLocation", "UninstallString", "DisplayIcon"):
                        try:
                            vals[vn] = str(winreg.QueryValueEx(kk, vn)[0])
                        except OSError:
                            vals[vn] = ""
                dn = vals["DisplayName"]
                own = norm(dn) == norm(nd.name) or any(nd.data_hit(vals[x]) for x in
                                                      ("InstallLocation", "UninstallString", "DisplayIcon"))
                if own and not col.still:
                    col.key(f"{base}\\{sk}", f"Apps & features entry “{dn or sk}” left behind.")

    step("Usage and compatibility records…")
    lists = [
        (r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache", "Program name cache (MuiCache)."),
        (r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store",
         "Program Compatibility Assistant record."),
        (r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", "Compatibility setting."),
        (r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", "Compatibility setting."),
        (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\SharedDLLs", "Shared file counter (SharedDLLs)."),
        (r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\SharedDLLs", "Shared file counter (SharedDLLs)."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppSwitched", "Taskbar usage record."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\ShowJumpView", "Taskbar usage record."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppLaunch", "Taskbar usage record."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppBadgeUpdated", "Taskbar badge record."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Search\JumplistData", "Jump list record."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\ApplicationAssociationToasts", "“New app can open this” record."),
        (r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run", "Startup on/off switch."),
        (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run", "Startup on/off switch."),
        (r"HKCU\Software\Microsoft\DirectInput", None),
        (r"HKCU\System\GameConfigStore\Children", None),
    ]
    for base, why in lists:
        k = _open(base)
        if not k:
            continue
        with k:
            if why is None:          # keys whose values point at the exe
                for sk in list(_subkeys(k)):
                    kk = _open(f"{base}\\{sk}")
                    if not kk:
                        continue
                    with kk:
                        for name, data, typ in _values(kk):
                            if isinstance(data, str) and nd.data_hit(data) or nd.key_name_hit(sk):
                                col.key(f"{base}\\{sk}", "Game/input settings of this app's program.")
                                break
                continue
            by_name = any(x in base for x in ("FeatureUsage", "JumplistData", "ApplicationAssociationToasts"))
            for name, data, typ in _values(k):
                if nd.data_hit(name) or (isinstance(data, str) and nd.data_hit(data)) or \
                        (base.endswith("StartupApproved\\Run") and nd.key_name_hit(name)) or \
                        (by_name and nd.name_hit_value(name)):
                    col.value(base, name, data if isinstance(data, str) else "", why)

    step("Notification settings…")
    nbase = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
    k = _open(nbase)
    if k:
        with k:
            for sk in list(_subkeys(k)):
                if nd.key_name_hit(sk.split("!")[-1]) or nd.key_name_hit(sk.split(".")[-1]):
                    col.key(f"{nbase}\\{sk}", "Notification settings of this app.")


def _msi_more(nd, col):
    """Features / UpgradeCodes records of the app's MSI product (same packed code)."""
    if not col.msi_packed or col.still:
        return
    for base in (r"HKLM\SOFTWARE\Classes\Installer\Features", r"HKCU\Software\Microsoft\Installer\Features"):
        for pk in col.msi_packed:
            k = _open(f"{base}\\{pk}")
            if k:
                k.Close()
                col.key(f"{base}\\{pk}", "Windows Installer (MSI) feature list of this app.")
    for base in (r"HKLM\SOFTWARE\Classes\Installer\UpgradeCodes", r"HKCU\Software\Microsoft\Installer\UpgradeCodes"):
        k = _open(base)
        if not k:
            continue
        with k:
            for sk in list(_subkeys(k)):
                kk = _open(f"{base}\\{sk}")
                if not kk:
                    continue
                with kk:
                    names = [n.upper() for n, d, t in _values(kk)]
                if names and all(n in col.msi_packed for n in names):
                    col.key(f"{base}\\{sk}", "Windows Installer (MSI) upgrade record of this app.")


SHELL_CLASSES = ("*", "Directory", r"Directory\Background", "Folder", "Drive", "AllFilesystemObjects",
                 "DesktopBackground", "lnkfile")
HANDLER_TYPES = ("ContextMenuHandlers", "DragDropHandlers", "PropertySheetHandlers", "CopyHookHandlers")


def _shell_integration(nd, col, step):
    """Explorer right-click menus, drag-drop and overlay icons the app registered,
    plus its file types' Open with entries. Like Revo's Advanced mode."""
    step("Explorer menus and icons…")
    for base in (r"HKCU\Software\Classes", r"HKLM\SOFTWARE\Classes"):
        for cls in SHELL_CLASSES:
            for ht in HANDLER_TYPES:
                hb = f"{base}\\{cls}\\shellex\\{ht}"
                k = _open(hb)
                if not k:
                    continue
                with k:
                    for sk in list(_subkeys(k)):
                        target = sk if sk.startswith("{") else _default(f"{hb}\\{sk}")
                        if nd.key_name_hit(sk) or target.lower() in col.clsids:
                            col.key(f"{hb}\\{sk}", "Explorer right-click / drag-drop extension of this app.")
            vb = f"{base}\\{cls}\\shell"
            k = _open(vb)
            if k:
                with k:
                    for sk in list(_subkeys(k)):
                        cmd = _default(f"{vb}\\{sk}\\command")
                        if cmd and nd.data_hit(cmd):
                            col.key(f"{vb}\\{sk}", "Right-click menu command of this app.")
    for base in (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\ShellIconOverlayIdentifiers",
                 r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Explorer\ShellIconOverlayIdentifiers"):
        k = _open(base)
        if k:
            with k:
                for sk in list(_subkeys(k)):
                    target = _default(f"{base}\\{sk}").lower()
                    if nd.key_name_hit(sk.strip()) or target in col.clsids:
                        col.key(f"{base}\\{sk}", "Explorer overlay icon of this app.")
    for base in (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved",
                 r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved"):
        k = _open(base)
        if k and col.clsids:
            with k:
                for name, data, typ in _values(k):
                    if name.lower() in col.clsids:
                        col.value(base, name, data if isinstance(data, str) else "", "Approved Explorer extension of this app.")
        elif k:
            k.Close()
    if col.progids:
        step("Open with entries…")
        for base in (r"HKCU\Software\Classes", r"HKLM\SOFTWARE\Classes"):
            k = _open(base)
            if not k:
                continue
            with k:
                exts = [sk for sk in _subkeys(k) if sk.startswith(".")]
            for ext in exts:
                ob = f"{base}\\{ext}\\OpenWithProgids"
                kk = _open(ob)
                if not kk:
                    continue
                with kk:
                    for name, data, typ in _values(kk):
                        if name.lower() in col.progids:
                            col.value(ob, name, "", f"“Open with” entry for {ext} files.")


# ---------------------------------------------------------------- pass 2
def _walk(nd, col, root, deadline, progress, counter):
    """Depth-first walk that opens each key relative to its parent handle (much
    faster than opening full paths). Returns False when the time limit hit."""
    top = _open(root)
    if not top:
        return True
    vendor_roots = (r"hkcu\software", r"hklm\software", r"hklm\software\wow6432node")

    def visit(handle, full, depth):
        counter[0] += 1
        if counter[0] % 5000 == 0:
            if progress:
                progress(f"Searching the registry… {counter[0]:,} keys".replace(",", " "))
            if time.monotonic() > deadline:
                return False
        for name, data, typ in _values(handle):
            if typ in (winreg.REG_SZ, winreg.REG_EXPAND_SZ, winreg.REG_MULTI_SZ):
                text = "\n".join(data) if isinstance(data, list) else data
                if nd.data_hit(text, False) or nd.data_hit(name, False):
                    col.value(full, name, text, "Points into this app's folder.", SAFE)
                elif nd.data_hit(text) or nd.data_hit(name):
                    col.value(full, name, text, "Points to a folder named after this app.", REVIEW)
        if depth > 14:
            return True
        low = full.lower()
        for sk in list(_subkeys(handle)):
            child = f"{full}\\{sk}"
            clow = child.lower()
            if any(clow == x or clow.startswith(x + "\\") for x in SKIP_WALK) or col.covered(child):
                continue
            hit = nd.key_name_hit(sk)
            if hit:
                parent_is_vendor = norm(full.rsplit("\\", 1)[-1]) in nd.pub_words or low in vendor_roots
                col.key(child, f"Settings key {hit}.", SAFE if parent_is_vendor else LIKELY)
                continue
            if norm(sk) in nd.pub_words and low in vendor_roots and not nd.pub_shared:
                col.key(child, "Publisher key, no other app from this publisher is installed.", LIKELY)
                continue
            try:
                h = winreg.OpenKey(handle, sk, 0, winreg.KEY_READ | V64)
            except (OSError, ValueError):
                continue
            with h:
                if norm(sk) in nd.pub_words and low in vendor_roots:
                    for kid in list(_subkeys(h)):
                        if nd.key_name_hit(kid):
                            col.key(f"{child}\\{kid}", "Settings key named after the app.", SAFE)
                if not visit(h, child, depth + 1):
                    return False
        return True

    with top:
        return visit(top, root, 0)


def scan(app, other_apps, still_installed, progress=None, deep=True, time_limit=120):
    if demo_mode() or not IS_WIN:
        from . import demo
        return demo.deep_registry(app) if demo_mode() else []
    nd = Needles(app, other_apps)
    col = Collector(still_installed)
    _known_places(nd, col, progress)
    if deep:
        deadline = time.monotonic() + time_limit
        counter = [0]
        for root in (r"HKCU\Software", r"HKLM\SOFTWARE"):      # HKLM\SOFTWARE includes WOW6432Node
            if progress:
                progress(f"Searching {root}…")
            if not _walk(nd, col, root, deadline, progress, counter):
                col.out.append(Leftover("note", "Registry search stopped at the time limit",
                                        "Some keys were not checked.", REVIEW))
                break
    return winsafe.keep_safe([x for x in col.out if x.kind != "note"])
