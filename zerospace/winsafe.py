"""winsafe: the last gate before anything is deleted. Qt-free, no app imports.

Every remover (folders, files, registry keys, registry values, services, tasks)
asks this module first. It answers with a reason to refuse, or "" when the item
may go. It does not trust the scanner: a scanner bug must never be able to
remove part of Windows.

Rules, in short:
  * Windows-owned registry trees (SYSTEM, Software\\Microsoft, Policies,
    PolicyManager, shell CLSIDs) are off limits, except one level below a short
    list of per-app containers (Uninstall\\X, App Paths\\X, Tracing\\X ...).
  * Services and event log sources are removable only when their program lives
    outside the Windows folder and is not svchost.
  * Registry values inside Windows trees only in known per-app lists
    (MuiCache, compatibility store, Run, StartupApproved, firewall rules ...).
  * Folders: never the Windows folder, user shell folders, drive roots,
    Windows-named folders under ProgramData / Public / AppData, system-attribute
    folders, or Explorer's own data (Recent, AutomaticDestinations ...).
  * Scheduled tasks under \\Microsoft\\ are never removed.
Shared between ZeroSpace and ZeroGuard; keep both copies identical.
"""
import os
import re
import sys

IS_WIN = sys.platform == "win32"
VERSION = 1

# ------------------------------------------------------------------ registry
_HIVE_ALIASES = {"HKEY_LOCAL_MACHINE": "HKLM", "HKEY_CURRENT_USER": "HKCU", "HKEY_CLASSES_ROOT": "HKCR",
                 "HKEY_USERS": "HKU", "HKLM32": "HKLM"}


def norm_key(path: str) -> str:
    """'HKEY_LOCAL_MACHINE\\Software\\X' / 'HKLM32\\Software\\X' -> 'hklm\\software\\...' (lower, no trailing \\)."""
    tag, _, rest = (path or "").strip().strip("\\").partition("\\")
    t = tag.upper()
    if t == "HKLM32":
        rest = re.sub(r"(?i)^software\\", r"SOFTWARE\\WOW6432Node\\", rest)
    t = _HIVE_ALIASES.get(t, t)
    if t == "HKCR":
        t, rest = "HKLM", "SOFTWARE\\Classes\\" + rest
    return (t + ("\\" + rest if rest else "")).lower().rstrip("\\")


def _sw_variants(*subpaths):
    """Each software-relative path under HKLM, HKLM WOW6432Node and HKCU."""
    out = []
    for s in subpaths:
        s = s.lower()
        out += [f"hklm\\software\\{s}", f"hklm\\software\\wow6432node\\{s}", f"hkcu\\software\\{s}"]
    return out


# Whole trees Windows owns.
PROTECTED_TREES = [
    "hklm\\system", "hkcu\\system", "hklm\\security", "hklm\\sam", "hklm\\bcd00000000", "hklm\\hardware",
    "hku", "hkcu\\control panel", "hkcu\\environment", "hkcu\\keyboard layout", "hkcu\\console",
    "hkcu\\appevents", "hkcu\\network", "hkcu\\printers", "hkcu\\volatile environment",
] + _sw_variants("microsoft", "policies", "classes", "windows", "registeredapplications", "clients",
                 "intel", "nvidia corporation", "realtek", "amd", "khronos", "odbc")

