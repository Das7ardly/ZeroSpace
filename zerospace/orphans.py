"""Leftovers of apps that are already gone (no installed app owns them). Qt-free, read-only.

Conservative on purpose:
  safe    empty folders, startup entries / scheduled tasks pointing at missing files,
          uninstall entries whose uninstaller and folder are both gone
  likely  Program Files / ProgramData folders no installed app (including hidden system
          components and services) can own, untouched for 90+ days
  review  AppData folders and registry keys with no owner. Never pre-ticked.
"""
import os
import re
import time

from . import winapps
from .leftovers import (Leftover, SAFE, LIKELY, REVIEW, norm, name_variants, clean_publisher, command_exe,
                        scheduled_tasks, default_roots)
from .paths import IS_WIN, demo_mode

if IS_WIN:
    import winreg

DAY = 86400

# Folder / key names that belong to Windows itself or are shared, never reported.
SYSTEM_NAMES = {norm(x) for x in """
microsoft windows packages temp tmp programs comms connecteddevicesplatform d3dscache crashdumps history
peerdistrepub peerdistpub peerdist common squirreltemp fontcache3 elevateddiagnostics iconcache
inetcache publishers virtualstore microsoftedge google mozilla nvidia nvidiacorporation intel amd realtek
packagecache commonfiles internetexplorer windowsdefender windowsdefenderadvancedthreatprotection windowsmail
windowsmediaplayer windowsnt windowsphotoviewer windowsportabledevices windowssidebar windowssecurity
windowspowershell windowsapps modifiablewindowsapps uninstallinformation referenceassemblies msbuild dotnet iis
iisexpress microsoftnet ssh regid1991-06.com.microsoft applicationdata desktop.ini ntuser startmenu templates
recent sendto networkshortcuts printershortcuts cookies localsettings mydocuments documents desktop
favorites links music pictures videos savedgames searches contacts onedrive identities appdata local roaming
locallow microsoftonedrive msi sun java oracle apple applecomputer adobe logs cache caches crashreports
fontcache gamebar xbox xboxlive peernetworking deliveryoptimization softwaredistribution ssl usoshared
usoprivate wer windowsholographicdevices regid packagedata clicktorun officeclicktorun microsoftoffice
microsoftupdatehealthtools wsl docker cmake git python nodejs npm npmcache pip pypa jetbrains vscode code
""".split()}
REG_SYSTEM = {norm(x) for x in """
classes clients microsoft policies wow6432node odbc intel registeredapplications description setup windows
appdatalow partner mozilla google nvidia nvidiacorporation realtek amd apple oracle javasoft python
khronos dolby wintrust inteldriverupdateutility syncintegrationclients chromium mozillaplugins
nuance volatile environment keyboardlayout printers console control panel software eventlabels
""".split()}


class Owners:
    """Everything that can own a folder: all uninstall entries (also hidden ones),
    services, startup commands and scheduled tasks that still exist."""

    def __init__(self, apps, extra_paths=()):
        self.variants = set()
        self.pubs = set()
        self.locs = set()
        for a in apps:
            for v in name_variants(a.name, a.publisher):
                self.variants.add(v)
            p = norm(clean_publisher(a.publisher))
            if len(p) >= 3:
                self.pubs.add(p)
            for path in (a.location, getattr(a, "found_folder", ""), os.path.dirname(winapps._clean_path(a.icon)) if a.icon else "",
                         os.path.dirname(winapps.split_command(a.uninstall)[0]) if a.uninstall else ""):
                if path and len(path) > 3:
                    self.locs.add(os.path.normcase(os.path.normpath(path)))
        for p in extra_paths:
            if p and len(p) > 3:
                self.locs.add(os.path.normcase(os.path.normpath(p)))
        # an uninstaller sitting directly in Program Files must not "own" all of it
        from .quarantine import _protected_dirs
        prot = _protected_dirs()
        self.locs = {x for x in self.locs if x not in prot and x.count(os.sep) >= 2}

    def owns(self, path, name=None):
        n = norm(name if name is not None else os.path.basename(path))
        if not n or n in SYSTEM_NAMES or len(n) < 3:
            return True
        if n in self.variants or n in self.pubs:
            return True
        for v in self.variants:
            if (len(n) >= 4 and v.startswith(n)) or (len(v) >= 5 and n.startswith(v)):
                return True
        if path:
            p = os.path.normcase(os.path.normpath(path))
            for loc in self.locs:
                if loc == p or loc.startswith(p + os.sep) or p.startswith(loc + os.sep):
                    return True
        return False


