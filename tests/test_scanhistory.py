"""What grew: which sizes are kept, how two scans are compared, how many scans stay."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["ZEROSPACE_DATA_DIR"] = tempfile.mkdtemp(prefix="zshist-")
from zerospace import scanhistory as H                    # noqa: E402
from zerospace.scanner import Node, ScanResult            # noqa: E402

MB, GB = 10 ** 6, 10 ** 9


def tree(spec, exact=True, method="walk", root="C:\\"):
    """spec: {"Users/K/Videos": size of the files directly in it}"""
    top = Node(root, None)
    for path, size in spec.items():
        node, chain = top, [top]
        for part in path.split("/"):
            kid = next((c for c in node.children if c.name == part), None)
            if kid is None:
                kid = Node(part, node)
                node.children.append(kid)
            node = kid
            chain.append(node)
        for n in chain:
            n.size += size
            n.alloc += size
    return ScanResult(top, [], 1.0, False, 0, exact, method=method)


old = tree({"Users/K/Videos": 1 * GB, "Users/K/Docs": 19 * GB, "Games/Old": 5 * GB, "Tiny": 60 * MB, "Swap/A": 9 * GB,
            "Swap/B": 1 * GB, "Same": 7 * GB})
new = tree({"Users/K/Videos": 13 * GB, "Users/K/Docs": 19 * GB, "New": 2 * GB, "Tiny": 70 * MB, "Swap/A": 6 * GB,
            "Swap/B": 4 * GB, "Same": 7 * GB, "Dust": 10 * MB})
got = H.compare(H.sizes(old), H.sizes(new))
assert [("/".join(c.path), c.delta) for c in got] == [
    ("Users", 12 * GB), ("Games", -5 * GB), ("Swap/A", -3 * GB), ("Swap/B", 3 * GB), ("New", 2 * GB)], got
assert H.deepest(got[0]).path == ("Users", "K", "Videos")
assert [c.path for c in got[1].children] == [("Games", "Old")]
assert "Dust" not in H.sizes(new) and "Tiny" in H.sizes(new)
assert H.compare(H.sizes(new), H.sizes(new)) == []
print("compare ok")

# names that sort between a folder and its content must not break the nesting
a, b = tree({"Data/x": GB, "Data-old": GB, "Data (2)/y": GB}), tree({"Data/x": 3 * GB, "Data-old": 2 * GB, "Data (2)/y": GB})
got = H.compare(H.sizes(a), H.sizes(b))
assert [c.path for c in got] == [("Data",), ("Data-old",)] and [c.path for c in got[0].children] == [("Data", "x")], got

deep = tree({"/".join(f"d{i}" for i in range(12)): GB})
assert max(p.count("/") for p in H.sizes(deep)) == H.DEPTH - 1

# saving, and only comparing scans that measured the same way
day = 86400
now = time.mktime((2026, 12, 24, 18, 0, 0, 0, 0, -1))
assert H.earlier(old) == [] and H.best([]) is None
H.save(old, now - 3 * day)
H.save(new, now - 3600)
assert H.earlier(new) == [int(now - 3600), int(now - 3 * day)]
assert H.best(H.earlier(new), now) == int(now - 3 * day), "an earlier day before one hour ago"
assert H.load(new, now - 3 * day).sizes == H.sizes(old)
for other in (tree({"x": GB}, exact=False), tree({"x": GB}, method="table"), tree({"x": GB}, root="D:\\")):
    assert H.earlier(other) == []
stopped = tree({"x": GB}, root="E:\\")
stopped.cancelled = True
H.save(stopped, now)
assert H.earlier(stopped) == []
print("save ok")

# damaged files are ignored
path = H._folder(new) / f"{int(now - 3 * day)}.json.gz"
for junk in (b"", b"no gzip", path.read_bytes()[:40]):
    path.write_bytes(junk)
    assert H.load(new, now - 3 * day) is None

# many scans: the newest five, then one a day, at most about a month of days
place = tree({"x": GB}, root="F:\\")
for i in range(60):
    for hour in range(3):
        H.save(place, now - (60 - i) * day + hour * 3600)
kept = H.earlier(place)
assert len(kept) <= H.KEEP_DAYS + H.KEEP_NEWEST and kept[0] == int(now - day + 7200), len(kept)
assert len({time.strftime("%d%m", time.localtime(t)) for t in kept}) >= 28
odd = tree({"\ud800bad": GB}, root="G:\\")               # NTFS allows broken UTF-16 names
H.save(odd, now)
assert H.load(odd, now).sizes == {"\ud800bad": GB}
print("history checks passed")