# Inside the protected trees, a DIRECT child of one of these may be removed
# (it is one app's own entry). Values are extra checks the caller must pass.
ALLOWED_CHILD_OF = {
    **{k: "" for k in _sw_variants(
        r"microsoft\windows\currentversion\uninstall",
        r"microsoft\windows\currentversion\app paths",
        r"microsoft\tracing",
        r"microsoft\windows\currentversion\notifications\settings",
        r"microsoft\directinput",
        r"classes\applications",
    )},
    "hklm\\software\\classes\\installer\\products": "",
    "hkcu\\software\\classes\\installer\\products": "",
    "hkcu\\system\\gameconfigstore\\children": "",
    "hklm\\system\\currentcontrolset\\services": "service",
    "hklm\\system\\currentcontrolset\\services\\eventlog\\application": "eventlog",
    "hklm\\system\\currentcontrolset\\services\\eventlog\\system": "eventlog",
    "hklm\\software\\classes\\clsid": "clsid",
    "hkcu\\software\\classes\\clsid": "clsid",
    "hklm\\software\\classes\\wow6432node\\clsid": "clsid",
    "hklm\\software\\wow6432node\\classes\\clsid": "clsid",
    "hklm\\software\\classes": "progid",
    "hkcu\\software\\classes": "progid",
    # per-app slots Windows keeps (one child = one app)
    "hkcu\\software\\microsoft\\windows\\currentversion\\pushnotifications\\backup": "",
    "hklm\\software\\classes\\installer\\features": "",
    "hklm\\software\\classes\\installer\\upgradecodes": "",
    "hkcu\\software\\microsoft\\installer\\products": "",
    "hkcu\\software\\microsoft\\installer\\features": "",
    "hkcu\\software\\microsoft\\installer\\upgradecodes": "",
    "hklm\\software\\microsoft\\windows\\currentversion\\explorer\\shelliconoverlayidentifiers": "handler",
    "hklm\\software\\wow6432node\\microsoft\\windows\\currentversion\\explorer\\shelliconoverlayidentifiers": "handler",
    # settings keys of standalone Microsoft apps (never Windows components): exact names only
    **{f"{h}\\microsoft": "msapp" for h in ("hkcu\\software", "hklm\\software", "hklm\\software\\wow6432node")},
}
# Explorer menu / drag-drop / property-sheet handlers registered on Windows' own classes.
_SHELL_CLASSES = ("*", "directory", "directory\\background", "folder", "drive", "allfilesystemobjects",
                  "desktopbackground", "lnkfile")
_HANDLER_TYPES = ("contextmenuhandlers", "dragdrophandlers", "propertysheethandlers", "copyhookhandlers")
for _h in ("hklm\\software\\classes", "hkcu\\software\\classes"):
    for _c in _SHELL_CLASSES:
        for _t in _HANDLER_TYPES:
            ALLOWED_CHILD_OF[f"{_h}\\{_c}\\shellex\\{_t}"] = "handler"
        ALLOWED_CHILD_OF[f"{_h}\\{_c}\\shell"] = "verb"
# Standalone Microsoft apps whose own settings key under Software\Microsoft may go
# when the app is uninstalled. Windows components are never on this list.
MS_APP_KEYS = {"powertoys", "teams", "msteams", "skype", "onedrive", "mousewithoutborders", "powerbidesktop",
               "azuredatastudio", "sqlservermanagementstudio", "visualstudiocode"}
# Start menu tile cache: any key below the app's own tile entry (never the containers).
_TILE_ROOT = "hkcu\\software\\microsoft\\windows\\currentversion\\start\\tileproperties"
_USERDATA_PRODUCTS = re.compile(
    r"^hklm\\software\\microsoft\\windows\\currentversion\\installer\\userdata\\[^\\]+\\products\\[^\\]+$")

# Values that may be removed from Windows-owned keys (per-app lists).
ALLOWED_VALUE_KEYS = [
    r"hkcu\software\classes\local settings\software\microsoft\windows\shell\muicache",
    r"hkcu\software\microsoft\windows nt\currentversion\appcompatflags\compatibility assistant\store",
    r"hkcu\software\microsoft\windows nt\currentversion\appcompatflags\layers",
    r"hklm\software\microsoft\windows nt\currentversion\appcompatflags\layers",
    r"hklm\software\microsoft\windows\currentversion\shareddlls",
    r"hklm\software\wow6432node\microsoft\windows\currentversion\shareddlls",
    r"hkcu\software\microsoft\windows\currentversion\explorer\featureusage\appswitched",
    r"hkcu\software\microsoft\windows\currentversion\explorer\featureusage\showjumpview",
    r"hkcu\software\microsoft\windows\currentversion\explorer\featureusage\applaunch",
    r"hkcu\software\microsoft\windows\currentversion\explorer\startupapproved\run",
    r"hklm\software\microsoft\windows\currentversion\explorer\startupapproved\run",
    r"hkcu\software\microsoft\windows\currentversion\explorer\startupapproved\run32",
    r"hklm\software\microsoft\windows\currentversion\explorer\startupapproved\run32",
    r"hkcu\software\microsoft\windows\currentversion\run",
    r"hklm\software\microsoft\windows\currentversion\run",
    r"hklm\software\wow6432node\microsoft\windows\currentversion\run",
    r"hkcu\software\microsoft\windows\currentversion\runonce",
    r"hklm\software\microsoft\windows\currentversion\runonce",
    r"hklm\system\currentcontrolset\services\sharedaccess\parameters\firewallpolicy\firewallrules",
    r"hklm\software\microsoft\windows\currentversion\installer\folders",
    r"hkcu\software\microsoft\windows\currentversion\explorer\featureusage\appbadgeupdated",
    r"hkcu\software\microsoft\windows\currentversion\search\jumplistdata",
    r"hkcu\software\microsoft\windows\currentversion\applicationassociationtoasts",
]
# Values whose NAME is a CLSID or ProgID: allowed only after a check.
_APPROVED_EXT = (r"hklm\software\microsoft\windows\currentversion\shell extensions\approved",
                 r"hklm\software\wow6432node\microsoft\windows\currentversion\shell extensions\approved")

