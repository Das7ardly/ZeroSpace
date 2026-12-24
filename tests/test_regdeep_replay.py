"""Replays the registry traces measured on Kikka's PC (16.10.2026) for three apps he
had uninstalled (PowerToys, Kingston SSD Manager, Spark Desktop) through the deep
registry search, with the Windows-owned keys that sit right next to them.
Every expected leftover must be found; nothing of Windows may be offered."""
import ntpath
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
U = r"C:\Users\Kikka"
os.environ.update({"USERPROFILE": U, "LOCALAPPDATA": U + r"\AppData\Local", "APPDATA": U + r"\AppData\Roaming",
                   "ProgramW6432": r"C:\Program Files", "ProgramFiles": r"C:\Program Files",
                   "ProgramFiles(x86)": r"C:\Program Files (x86)", "SystemRoot": r"C:\Windows"})
CV = r"HKCU\Software\Microsoft\Windows\CurrentVersion"
FU = CV + r"\Explorer\FeatureUsage"
REG = {   # key -> {value name: data}; every key listed exists (parents are created automatically)
    # ---- PowerToys traces (real)
    r"HKCU\Software\Microsoft\PowerToys": {"InstallScope": "perUser"},
    FU + r"\AppSwitched": {U + r"\Downloads\Microsoft PowerToys Installer.exe": 1,
                           U + r"\AppData\Local\PowerToys\WinUI3Apps\PowerToys.Settings.exe": 4,
                           "Microsoft.Windows.Explorer": 99, "Spark Desktop": 3},
    CV + r"\Notifications\Settings\Microsoft.PowerToysWin32": {"Enabled": 1},
    CV + r"\Notifications\Settings\Microsoft.Windows.Explorer": {"Enabled": 1},
    CV + r"\Start\TileProperties\W~Microsoft.PowerToysWin32": {"x": 1},
    r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store": {
        U + r"\AppData\Local\PowerToys\PowerToys.exe": b"\x00", U + r"\Downloads\Microsoft PowerToys Installer.exe": b"\x00",
        r"C:\Windows\explorer.exe": b"\x00"},
    r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache": {
        U + r"\AppData\Local\PowerToys\WinUI3Apps\PowerToys.Peek.UI.exe.FriendlyAppName": "PowerToys.Peek.UI",
        r"C:\Windows\System32\notepad.exe.FriendlyAppName": "Notepad"},
    r"HKLM\SOFTWARE\Microsoft\Tracing\Microsoft PowerToys Installer_RASAPI32": {"EnableFileTracing": 0},
    r"HKLM\SOFTWARE\Microsoft\Tracing\Microsoft PowerToys Installer_RASMANCS": {"EnableFileTracing": 0},
    # Windows' own package records about PowerToys: must stay
    CV + r"\BackgroundAccessApplications\Microsoft.PowerToys.SparseApp_8wekyb3d8bbwe": {"Disabled": 0},
    r"HKCU\Software\Microsoft\Windows NT\CurrentVersion\HostActivityManager\CommitHistory\Microsoft.PowerToys.SparseApp_8wekyb3d8bbwe!PowerToys.CmdPalExtension": {"x": 1},
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModel\StateRepository\Cache\PackageFamily\Data\c7": {
        "PackageFamilyName": "Microsoft.PowerToys.SparseApp_8wekyb3d8bbwe"},
    r"HKCU\Software\Microsoft\UserData\UninstallTimes": {"Microsoft.PowerToys.SparseApp_8wekyb3d8bbwe": 1},
    # PowerToys Explorer extension (typical): its COM class lives in its deleted folder
    r"HKLM\SOFTWARE\Classes\CLSID\{0440049F-D1DC-4E46-B27B-98393D79486B}\InprocServer32": {
        "": r"C:\Program Files\PowerToys\PowerToys.PowerRenameExt.dll"},
    r"HKLM\SOFTWARE\Classes\*\shellex\ContextMenuHandlers\PowerRenameExt": {"": "{0440049F-D1DC-4E46-B27B-98393D79486B}"},
    r"HKLM\SOFTWARE\Classes\*\shellex\ContextMenuHandlers\Sharing": {"": "{f81e9010-6ea4-11ce-a7ff-00aa003ca9f6}"},
    r"HKLM\SOFTWARE\Classes\CLSID\{f81e9010-6ea4-11ce-a7ff-00aa003ca9f6}\InprocServer32": {"": r"%SystemRoot%\system32\ntshrui.dll"},
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Shell Extensions\Approved": {
        "{0440049F-D1DC-4E46-B27B-98393D79486B}": "PowerRename", "{f81e9010-6ea4-11ce-a7ff-00aa003ca9f6}": "Sharing"},
    # ---- Kingston (real)
    CV + r"\Start\TileProperties\W~{6D809377-6AF0-444B-8957-A3773F02200E}\Kingston_SSD_Manager": {"x": 1},
    CV + r"\Start\TileProperties\W~{6D809377-6AF0-444B-8957-A3773F02200E}\7-Zip": {"x": 1},
    CV + r"\Search\JumplistData": {r"C:\Program Files\Kingston_SSD_Manager\KSM_Gen15.exe": 5,
                                  "Spark Desktop": 1, "com.readdle.SparkDesktop": 2, "Microsoft.Windows.Explorer": 9},
    CV + r"\UFH\SHC": {"0": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Kingston SSD Manager x64\Kingston SSD Manager x64.lnk",
                             r"C:\Program Files\Kingston_SSD_Manager\KSM_Gen15.exe"]},
    CV + r"\Applets\Regedit": {"LastKey": r"Computer\HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Start\TileProperties\W~{6D809377-6AF0-444B-8957-A3773F02200E}\Kingston_"},
    # ---- Spark (real)
    CV + r"\ApplicationAssociationToasts": {"SparkDesktop.mailto_mailto": 0, "MSEdgeHTM_http": 0},
    FU + r"\AppLaunch": {"Spark Desktop": 2, "Microsoft.Windows.Explorer": 50},
    FU + r"\ShowJumpView": {"Spark Desktop": 1},
    FU + r"\AppBadgeUpdated": {"Spark Desktop": 7},
    CV + r"\PushNotifications\Backup\Spark Desktop": {"x": 1},
    CV + r"\PushNotifications\Backup\Microsoft.Windows.Explorer": {"x": 1},
    CV + r"\Start\TileProperties\W~com.readdle.SparkDesktop": {"x": 1},
    r"HKCU\Software\Classes\mailto\shell\open\command": {"": '"' + U + r'\AppData\Local\Programs\SparkDesktop\Spark Desktop.exe" --win-open-url -- "%1"'},
    r"HKCU\Software\Classes\SparkDesktop.mailto\shell\open\command": {"": '"' + U + r'\AppData\Local\Programs\SparkDesktop\Spark Desktop.exe" "%1"'},
    r"HKCU\Software\Classes\.eml\OpenWithProgids": {"SparkDesktop.mailto": "", "Outlook.File.eml.15": ""},
    # ---- the Spark-incident Windows keys (must never come back)
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\HomeFolderDesktop": {"x": 1},
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\VirtualDesktops": {"x": 1},
    r"HKLM\SYSTEM\CurrentControlSet\Services\DispBrokerDesktopSvc": {"ImagePath": r"%SystemRoot%\system32\svchost.exe -k LocalService"},
    r"HKLM\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules": {"x": "v2|Name=Edge|"},
}
for k in list(REG):
    parts = k.split("\\")
    for i in range(2, len(parts)):
        REG.setdefault("\\".join(parts[:i]), {})