def _service_dirs():
    if demo_mode() or not IS_WIN:
        return []
    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services")
    except OSError:
        return out
    with root:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, sub) as k:
                    img, _ = winreg.QueryValueEx(k, "ImagePath")
            except OSError:
                continue
            exe = command_exe(str(img)).replace("\\??\\", "")
            if ":" in exe:
                out.append(os.path.dirname(exe))
    return out


def _quick_stats(path, limit_s=4.0, exes=None):
    """(size, files, newest mtime) with a time limit. Program file names found
    are added to `exes` (to spot portable apps)."""
    t0 = time.monotonic()
    size = files = 0
    newest = 0.0
    for dirpath, dirs, fs in os.walk(path, onerror=lambda e: None):
        for f in fs:
            try:
                st = os.lstat(os.path.join(dirpath, f))
            except OSError:
                continue
            size += st.st_size
            files += 1
            if st.st_mtime > newest:
                newest = st.st_mtime
            if exes is not None and f.lower().endswith(".exe"):
                exes.append(f)
        if time.monotonic() - t0 > limit_s:
            break
    if not files:
        try:
            newest = os.stat(path).st_mtime
        except OSError:
            pass
    return size, files, newest


def _listdirs(p):
    try:
        with os.scandir(p) as it:
            return [(e.name, e.path) for e in it if e.is_dir(follow_symlinks=False) and not e.is_symlink()
                    and not e.name.startswith((".", "$", "{"))]
    except OSError:
        return []