# Windows' own ProgIDs / class names under Classes that are never one app's.
WINDOWS_PROGIDS = {
    "*", "allfilesystemobjects", "directory", "drive", "folder", "desktopbackground", "exefile", "lnkfile",
    "batfile", "cmdfile", "comfile", "dllfile", "sysfile", "inffile", "regfile", "msi.package", "msi.patch",
    "txtfile", "htmlfile", "urlfile", "jsfile", "vbsfile", "wsffile", "ps1file", "microsoft.powershellscript.1",
    "systemfileassociations", "applications", "clsid", "interface", "typelib", "appid", "installer",
    "wow6432node", "local settings", "mime", "protocols", "http", "https", "mailto", "ms-settings",
    "file", "ftp", "network", "printers", "unknown", "shell", "launcher.immersiveshell", "image", "audio", "video",
}

_SYSROOT = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))


def _in_windows(path_text: str) -> bool:
    """Does this command line / file path point into Windows itself?"""
    t = os.path.normcase(os.path.expandvars(str(path_text or "")).strip().strip('"'))
    if not t:
        return True                                   # no program: can't prove it is an app's
    low = t.lower()
    if "svchost" in low or low.startswith(("system32\\", "\\systemroot\\", "%systemroot%", "\\??\\c:\\windows")):
        return True
    if "%windir%" in low or "%systemroot%" in low:
        return True
    return low.startswith(_SYSROOT.lower()) or low.startswith("c:\\windows")


def _app_program(text) -> bool:
    """True only when the command/icon names a full program path (X:\\...) outside
    Windows. Bare names like cmd.exe, rundll32 or explorer are Windows' own."""
    t = os.path.expandvars(str(text or "")).strip()
    m = re.search(r'(?i)"?([a-z]:\\[^"*?<>|]+?\.(exe|dll|ico|com|bat|cmd))', t)
    return bool(m) and not _in_windows(m.group(1))


