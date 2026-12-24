"""1.0.0: bugs found in the review before the first public release."""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["ZEROSPACE_DATA_DIR"] = tempfile.mkdtemp(prefix="zs100-")
os.environ["ZEROSPACE_DEMO"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from zerospace import demo, drives, finder, quarantine, restorepoints, settings, winapps     # noqa: E402
from zerospace.leftovers import Leftover                                                     # noqa: E402


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


# ---- duplicates: 64-128 KB files that differ only after the first 64 KB are not copies
d = tempfile.mkdtemp()
write(f"{d}/a.bin", b"x" * 70_000 + b"A" * 30_000)
write(f"{d}/b.bin", b"x" * 70_000 + b"B" * 30_000)
assert finder.duplicates([d], 1000) == [], "different files reported as duplicates"
write(f"{d}/c.bin", b"x" * 70_000 + b"A" * 30_000)
groups = finder.duplicates([d], 1000)
assert len(groups) == 1 and {f.name for f in groups[0].files} == {"a.bin", "c.bin"}
print("duplicates ok")

# ---- the copy that stays must still be there when the others are removed
finder.auto_select(groups)
assert finder.kept_copies_ok(groups)
kept = next(f for f in groups[0].files if not f.checked)
os.remove(kept.path)
assert not finder.kept_copies_ok(groups), "the kept copy is gone: removing the others would lose the file"
print("kept copy check ok")

# ---- delete for good: say so when the folder is still there
e = demo.env()
demo.build()
stuck = os.path.join(e["USERPROFILE"], "Downloads", "stuck")
write(os.path.join(stuck, "f.bin"), b"1" * 4000)
real_rmtree = shutil.rmtree


def refuses(path, *a, **k):
    handler = k.get("onexc") or k.get("onerror")
    ex = OSError("Cannot call rmtree on a symbolic link")
    handler(os.path.islink, path, ex if k.get("onexc") else (OSError, ex, None))


shutil.rmtree = refuses
item = Leftover("userfile", stuck, "test", "likely", 4000, True)
batch = quarantine.remove([item], "stuck", permanent=True)
shutil.rmtree = real_rmtree
assert os.path.exists(stuck) and item.result != "Deleted", item.result
assert batch["size"] == 0, "nothing was freed, so nothing is counted"
print("delete result ok")

# ---- History survives a damaged index and never loses the damaged file
item = Leftover("userfile", stuck, "test", "likely", 4000, True)
first = quarantine.remove([item], "keep me")
index = quarantine.qdir() / "index.json"
index.write_text("{ broken", encoding="utf-8")
assert quarantine.load_index() == []
assert list(quarantine.qdir().glob("index.damaged-*.json")), "damaged index kept for repair"
print("history index ok")

# ---- app names never become PowerShell code
for name in ("Foo $(calc.exe)", "Foo `$x", 'Foo "; calc; "', "Foo'; calc; '", "Foo\u2019; calc; \u2019"):
    q = restorepoints.ps_quote(name)
    assert q[0] == q[-1] == "'"
    assert not set(q[1:-1].replace("''", "")) & set("'\u2018\u2019\u201a\u201b"), q
assert winapps.valid_package("5319275A.WhatsAppDesktop_2.24.1_x64__cv1g1gvanyjgm")
assert not winapps.valid_package("x' ; calc ; '")
print("powershell quoting ok")

# ---- settings are written whole or not at all
settings.SETTINGS.save()
assert not list(settings.data_dir().glob("settings*.tmp"))

# ---- network drives are listed without touching them (a dead one blocks for 21 s)
touched = []
got = drives.windows_drives(mask=0b1 << 2 | 0b1 << 24, kind=lambda p: 3 if p[0] == "C" else 4,
                            usage=lambda p: touched.append(p) or (100, 60, 40))
assert [(x.name, x.network) for x in got] == [("C:", False), ("Y:", True)] and touched == ["C:\\"]
print("drives ok")

# ---- apps compare by identity (two entries with equal fields are two apps)
a, b = winapps.App(key="k", name="n"), winapps.App(key="k", name="n")
assert a != b and len({a, b}) == 2

# ---- the "+N more" bubble paints (it crashed the map, and then the app on exit)
from PySide6.QtWidgets import QApplication                                                   # noqa: E402
from zerospace.scanner import Node                                                           # noqa: E402
from zerospace.ui.bubblemap import BubbleMap                                                 # noqa: E402
app = QApplication.instance() or QApplication([])
root = Node("C:\\", None)
for i in range(40):
    n = Node(f"folder{i}", root)
    n.size = 1000 - i
    root.children.append(n)
    root.size += n.size
bm = BubbleMap(lambda n: "#49B265")
bm.resize(700, 600)
bm.set_base(root)
sys.last_exc = None
hook, seen = sys.excepthook, []
sys.excepthook = lambda *a: seen.append(a)
bm.grab()
sys.excepthook = hook
assert not seen and any(n.kind == "more" for n, *_ in bm.items)
print("bubble map ok")

# ---- closing while a measuring thread runs must end normally
import subprocess                                                                            # noqa: E402
code = """
import sys, time
sys.path.insert(0, %r)
from PySide6.QtCore import QTimer
from zerospace import quickwins
quickwins.measure = lambda progress=None: time.sleep(20) or []
import main
from zerospace.ui.main_window import MainWindow
start = MainWindow.__init__
def init(self):
    start(self)
    QTimer.singleShot(700, self.close)
MainWindow.__init__ = init
main.main()
""" % os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
t = time.time()
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
assert r.returncode == 0, (r.returncode, r.stderr[-800:])
assert "Destroyed while" not in r.stderr and time.time() - t < 15
print("clean exit ok")
print("1.0.0 checks passed")
