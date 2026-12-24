"""Run: python -m tests.test_v04   Checks for 0.4.0: finders, delete-for-good, new safety gates, silent uninstall."""
import os
import tempfile

os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp())
os.environ["ZEROSPACE_DEMO"] = "1"

from zerospace import finder, quarantine, winsafe as W, winapps, demo  # noqa: E402
from zerospace.leftovers import Leftover  # noqa: E402

# ---- duplicate finder
d = tempfile.mkdtemp()
big = os.urandom(300_000)
for n in ("a.bin", "sub/b.bin", "sub/deeper/c.bin"):
    p = os.path.join(d, n)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(big)
same_size_other = bytearray(big)
same_size_other[150_000] ^= 0xFF                    # same size, same head and tail, different middle
open(os.path.join(d, "x.bin"), "wb").write(bytes(same_size_other))
os.link(os.path.join(d, "a.bin"), os.path.join(d, "hardlink.bin"))     # same file, not a duplicate
os.makedirs(os.path.join(d, "skipme"))
open(os.path.join(d, "skipme", "d.bin"), "wb").write(big)
groups = finder.duplicates([d], 1000, skip=[os.path.join(d, "skipme")])
assert len(groups) == 1, [[f.path for f in g.files] for g in groups]
names = sorted(os.path.basename(f.path) for f in groups[0].files)
assert len(names) == 3 and "x.bin" not in names and "d.bin" not in names, names
assert not ({"a.bin", "hardlink.bin"} <= set(names)), "hard link twin counted as a copy"
finder.auto_select(groups, "newest")
assert sum(f.checked for f in groups[0].files) == 2 and finder.keeps_one(groups)
for f in groups[0].files:
    f.checked = True
assert not finder.keeps_one(groups)

lf = finder.large_files([d], 200_000)
assert lf and lf[0].size == 300_000

# ---- quarantine: delete for good vs quarantine, userfile gate
e = demo.env()
demo.build()
tmpf = os.path.join(e["USERPROFILE"], "Downloads", "dupe-copy.bin")
open(tmpf, "wb").write(b"x" * 5000)
tmp2 = os.path.join(e["USERPROFILE"], "Downloads", "dupe-copy2.bin")
open(tmp2, "wb").write(b"x" * 5000)
items = [Leftover("userfile", tmpf, "dup", "likely", 5000, True)]
b = quarantine.remove(items, "test delete", permanent=True)
assert not os.path.exists(tmpf) and items[0].result == "Deleted", items[0].result
assert b["permanent"] and b["items"][0].get("deleted")
items = [Leftover("userfile", tmp2, "dup", "likely", 5000, True)]
b = quarantine.remove(items, "test quarantine")
assert not os.path.exists(tmp2) and items[0].result == "In quarantine"
assert not quarantine.restore(b["id"]) and os.path.exists(tmp2)

# ---- new winsafe gates (Windows-style paths, checked with an explicit env)
env = {"USERPROFILE": r"C:\Users\Kikka", "ProgramFiles": r"C:\Program Files", "ProgramFiles(x86)": r"C:\Program Files (x86)",
       "ProgramData": r"C:\ProgramData", "SystemRoot": r"C:\Windows", "APPDATA": r"C:\Users\Kikka\AppData\Roaming",
       "LOCALAPPDATA": r"C:\Users\Kikka\AppData\Local"}
if os.sep == "\\":
    for p in [r"C:\Program Files\App\lib.dll", r"C:\ProgramData\X\data.db", r"C:\Windows\System32\a.dll",
              r"C:\$Recycle.Bin\S-1-5\x.txt", r"C:\pagefile.sys"]:
        assert W.user_file_refusal(p, env), p
    assert not W.user_file_refusal(r"C:\Users\Kikka\Downloads\movie (1).mkv", env)
assert W.installed_refusal(r"C:\Program Files\Kingston", [r"C:\Program Files\Kingston\SSD Manager"]) or os.sep != "\\"
assert not W.installed_refusal(r"C:\Program Files\Old", [r"C:\Program Files\Kingston"])
assert W.startup_refusal({"hive": "HKLM", "key": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
                          "name": "SecurityHealth", "value": r"%windir%\system32\SecurityHealthSystray.exe"})
assert not W.startup_refusal({"hive": "HKCU", "key": r"Software\Microsoft\Windows\CurrentVersion\Run",
                              "name": "Spark", "value": r'"C:\Program Files\Spark\Spark.exe" --tray'})
assert W.startup_refusal({"hive": "HKCU", "key": r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                          "name": "x", "value": r"C:\x.exe"})
for pkg in ("Microsoft.WindowsStore_22401.1400.6.0_x64__8wekyb3d8bbwe", "Microsoft.VCLibs.140.00_14.0",
            "Microsoft.UI.Xaml.2.8", "Microsoft.SecHealthUI", "MicrosoftWindows.Client.WebExperience"):
    assert W.store_refusal(pkg), pkg
for pkg in ("SpotifyAB.SpotifyMusic_1.2", "king.com.CandyCrushSaga_1.2", "5319275A.WhatsAppDesktop_2.24"):
    assert not W.store_refusal(pkg), pkg

# ---- silent uninstall detection (Bulk Crap Uninstaller style)
inno = winapps.App(key=r"HKLM32\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{53F657CD}_is1", name="Kingston SSD Manager",
                   uninstall=r'"C:\Program Files\Kingston_SSD_Manager\unins000.exe"')
assert winapps.installer_type(inno) == "inno"
exe, args = winapps.uninstall_command(inno, True)
assert "/VERYSILENT" in args and "/SUPPRESSMSGBOXES" in args, args
msi = winapps.App(key="k", name="X", uninstall="MsiExec.exe /I{ABC}", msi=True)
exe, args = winapps.uninstall_command(msi, True)
assert args.startswith("/X{ABC}") and "/qb" in args, args
exe, args = winapps.uninstall_command(inno, False)
assert args == "", args
print("0.4.0 checks passed")