def _reg_read(key_norm, value=""):
    """Read one value (None when missing). Tests replace this function."""
    if not IS_WIN:
        return None
    import winreg
    hive, _, sub = key_norm.partition("\\")
    h = {"hklm": winreg.HKEY_LOCAL_MACHINE, "hkcu": winreg.HKEY_CURRENT_USER}.get(hive)
    if h is None:
        return None
    try:
        with winreg.OpenKey(h, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryValueEx(k, value)[0]
    except OSError:
        return None


def _under(key, tree):
    return key == tree or key.startswith(tree + "\\")


def _clsid_refusal(clsid):
    """A CLSID may be cleaned up only when its program is not part of Windows
    (or the class is already gone)."""
    c = clsid.strip().lower()
    if not re.fullmatch(r"\{[0-9a-f\-]{36}\}", c):
        return "not a class id"
    found = False
    for base in ("hklm\\software\\classes\\clsid", "hkcu\\software\\classes\\clsid",
                 "hklm\\software\\classes\\wow6432node\\clsid"):
        for srv in ("inprocserver32", "localserver32"):
            d = _reg_read(f"{base}\\{c}\\{srv}", "")
            if d is not None:
                found = True
                if _in_windows(d):
                    return "Windows component (COM class)"
    if not found and (_reg_read(f"hklm\\software\\classes\\clsid\\{c}", "") is not None or
                      _reg_read(f"hkcu\\software\\classes\\clsid\\{c}", "") is not None):
        return "Windows shell or system class"
    return ""


def reg_key_refusal(path: str) -> str:
    """Reason a whole registry key must not be deleted, or ''."""
    k = norm_key(path)
    parts = k.split("\\")
    if len(parts) < 3:
        return "top-level registry key"
    parent, leaf = "\\".join(parts[:-1]), parts[-1]
    if _USERDATA_PRODUCTS.match(k):
        return ""
    if k.startswith(_TILE_ROOT + "\\"):
        rest = k[len(_TILE_ROOT) + 1:].split("\\")
        if len(rest) == 1 and re.fullmatch(r"w~\{[0-9a-f\-]{36}\}", rest[0]):
            return "Start menu tile container shared by many apps"
        return ""
    check = ALLOWED_CHILD_OF.get(parent)
    if check is not None:
        if check == "service":
            img = _reg_read(k, "ImagePath")
            if _in_windows(img):
                return "Windows service (its program is part of Windows)"
            typ = _reg_read(k, "Type")
            if isinstance(typ, int) and typ <= 2 and img is None:
                return "Windows driver"
            return ""
        if check == "eventlog":
            msg = _reg_read(k, "EventMessageFile")
            if _in_windows(msg):
                return "Windows event log source"
            return ""
        if check == "clsid":
            for srv in ("InprocServer32", "LocalServer32"):
                d = _reg_read(f"{k}\\{srv.lower()}", "")
                if d is not None:
                    return "Windows component (COM class)" if _in_windows(d) else ""
            return "Windows shell or system class"
        if check == "progid":
            if leaf in WINDOWS_PROGIDS or leaf.startswith((".", "{", "ms-", "windows.", "microsoft.", "appx")):
                return "Windows file type or class"
            # evidence that it is an app's: its command or icon, all outside Windows
            ev = [x for x in (_reg_read(f"{k}\\shell\\open\\command", ""), _reg_read(f"{k}\\defaulticon", ""))
                  if x is not None and str(x).strip()]
            if not ev or not all(_app_program(x) for x in ev):
                return "file type handled by Windows"
            return ""
        if check == "handler":
            target = leaf if leaf.startswith("{") else str(_reg_read(k, "") or "")
            return _clsid_refusal(target) and "Explorer extension that is part of Windows"
        if check == "verb":
            cmd = _reg_read(f"{k}\\command", "")
            if cmd is None or not _app_program(cmd):
                return "Windows menu command"
            return ""
        if check == "msapp":
            return "" if re.sub(r"[^a-z0-9]", "", leaf) in MS_APP_KEYS else "part of Windows (Microsoft key)"
        return ""
    for tree in PROTECTED_TREES:
        if _under(k, tree):
            return "part of Windows (protected registry area)"
    return ""


def reg_value_refusal(key: str, name: str = "") -> str:
    k = norm_key(key)
    if k in ALLOWED_VALUE_KEYS:
        return ""
    if k in _APPROVED_EXT:
        return _clsid_refusal(name) and "approved Windows shell extension"
    if re.fullmatch(r"hk(lm|cu)\\software\\classes\\\.[^\\]+\\openwithprogids", k):
        n = (name or "").lower()
        if not n or n in WINDOWS_PROGIDS or n.startswith(("windows.", "microsoft.", "ms-", "appx", "{")):
            return "Windows file type"
        return ""
    for tree in PROTECTED_TREES:
        if _under(k, tree):
            # values inside an app's own entry (e.g. its Uninstall\X key) are fine
            parts = k.split("\\")
            for i in range(len(parts) - 1, 2, -1):
                head = "\\".join(parts[:i])
                if head in ALLOWED_CHILD_OF and not reg_key_refusal("\\".join(parts[:i + 1])):
                    return ""
            return "value inside a Windows registry area"
    if len(k.split("\\")) < 3:
        return "top-level registry key"
    return ""


def service_refusal(name: str, image_path=None) -> str:
    if not name or "\\" in name:
        return "invalid service name"
    img = image_path if image_path is not None else _reg_read(
        f"hklm\\system\\currentcontrolset\\services\\{name.lower()}", "ImagePath")
    if _in_windows(img):
        return "Windows service (its program is part of Windows)"
    return ""


def task_refusal(task_path: str) -> str:
    t = (task_path or "").replace("/", "\\").lower()
    if not t.startswith("\\"):
        t = "\\" + t
    if t.startswith("\\microsoft\\") or t.count("\\") < 1:
        return "Windows scheduled task"
    return ""


# ------------------------------------------------------------------ files and folders
# Folder names Windows creates under ProgramData, Public, the profile and AppData.
WINDOWS_FOLDER_NAMES = {
    "desktop", "documents", "downloads", "music", "pictures", "videos", "favorites", "links", "contacts",
    "searches", "saved games", "3d objects", "onedrive", "start menu", "startup", "templates", "programs",
    "microsoft", "windows", "packages", "package cache", "regid.1991-06.com.microsoft", "ssh", "usoshared",
    "usoprivate", "softwaredistribution", "windowsapps", "connecteddevicesplatform", "comms", "temp",
    "recent", "sendto", "network shortcuts", "printer shortcuts", "application data", "local settings",
    "my documents", "nethood", "printhood", "cookies", "history", "localappdata", "roaming", "local",
    "locallow", "public", "default", "default user", "all users", "appdata", "system32", "syswow64",
    "common files", "windowspowershell", "windows defender", "windows nt", "internet explorer",
    "microsoft.net", "reference assemblies", "modifiableswindowsapps", "msbuild",
}
# Paths (relative to an env folder) that are Windows' own data.
WINDOWS_SUBPATHS = [
    ("APPDATA", r"Microsoft"), ("LOCALAPPDATA", r"Microsoft"), ("LOCALAPPDATA", r"Packages"),
    ("ProgramData", r"Microsoft"), ("APPDATA", r"Microsoft\Windows\Recent"),
    ("APPDATA", r"Microsoft\Windows\Recent\AutomaticDestinations"),
    ("APPDATA", r"Microsoft\Windows\Recent\CustomDestinations"),
    ("APPDATA", r"Microsoft\Windows\Start Menu"), ("ProgramData", r"Microsoft\Windows\Start Menu"),
]


def _nc(p):
    return os.path.normcase(os.path.normpath(p)) if p else ""


def _env(env, k):
    return (env or os.environ).get(k, "")


def protected_roots(env=None):
    """Folders whose direct children carry Windows names that we never remove."""
    home = _env(env, "USERPROFILE") or os.path.expanduser("~")
    roots = [home, os.path.dirname(home), _env(env, "PUBLIC"), _env(env, "ProgramData"), _env(env, "ALLUSERSPROFILE"),
             _env(env, "APPDATA"), _env(env, "LOCALAPPDATA"), _env(env, "ProgramFiles"), _env(env, "ProgramFiles(x86)"),
             _env(env, "ProgramW6432"), _env(env, "SystemDrive") + "\\" if _env(env, "SystemDrive") else "",
             os.path.join(home, "AppData")]
    return {_nc(r) for r in roots if r}


def _is_system_attr(path):
    if not IS_WIN:
        return False
    try:
        import ctypes
        a = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        return a != -1 and a != 0xFFFFFFFF and bool(a & 0x4)       # FILE_ATTRIBUTE_SYSTEM
    except Exception:
        return False


TOOLKIT_APPS = ("ZeroSpace", "ZeroGuard", "ZeroCut", "ZeroPDF", "ZeroMate")


def own_app_refusal(path: str, env=None) -> str:
    """The toolkit never removes itself: the running program's folder (or a
    folder holding it), or a toolkit app's data folder with its quarantine,
    backups and history."""
    p = _nc(path)
    if not p:
        return ""
    if _env(env, "ZEROSPACE_DEMO") == "1" and (os.sep + "demo-drive" + os.sep) in p + os.sep:
        return ""           # ZeroSpace's fake demo drive lives in its data folder

    def hits(d):
        d = _nc(d)
        return bool(d) and (p == d or p.startswith(d + os.sep) or d.startswith(p + os.sep))

    if getattr(sys, "frozen", False) and hits(os.path.dirname(os.path.abspath(sys.executable))):
        return "the running ASHKELAD app itself"
    for base in (_env(env, "LOCALAPPDATA"), _env(env, "APPDATA"),
                 os.path.join(_env(env, "LOCALAPPDATA"), "Programs") if _env(env, "LOCALAPPDATA") else ""):
        if base and any(hits(os.path.join(base, name)) for name in TOOLKIT_APPS):
            return "ASHKELAD toolkit data (quarantine, backups, history)"
    for var in ("ZEROSPACE_DATA_DIR", "ZEROGUARD_DATA_DIR"):
        if _env(env, var) and hits(_env(env, var)):
            return "ASHKELAD toolkit data (quarantine, backups, history)"
    return ""


def path_refusal(path: str, env=None) -> str:
    """Reason a file or folder must not be removed, or ''."""
    p = _nc(path)
    if not p or len(p.rstrip("\\/")) <= 3 or p in ("/", "\\"):
        return "drive root"
    why = own_app_refusal(path, env)
    if why:
        return why
    home = _nc(_env(env, "USERPROFILE") or os.path.expanduser("~"))
    users = os.path.dirname(home)
    if users and len(users) > 3 and p.startswith(users + os.sep) and not (p == home or p.startswith(home + os.sep)):
        # as administrator ZeroSpace could reach other accounts' profiles: never touch them
        return "belongs to another Windows account"
    sysroot = _nc(_env(env, "SystemRoot") or r"C:\Windows")
    if p == sysroot or p.startswith(sysroot + os.sep):
        return "inside Windows"
    roots = protected_roots(env)
    if p in roots:
        return "system or user folder"
    parent, leaf = os.path.dirname(p), os.path.basename(p).lower()
    if parent in roots and leaf in WINDOWS_FOLDER_NAMES:
        return "Windows folder"
    for var, sub in WINDOWS_SUBPATHS:
        base = _env(env, var)
        if not base:
            continue
        w = _nc(os.path.join(base, sub))
        if p == w or p.startswith(w + os.sep):
            return "Windows data (Explorer, Start menu or Microsoft)"
    if os.path.isdir(path) and _is_system_attr(path) and parent in roots:
        return "folder marked as system by Windows"
    return ""


def startup_refusal(data) -> str:
    """Run values and Startup-folder shortcuts. Windows' own entries (Security
    tray icon and the like) are never touched."""
    data = data or {}
    f = data.get("file")
    if f:
        p = _nc(f)
        if os.path.basename(os.path.dirname(p)).lower() != "startup" or os.path.basename(p).lower() == "desktop.ini":
            return "not a startup shortcut"
        return ""
    if not data.get("name"):
        return "invalid startup entry"
    why = reg_value_refusal(f"{data.get('hive', 'HKCU')}\\{data.get('key', '')}", data["name"])
    if why:
        return why
    cmd = str(data.get("value", "")).strip()
    exe = cmd[1:].split('"')[0] if cmd.startswith('"') else cmd.split(" ")[0]
    if _in_windows(exe):
        return "Windows startup entry"
    return ""


# Store packages that are part of Windows even when they look like apps.
STORE_SYSTEM_PREFIXES = (
    "microsoft.windows", "microsoftwindows.", "windows.", "microsoft.ui.", "microsoft.vclibs", "microsoft.net.",
    "microsoft.services.store", "microsoft.desktopappinstaller", "microsoft.storepurchaseapp",
    "microsoft.secheathui", "microsoft.sechealthui", "microsoft.aad.", "microsoft.accountscontrol",
    "microsoft.lockapp", "microsoft.windowsstore", "microsoft.webexperience", "microsoft.winappruntime",
    "microsoft.windowsappruntime", "microsoft.directx", "microsoft.hevcvideoextension", "microsoft.vp9videoextensions",
    "microsoft.webpimageextension", "microsoft.heifimageextension", "microsoft.av1videoextension",
    "microsoft.rawimageextension", "microsoft.webmediaextensions", "microsoft.mpeg2videoextension",
    "microsoft.xboxgamecallableui", "microsoft.xboxidentityprovider", "microsoft.xbox.tcui", "microsoft.gamingservices",
    "microsoft.ecapp", "microsoft.creddialoghost", "microsoft.asynctextservice", "microsoft.bioenrollment",
    "microsoft.win32webviewhost", "microsoft.microsoftedge", "microsoft.edge", "ncsiuwpapp", "microsoftcorporationii.",
    "microsoft.applicationcompatibilityenhancements", "microsoft.oneconnect", "c5e2524a-ea46-4f67-841f-6a9465d9d515",
    "1527c705-839a-4832-9118-54d4bd6a0c89", "e2a4f912-2574-4a75-9bb0-0d023378592b",
    "f46d4000-fd22-4db4-ac8e-4e1ddde828fe", "aad.brokerplugin", "inputapp",
)


# Microsoft's own packages are refused unless they are one of these ordinary apps.
MICROSOFT_REMOVABLE = (
    "microsoft.bingnews", "microsoft.bingweather", "microsoft.bingsearch", "microsoft.bingfinance",
    "microsoft.bingsports", "microsoft.gethelp", "microsoft.getstarted", "microsoft.microsoftsolitairecollection",
    "microsoft.microsoftstickynotes", "microsoft.people", "microsoft.skypeapp", "microsoft.zunemusic",
    "microsoft.zunevideo", "microsoft.microsoft3dviewer", "microsoft.mixedreality.portal", "microsoft.mspaint",
    "microsoft.paint", "microsoft.todos", "microsoft.powerautomatedesktop", "microsoft.yourphone",
    "microsoft.windowsfeedbackhub", "microsoft.windowsmaps", "microsoft.windowsalarms", "microsoft.windowscamera",
    "microsoft.windowssoundrecorder", "microsoft.outlookforwindows", "microsoft.microsoftofficehub",
    "microsoft.xboxapp", "microsoft.gamingapp", "microsoft.xboxgameoverlay", "microsoft.xboxgamingoverlay",
    "microsoft.xboxspeechtotextoverlay", "microsoft.whiteboard", "microsoft.microsoftjournal", "microsoft.copilot",
    "microsoft.windows.devhome", "microsoft.messaging", "microsoft.oneconnect", "microsoft.print3d",
    "microsoft.office.onenote", "microsoft.office.sway", "microsoft.networkspeedtest", "microsoft.news",
    "microsoft.wallet", "microsoft.minecraftuwp", "microsoft.powerbidesktop", "microsoft.remotedesktop",
    "microsoftteams", "msteams", "clipchamp.clipchamp", "microsoft.windowscommunicationsapps",
)
# Never apps, whoever publishes them.
NOT_APPS = ("languageexperiencepack", "runtime", "framework", "vclibs", "extension", "winget", "widgetsplatform",
            "startexperiences", "webexperience", "directx", "xaml", ".net.", "storepurchase", "desktopappinstaller")


def store_refusal(package_name: str) -> str:
    n = (package_name or "").lower()
    if not n:
        return "no package name"
    if n.startswith(MICROSOFT_REMOVABLE):
        return ""
    if n.startswith(STORE_SYSTEM_PREFIXES):
        return "part of Windows (system Store package)"
    if any(x in n for x in NOT_APPS):
        return "Windows component, language pack or runtime, not an app"
    if n.startswith(("microsoft.", "microsoftwindows", "microsoftcorporationii", "windows")):
        return "part of Windows (Microsoft system package)"
    return ""


def installed_refusal(path, installed_locations) -> str:
    """A folder that is, or holds, a currently installed app is never a leftover."""
    p = _nc(path)
    for loc in installed_locations or ():
        lo = _nc(loc)
        if lo and len(lo) > 3 and (lo == p or lo.startswith(p + os.sep)):
            return f"holds an installed app ({loc})"
    return ""


def user_file_refusal(path, env=None) -> str:
    """For the duplicate / large file finders: only your own files, never program
    or Windows files (a 'duplicate' DLL in Program Files is needed by its app)."""
    why = path_refusal(path, env)
    if why:
        return why
    p = _nc(path)
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "ALLUSERSPROFILE"):
        base = _nc(_env(env, var))
        if base and (p == base or p.startswith(base + os.sep)):
            return "program file (inside Program Files / ProgramData)"
    low = p.lower()
    for bad in ("\\$recycle.bin", "\\system volume information", "\\windowsapps", "\\$windows.~bt", "\\$winreagent"):
        if bad in low:
            return "Windows system folder"
    if IS_WIN and os.path.exists(path) and _is_system_attr(path):
        return "file marked as system by Windows"
    if os.path.basename(low) in ("pagefile.sys", "hiberfil.sys", "swapfile.sys", "desktop.ini", "ntuser.dat"):
        return "Windows file"
    return ""