LOW = {k.lower(): k for k in REG}

fw = types.ModuleType("winreg")
fw.HKEY_LOCAL_MACHINE, fw.HKEY_CURRENT_USER = "HKLM", "HKCU"
fw.KEY_READ, fw.KEY_WOW64_64KEY, fw.KEY_WOW64_32KEY = 1, 2, 4
fw.REG_SZ, fw.REG_EXPAND_SZ, fw.REG_MULTI_SZ, fw.REG_BINARY, fw.REG_DWORD = 1, 2, 7, 3, 4


class H(str):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def Close(self):
        pass


def OpenKey(base, sub, *a):
    full = (str(base) + "\\" + sub).rstrip("\\") if sub else str(base)
    if full.lower() not in LOW:
        raise OSError("missing")
    return H(LOW[full.lower()])


def _kids(h):
    pre = h.lower() + "\\"
    return sorted({LOW[k][len(pre):].split("\\")[0] for k in LOW if k.startswith(pre)})


def EnumKey(h, i):
    kids = _kids(h)
    if i >= len(kids):
        raise OSError("no more")
    return kids[i]


def EnumValue(h, i):
    vals = list(REG[str(h)].items())
    if i >= len(vals):
        raise OSError("no more")
    n, d = vals[i]
    t = fw.REG_MULTI_SZ if isinstance(d, list) else fw.REG_SZ if isinstance(d, str) else (
        fw.REG_BINARY if isinstance(d, bytes) else fw.REG_DWORD)
    return n, d, t


