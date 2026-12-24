"""Find what an app leaves behind. Qt-free, read-only.

Rules first:
  safe    only this app can own it (its own install folder, a folder named
          exactly after the app, its startup entry pointing at a missing exe)
  likely  publisher-level folder/key and no other installed app has that publisher
  review  your own files (Documents) or things that look shared; never pre-ticked
"""
import os
import re
from dataclasses import dataclass, field

from .paths import IS_WIN, demo_mode

if IS_WIN:
    import winreg

SAFE, LIKELY, REVIEW = "safe", "likely", "review"

# Publisher folders we never offer as a whole: shared by many products.
SHARED_PUBLISHERS = {
    "microsoft", "windows", "google", "intel", "nvidia", "amd", "realtek", "apple", "adobe",
    "packages", "common files", "temp", "programs", "microsoft corporation", "oracle", "java",
    "mozilla", "python", "nodejs", "npm", "jetbrains", "autodesk", "corsair", "logitech",
    "razer", "steam", "valve", "epic games", "electronic arts", "ubisoft", "dell", "hp", "lenovo", "asus",
}
COMPANY_SUFFIX = re.compile(
    r"(?i)[,\s]+(inc\.?|llc|ltd\.?|limited|gmbh|corp\.?|corporation|co\.?|company|software|"
    r"s\.?r\.?o\.?|ab|ag|sa|bv|b\.v\.|oy|srl|pty|plc|technologies|technology|tech|systems|incorporated|"
    r"group|international|labs|solutions|electronics|interactive|studios?|entertainment|digital)$")
GENERIC_NAMES = {"microsoft", "windows", "google", "packages", "temp", "programs", "commonfiles",
                 "update", "updater", "tools", "apps", "application", "software", "system", "driver", "drivers",
                 "runtime", "service", "launcher", "client", "helper", "data", "cache", "config", "settings"}
# Ordinary words: a name that is only one of these says nothing about which app
# owns a key or folder ("Spark Desktop" minus publisher "Spark" = "Desktop").
COMMON_WORDS = {
    "desktop", "mail", "email", "studio", "player", "manager", "browser", "viewer", "editor", "center",
    "centre", "assistant", "connect", "cloud", "sync", "drive", "share", "shell", "explorer", "start",
    "startmenu", "taskbar", "search", "store", "office", "media", "music", "video", "videos", "photo",
    "photos", "pictures", "documents", "downloads", "audio", "sound", "camera", "display", "monitor",
    "network", "security", "defender", "firewall", "backup", "recovery", "control", "panel", "portal",
    "agent", "core", "common", "shared", "plugin", "plugins", "extension", "extensions", "addin", "addon",
    "notes", "calendar", "contacts", "chat", "messenger", "meeting", "meetings", "remote", "access",
    "home", "gallery", "files", "file", "folder", "folders", "storage", "print", "printer", "scanner",
    "device", "devices", "input", "keyboard", "mouse", "touch", "pen", "power", "battery", "energy",
    "graphics", "gaming", "game", "games", "games", "live", "online", "web", "internet", "edge", "pro",
    "plus", "premium", "free", "lite", "express", "standard", "enterprise", "professional", "community",
    "edition", "suite", "toolkit", "toolbox", "utility", "utilities", "framework", "engine", "platform",
    "server", "host", "hub", "bridge", "console", "terminal", "command", "script", "scripts", "user",
    "users", "account", "accounts", "profile", "profiles", "local", "global", "default", "custom",
    "explorer", "windows", "microsoft", "virtual", "virtualdesktops", "streams", "session", "sessions",
    "policy", "policies", "classes", "components", "component", "tracing", "logs", "log", "events",
}
NOISE = re.compile(r"(?i)\b(x64|x86|64-bit|32-bit|amd64|win64|win32|\(.*?\)|version|ver\.?)\b")


@dataclass
class Leftover:
    kind: str          # folder | file | registry | startup | task | uninstall
    path: str
    reason: str
    confidence: str
    size: int = 0
    checked: bool = False
    mtime: float = 0.0
    data: dict = field(default_factory=dict)   # what the remover needs (startup value, task name…)
    owner: str = ""                            # app name, if known
    result: str = ""                           # filled after removal


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def clean_publisher(p: str) -> str:
    p = (p or "").strip().strip(".,")
    # "@2021 Kingston Digital, Inc.", "© 2019 Foo Ltd", "Copyright (c) Bar"
    p = re.sub(r"(?i)^(copyright|\(c\)|©|@|\s|\d{4}([-–]\d{2,4})?)+", "", p).strip(" ,.-")
    for _ in range(3):
        p2 = COMPANY_SUFFIX.sub("", p).strip().strip(".,")
        if p2 == p:
            break
        p = p2
    return p