# ------------------------------------------------------------------ cleaner
_BROWSER_CACHE = (r"google\chrome", r"microsoft\edge", r"bravesoftware\brave-browser", r"vivaldi")
_CACHE_SUBS = ("cache", "code cache", "gpucache", r"service worker\cachestorage")


def clean_roots_ok(root: str, env=None) -> str:
    """Quick-wins cleaning works only inside these exact folders. Returns a
    reason when `root` is not one of them, or ''."""
    r = _nc(root)
    if not r:
        return "no folder"
    sep = re.escape(os.sep)

    def esc(x):
        return sep.join(re.escape(part) for part in _nc(x).split(os.sep))

    local = _env(env, "LOCALAPPDATA")
    sysroot = _nc(_env(env, "SystemRoot") or r"C:\Windows")
    temp = _env(env, "TEMP") or _env(env, "TMP")
    if temp and r == _nc(temp):
        if r in protected_roots(env) or r == sysroot or r.startswith(sysroot + os.sep) or len(r.rstrip("\\/")) <= 3:
            return "TEMP points to a system or user folder"
        return ""
    if local:
        if r == _nc(os.path.join(local, "CrashDumps")):
            return ""
        L = esc(local)
        subs = "|".join(sep.join(re.escape(x) for x in s.split("\\")) for s in _CACHE_SUBS)
        vendors = "|".join(sep.join(re.escape(x) for x in v.split("\\")) for v in _BROWSER_CACHE)
        if re.fullmatch(rf"{L}{sep}(?:{vendors}){sep}user data{sep}[^{sep}]+{sep}(?:{subs})", r, re.I):
            return ""
        if re.fullmatch(rf"{L}{sep}mozilla{sep}firefox{sep}profiles{sep}[^{sep}]+{sep}cache2", r, re.I):
            return ""
    return "not a temp or cache folder ZeroSpace cleans"


