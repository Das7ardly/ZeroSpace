"""Run: python -m tests.test_bubbles   (bubble map packing and badges; Qt is imported but no window opens)"""
import math
import os
import random
import tempfile

os.environ.setdefault("ZEROSPACE_DATA_DIR", tempfile.mkdtemp())
os.environ["ZEROSPACE_DEMO"] = "1"

from zerospace import scanner, demo  # noqa: E402
from zerospace.quickwins import Win  # noqa: E402
from zerospace.ui.bubblemap import pack, reclaimable, win_roots  # noqa: E402
from zerospace.ui.home import split_size  # noqa: E402

# ---- packing: no overlaps, nothing lost, stays compact
random.seed(4)
for trial in range(30):
    rs = sorted((random.uniform(0.16, 1.0) for _ in range(random.randint(1, 23))), reverse=True)
    cs = pack(rs)
    assert len(cs) == len(rs)
    for i in range(len(rs)):
        for j in range(i + 1, len(rs)):
            d = math.hypot(cs[i][0] - cs[j][0], cs[i][1] - cs[j][1])
            assert d >= rs[i] + rs[j] - 1e-6, f"overlap {trial} {i} {j}"
    area = sum(r * r for r in rs)
    ext = max(math.hypot(x, y) + r for (x, y), r in zip(cs, rs))
    assert ext * ext <= area * 5, "packing is loose"     # 200 random sets peak at ~4.3
assert pack([1.0]) == [(0.0, 0.0)]
print("packing ok")

# ---- badges land on the folder that holds the win, counted once
root = demo.build()
res = scanner.scan(root)
r = res.root
wins = demo.quick_wins()
badges = reclaimable(r, wins)
by_name = {n.name: v for n, v in badges.items()}
assert "Users" in by_name and "Windows" in by_name, by_name.keys()
assert by_name["Windows"][0] == next(w.size for w in wins if w.key == "windows")
users = r.find(os.path.join(root, "Users", "Kikka"))
inner = {n.name: v for n, v in reclaimable(users, wins).items()}
assert inner["Downloads"][1] == ["Old installers in Downloads"], inner
assert "AppData" in inner and "Temp files" in inner["AppData"][1]
total = sum(v[0] for v in badges.values())
assert total <= sum(w.size for w in wins), "never more than measured"
assert reclaimable(r, []) == {} and reclaimable(None, wins) == {}
# a measured win's own paths beat the fallback
w = Win("temp", "Temp", "", 10, 1, [os.path.join(root, "Games")])
assert win_roots(w) == [os.path.join(root, "Games")]
assert {n.name for n in reclaimable(r, [w])} == {"Games"}
print("badges ok")

assert split_size(28.4e9)[1] in ("GB", "GiB") and split_size(0)[0]
print("all bubble checks passed")