def base_name(name: str) -> str:
    n = re.sub(r"\(.*?\)|\[.*?\]", " ", name or "")
    n = NOISE.sub(" ", n)
    words = n.split()
    # drop trailing version-looking words: 2025, 19, v4.38.0, 88.0
    while len(words) > 1 and re.fullmatch(r"v?\d+([.\-]\d+)*[a-z]?", words[-1], re.I):
        words.pop()
    return " ".join(words).strip(" -_.")


def name_variants(name: str, publisher: str = ""):
    """Normalised names a folder or key of this app could have.
    Short or generic variants are dropped to avoid false matches."""
    out = []
    b = base_name(name)
    pub = clean_publisher(publisher)
    cands = [b, name]
    for p in dict.fromkeys([pub, pub.split()[0] if pub.split() else ""]):
        if p and len(p) >= 3 and norm(b).startswith(norm(p)) and len(norm(b)) > len(norm(p)) + 2:
            cands.append(b[len(p):].strip(" -_"))          # "Adobe Premiere Pro" -> "Premiere Pro"
    first2 = " ".join(b.split()[:2])
    if len(b.split()) > 2 and len(norm(first2)) >= 6:
        cands.append(first2)
    for c in cands:
        n = norm(c)
        if len(n) >= 4 and n not in out and n not in GENERIC_NAMES and n not in COMMON_WORDS:
            out.append(n)
    return out


def publisher_keys(publisher, include_shared=False):
    """Normalised names a vendor folder/key can have: 'Kingston Technology Company, Inc.'
    -> {'kingston'}; 'Blackmagic Design' -> {'blackmagicdesign', 'blackmagic'}."""
    pub = clean_publisher(publisher)
    out = set()
    if len(norm(pub)) >= 3:
        out.add(norm(pub))
    words = pub.split()
    if words and len(norm(words[0])) >= 4:
        out.add(norm(words[0]))
    if include_shared:
        return {x for x in out if x not in GENERIC_NAMES}
    shared = {norm(x) for x in SHARED_PUBLISHERS} | GENERIC_NAMES
    return {x for x in out if x not in shared}


def _other_owner(nname, others):
    """Does another installed app also match this normalised folder name?"""
    for o in others:
        if nname in o:
            return True
    return False


def default_roots(env=None):
    env = env if env is not None else os.environ
    home = env.get("USERPROFILE") or os.path.expanduser("~")
    roots = [
        (env.get("APPDATA", ""), "Roaming app data"),
        (env.get("LOCALAPPDATA", ""), "Local app data"),
        (os.path.join(env.get("LOCALAPPDATA", ""), "Programs") if env.get("LOCALAPPDATA") else "", "Per-user programs"),
        (env.get("PROGRAMDATA", ""), "Shared app data"),
        (env.get("ProgramFiles", ""), "Program Files"),
        (env.get("ProgramFiles(x86)", ""), "Program Files (x86)"),
        (os.path.join(home, "Documents"), "Documents"),
        (os.path.join(home, "AppData", "LocalLow") if home else "", "LocalLow"),
    ]
    return [(r, label) for r, label in roots if r and os.path.isdir(r)]


def _listdir(p):
    try:
        with os.scandir(p) as it:
            return [(e.name, e.path) for e in it if e.is_dir(follow_symlinks=False)]
    except OSError:
        return []