def clean_refusal(path: str, root: str, env=None) -> str:
    """For the Quick wins cleaner: the file must really sit inside one of the
    allowed temp/cache roots (no symlink or junction escape) and is never the
    root itself."""
    why = clean_roots_ok(root, env)
    if why:
        return why
    p, r = _nc(path), _nc(root)
    if p == r or not p.startswith(r + os.sep):
        return "outside the folder being cleaned"
    try:
        rp, rr = _nc(os.path.realpath(path)), _nc(os.path.realpath(root))
    except (OSError, ValueError):
        return "path can't be resolved"
    if rp == rr or not rp.startswith(rr + os.sep):
        return "link pointing outside the folder being cleaned"
    if os.path.basename(p) == "desktop.ini":
        return "Windows file"
    return own_app_refusal(path, env)


# ------------------------------------------------------------------ batch sanity
MAX_REGISTRY_ITEMS_PER_APP = 120


def batch_refusal(n_registry_items: int) -> str:
    """One app almost never leaves this many keys/values; a scan that finds more is matching too broadly."""
    if n_registry_items > MAX_REGISTRY_ITEMS_PER_APP:
        return (f"{n_registry_items} registry items for one app is not plausible, the scan matched too broadly. "
                "Registry items were not removed.")
    return ""


def refusal_for(kind: str, path: str, data=None) -> str:
    """One entry point for any removable item. kind: folder|file|registry|uninstall|regvalue|service|task|startup."""
    data = data or {}
    if kind in ("folder", "file"):
        return path_refusal(path)
    if kind in ("registry", "uninstall"):
        return reg_key_refusal(path)
    if kind == "regvalue":
        return reg_value_refusal(data.get("key", path), data.get("name", ""))
    if kind == "service":
        return service_refusal(data.get("service", path.replace("Service: ", "")))
    if kind == "task":
        return task_refusal(data.get("task", path))
    if kind == "startup":
        return startup_refusal(data)
    if kind == "userfile":
        return user_file_refusal(path)
    return ""


def keep_safe(items, get=lambda x: (x.kind, x.path, getattr(x, "data", None))):
    """Drop everything this module would refuse (scanners call it so the user never even sees it)."""
    return [x for x in items if not refusal_for(*get(x))]
