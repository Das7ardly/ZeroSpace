"""Read-only checks on a real PC. Changes nothing. Run: py tools\\probe_04.py"""
import os, sys, time, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from zerospace import scanner, winapps, orphans, finder, fmt, paths

print("admin:", winapps.is_admin())
demo = os.path.join(os.environ["LOCALAPPDATA"], "ZeroSpace", "demo-drive")
if os.path.isdir(demo):
    used = shutil.disk_usage(demo)
    tot = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(demo) for f in fs)
    print("demo drive exists, logical size", fmt.size(tot))

win = os.environ.get("SystemRoot", r"C:\Windows")
t = time.time(); r1 = scanner.scan(win, exact=False); a = time.time() - t
t = time.time(); r2 = scanner.scan(win, exact=True); b = time.time() - t
print(f"Windows folder  plain: {fmt.size(r1.root.size)} in {a:.0f}s | exact: size {fmt.size(r2.root.size)}, "
      f"on disk {fmt.size(r2.root.alloc)}, hard links counted once {fmt.size(r2.hardlink_bytes)} in {b:.0f}s, "
      f"unreadable folders {r2.errors}")
for c in r2.root.children[:6]:
    print(f"   {c.name:28} {fmt.size(c.size):>10} on disk {fmt.size(c.alloc):>10}")

store = winapps.list_store_apps()
print(f"Store apps listed: {len(store)}:", ", ".join(x.name for x in store[:25]))
apps = winapps.list_apps()
for x in apps:
    if "kingston" in x.name.lower():
        print("Kingston:", x.name, "| installer:", winapps.installer_type(x), "| silent cmd:", winapps.uninstall_command(x, True))

t = time.time(); found = orphans.scan()
print(f"Leftovers tab scan: {len(found)} items in {time.time()-t:.0f}s")
for conf in ("safe", "likely", "review"):
    xs = [x for x in found if x.confidence == conf]
    print(f"  {conf}: {len(xs)}")
    for x in xs[:12]:
        print(f"     {x.kind:9} {fmt.size(x.size):>9}  {x.path}  | {x.reason[:90]}")

dl = os.path.join(os.environ["USERPROFILE"], "Downloads")
t = time.time(); groups = finder.duplicates([dl], 1000 ** 2, skip=finder.default_skips())
print(f"Duplicates in Downloads (>=1 MB): {len(groups)} sets, {fmt.size(sum(g.wasted for g in groups))} extra, {time.time()-t:.0f}s")
for g in groups[:5]:
    print("   ", fmt.size(g.size), " | ".join(os.path.basename(f.path) for f in g.files))