def scan(progress=None, cancel=None):
    """All orphan leftovers on this PC, safest first within each kind."""
    def step(t):
        if progress:
            progress(t)

    step("Reading installed apps (including hidden ones)…")
    apps = winapps.list_apps(include_system=True)
    try:   # Store/MSIX apps (Claude, ChatGPT, PC Manager...) keep data in normal AppData too
        apps += winapps.list_store_apps(all_packages=True)
    except Exception:
        pass
    startup = winapps.startup_entries()
    tasks = scheduled_tasks()
    extra = _service_dirs()
    extra += [os.path.dirname(command_exe(e[2])) for e in startup if os.path.exists(command_exe(e[2]))]
    extra += [os.path.dirname(c) for _, c, _ in tasks if os.path.exists(os.path.expandvars(c))]
    owners = Owners(apps, extra)
    prefetch = winapps.prefetch_times()     # {} without admin rights
    now = time.time()
    out = []

    env = None
    if demo_mode():
        from . import demo
        env = demo.env()
    roots = default_roots(env)
    for root, label in roots:
        if label == "Documents":
            continue
        step(f"Checking {label}…")
        pf = label.startswith("Program Files") or label == "Per-user programs"
        for name, path in _listdirs(root):
            if cancel and cancel():
                return out
            n = norm(name)
            # a known publisher folder: look one level down
            if n in SYSTEM_NAMES:
                continue
            cands = [] if owners.owns(path, name) else [(name, path)]
            for cn, cp in cands:
                exes = []
                size, files, newest = _quick_stats(cp, exes=exes)
                ran = max([prefetch.get(e.upper(), 0) for e in exes] + [0])
                age = (now - newest) / DAY if newest else 9999
                if files == 0:
                    conf, why = SAFE, f"{label}: empty folder, no installed app uses it."
                elif pf or label == "Shared app data":
                    if ran and now - ran < 365 * DAY:
                        conf, why = REVIEW, (f"{label}: no installed app uses it, but a program in it ran "
                                             f"{int((now - ran) / DAY)} days ago (portable app?).")
                    elif exes:
                        conf, why = REVIEW, (f"{label}: no installed app uses it, but it has programs in it "
                                             "(could be a portable app you use).")
                    elif age >= 90:
                        conf, why = LIKELY, f"{label}: no installed app uses it, untouched for {int(age)} days."
                    else:
                        conf, why = REVIEW, f"{label}: no installed app uses it, but it changed recently."
                else:
                    conf, why = REVIEW, (f"{label}: no installed app matches it. Could be a portable app "
                                         f"or a game's saves. Untouched for {int(age)} days.")
                out.append(Leftover("folder", cp, why, conf, size, conf != REVIEW, mtime=newest))

    step("Checking startup entries…")
    for where, name, cmd, meta in startup:
        exe = command_exe(cmd)
        if re.match(r"(?i)^[a-z]:\\", exe) and not os.path.exists(exe):
            out.append(Leftover("startup", f"{where}: {name}", f"Starts with Windows but runs a missing file: {exe}",
                                SAFE, 0, True, data=dict(meta)))

    step("Checking scheduled tasks…")
    for tname, cmd, xml in tasks:
        exe = os.path.expandvars(cmd)
        if re.match(r"(?i)^[a-z]:\\", exe) and not os.path.exists(exe):
            out.append(Leftover("task", tname, f"Scheduled task runs a missing file: {exe}", SAFE, 0, True,
                                data={"task": tname, "xml": xml, "command": cmd}))

    step("Checking Apps & features entries…")
    for a in apps:
        exe, _ = winapps.split_command(a.uninstall)
        if not exe or os.path.basename(exe).lower() in ("msiexec.exe", "msiexec", "rundll32.exe"):
            continue
        if re.match(r"(?i)^[a-z]:\\", exe) and not os.path.exists(exe) and \
                not (a.location and os.path.isdir(a.location)):
            out.append(Leftover("uninstall", a.key, f"“{a.name}” is listed in Apps & features but its files "
                                f"and uninstaller are gone.", SAFE, 0, True, owner=a.name))

    step("Checking registry…")
    out += _registry_orphans(owners)
    if demo_mode():
        from . import demo
        out += demo.extra_orphans()
    if not demo_mode():
        from . import winsafe
        out = winsafe.keep_safe(out)
    order = {SAFE: 0, LIKELY: 1, REVIEW: 2}
    out.sort(key=lambda lo: (lo.kind, order[lo.confidence], -lo.size))
    step("Done")
    return out


def _registry_orphans(owners):
    if demo_mode() or not IS_WIN:
        return []
    out = []
    places = [(winreg.HKEY_CURRENT_USER, "HKCU", "Software", 0),
              (winreg.HKEY_LOCAL_MACHINE, "HKLM", "SOFTWARE", winreg.KEY_WOW64_64KEY),
              (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"SOFTWARE\WOW6432Node", winreg.KEY_WOW64_64KEY)]
    from .leftovers import _reg_subkeys
    for hive, hname, base, view in places:
        for sk in _reg_subkeys(hive, base, view):
            n = norm(sk)
            if n in REG_SYSTEM or owners.owns(None, sk):
                if n in owners.pubs and n not in REG_SYSTEM:
                    for kk in _reg_subkeys(hive, f"{base}\\{sk}", view):
                        if not owners.owns(None, kk) and norm(kk) not in REG_SYSTEM:
                            out.append(Leftover("registry", f"{hname}\\{base}\\{sk}\\{kk}",
                                                "Settings key, no installed app matches it.", REVIEW))
                continue
            out.append(Leftover("registry", f"{hname}\\{base}\\{sk}",
                                "Settings key, no installed app or publisher matches it.", REVIEW))
    return out