def find_folders(app, installed_others, roots, size_fn=None):
    """app: object with name, publisher, location. installed_others: the
    other installed apps (for shared checks)."""
    found = []
    seen = set()
    variants = name_variants(app.name, app.publisher)
    pub = clean_publisher(app.publisher)
    pubs = publisher_keys(app.publisher, include_shared=True)
    other_variants = [name_variants(o.name, o.publisher) for o in installed_others]
    other_pubs = set()
    for o in installed_others:
        other_pubs |= publisher_keys(o.publisher)
    other_locs = {os.path.normcase(o.folder.rstrip("\\/")) for o in installed_others if o.folder}

    def add(path, reason, conf):
        key = os.path.normcase(path.rstrip("\\/"))
        if key in seen:
            return
        # a folder that holds another app's install is never ours
        for ol in other_locs:
            if ol == key or ol.startswith(key + os.sep):
                return
        seen.add(key)
        size = size_fn(path) if size_fn else 0
        found.append(Leftover("folder", path, reason, conf, size, conf != REVIEW))

    if app.location and os.path.isdir(app.location):
        add(app.location, "Install folder. The uninstaller left it behind.", SAFE)

    if not variants:
        return found

    for root, label in roots:
        is_docs = label == "Documents"
        for name, path in _listdir(root):
            n = norm(name)
            if n in variants:
                shared = any(n in ov for ov in other_variants)
                if is_docs:
                    add(path, "In Documents, may hold your own files (saves, projects, exports).", REVIEW)
                elif shared:
                    add(path, "Named after this app, but another installed app has the same name.", REVIEW)
                else:
                    add(path, f"{label}: named after this app, no other installed app uses it.", SAFE)
            elif n in pubs:
                kids = _listdir(path)
                matched = False
                for kname, kpath in kids:
                    kn = norm(kname)
                    if kn in variants:
                        matched = True
                        conf = REVIEW if is_docs or _other_owner(kn, other_variants) else SAFE
                        why = ("In Documents, may hold your own files." if is_docs
                               else f"{label}: {pub}\\{kname}, only this app uses it.")
                        add(kpath, why, conf)
                if (not matched or len(kids) <= 1) and n not in other_pubs \
                        and pub.lower() not in SHARED_PUBLISHERS and not is_docs:
                    add(path, f"{label}: publisher folder, no other {pub} app is installed.", LIKELY)
    return found


# ---------------------------------------------------------------- registry

def _reg_exists(hive, path, view=0):
    try:
        winreg.CloseKey(winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view))
        return True
    except OSError:
        return False


def _reg_subkeys(hive, path, view=0):
    try:
        k = winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view)
    except OSError:
        return []
    out = []
    with k:
        i = 0
        while True:
            try:
                out.append(winreg.EnumKey(k, i))
            except OSError:
                break
            i += 1
    return out


def find_registry(app, installed_others, still_installed):
    if demo_mode():
        from . import demo
        return demo.registry_leftovers(app)
    if not IS_WIN:
        return []
    out = []
    variants = name_variants(app.name, app.publisher)
    pub = clean_publisher(app.publisher)
    pubs = publisher_keys(app.publisher, include_shared=True)
    other_pubs = set()
    for o in installed_others:
        other_pubs |= publisher_keys(o.publisher)
    other_variants = [name_variants(o.name, o.publisher) for o in installed_others]
    HK = winreg.HKEY_CURRENT_USER
    HL = winreg.HKEY_LOCAL_MACHINE
    places = [(HK, "HKCU", r"Software", 0), (HL, "HKLM", r"SOFTWARE", winreg.KEY_WOW64_64KEY),
              (HL, "HKLM", r"SOFTWARE\WOW6432Node", winreg.KEY_WOW64_64KEY)]
    for hive, hname, base, view in places:
        for sk in _reg_subkeys(hive, base, view):
            n = norm(sk)
            if n in variants:
                conf = REVIEW if any(n in ov for ov in other_variants) else SAFE
                out.append(Leftover("registry", f"{hname}\\{base}\\{sk}", "Settings key named after this app.",
                                    conf, 0, conf != REVIEW))
            elif n in pubs:
                kids = _reg_subkeys(hive, f"{base}\\{sk}", view)
                hit = False
                for kk in kids:
                    if norm(kk) in variants:
                        hit = True
                        out.append(Leftover("registry", f"{hname}\\{base}\\{sk}\\{kk}",
                                            f"{pub}\\{kk}: settings of this app.", SAFE, 0, True))
                if (not hit or len(kids) <= 1) and n not in other_pubs and pub.lower() not in SHARED_PUBLISHERS:
                    out.append(Leftover("registry", f"{hname}\\{base}\\{sk}",
                                        f"Publisher key, no other {pub} app is installed.", LIKELY, 0, True))
    if not still_installed and app.key and "\\" in app.key:
        tag, _, path = app.key.partition("\\")
        hive = HK if tag == "HKCU" else HL
        view = winreg.KEY_WOW64_32KEY if tag == "HKLM32" else (winreg.KEY_WOW64_64KEY if tag == "HKLM" else 0)
        if _reg_exists(hive, path, view):
            out.append(Leftover("registry", f"{tag}\\{path}", "Uninstall entry left in Apps & features.", SAFE, 0, True))
    return out