def QueryValueEx(h, name):
    v = REG[str(h)]
    if name not in v:
        raise OSError("no value")
    return v[name], 1


fw.OpenKey, fw.EnumKey, fw.EnumValue, fw.QueryValueEx = OpenKey, EnumKey, EnumValue, QueryValueEx
sys.modules["winreg"] = fw

os.path = ntpath                       # Windows path rules on Linux (normcase lowercases)
from zerospace import winsafe as W     # noqa: E402
W.IS_WIN = True
W._SYSROOT = "c:\\windows"


def reg_read(k, v=""):
    try:
        return QueryValueEx(OpenKey(k.split("\\")[0].upper(), k.split("\\", 1)[1]), v)[0]
    except OSError:
        return None


W._reg_read = reg_read
from zerospace import regdeep as R      # noqa: E402
R.winreg = fw
R.HIVES = {"HKLM": "HKLM", "HKCU": "HKCU"}
R.V64 = 2
from zerospace.winapps import App      # noqa: E402


def run(name, pub=""):
    app = App(key="", name=name, publisher=pub)
    nd = R.Needles(app, [])
    col = R.Collector(False)
    R._known_places(nd, col, None)
    for root in (r"HKCU\Software", r"HKLM\SOFTWARE"):
        R._walk(nd, col, root, float("inf"), None, [0])
    return W.keep_safe(col.out)


WINDOWS = ["StateRepository", "BackgroundAccessApplications", "HostActivityManager", "UninstallTimes", r"\UFH\SHC",
           "Regedit", r"Classes\mailto", "HomeFolderDesktop", "VirtualDesktops", "DispBrokerDesktopSvc",
           "Microsoft.Windows.Explorer", r"W~{6D809377-6AF0-444B-8957-A3773F02200E}\7-Zip", "Sharing", "{f81e9010",
           "Outlook.File", "MSEdgeHTM", "notepad", "explorer.exe", "FirewallRules"]
EXPECT = {
    ("PowerToys", ""): [r"HKCU\Software\Microsoft\PowerToys", "Microsoft PowerToys Installer.exe", "PowerToys.Settings.exe",
                        "Microsoft.PowerToysWin32", r"W~Microsoft.PowerToysWin32", "PowerToys.exe", "PowerToys.Peek.UI.exe",
                        "Installer_RASAPI32", "Installer_RASMANCS", r"{0440049F-D1DC-4E46-B27B-98393D79486B}",
                        "ContextMenuHandlers\\PowerRenameExt", r"Approved  ::  {0440049F"],
    ("Kingston SSD Manager", "Kingston"): [r"\Kingston_SSD_Manager", "KSM_Gen15.exe"],
    ("Spark Desktop", "Spark"): ["SparkDesktop.mailto_mailto", r"AppLaunch  ::  Spark Desktop", r"ShowJumpView  ::  Spark Desktop",
                                 r"AppBadgeUpdated  ::  Spark Desktop", r"AppSwitched  ::  Spark Desktop",
                                 r"Backup\Spark Desktop", "W~com.readdle.SparkDesktop", r"JumplistData  ::  Spark Desktop",
                                 "com.readdle.SparkDesktop", r"Classes\SparkDesktop.mailto",
                                 r"OpenWithProgids  ::  SparkDesktop.mailto"],
}
bad = []
for (name, pub), want in EXPECT.items():
    found = run(name, pub)
    paths = [f.path for f in found]
    print(f"{name}: {len(found)} items")
    for f in found:
        print("   ", f.kind, f.confidence, f.path)
    for w in want:
        if not any(w.lower() in p.lower() for p in paths):
            bad.append(f"{name}: MISSED {w}")
    for p in paths:
        for x in WINDOWS:
            if x.lower() in p.lower() and not ("Spark Desktop" in p and "Explorer" in x):
                bad.append(f"{name}: OFFERED WINDOWS ITEM {p}")
    assert len(found) <= W.MAX_REGISTRY_ITEMS_PER_APP
if bad:
    print("\n".join(bad))
    sys.exit(1)
print("registry replay: all real leftovers found, no Windows items offered")
