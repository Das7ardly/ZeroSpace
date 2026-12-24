"""0.4.2: Quick wins cleaning gate + cleaner on a fake profile, quarantine space check.
Run on Linux (or anywhere): builds its own temp folders, never touches real ones."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
base = tempfile.mkdtemp(prefix="zs042-")
os.environ["ZEROSPACE_DATA_DIR"] = os.path.join(base, "data")
os.makedirs(os.environ["ZEROSPACE_DATA_DIR"])
from zerospace import winsafe as W, quickwins as Q, quarantine          # noqa: E402
from zerospace.leftovers import Leftover                               # noqa: E402

home = os.path.join(base, "Users", "Kikka")
local = os.path.join(home, "AppData", "Local")
temp = os.path.join(local, "Temp")
outside = os.path.join(base, "precious.txt")
old = time.time() - 5 * 86400


def mk(p, data=b"x" * 1000, mtime=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    if mtime:
        os.utime(p, (mtime, mtime))
    return p


env = {"USERPROFILE": home, "LOCALAPPDATA": local, "APPDATA": os.path.join(home, "AppData", "Roaming"),
       "TEMP": temp, "SystemRoot": os.path.join(base, "Windows")}
os.environ.update(env)
os.environ["ZEROSPACE_REAL_WINS"] = "1"
os.environ.pop("ZEROSPACE_DEMO", None)

t_old = mk(os.path.join(temp, "a", "old.tmp"), mtime=old)
t_new = mk(os.path.join(temp, "new.tmp"))
mk(outside)
os.symlink(outside, os.path.join(temp, "link.tmp"))
if os.utime in os.supports_follow_symlinks:         # not on Windows
    os.utime(os.path.join(temp, "link.tmp"), (old, old), follow_symlinks=False)
os.symlink(base, os.path.join(temp, "dirlink"))
d1 = mk(os.path.join(local, "CrashDumps", "app.exe.123.dmp"))
c1 = mk(os.path.join(local, "Google", "Chrome", "User Data", "Default", "Cache", "Cache_Data", "f_0001"))
c_keep = mk(os.path.join(local, "Google", "Chrome", "User Data", "Default", "Bookmarks"))
f1 = mk(os.path.join(local, "Mozilla", "Firefox", "Profiles", "ab.default", "cache2", "entries", "E1"))
inst = mk(os.path.join(home, "Downloads", "setup.exe"), mtime=time.time() - 40 * 86400)
mk(os.path.join(home, "Downloads", "new-setup.exe"))

# gate
assert not W.clean_roots_ok(temp)
assert not W.clean_roots_ok(os.path.join(local, "CrashDumps"))
assert not W.clean_roots_ok(os.path.join(local, "Google", "Chrome", "User Data", "Default", "Cache"))
assert not W.clean_roots_ok(os.path.join(local, "Mozilla", "Firefox", "Profiles", "ab.default", "cache2"))
for bad in [local, home, os.path.join(local, "Google", "Chrome", "User Data", "Default"),
            os.path.join(local, "Google", "Chrome", "User Data"), os.path.join(local, "Microsoft"), base]:
    assert W.clean_roots_ok(bad), bad
assert W.clean_roots_ok(home, dict(env, TEMP=home)), "TEMP set to the profile must be refused"
assert W.clean_refusal(temp, temp), "root itself"
assert W.clean_refusal(outside, temp), "outside"
assert W.clean_refusal(os.path.join(temp, "link.tmp"), temp), "symlink escaping"
assert not W.clean_refusal(t_old, temp)

# listing never follows links
listed = {p for _, p, _ in Q.files_for("temp")}
assert t_old in listed and t_new not in listed and not any("dirlink" in p for p in listed), listed
assert {p for _, p, _ in Q.files_for("installers")} == {inst}

res = Q.clean(["temp", "dumps", "browser"])
assert not os.path.exists(t_old) and os.path.exists(t_new), "temp: old gone, new kept"
assert os.path.exists(outside) and open(outside, "rb").read() == b"x" * 1000, "file behind link untouched"
assert os.path.exists(base) and os.path.islink(os.path.join(temp, "dirlink"))
assert not os.path.exists(d1) and not os.path.exists(c1) and not os.path.exists(f1)
assert os.path.exists(c_keep), "browser profile data (bookmarks) untouched"
assert os.path.isdir(os.path.join(local, "Google", "Chrome", "User Data", "Default", "Cache")), "cache root kept"
assert res["temp"]["count"] == 1 and res["browser"]["count"] == 2, res

# installers through quarantine (userfile gate), then undo
items = [Leftover("userfile", p, "old installer", "likely", s, True) for _, p, s in Q.files_for("installers")]
b = quarantine.remove(items, "Old installers in Downloads")
assert items[0].result == "In quarantine" and not os.path.exists(inst), items[0].result
assert not quarantine.restore(b["id"]) and os.path.exists(inst)

# History record for cleaning
r = quarantine.record("Quick wins: Temp files", [{"kind": "clean", "path": "Temp files", "size": 1000, "done": True,
                                                 "deleted": True}])
assert quarantine.load_index()[0]["id"] == r["id"] and r["size"] == 1000

# quarantine across drives: refuse when it would fill the quarantine drive
import shutil as _sh                                                   # noqa: E402
real = _sh.disk_usage
lo = Leftover("userfile", "D:\\big.iso" if os.sep == "\\" else "/other/big.iso", "x", "likely", 50 * 1000 ** 3)
orig_split = os.path.splitdrive
if os.sep != "\\":
    os.path.splitdrive = lambda p: ("D:", p) if p.startswith("/other") else ("C:", p)
_sh.disk_usage = lambda p: type("U", (), {"free": 10 * 1000 ** 3})()
try:
    assert "Delete for good" in quarantine._space_refusal(lo, str(quarantine.qdir()))
    lo.size = 1000
    assert quarantine._space_refusal(lo, str(quarantine.qdir())) == ""
finally:
    _sh.disk_usage = real
    os.path.splitdrive = orig_split
print("0.4.2 checks passed")