def find_startup(app, startup_entries):
    out = []
    loc = os.path.normcase(app.location) if app.location else ""
    variants = name_variants(app.name, app.publisher)
    for where, name, cmd, meta in startup_entries:
        c = os.path.normcase(os.path.expandvars(cmd))
        exe = command_exe(c)
        if (loc and loc in c) or norm(name) in variants:
            missing = exe.endswith(".exe") and not os.path.exists(exe)
            out.append(Leftover("startup", f"{where}: {name}",
                                "Starts with Windows" + (", points at a file that no longer exists." if missing
                                                         else ", belongs to this app."),
                                SAFE, 0, True, data=dict(meta)))
    return out


def command_exe(cmd: str) -> str:
    """Executable path from a command line (quoted or not)."""
    cmd = os.path.expandvars((cmd or "").strip())
    if cmd.startswith('"'):
        return cmd[1:].split('"')[0]
    m = re.match(r"(?i)^(.+?\.(exe|bat|cmd|com))(\s|$)", cmd)
    return m.group(1) if m else cmd.split(" ")[0]


def scheduled_tasks():
    """[(task name, command)] from C:\\Windows\\System32\\Tasks XML files (some need admin)."""
    if demo_mode():
        from . import demo
        return demo.scheduled_tasks()
    if not IS_WIN:
        return []
    base = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "Tasks")
    out = []
    for dirpath, dirs, files in os.walk(base, onerror=lambda e: None):
        if os.path.basename(dirpath).lower() == "microsoft" and os.path.dirname(dirpath) == base:
            dirs[:] = []           # Windows' own tasks
            continue
        for f in files:
            fp = os.path.join(dirpath, f)
            try:
                with open(fp, "rb") as fh:
                    raw = fh.read(200000)
            except OSError:
                continue
            txt = raw.decode("utf-16", "ignore") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "ignore")
            m = re.search(r"<Command>(.*?)</Command>", txt, re.S)
            if not m:
                continue
            name = "\\" + os.path.relpath(fp, base)
            out.append((name, m.group(1).strip().strip('"'), fp))
    return out


def find_tasks(app, tasks):
    out = []
    loc = os.path.normcase(app.location.rstrip("\\/")) if app.location else ""
    variants = name_variants(app.name, app.publisher)
    for name, cmd, xml in tasks:
        c = os.path.normcase(os.path.expandvars(cmd))
        tname = norm(os.path.basename(name))
        if (loc and c.startswith(loc + os.sep)) or any(v in tname for v in variants if len(v) >= 5):
            missing = not os.path.exists(c)
            out.append(Leftover("task", name, "Scheduled task of this app" +
                                (", runs a file that no longer exists." if missing else "."),
                                SAFE, 0, True, data={"task": name, "xml": xml, "command": cmd}))
    return out


def scan(app, installed_others, startup_entries, still_installed, size_fn=None, roots=None):
    """All leftovers for one app, sorted folders, registry, startup."""
    if roots is None:
        if demo_mode():
            from . import demo
            roots = default_roots(demo.env())
        else:
            roots = default_roots()
    res = find_folders(app, installed_others, roots, size_fn)
    if still_installed:
        for r in res:
            if r.path == app.location:
                r.reason = "Install folder. The uninstaller normally removes this."
                r.checked = False
    res += find_registry(app, installed_others, still_installed)
    res += find_startup(app, startup_entries)
    res += find_tasks(app, scheduled_tasks())
    for r in res:
        r.owner = app.name
    if not demo_mode():
        from . import winsafe
        res = winsafe.keep_safe(res)
    return res


def removed_app(name, installed, roots=None):
    """A stand-in App for something already uninstalled, so its traces can be
    searched by name. Guesses the publisher (first word) and the old folder."""
    from .winapps import App
    words = name.split()
    # guessed publisher = first word; the rest of the name must still be distinctive,
    # never a plain word like "Desktop" (see COMMON_WORDS)
    pub = words[0] if len(words) >= 2 else ""
    a = App(key="", name=name.strip(), publisher=pub)
    variants = name_variants(a.name, pub)
    if roots is None:
        if demo_mode():
            from . import demo
            roots = default_roots(demo.env())
        else:
            roots = default_roots()
    for root, label in roots:
        if not label.startswith("Program Files") and label != "Per-user programs":
            continue
        for n, p in _listdir(root):
            cands = [(n, p)] + (_listdir(p) if norm(n) == norm(pub) else [])
            for cn, cp in cands:
                if norm(cn) in variants or any(len(v) >= 6 and v in norm(cn) for v in variants):
                    a.location = cp
                    a.exes = [f for f in os.listdir(cp) if f.lower().endswith(".exe")] if os.path.isdir(cp) else []
                    return a
    return a
